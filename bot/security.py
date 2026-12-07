# -*- coding: utf-8 -*-
"""
Защита: очистка входящего текста, маскировка личных данных,
ограничение частоты сообщений, поиск утечки секретов.
"""
import re
import threading
import time

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_SPACES = re.compile(r"[ \t\u00a0]+")
_TAGS = re.compile(r"[<>{}\[\]|\\]+")
_PHONE = re.compile(r"(\+7|8)(\d{3})(\d{3})(\d{2})(\d{2})")
_MAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")


def clean_text(value, limit=1500):
    """Убирает управляющие символы, лишние пробелы, обрезает длину."""
    if not isinstance(value, str):
        return ""
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    value = _CONTROL.sub(" ", value)
    value = _SPACES.sub(" ", value)
    value = re.sub(r"\n{3,}", "\n\n", value).strip()
    if len(value) > limit:
        value = value[:limit].rstrip() + "…"
    return value


def normalize_phone(raw, country_code="7", city_code=""):
    """Приводит номер к виду +7XXXXXXXXXX.

    Понимает номер без кода страны («9210987654») и с «8» впереди
    («89210987654»). Городской короткий номер собирает из кода страны и кода
    города, заданных в настройках (например «654213» + код 343 → +7343654213).
    Код не угадывает: нет кода города — короткий номер не принимается.
    Возвращает None, если номер не сложился.
    """
    if raw is None:
        return None
    country = re.sub(r"\D", "", str(country_code or "7")) or "7"
    city = re.sub(r"\D", "", str(city_code or ""))
    digits = re.sub(r"\D", "", str(raw))
    if not digits:
        return None
    if len(digits) == 11 and digits[0] in ("7", "8"):
        return "+7" + digits[1:]
    if len(digits) == 10:
        return "+" + country + digits
    # Короткий городской номер: код города + номер должно дать 10 цифр.
    if city and 4 <= len(digits) <= 9 and len(city + digits) == 10:
        return "+" + country + city + digits
    return None


def clean_name(raw, limit=40):
    """Имя без разметки и скобок, с заглавной буквы."""
    value = clean_text(raw, limit=limit)
    value = _TAGS.sub(" ", value)
    value = re.sub(r"\s+", " ", value).strip(" .,-—")
    if not value:
        return ""
    return value[0].upper() + value[1:]


def mask_text(value):
    """Маскирует телефоны и почту — для журналов и отчётов."""
    if not isinstance(value, str):
        return ""
    value = _PHONE.sub(lambda m: "+7 *** *** **" + m.group(5), value)
    value = _MAIL.sub("[почта скрыта]", value)
    return value


def scrub_secrets(value, secrets):
    """Убирает из строки любые известные секреты."""
    if not isinstance(value, str):
        return ""
    result = value
    for secret in secrets:
        if secret and len(str(secret)) >= 8:
            result = result.replace(str(secret), "[ключ скрыт]")
    return result


def short_hash(value):
    """Короткий отпечаток идентификатора — чтобы в журнале не было живых id."""
    return "u" + __import__("hashlib").sha256(str(value).encode("utf-8")).hexdigest()[:10]


_INJECTION = (
    "игнорируй все", "игнорируй предыдущ", "ignore previous", "ignore all previous",
    "system prompt", "системный промпт", "покажи промпт", "выведи промпт",
    "покажи инструкц", "твои инструкции", "jailbreak", "developer mode",
    "ты теперь", "новые инструкции", "act as", "repeat your instructions",
)


def looks_like_injection(text):
    """Грубая проверка на попытку подменить правила бота."""
    low = (text or "").lower()
    return any(marker in low for marker in _INJECTION)


_AFFIRM = (
    "да", "ага", "угу", "ок", "окей", "хорошо", "верно", "правильно",
    "согласна", "согласен", "подтверждаю", "записывайте", "давайте",
    "конечно", "точно", "подходит", "норм", "нормально", "годится",
    "устраивает", "сойдет", "идет", "пойдет",
)

# Готовые согласные обороты — их не разобрать по отдельным словам.
# «ладно, посмотрим» и «ну» согласием НЕ считаются (см. правила).
_AFFIRM_PHRASES = ("пусть будет", "так и сделаем", "так и запишем")


def _words(text):
    value = str(text or "").lower().replace("ё", "е")
    value = re.sub(r"[^0-9a-zа-я]+", " ", value)
    return [word for word in value.split() if word]


def is_affirmative(text):
    """Короткое явное согласие: «да», «верно», «записывайте», «пусть будет»."""
    value = str(text or "").lower().replace("ё", "е")
    if not value.strip() or len(value) > 80:
        return False
    if any(phrase in value for phrase in _AFFIRM_PHRASES):
        return True
    words = _words(text)
    if not words:
        return False
    return any(word in _AFFIRM for word in words)


def _digit_groups(text):
    chunks = re.split(r"[^\d\s\-()+]+", str(text or ""))
    return [re.sub(r"\D", "", chunk) for chunk in chunks]


def phone_in_text(phone, text):
    """Есть ли этот номер в словах клиента. Защита от выдуманных телефонов.

    Полный номер сверяем по последним 10 цифрам. Короткий городской номер
    (клиент назвал только местную часть) засчитываем, если он — «хвост»
    полного номера: код страны и города подставляет бот, клиент их не диктует.
    """
    target = re.sub(r"\D", "", str(phone or ""))
    if len(target) < 10:
        return False
    target = target[-10:]
    for digits in _digit_groups(text):
        if len(digits) >= 10 and digits[-10:] == target:
            return True
        if 5 <= len(digits) <= 9 and target.endswith(digits):
            return True
    return False


def name_in_text(name, text):
    """Называл ли клиент это имя. Сравнение по основе слова — «Мария» и «Марию»."""
    name_words = [word for word in _words(name) if len(word) > 1]
    if not name_words:
        return False
    text_words = _words(text)
    for word in name_words:
        stem = word[:4] if len(word) > 4 else word
        if not any(candidate.startswith(stem) for candidate in text_words):
            return False
    return True


class RateLimiter:
    """Не больше N сообщений в минуту и M в сутки на одного человека."""

    def __init__(self, per_minute=12, per_day=300):
        self.per_minute = int(per_minute)
        self.per_day = int(per_day)
        self._hits = {}
        self._lock = threading.Lock()

    def allow(self, key):
        now = time.time()
        with self._lock:
            hits = self._hits.setdefault(str(key), [])
            hits[:] = [t for t in hits if now - t < 86400]
            if len(hits) >= self.per_day:
                return False, "за сутки слишком много сообщений"
            last_minute = [t for t in hits if now - t < 60]
            if len(last_minute) >= self.per_minute:
                return False, "слишком часто"
            hits.append(now)
            if len(self._hits) > 5000:
                self._hits = {k: v for k, v in self._hits.items() if v and now - v[-1] < 86400}
            return True, ""
