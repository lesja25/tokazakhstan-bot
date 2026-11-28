import hmac
import os
import re
from collections import OrderedDict
from logging import Logger
from time import monotonic

from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramAPIError


def required_bot_token() -> str:
    token = os.getenv("BOT_TOKEN", "").strip()
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]{30,}", token, flags=re.ASCII):
        raise SystemExit("Задайте BOT_TOKEN в переменных окружения.")
    return token


def required_admin_id() -> int:
    admin_id = os.getenv("ADMIN_ID", "").strip()
    if not re.fullmatch(r"[1-9][0-9]{0,15}", admin_id, flags=re.ASCII):
        raise SystemExit("Задайте положительный числовой ADMIN_ID в переменных окружения.")
    value = int(admin_id)
    if value >= 2**52:
        raise SystemExit("ADMIN_ID вне диапазона Telegram.")
    return value


def reply_signature(token: str, admin_id: int, user_id: int) -> str:
    payload = f"admin-reply:v1:{admin_id}:{user_id}".encode()
    return hmac.digest(token.encode(), payload, "sha256").hex()


class IntakeLimit:
    WINDOW_SECONDS = 15
    MAX_MESSAGES_PER_USER = 10
    MAX_TRACKED_USERS = 2048

    def __init__(self):
        self.windows: OrderedDict[int, tuple[float, int]] = OrderedDict()

    def allow(self, user_id: int) -> bool:
        now = monotonic()
        while self.windows:
            _, (started, _) = next(iter(self.windows.items()))
            if now - started < self.WINDOW_SECONDS:
                break
            self.windows.popitem(last=False)
        if user_id in self.windows:
            started, count = self.windows[user_id]
            if count >= self.MAX_MESSAGES_PER_USER:
                return False
            self.windows[user_id] = (started, count + 1)
            return True
        if len(self.windows) >= self.MAX_TRACKED_USERS:
            return False
        self.windows[user_id] = (now, 1)
        return True


async def start_polling(bot: Bot, dispatcher: Dispatcher, expected_username: str, logger: Logger):
    async with bot.session:
        try:
            account = await bot.me()
            if (account.username or "").casefold() != expected_username:
                raise SystemExit("BOT_TOKEN принадлежит другому боту. Проверьте Railway Variables.")
            webhook = await bot.get_webhook_info()
            if webhook.url:
                logger.warning("Обнаружен webhook. Отключаю его для long polling.")
                await bot.delete_webhook(drop_pending_updates=False)
        except TelegramAPIError as error:
            raise SystemExit(f"Ошибка запуска Telegram API: {type(error).__name__}") from None
        await dispatcher.start_polling(bot, close_bot_session=False)
