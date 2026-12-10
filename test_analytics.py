import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from analytics import Analytics


class AnalyticsTests(unittest.TestCase):
    def test_persistence_payment_conversion_and_aggregate_export(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"ANALYTICS_DB_PATH": str(Path(directory) / "analytics.sqlite")}, clear=False):
            store = Analytics("test-token", {"menu_0": "https://example.org"})
            store.record(123, "start", source="telegram_channel")
            store.record(123, "price", "menu_consultation")
            store.record(123, "application", "message")
            store.paid(123, "5000.00", "RUB", "consultation", 48)
            with self.assertRaisesRegex(ValueError, "уже отмечена"):
                store.paid(123, "5000", "RUB", "consultation", 48)
            reopened = Analytics("test-token", {"menu_0": "https://example.org"})
            report = reopened.report("all")
            self.assertEqual((report["users"], report["paying"], report["revenue"]["RUB"]), (1, 1, 5000))
            self.assertEqual(reopened.price_conversion("all"), (1, 1))
            self.assertIn("payment_category,consultation_RUB", reopened.csv("all").decode("utf-8-sig"))
            self.assertNotIn("123", reopened.csv("all").decode("utf-8-sig"))
            snapshot = reopened.backup()
            with sqlite3.connect(":memory:") as restored:
                restored.deserialize(snapshot)
                self.assertEqual(restored.execute("SELECT COUNT(*) FROM payments").fetchone()[0], 1)
            data = (Path(directory) / "analytics.sqlite").read_bytes()
            self.assertNotIn(b"test-token", data)
            self.assertNotIn(b"telegram id", data)

    def test_redirect_signature_and_source_validation(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {
            "ANALYTICS_DB_PATH": str(Path(directory) / "analytics.sqlite"),
            "ANALYTICS_PUBLIC_URL": "https://example.org",
        }, clear=False):
            store = Analytics("test-token", {"menu_0": "https://example.net/path"})
            self.assertIn("https://example.org/out?", store.redirect_url(123, "menu_0"))
            store.record(123, "start", source="<private message>")
            self.assertEqual(store.report("all")["sources"], [("direct", 1)])


if __name__ == "__main__":
    unittest.main()
