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
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    CallbackQuery,
    ErrorEvent,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
    ReplyParameters,
)

import config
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
ADMIN_MESSAGE_TITLE = "📩 НОВОЕ СООБЩЕНИЕ В БОТЕ @tokazakhstan_bot!"


# ===================== FSM СОСТОЯНИЯ =====================

class AdRequestState(StatesGroup):
    waiting_for_message = State()


# ===================== КЛАВИАТУРЫ =====================

def get_main_menu_keyboard() -> InlineKeyboardMarkup:
    """Главное меню бота @tokazakhstan_bot («Пограничник» РК)"""
    keyboard = [
        [InlineKeyboardButton(text="🗓 Запись на юридическую консультацию", callback_data="menu_consultation")],
        [InlineKeyboardButton(text="🏢 Миграционные услуги: РВП, ВНЖ, ТОО и др.", callback_data="menu_migration_services")],
        [InlineKeyboardButton(text="📖 Гайд по переезду в Казахстан", callback_data="menu_guide")],
        [InlineKeyboardButton(text="⭐ Отзывы", url=config.REVIEWS_URL)],
        [
            InlineKeyboardButton(text="👩‍💼 Обо мне", url=config.ABOUT_URL),
            InlineKeyboardButton(text="🏛 О юридической компании", url=config.COMPANY_URL),
        ],
        [InlineKeyboardButton(text="📢 Запрос по рекламе", callback_data="menu_ad_info")],
        [InlineKeyboardButton(text="💬 Написать администратору", callback_data="write_to_admin")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def get_consultation_keyboard() -> InlineKeyboardMarkup:
    """Клавиатура раздела Консультации"""
    keyboard = [
        [InlineKeyboardButton(text="💬 Написать юристу", url=config.LAWYER_CONTACT_URL)],
        [InlineKeyboardButton(text="ℹ️ Подробнее о комплексной консультации", url=config.CONSULTATION_MORE_URL)],
        [InlineKeyboardButton(text="⬅️ Главное меню", callback_data="back_to_main")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def get_migration_services_keyboard() -> InlineKeyboardMarkup:
    """Клавиатура раздела Миграционные услуги"""
    keyboard = [
        [InlineKeyboardButton(text="💬 Запросить услугу", url=config.MIGRATION_CONTACT_URL)],
        [InlineKeyboardButton(text="⬅️ Главное меню", callback_data="back_to_main")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def get_guide_keyboard() -> InlineKeyboardMarkup:
    """Клавиатура раздела Гайд по переезду"""
    keyboard = [
        [InlineKeyboardButton(text="ℹ️ Подробнее о гайде", url=config.GUIDE_MORE_URL)],
        [InlineKeyboardButton(text="💳 КУПИТЬ ГАЙД", url=config.GUIDE_BUY_URL)],
        [InlineKeyboardButton(text="⬅️ Главное меню", callback_data="back_to_main")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def get_ad_info_keyboard() -> InlineKeyboardMarkup:
    """Клавиатура экрана условий рекламы"""
    keyboard = [
        [InlineKeyboardButton(text="✍️ Направить запрос на рекламу", callback_data="start_ad_input")],
        [InlineKeyboardButton(text="⬅️ Главное меню", callback_data="back_to_main")],
    ]
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def get_cancel_ad_keyboard() -> InlineKeyboardMarkup:
    """Кнопка отмены при вводе рекламного поста"""
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="back_to_main")]]
    )


# ===================== ТЕКСТЫ =====================

WELCOME_TEXT = (
    "<b>Здравствуйте! Рада приветствовать вас!</b> 🇰🇿\n\n"
    "Я — <b>Олеся Аблёзгова</b>, кандидат юридических наук, учредитель Правового агентства <b>«РЕАКЦИЯ»</b> "
    "и автор экспертного канала о релокации <b>«Едем в Казахстан»</b>.\n\n"
    "С помощью бота «Пограничник» вы сможете:\n"
    "• <b>Записаться на юридическую консультацию</b>;\n"
    "• <b>Заказать миграционные услуги</b> (РВП, ВНЖ, ТОО, счета);\n"
    "• <b>Приобрести Гайд по переезду в Казахстан</b>;\n"
    "• <b>Обратиться по поводу размещения рекламы</b> в канале «Едем в Казахстан».\n\n"
    "Выберите нужный раздел в меню ниже 👇"
)

CONSULTATION_TEXT = (
    "<b>⚖️ Юридическая консультация Олеси Аблёзговой</b>\n\n"
    "Консультации проводит кандидат юридических наук, специалист по релокации и международному частному праву.\n\n"
    "<b>Стоимость юридической консультации:</b>\n\n"
    "✔️ <b>для физических лиц по гражданским делам по российскому праву</b> — от 5 000 рублей;\n\n"
    "✔️ <b>для физических лиц по налоговым, банковским вопросам; воинскому учёту; легализации в РК (оформление РВП, ВНЖ)</b> — от 7 000 рублей;\n\n"
    "✔️ <b>комплексная консультация по релокации</b> (стратегия переезда, налоги, имущество, открытие бизнеса, легализация) — от 10 000 рублей;\n\n"
    "✔️ <b>консультации по коммерческим вопросам, иностранному праву, для юридических лиц</b> — от 15 000 рублей.\n\n"
    "━━━━━━━━━━━━━━━━━━━━━\n"
    "<b>Порядок оказания услуги:</b>\n"
    "✔️ согласование времени;\n"
    "✔️ оплата консультации;\n"
    "✔️ консультация в режиме телефонного разговора или видеосвязи (по вашему выбору).\n\n"
    "<b>Также возможна экспресс-консультация:</b>\n"
    "✔️ вопросы голосовым сообщением (до 10 минут) или текстом;\n"
    "✔️ оплата услуги;\n"
    "✔️ ответ голосовым сообщением (до 15 минут) в течение 1–3 часов в рабочие дни.\n"
    "Стоимость экспресс-консультации: 3 000 рублей.\n\n"
    "━━━━━━━━━━━━━━━━━━━━━\n"
    "Просьба уточнить ваш вопрос перед выбором. Для некоторых ситуаций возможна только индивидуальная консультация (налоговые вопросы, семейные споры и др).\n\n"
    "Перед консультацией по релокации, а также по налоговым и банковским вопросам, необходим примерный список ваших вопросов и краткое описание ситуации.\n\n"
    "В ходе консультации вы получите правовую оценку ситуации и информацию о необходимых дальнейших действиях.\n\n"
    "Для записи на консультацию или уточнения стоимости направьте краткое описание вашей ситуации 👇"
)

MIGRATION_SERVICES_TEXT = (
    "<b>МИГРАЦИОННЫЕ УСЛУГИ:</b>\n\n"
    "✔️ <b>РВП</b> — сопровождение получения разрешения на временное проживание. "
    "Срок действия — 1 год, с возможностью продления.\n\n"
    "✔️ <b>Сопровождение процедуры получения ВНЖ</b>;\n\n"
    "✔️ <b>Сопровождение получения уведомления о прибытии</b>, регистрации по месту пребывания;\n\n"
    "✔️ <b>Сопровождение открытия ТОО</b>;\n\n"
    "✔️ <b>Сопровождение открытия банковских карт СНГ</b>.\n\n"
    "Для запроса услуги или консультации нажмите кнопку ниже 👇"
)

GUIDE_TEXT = (
    "<b>📖 ГАЙД ПО ПЕРЕЕЗДУ В КАЗАХСТАН:</b>\n\n"
    "✔️ <b>пошаговый ЮРИДИЧЕСКИЙ путеводитель</b>;\n"
    "✔️ <b>30+ страниц</b> исключительно важной, актуальной и необходимой информации, которая позволит вам спокойно переехать в Казахстан;\n"
    "✔️ <b>четкий план</b>: с чего начинать дома, куда бежать и что делать по приезду;\n"
    "✔️ <b>разобраны все необходимые для обустройства нюансы</b>: документы, апостили, доверенности, деньги, животные, авто, выезд, ИИН, ЦОНы, ЭЦП, SIM-карты, телефоны, банки, жилье, работа, регистрация, РВП, ВНЖ.\n\n"
    "⚠️ <b>Ограничения использования:</b> гайд создан для граждан России по законодательству России и Казахстана.\n"
    "<i>Релокацию из других стран обсуждаем в рамках индивидуальной консультации.</i>\n\n"
    "━━━━━━━━━━━━━━━━━━━━━\n"
    "<b>Как это работает:</b>\n"
    "✔️ оплата любой картой (через официальное приложение Telegram);\n"
    "✔️ получение доступа к pdf-файлу;\n"
    "✔️ внимательное изучение;\n"
    "✔️ переезд в Казахстан."
)

AD_INFO_TEXT = (
    "<b>📢 Размещение рекламы в канале «Едем в Казахстан» и чате «Переезд в Казахстан»</b>\n\n"
    "Для определения возможности и стоимости размещения рекламного поста, "
    "предварительно просим направить информацию о вашей рекламе:\n\n"
    "• <b>Примерный текст поста</b> со ссылками на рекламируемые товары, услуги или канал;\n"
    "• <b>Желаемую площадку</b> (канал или чат) и примерные даты публикации.\n\n"
    "⚠️ <i>Обратите внимание: без текста поста и ссылок на продукт заявки не рассматриваются.</i>\n\n"
    "Нажмите кнопку ниже, чтобы направить материалы 👇"
)


# ===================== ОБРАБОТЧИКИ КОМАНД =====================

@dp.message(CommandStart(), F.chat.type == ChatType.PRIVATE)
async def cmd_start(message: Message, state: FSMContext):
    """Стартовое меню"""
    await state.clear()
    await message.answer(WELCOME_TEXT, reply_markup=get_main_menu_keyboard())


@dp.message(Command("id", "myid"), F.chat.type == ChatType.PRIVATE)
async def cmd_get_id(message: Message):
    """Помогает узнать свой Telegram ID"""
    await message.answer(
        f"Ваш числовой Telegram ID: <code>{message.from_user.id}</code>"
    )


@dp.callback_query(F.message.chat.type == ChatType.PRIVATE, F.data == "back_to_main")
async def callback_back_to_main(callback: CallbackQuery, state: FSMContext):
    """Возврат в главное меню"""
    await state.clear()
    try:
        await callback.message.edit_text(WELCOME_TEXT, reply_markup=get_main_menu_keyboard())
    except TelegramBadRequest:
        await callback.message.answer(WELCOME_TEXT, reply_markup=get_main_menu_keyboard())
    await callback.answer()


# ===================== РАЗДЕЛ: КОНСУЛЬТАЦИИ =====================

@dp.callback_query(F.message.chat.type == ChatType.PRIVATE, F.data == "menu_consultation")
async def show_consultation(callback: CallbackQuery):
    await callback.message.edit_text(CONSULTATION_TEXT, reply_markup=get_consultation_keyboard())
    await callback.answer()


# ===================== РАЗДЕЛ: МИГРАЦИОННЫЕ УСЛУГИ =====================

@dp.callback_query(F.message.chat.type == ChatType.PRIVATE, F.data == "menu_migration_services")
async def show_migration_services(callback: CallbackQuery):
    await callback.message.edit_text(MIGRATION_SERVICES_TEXT, reply_markup=get_migration_services_keyboard())
    await callback.answer()


# ===================== РАЗДЕЛ: ГАЙД ПО ПЕРЕЕЗДУ =====================

@dp.callback_query(F.message.chat.type == ChatType.PRIVATE, F.data == "menu_guide")
async def show_guide(callback: CallbackQuery):
    await callback.message.edit_text(GUIDE_TEXT, reply_markup=get_guide_keyboard())
    await callback.answer()


# ===================== РАЗДЕЛ: РЕКЛАМА (ИНФО) =====================

@dp.callback_query(F.message.chat.type == ChatType.PRIVATE, F.data == "menu_ad_info")
async def show_ad_info(callback: CallbackQuery, state: FSMContext):
    """Экран с условиями рекламы"""
    await state.clear()
    await callback.message.edit_text(AD_INFO_TEXT, reply_markup=get_ad_info_keyboard())
    await callback.answer()


@dp.callback_query(F.message.chat.type == ChatType.PRIVATE, F.data == "start_ad_input")
async def start_ad_input(callback: CallbackQuery, state: FSMContext):
    """Переход к вводу рекламного поста"""
    await state.set_state(AdRequestState.waiting_for_message)
    prompt_text = (
        "✍️ <b>Отправьте текст вашего рекламного поста</b>\n\n"
        "Пришлите в ответном сообщении текст поста со ссылками на рекламируемые товары или услуги. "
        "Вы также можете прикрепить баннер или изображение к сообщению 👇"
    )
    await callback.message.edit_text(prompt_text, reply_markup=get_cancel_ad_keyboard())
    await callback.answer()


@dp.callback_query(F.data == "write_to_admin", F.message.chat.type == ChatType.PRIVATE)
async def write_to_admin(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text(
        "💬 Напишите сообщение администратору прямо в этом чате. "
        "При необходимости прикрепите фото, документ или голосовое сообщение.",
        reply_markup=get_cancel_ad_keyboard(),
    )
    await callback.answer()


# ===================== ПЕРЕПИСКА С АДМИНИСТРАТОРОМ =====================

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
        or not original_text.startswith(ADMIN_MESSAGE_TITLE + "\n")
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
        await message.copy_to(chat_id=target_user_id)
    except TelegramAPIError as error:
        logger.warning("Ошибка доставки ответа: %s", type(error).__name__)
        await message.answer(
            "❌ Ответ не доставлен. Проверьте, что пользователь может получать сообщения бота, "
            "или повторите отправку в другом формате."
        )
        return

    await message.reply("✅ Ответ доставлен пользователю в чат бота.")


@dp.message(F.chat.type == ChatType.PRIVATE, F.from_user)
async def handle_any_user_message(message: Message, state: FSMContext):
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
        f"👤 <b>От:</b> {user_name} ({user_info})\n"
        f"🆔 <b>ID:</b> <code>{user.id}</code>\n\n"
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
        await message.answer("❌ Сообщение не доставлено полностью. Попробуйте отправить его ещё раз.")
        return

    await state.clear()
    await message.answer(
        "✅ <b>Спасибо! Ваше сообщение передано Олесе.</b>\n\n"
        "Она ответит вам прямо в этом чате в ближайшее рабочее время.",
        reply_markup=get_main_menu_keyboard(),
    )


# ===================== ЗАПУСК =====================

@dp.errors()
async def log_update_error(event: ErrorEvent) -> bool:
    logger.error("Ошибка обработки обновления: %s", type(event.exception).__name__)
    return True


async def main():
    logger.info("Запуск бота «Пограничник» (@tokazakhstan_bot)...")
    await start_polling(bot, dp, "tokazakhstan_bot", logger)


if __name__ == "__main__":
    asyncio.run(main())
