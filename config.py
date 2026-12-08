from dotenv import load_dotenv

from bot_security import required_admin_id, required_bot_token

load_dotenv()

# Токен бота @tokazakhstan_bot (Пограничник)
BOT_TOKEN = required_bot_token()

# Числовой Telegram ID администратора из окружения
ADMIN_ID = required_admin_id()

# Ссылки из главного меню
REVIEWS_URL = "https://t.me/tokazakhstan_2022/3317"
ABOUT_URL = "https://reaction64.ru/department"
COMPANY_URL = "https://reaction64.ru/relocation"

# Ссылки для раздела Консультации
LAWYER_CONTACT_URL = "https://t.me/lesja64"
CONSULTATION_MORE_URL = "https://reaction64.ru/relocation_kz"

# Ссылка для раздела Миграционные услуги
MIGRATION_CONTACT_URL = "https://t.me/kz_konsalting"

# Ссылки для раздела Гайд по переезду
GUIDE_MORE_URL = "https://reaction64.ru/relocation_kz_guide"
GUIDE_BUY_URL = "https://web.tribute.tg/p/E1i"
