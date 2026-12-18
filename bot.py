import asyncio
import hmac
import logging
import re
from html import escape

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatType, ParseMode
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    ErrorEvent,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    ReplyParameters,
)

import config
from analytics import Analytics
import os
from bot_security import IntakeLimit, reply_signature, start_polling

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
logging.getLogger("aiogram.event").setLevel(logging.CRITICAL)

bot = Bot(
    token=config.BOT_TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML)
)
dp = Dispatcher(storage=MemoryStorage())
intake_limit = IntakeLimit()
ADMIN_MESSAGE_TITLE = "НОВОЕ СООБЩЕНИЕ В БОТЕ @tokazakhstan_bot!"
# Accept signed notifications sent before the header was simplified.
ADMIN_PREFIXES = (ADMIN_MESSAGE_TITLE + "\n", "📩 " + ADMIN_MESSAGE_TITLE + "\n")

SCREENS = {
    "back_to_main": [
        "Здравствуйте! Рада приветствовать вас!\n\nЯ — Олеся Аблёзгова, кандидат юридических наук, учредитель Правового агентства «РЕАКЦИЯ» и автор экспертного канала о релокации «Едем в Казахстан».\n\nС помощью бота вы сможете:\n• Записаться на юридическую консультацию;\n• Заказать сопровождение по миграционным услугам (РВП, ВНЖ, ТОО, др.);\n• Приобрести Гайд по переезду в Казахстан;\n• Обратиться по поводу размещения рекламы в канале «Едем в Казахстан».\n\nВыберите нужный раздел в меню ниже",
        [
            [
                "Запись на юридическую консультацию",
                "menu_consultation"
            ],
            [
                "Миграционные услуги",
                "menu_migration_services"
            ],
            [
                "Гайд по переезду в Казахстан",
                "menu_guide"
            ],
            [
                "Отзывы",
                "https://t.me/tokazakhstan_2022/3317"
            ],
            [
                "Обо мне",
                "menu_about"
            ],
            [
                "О юридической компании",
                "https://reaction64.ru"
            ],
            [
                "Запрос по рекламе",
                "menu_ad_info"
            ]
        ]
    ],
    "menu_consultation": [
        "Юридическая консультация Олеси Аблёзговой\n\nКонсультации проводит кандидат юридических наук, специалист по релокации и международному частному праву.\n\nСтоимость юридической консультации:\n\n• для физических лиц по гражданским делам по российскому праву — от 5 000 рублей;\n\n• для физических лиц по налоговым, банковским вопросам; воинскому учёту; легализации в Казахстане (оформление РВП, ВНЖ) — от 7 000 рублей;\n\n• комплексная консультация по релокации (стратегия переезда, налоги, имущество, открытие бизнеса, легализация) — от 10 000 рублей;\n\n• консультации по коммерческим вопросам, иностранному праву, для юридических лиц — от 15 000 рублей.\n\n━━━━━━━━━━━━━━━━━━━━━\nПорядок оказания услуги:\n• согласование времени;\n• оплата консультации;\n• консультация в режиме телефонного разговора или видеосвязи (по вашем выбору).\n\nТакже возможна экспресс-консультация:\n• вопросы голосовым сообщением (до 10 минут) или текстом;\n• оплата услуги;\n• ответ голосовым сообщением (до 15 минут) в течение 1–3 часов в рабочие дни.\nСтоимость экспресс-консультации: 3 000 рублей.\n\n━━━━━━━━━━━━━━━━━━━━━\nПросьба уточнить ваш вопрос перед выбором. Для некоторых ситуаций возможна только индивидуальная консультация (налоговые вопросы, семейные споры и др).\n\nПеред консультацией по релокации, а также по налоговым и банковским вопросам, необходим примерный список ваших вопросов и краткое описание ситуации.\n\nВ ходе консультации вы получите правовую оценку ситуации и информацию о необходимых дальнейших действиях.\n\nДля записи на консультацию или уточнения стоимости направьте краткое описание вашей ситуации",
        [
            [
                "Написать юристу",
                "contact"
            ],
            [
                "Подробнее о комплексной консультации по релокации",
                "https://reaction64.ru/relocation_kz"
            ],
            [
                "⬅️ Главное меню",
                "back_to_main"
            ]
        ]
    ],
    "menu_migration_services": [
        "МИГРАЦИОННЫЕ УСЛУГИ:\n\n• РВП — сопровождение получения разрешения на временное проживание. Срок действия — 1 год, с возможностью продления.\n\n• Сопровождение процедуры получения ВНЖ;\n\n• Сопровождение получения уведомления о прибытии, регистрации по месту пребывания;\n\n• Сопровождение открытия ТОО;\n\n• Сопровождение открытия банковских карт СНГ.",
        [
            [
                "Запросить услугу",
                "https://t.me/kz_konsalting"
            ],
            [
                "⬅️ Главное меню",
                "back_to_main"
            ]
        ]
    ],
    "menu_guide": [
        "ГАЙД ПО ПЕРЕЕЗДУ В КАЗАХСТАН:\n\n• пошаговый ЮРИДИЧЕСКИЙ путеводитель;\n• 30+ страниц исключительно важной, актуальной и необходимой информации, которая позволит вам спокойно переехать в Казахстан;\n• четкий план: с чего начинать дома, куда бежать и что делать по приезду;\n• разобраны все необходимые для обустройства нюансы: документы, апостили, доверенности, деньги, животные, авто, выезд, ИИН, ЦОНы, ЭЦП, SIM-карты, телефоны, банки, жилье, работа, регистрация, РВП, ВНЖ.\n\nОграничения использования: гайд создан для граждан России по законодательству России и Казахстана.\nРелокацию из других стран обсуждаем в рамках индивидуальной консультации.\n\n━━━━━━━━━━━━━━━━━━━━━\nКак это работает:\n• оплата любой картой (через официальное приложение Telegram);\n• получение доступа к pdf-файлу;\n• внимательное изучение;\n• переезд в Казахстан.",
        [
            [
                "Подробнее о гайде",
                "https://reaction64.ru/relocation_kz_guide"
            ],
            [
                "КУПИТЬ ГАЙД",
                "https://web.tribute.tg/p/E1i"
            ],
            [
                "⬅️ Главное меню",
                "back_to_main"
            ]
        ]
    ],
    "menu_about": [
        "Автор блога: Олеся Аблёзгова\n\n• Кандидат юридических наук, соучредитель Правового агентства “РЕАКЦИЯ”;\n• Более 20 лет успешной юридической практики;\n\n• Специализация в области миграции, международного частного и гражданского права.\n• Эксперт и спикер в СМИ;\n• Реальные судебные дела как на территории России, так и на территории Республики Казахстан.",
        [
            [
                "Подробнее обо мне на сайте компании",
                "https://reaction64.ru/department"
            ],
            [
                "Интервью и публикации в СМИ",
                "https://reaction64.ru/smi"
            ],
            [
                "⬅️ Главное меню",
                "back_to_main"
            ]
        ]
    ],
    "menu_ad_info": [
        "Размещение рекламы в канале «Едем в Казахстан» и чате «Переезд в Казахстан»\n\nДля определения возможности и стоимости размещения рекламного поста, предварительно просим направить информацию о вашей рекламе:\n\n• Примерный текст поста с информацией о рекламируемых товарах, услугах или канале;\n• Желаемую площадку (канал или чат) и примерные даты публикации.\n\nОбратите внимание: без информации о предмете рекламы заявки не рассматриваются.\n\nНажмите кнопку ниже, чтобы направить материалы",
        [
            [
                "Направить запрос на рекламу",
                "start_ad_input"
            ],
            [
                "⬅️ Главное меню",
                "back_to_main"
            ]
        ]
    ],
    "start_ad_input": [
        "Отправьте текст вашего рекламного поста\n\nПришлите в ответном сообщении текст поста. Вы также можете прикрепить баннер или изображение к сообщению",
        [
            [
                "Отмена",
                "back_to_main"
            ]
        ]
    ]
}
DELIVERED = "Спасибо! Ваше сообщение направлено.\nМы ответим вам в этом чате в ближайшее рабочее время."
REPLY_TITLE = "Ответ («Едем в Казахстан»):"
REPLY_FOOTER = "────────────────────────\n(Вы можете написать ответное сообщение прямо сюда)"

