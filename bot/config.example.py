# -*- coding: utf-8 -*-
"""ОБРАЗЕЦ настроек с заглушками вместо ключей.
Скопируйте в bot\config.py и впишите свои значения.
Ключи в этот файл НЕ вписываются: они живут в secrets\уведомления.env.
"""

# Настройки салона
VK_GROUP_ID = 0            # номер сообщества ВКонтакте
SALON_TZ_OFFSET = 5        # часовой пояс: Екатеринбург = 5, Москва = 3

# Куда отправлять уведомления: vk, telegram, max
NOTIFY_CHANNELS = ("vk",)

# Модель через ProxyAPI
LLM_MODEL = "gpt-4.1-mini"
TEMPERATURE = 0.7
MAX_TOKENS = 700

# Лимиты и защита
RATE_LIMIT_PER_MINUTE = 12
RATE_LIMIT_PER_DAY = 300
MASK_PHONE_IN_MESSENGERS = True
LOG_MESSAGE_TEXT = False

# Как бот говорит
REPLY_PART_MIN = 300
REPLY_PART_MAX = 400
TYPING_CPS = 55

# Таблицы
EXCEL_SYNC = True
# Имена файлов данных. Меняются при переносе продукта на другую отрасль.
BOOK_FILE_NAME = "Шаблон_записей.xlsx"     # услуги, мастера, смены, записи
PROMPT_FILE_NAME = "системный-промпт.md"   # характер и правила бота

# Ключи (заполняются из secrets\уведомления.env или переменных окружения)
VK_TOKEN = ""
PROXY_API_KEY = ""
TELEGRAM_BOT_TOKEN = ""
TELEGRAM_CHAT_ID = ""
MAX_TOKEN = ""
MAX_USER_ID = ""
MAX_CHAT_ID = ""
