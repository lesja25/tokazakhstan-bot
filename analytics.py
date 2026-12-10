"""Small, private SQLite event store for the bot's commercial funnel."""

import csv
import hmac
import io
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlencode

from aiohttp import web

PERIODS = {"day": 1, "week": 7, "month": 30, "all": None}
CATEGORIES = {"consultation", "migration", "documents", "guide", "advertising", "other"}
EVENTS = {"start", "button", "section", "price", "contact", "application", "external"}


class Analytics:
    def __init__(self, token, destinations):
        path = Path(os.getenv("ANALYTICS_DB_PATH", "/data/analytics.sqlite" if os.getenv("RAILWAY_ENVIRONMENT") else "analytics.sqlite"))
        if os.getenv("RAILWAY_ENVIRONMENT") and not path.is_relative_to("/data"):
            raise RuntimeError("ANALYTICS_DB_PATH должен находиться на Railway Volume /data")
        if os.getenv("RAILWAY_ENVIRONMENT") and not Path("/data").is_mount():
            raise RuntimeError("Подключите Railway Volume к /data перед запуском аналитики")
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.secret = sha256(("analytics:v1:" + token).encode()).digest()
        self.destinations = destinations
        self.public_url = os.getenv("ANALYTICS_PUBLIC_URL", "").rstrip("/")
        if self.public_url and not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]+)?", self.public_url):
            raise RuntimeError("ANALYTICS_PUBLIC_URL должен быть публичным HTTPS адресом")
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    uid TEXT PRIMARY KEY, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
                    source TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY, uid TEXT NOT NULL, at TEXT NOT NULL,
                    kind TEXT NOT NULL, detail TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS events_at ON events(at);
                CREATE INDEX IF NOT EXISTS events_uid_at ON events(uid, at);
                CREATE TABLE IF NOT EXISTS payments (
                    id INTEGER PRIMARY KEY, uid TEXT NOT NULL, at TEXT NOT NULL,
                    amount TEXT NOT NULL, currency TEXT NOT NULL, category TEXT NOT NULL,
                    reference TEXT NOT NULL UNIQUE
                );
                CREATE INDEX IF NOT EXISTS payments_at ON payments(at);
            """)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA busy_timeout=10000")
        return db

    def identity(self, user_id):
        return hmac.digest(self.secret, f"user:{user_id}".encode(), "sha256").hex()

    def record(self, user_id, kind, detail="", source="direct"):
        if kind not in EVENTS or not re.fullmatch(r"[a-z0-9_]{0,64}", detail):
            raise ValueError("Invalid analytics event")
        uid = self.identity(user_id)
        now = datetime.now(timezone.utc).isoformat()
        source = source if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", source) else "direct"
        with self.connect() as db:
            db.execute("INSERT INTO users VALUES (?, ?, ?, ?) ON CONFLICT(uid) DO UPDATE SET last_seen=excluded.last_seen", (uid, now, now, source))
            db.execute("INSERT INTO events(uid, at, kind, detail) VALUES (?, ?, ?, ?)", (uid, now, kind, detail))
            self.cleanup(db, now)

    def cleanup(self, db, now):
        # One cleanup per calendar day, shared across process restarts.
        db.execute("CREATE TABLE IF NOT EXISTS maintenance (day TEXT PRIMARY KEY)")
        day = now[:10]
        if db.execute("INSERT OR IGNORE INTO maintenance(day) VALUES (?)", (day,)).rowcount:
            cutoff = (datetime.now(timezone.utc) - timedelta(days=365)).isoformat()
            db.execute("DELETE FROM events WHERE at < ?", (cutoff,))
            db.execute("DELETE FROM users WHERE last_seen < ?", (cutoff,))
            db.execute("DELETE FROM payments WHERE at < ?", ((datetime.now(timezone.utc) - timedelta(days=1095)).isoformat(),))
            db.execute("DELETE FROM maintenance WHERE day < ?", (day,))

    def paid(self, user_id, amount, currency, category, reference):
        if category not in CATEGORIES or not re.fullmatch(r"[A-Z]{3}", currency):
            raise ValueError("Недопустимая категория или валюта")
        try:
            value = Decimal(amount)
        except InvalidOperation:
            raise ValueError("Неверная сумма") from None
        if not value.is_finite() or value <= 0 or value > 1_000_000_000 or value.as_tuple().exponent < -2:
            raise ValueError("Сумма должна быть положительной, не более двух знаков после запятой")
        uid = self.identity(user_id)
        now = datetime.now(timezone.utc).isoformat()
        with self.connect() as db:
            if not db.execute("SELECT 1 FROM users WHERE uid=?", (uid,)).fetchone():
                raise ValueError("Пользователь отсутствует в аналитике")
            try:
                db.execute("INSERT INTO payments(uid, at, amount, currency, category, reference) VALUES (?, ?, ?, ?, ?, ?)",
                           (uid, now, str(value), currency, category, str(reference)))
            except sqlite3.IntegrityError:
                raise ValueError("Оплата по этому уведомлению уже отмечена") from None

    def report(self, period):
        if period not in PERIODS:
            raise ValueError("Период: day, week, month, all")
        since = (datetime.now(timezone.utc) - timedelta(days=PERIODS[period])).isoformat() if PERIODS[period] else ""
        with self.connect() as db:
            events = db.execute("SELECT kind, detail, COUNT(*), COUNT(DISTINCT uid) FROM events WHERE at>=? GROUP BY kind, detail ORDER BY kind, detail", (since,)).fetchall()
            users = db.execute("SELECT COUNT(DISTINCT uid) FROM events WHERE at>=?", (since,)).fetchone()[0]
            new = db.execute("SELECT COUNT(*) FROM users WHERE first_seen>=?", (since,)).fetchone()[0]
            returning = db.execute("SELECT COUNT(DISTINCT uid) FROM events WHERE at>=? AND uid IN (SELECT uid FROM users WHERE first_seen<?)", (since, since)).fetchone()[0] if since else db.execute("SELECT COUNT(*) FROM (SELECT uid FROM events WHERE kind='start' GROUP BY uid HAVING COUNT(*) > 1)").fetchone()[0]
            payments = db.execute("SELECT uid, amount, currency, category FROM payments WHERE at>=?", (since,)).fetchall()
            categories = db.execute("SELECT category, currency, amount FROM payments WHERE at>=?", (since,)).fetchall()
            sources = db.execute("SELECT source, COUNT(*) FROM users WHERE first_seen>=? GROUP BY source ORDER BY COUNT(*) DESC", (since,)).fetchall()
        revenue = {}
        for _, amount, currency, _ in payments:
            revenue[currency] = revenue.get(currency, Decimal(0)) + Decimal(amount)
        return {"period": period, "users": users, "new": new, "returning": returning,
                "events": events, "payments": payments, "paying": len({p[0] for p in payments}),
                "revenue": revenue, "categories": categories, "sources": sources}

    def price_conversion(self, period):
        if period not in PERIODS:
            raise ValueError("Период: day, week, month, all")
        days = PERIODS[period]
        since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat() if days else ""
        with self.connect() as db:
            exposed = db.execute("SELECT COUNT(DISTINCT uid) FROM events WHERE kind='price' AND at>=?", (since,)).fetchone()[0]
            converted = db.execute("""SELECT COUNT(DISTINCT p.uid) FROM payments p
                WHERE p.at>=? AND EXISTS (SELECT 1 FROM events e WHERE e.uid=p.uid
                AND e.kind='price' AND e.at>=? AND e.at<=p.at)""", (since, since)).fetchone()[0]
        return exposed, converted

    def csv(self, period):
        report = self.report(period)
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(("period", "metric", "detail", "events", "unique_users"))
        for kind, detail, count, users in report["events"]:
            writer.writerow((period, kind, detail, count, users))
        for source, count in report["sources"]:
            writer.writerow((period, "source", source, count, count))
        category_totals = {}
        for category, currency, amount in report["categories"]:
            category_totals[(category, currency)] = category_totals.get((category, currency), Decimal(0)) + Decimal(amount)
        for (category, currency), amount in sorted(category_totals.items()):
            writer.writerow((period, "payment_category", f"{category}_{currency}", amount, ""))
        for currency, amount in sorted(report["revenue"].items()):
            writer.writerow((period, "revenue", currency, amount, report["paying"]))
        return out.getvalue().encode("utf-8-sig")

    def backup(self):
        """Return a consistent SQLite snapshot for admin-initiated off-volume storage."""
        with self.connect() as source, sqlite3.connect(":memory:") as snapshot:
            source.backup(snapshot)
            return snapshot.serialize()

    def redirect_url(self, user_id, destination_key):
        if not self.public_url or destination_key not in self.destinations:
            return self.destinations[destination_key]
        uid = self.identity(user_id)
        signature = hmac.digest(self.secret, f"click:{uid}:{destination_key}".encode(), "sha256").hex()
        return f"{self.public_url}/out?{urlencode({'u': uid, 'k': destination_key, 's': signature})}"

    async def serve(self):
        if not self.public_url:
            return None

        async def redirect(request):
            uid, key, signature = (request.query.get(k, "") for k in ("u", "k", "s"))
            expected = hmac.digest(self.secret, f"click:{uid}:{key}".encode(), "sha256").hex()
            if key not in self.destinations or not re.fullmatch(r"[a-f0-9]{64}", uid) or not hmac.compare_digest(signature, expected):
                raise web.HTTPNotFound()
            with self.connect() as db:
                db.execute("INSERT INTO events(uid, at, kind, detail) VALUES (?, ?, 'external', ?)",
                           (uid, datetime.now(timezone.utc).isoformat(), key))
                if key.endswith("_0") and self.destinations[key].startswith("https://t.me/"):
                    db.execute("INSERT INTO events(uid, at, kind, detail) VALUES (?, ?, 'contact', ?)",
                               (uid, datetime.now(timezone.utc).isoformat(), key))
            raise web.HTTPFound(self.destinations[key])

        app = web.Application()
        app.router.add_get("/out", redirect)
        runner = web.AppRunner(app)
        await runner.setup()
        await web.TCPSite(runner, "0.0.0.0", int(os.getenv("PORT", "8080"))).start()
        return runner