CONTACT_URL = config.LAWYER_CONTACT_URL

DESTINATIONS = {f"{screen}_{index}": (CONTACT_URL if target == "contact" else target)
                for screen, (_, buttons) in SCREENS.items()
                for index, (_, target) in enumerate(buttons) if target == "contact" or target.startswith("https://")}
analytics = Analytics(config.BOT_TOKEN, DESTINATIONS)
EXCLUDED_IDS = {config.ADMIN_ID} | {
    int(value) for value in os.getenv("ANALYTICS_EXCLUDE_IDS", "").split(",") if value.strip().isdigit()
}


def track(user_id, kind, detail="", source="direct"):
    if user_id not in EXCLUDED_IDS:
        analytics.record(user_id, kind, detail, source)


def verified_customer(message):
    original = message.reply_to_message
    if not original or not original.from_user or original.from_user.id != bot.id or original.chat.id != config.ADMIN_ID:
        return None
    content = original.text or ""
    if not content.startswith(ADMIN_PREFIXES):
        return None
    match = re.fullmatch(r"#user_([1-9][0-9]{0,15}) ([0-9a-f]{64})", content.rstrip().rsplit("\n", 1)[-1])
    if not match or not hmac.compare_digest(match[2], reply_signature(config.BOT_TOKEN, config.ADMIN_ID, int(match[1]))):
        return None
    return int(match[1])


@dp.message(Command("stats"), F.chat.type == ChatType.PRIVATE, F.from_user.id == config.ADMIN_ID)
async def stats(message: Message):
    period = (message.text or "").split()
    period = period[1] if len(period) == 2 else "day"
    try:
        data = analytics.report(period)
    except ValueError as error:
        await message.answer(str(error))
        return
    counts = {kind: sum(row[2] for row in data["events"] if row[0] == kind)
              for kind in ("start", "button", "section", "price", "contact", "application", "external")}
    exposed, converted = analytics.price_conversion(period)
    paid = data["paying"]
    leads = counts["application"]
    lines = [f"Статистика {period} (UTC)", f"Посетители: {data['users']} (новые {data['new']}, повторные {data['returning']})",
             f"Запуски: {counts['start']}; кнопки: {counts['button']}; разделы: {counts['section']}",
             f"Показ цены: {counts['price']} ({exposed} человек); обращения: {counts['contact']}; заявки: {leads}",
             f"Внешние переходы: {counts['external']}; оплатили: {paid}",
             f"Конверсия после цены: {converted / exposed * 100:.1f}%" if exposed else "Конверсия после цены: —",
             "Выручка: " + (", ".join(f"{amount} {currency}" for currency, amount in sorted(data['revenue'].items())) or "0"),
             "Источники: " + (", ".join(f"{source} {count}" for source, count in data["sources"]) or "—"),
             "Команды: /stats day|week|month|all; /stats_csv [период]; /paid сумма валюта категория (ответом на уведомление клиента)"]
    await message.answer("\n".join(lines))



@dp.message(Command("stats_csv"), F.chat.type == ChatType.PRIVATE, F.from_user.id == config.ADMIN_ID)
async def stats_csv(message: Message):
    parts = (message.text or "").split()
    period = parts[1] if len(parts) == 2 else "month"
    try:
        contents = analytics.csv(period)
    except ValueError as error:
        await message.answer(str(error))
        return
    await message.answer_document(BufferedInputFile(contents, filename=f"analytics-{period}.csv"))


@dp.message(Command("backup"), F.chat.type == ChatType.PRIVATE, F.from_user.id == config.ADMIN_ID)
async def backup_analytics(message: Message):
    from datetime import datetime, timezone
    filename = f"analytics-{datetime.now(timezone.utc):%Y-%m-%d}.sqlite"
    await message.answer_document(BufferedInputFile(analytics.backup(), filename=filename))


@dp.message(Command("paid"), F.chat.type == ChatType.PRIVATE, F.from_user.id == config.ADMIN_ID)
async def paid(message: Message):
    parts = (message.text or "").split()
    user_id = verified_customer(message)
    if len(parts) != 4 or user_id is None or user_id in EXCLUDED_IDS:
        await message.answer("Ответьте на подлинное уведомление о клиенте: /paid 5000 RUB consultation. Категории: consultation, migration, documents, guide, advertising, other")
        return
    try:
        analytics.paid(user_id, parts[1], parts[2].upper(), parts[3].lower(), message.reply_to_message.message_id)
    except ValueError as error:
        await message.answer(str(error))
        return
    await message.answer("Оплата учтена в статистике.")


def keyboard(screen, user_id=None):
    rows = []
    for index, (label, target) in enumerate(SCREENS[screen][1]):
        if target == "contact":
            target = CONTACT_URL
        if user_id not in (None, *EXCLUDED_IDS) and (target.startswith("https://") or target == CONTACT_URL):
            target = analytics.redirect_url(user_id, f"{screen}_{index}")
        action = {"url": target} if target.startswith("https://") else {"callback_data": target}
        rows.append([InlineKeyboardButton(text=label, **action)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@dp.message(CommandStart(), F.chat.type == ChatType.PRIVATE)
async def cmd_start(message: Message):
    await message.answer(SCREENS["back_to_main"][0], reply_markup=keyboard("back_to_main", message.from_user.id))
    track(message.from_user.id, "start", source=(message.text or "").split(maxsplit=1)[1] if len((message.text or "").split(maxsplit=1)) == 2 else "direct")


@dp.callback_query(F.message.chat.type == ChatType.PRIVATE)
async def navigate(callback: CallbackQuery):
    screen = callback.data
    if screen == "pending":
        track(callback.from_user.id, "button", "pending")
        await callback.answer("Материал готовится к размещению.")
        return
    if screen not in SCREENS:
        screen = "back_to_main"
    await callback.answer()
    text = SCREENS[screen][0]
    markup = keyboard(screen, callback.from_user.id)
    track(callback.from_user.id, "button", screen)
    if screen != "back_to_main":
        track(callback.from_user.id, "section", screen)
    if screen == "menu_consultation":
        track(callback.from_user.id, "price", screen)
    if callback.message.text == text and callback.message.reply_markup == markup:
        return
    if callback.message.text:
        await callback.message.edit_text(text, reply_markup=markup)
    else:
        await callback.message.answer(text, reply_markup=markup)

@dp.message(Command("id", "myid"), F.chat.type == ChatType.PRIVATE)
async def cmd_get_id(message: Message):
    """Помогает узнать свой Telegram ID"""
    await message.answer(
        f"Ваш числовой Telegram ID: <code>{message.from_user.id}</code>"
    )


@dp.message(F.chat.type == ChatType.PRIVATE, F.from_user.id == config.ADMIN_ID, F.reply_to_message)
async def process_admin_reply(message: Message):
    original = message.reply_to_message
    original_text = original.text or ""
    match = re.fullmatch(
        r"#user_([1-9][0-9]{0,15}) ([0-9a-f]{64})",
        original_text.rstrip().rsplit("\n", 1)[-1],
    )
    if (
        not original.from_user
        or original.from_user.id != bot.id
        or not original_text.startswith(ADMIN_PREFIXES)
        or original.chat.id != config.ADMIN_ID
        or not match
        or not hmac.compare_digest(
            match[2], reply_signature(config.BOT_TOKEN, config.ADMIN_ID, int(match[1]))
        )
    ):
        await message.answer("Чтобы ответить пользователю, нажмите «Ответить» на уведомлении «НОВОЕ СООБЩЕНИЕ».")
        return

    target_user_id = int(match.group(1))
    try:
        body = message.text or message.caption or ""
        formatted = f"{REPLY_TITLE}\n\n{body}\n{REPLY_FOOTER}"
        size = len(formatted.encode("utf-16-le")) // 2
        if message.text and size <= 4096:
            await bot.send_message(target_user_id, formatted, parse_mode=None)
        elif message.content_type in {"photo", "video", "document", "audio", "animation", "voice"} and size <= 1024:
            await message.copy_to(target_user_id, caption=formatted, parse_mode=None)
        else:
            await bot.send_message(target_user_id, REPLY_TITLE, parse_mode=None)
            await message.copy_to(target_user_id)
            await bot.send_message(target_user_id, REPLY_FOOTER, parse_mode=None)
    except TelegramAPIError as error:
        logger.warning("Ошибка доставки ответа: %s", type(error).__name__)
        await message.answer(
            "Ответ не доставлен. Проверьте, что пользователь может получать сообщения бота, "
            "или повторите отправку в другом формате."
        )
        return

    await message.reply("Ответ доставлен пользователю в чат бота.")


@dp.message(F.chat.type == ChatType.PRIVATE, F.from_user)
async def handle_any_user_message(message: Message):
    """Доставляет входящие сообщения администратору и подтверждает успешную отправку."""
    user = message.from_user
    if user.id == config.ADMIN_ID:
        await message.answer("Для ответа пользователю ответьте на уведомление о его обращении.")
        return
    if not intake_limit.allow(user.id):
        return
    user_name = escape(user.full_name)
    user_info = f"@{escape(user.username)}" if user.username else "без username"
    admin_header = (
        f"<b>{ADMIN_MESSAGE_TITLE}</b>\n\n"
        f"<b>От:</b> {user_name} ({user_info})\n"
        f"<b>ID:</b> <code>{user.id}</code>\n\n"
        "Чтобы ответить пользователю, нажмите «Ответить» на этом уведомлении.\n"
        f"#user_{user.id} {reply_signature(config.BOT_TOKEN, config.ADMIN_ID, user.id)}"
    )
    try:
        copied = await message.copy_to(chat_id=config.ADMIN_ID)
        await bot.send_message(
            chat_id=config.ADMIN_ID,
            text=admin_header,
            reply_parameters=ReplyParameters(message_id=copied.message_id),
        )
    except TelegramAPIError as error:
        logger.warning("Ошибка доставки обращения: %s", type(error).__name__)
        await message.answer("Сообщение не доставлено полностью. Попробуйте отправить его ещё раз.")
        return

    track(user.id, "application", "message")
    await message.answer(DELIVERED, reply_markup=keyboard("back_to_main", user.id))


# ===================== ЗАПУСК =====================

@dp.errors()
async def log_update_error(event: ErrorEvent) -> bool:
    logger.error("Ошибка обработки обновления: %s", type(event.exception).__name__)
    return True


async def main():
    logger.info("Запуск бота «Пограничник» (@tokazakhstan_bot)...")
    redirect_server = await analytics.serve()
    try:
        await start_polling(bot, dp, "tokazakhstan_bot", logger)
    finally:
        if redirect_server:
            await redirect_server.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
