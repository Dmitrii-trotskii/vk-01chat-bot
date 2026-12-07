# -*- coding: utf-8 -*-
"""
Знания бота: системный промпт из .md и данные салона из таблицы .xlsx.
Файлы читаются при старте и перечитываются, если изменились.
"""
import os
import re
import threading

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR)


def data_file(default_name, setting_name):
    """Путь к файлу данных: из config.py, если задан, иначе рядом с ботом.

    Так продукт переносится на другую отрасль без правки кода: имена файлов
    задаются в настройках.
    """
    try:
        import config
        value = getattr(config, setting_name, "")
    except Exception:   # noqa: BLE001 — настроек может не быть при проверке
        value = ""
    if value:
        return value if os.path.isabs(value) else os.path.join(ROOT_DIR, value)
    return os.path.join(ROOT_DIR, default_name)


PROMPT_FILE = data_file("системный-промпт.md", "PROMPT_FILE_NAME")
BOOK_FILE = data_file("Шаблон_записей.xlsx", "BOOK_FILE_NAME")
SYNONYMS_FILE = os.path.join(ROOT_DIR, "синонимы.md")

_lock = threading.RLock()
_cache = {"stamp": None, "prompt": "", "services": [], "masters": [], "shifts": [],
          "settings": {}, "addons": []}

FALLBACK_SERVICES = [
    {"service": "Женская стрижка", "category": "Волосы", "duration": 60, "price": 3500, "buffer": 15, "active": True, "say": ""},
    {"service": "Укладка", "category": "Волосы", "duration": 45, "price": 2500, "buffer": 15, "active": True, "say": ""},
    {"service": "Окрашивание в один тон", "category": "Волосы", "duration": 120, "price": 6500, "buffer": 15, "active": True, "say": ""},
    {"service": "Тонирование", "category": "Волосы", "duration": 90, "price": 4500, "buffer": 15, "active": True, "say": ""},
    {"service": "Мелирование", "category": "Волосы", "duration": 150, "price": 8500, "buffer": 15, "active": True, "say": ""},
    {"service": "Ботокс волос", "category": "Волосы", "duration": 120, "price": 7500, "buffer": 15, "active": True, "say": ""},
    {"service": "Маникюр с покрытием", "category": "Ногти", "duration": 90, "price": 3100, "buffer": 15, "active": True, "say": ""},
    {"service": "Маникюр с укреплением", "category": "Ногти", "duration": 120, "price": 3900, "buffer": 15, "active": True, "say": ""},
    {"service": "Педикюр с покрытием", "category": "Ногти", "duration": 90, "price": 3800, "buffer": 15, "active": True, "say": ""},
    {"service": "Дизайн (за один ноготь)", "category": "Ногти", "duration": 10, "price": 300, "buffer": 0, "active": True, "say": ""},
    {"service": "SPA-уход для рук", "category": "Ногти", "duration": 40, "price": 1500, "buffer": 15, "active": True, "say": ""},
    {"service": "Коррекция бровей", "category": "Брови и ресницы", "duration": 30, "price": 1200, "buffer": 15, "active": True, "say": ""},
    {"service": "Окрашивание бровей", "category": "Брови и ресницы", "duration": 30, "price": 1000, "buffer": 15, "active": True, "say": ""},
    {"service": "Ламинирование ресниц", "category": "Брови и ресницы", "duration": 60, "price": 3500, "buffer": 15, "active": True, "say": ""},
    {"service": "Наращивание ресниц", "category": "Брови и ресницы", "duration": 120, "price": 4500, "buffer": 15, "active": True, "say": ""},
    {"service": "Чистка лица", "category": "Косметология", "duration": 90, "price": 5500, "buffer": 15, "active": True, "say": ""},
    {"service": "Пилинг", "category": "Косметология", "duration": 60, "price": 4500, "buffer": 15, "active": True, "say": ""},
    {"service": "Уход для лица", "category": "Косметология", "duration": 60, "price": 4000, "buffer": 15, "active": True, "say": ""},
    {"service": "Массаж лица", "category": "Косметология", "duration": 40, "price": 2500, "buffer": 15, "active": True, "say": ""},
]

# Что предложить «заодно». Список задаёт владелец в листе «Допуслуги».
# Здесь — запасной вариант на случай, когда таблицы нет.
FALLBACK_ADDONS = [
    {"main": "Чистка лица", "extra": "Уход для лица", "when": "сразу после чистки, если кожа спокойная"},
    {"main": "Чистка лица", "extra": "Массаж лица", "when": "сразу после чистки, если нет раздражения"},
    {"main": "Женская стрижка", "extra": "Укладка", "when": "в тот же визит, сразу после стрижки"},
    {"main": "Маникюр с покрытием", "extra": "Дизайн (за один ноготь)", "when": "во время маникюра, если есть время"},
    {"main": "Маникюр с покрытием", "extra": "SPA-уход для рук", "when": "сразу после маникюра"},
]

FALLBACK_MASTERS = [
    {"name": "Анна", "role": "Стилист", "categories": ["Волосы"], "active": True},
    {"name": "Марина", "role": "Колорист", "categories": ["Волосы"], "active": True},
    {"name": "Ольга", "role": "Нейл-мастер", "categories": ["Ногти"], "active": True},
    {"name": "Светлана", "role": "Нейл-мастер", "categories": ["Ногти"], "active": True},
    {"name": "Ксения", "role": "Косметолог", "categories": ["Косметология"], "active": True},
    {"name": "Виктория", "role": "Мастер по бровям и ресницам", "categories": ["Брови и ресницы"], "active": True},
]


def _time_str(value):
    if value is None:
        return ""
    if hasattr(value, "strftime"):
        return value.strftime("%H:%M")
    text = str(value).strip()
    match = re.match(r"^(\d{1,2}):(\d{2})", text)
    if match:
        return "{:02d}:{}".format(int(match.group(1)), match.group(2))
    return ""


def _date_str(value):
    if value is None:
        return ""
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d")
    return str(value).strip()[:10]


def _int(value, default=0):
    try:
        return int(round(float(str(value).replace(" ", "").replace(",", "."))))
    except Exception:
        return default


def _load_prompt():
    if not os.path.isfile(PROMPT_FILE):
        return ""
    with open(PROMPT_FILE, "r", encoding="utf-8") as handle:
        text = handle.read()
    start = text.find("НАЧАЛО ПРОМПТА")
    end = text.find("КОНЕЦ ПРОМПТА")
    if start != -1 and end != -1 and end > start:
        body = text[start + len("НАЧАЛО ПРОМПТА"):end]
        return body.strip().strip("*").strip()
    return text.strip()


def _load_book():
    services, masters, shifts, settings, addons = [], [], [], {}, []
    if not os.path.isfile(BOOK_FILE):
        return services, masters, shifts, settings, addons
    try:
        import openpyxl
    except ImportError:
        return services, masters, shifts, settings, addons

    workbook = openpyxl.load_workbook(BOOK_FILE, data_only=True)

    sheet = workbook["Услуги"] if "Услуги" in workbook.sheetnames else None
    if sheet is not None:
        for row in sheet.iter_rows(min_row=2, values_only=True):
            if not row or not row[1]:
                continue
            services.append({
                "category": str(row[0] or "").strip(),
                "service": str(row[1]).strip(),
                "duration": _int(row[2], 60),
                "price": _int(row[3], 0),
                "buffer": _int(row[4], 15),
                "active": str(row[5] or "да").strip().lower() not in ("нет", "false", "0"),
                "say": str(row[6] or "").strip() if len(row) > 6 else "",
            })

    sheet = workbook["Мастера"] if "Мастера" in workbook.sheetnames else None
    if sheet is not None:
        for row in sheet.iter_rows(min_row=2, values_only=True):
            if not row or not row[0]:
                continue
            cats = [c.strip() for c in str(row[2] or "").split(",") if c.strip()]
            masters.append({
                "name": str(row[0]).strip(),
                "role": str(row[1] or "").strip(),
                "categories": cats,
                "active": str(row[4] or "да").strip().lower() not in ("нет", "false", "0"),
            })

    sheet = workbook["Смены"] if "Смены" in workbook.sheetnames else None
    if sheet is not None:
        for row in sheet.iter_rows(min_row=2, values_only=True):
            if not row or not row[1]:
                continue
            day_off = str(row[6] or "нет").strip().lower() in ("да", "true", "1")
            shifts.append({
                "date": _date_str(row[0]),
                "master": str(row[1]).strip(),
                "start": _time_str(row[2]),
                "end": _time_str(row[3]),
                "break_from": _time_str(row[4]),
                "break_to": _time_str(row[5]),
                "day_off": day_off,
            })

    sheet = workbook["Настройки"] if "Настройки" in workbook.sheetnames else None
    if sheet is not None:
        for row in sheet.iter_rows(min_row=2, values_only=True):
            if row and row[0]:
                settings[str(row[0]).strip()] = "" if row[1] is None else str(row[1]).strip()

    sheet = workbook["Допуслуги"] if "Допуслуги" in workbook.sheetnames else None
    if sheet is not None:
        for row in sheet.iter_rows(min_row=2, values_only=True):
            if not row or not row[1]:
                continue
            addons.append({
                "main": str(row[0] or "").strip(),
                "extra": str(row[1]).strip(),
                "when": str(row[2] or "").strip() if len(row) > 2 else "",
            })

    return services, masters, shifts, settings, addons


def _stamp():
    parts = []
    for path in (PROMPT_FILE, BOOK_FILE):
        try:
            stat = os.stat(path)
            parts.append("{}-{}".format(stat.st_mtime_ns, stat.st_size))
        except OSError:
            parts.append("нет")
    return "|".join(parts)


def reload_if_changed(force=False):
    with _lock:
        stamp = _stamp()
        if not force and stamp == _cache["stamp"]:
            return
        prompt = _load_prompt()
        services, masters, shifts, settings, addons = _load_book()
        _cache["prompt"] = prompt
        _cache["services"] = services or [dict(s) for s in FALLBACK_SERVICES]
        _cache["masters"] = masters or [dict(m) for m in FALLBACK_MASTERS]
        _cache["shifts"] = shifts
        _cache["settings"] = settings
        _cache["addons"] = addons or [dict(a) for a in FALLBACK_ADDONS]
        _cache["stamp"] = stamp


def prompt():
    reload_if_changed()
    return _cache["prompt"]


def services(only_active=True):
    reload_if_changed()
    items = _cache["services"]
    return [s for s in items if s["active"]] if only_active else list(items)


def masters(only_active=True):
    reload_if_changed()
    items = _cache["masters"]
    return [m for m in items if m["active"]] if only_active else list(items)


def shifts():
    reload_if_changed()
    return list(_cache["shifts"])


def settings():
    reload_if_changed()
    return dict(_cache["settings"])


def addons():
    """Что предложить «заодно»: список из листа «Допуслуги».

    Каждая строка — «основная услуга → дополнительная». Владелец правит список
    в таблице, код трогать не нужно. Пусто — дополнений нет.
    """
    reload_if_changed()
    return [dict(row) for row in _cache["addons"]]


def addons_for(service_name):
    """Дополнения к услуге: пары из «Допуслуги», где основная = эта услуга."""
    if not service_name:
        return []
    target = _norm(service_name)
    result = []
    for row in addons():
        if _norm(row.get("main", "")) != target:
            continue
        extra = service_by_name(row.get("extra", ""))
        result.append({
            "extra": row.get("extra", ""),
            "when": row.get("when", ""),
            "price": extra["price"] if extra else 0,
            "duration": extra["duration"] if extra else 0,
        })
    return result


def service_by_name(name):
    """Услуга по названию. Строго: без поиска по куску слова.

    «Мужская стрижка» не превращается в «Женскую стрижку», потому что слова
    «мужская» нет ни в одном названии прайса. Зато «шеллак» и «гель-лак»
    находятся по словарю синонимов.
    """
    if not name:
        return None
    query = _norm(name)
    if not query:
        return None

    items = services(only_active=False)

    for item in items:
        if _norm(item["service"]) == query:
            return item

    target = synonyms().get(query)
    if target:
        for item in items:
            if _norm(item["service"]) == _norm(target):
                return item

    matches = service_matches(name)
    return matches[0] if len(matches) == 1 else None


def service_matches(name):
    """Все услуги, которые подходят под запрос. Пусто — такой услуги нет."""
    if not name:
        return []
    query_tokens = _tokens(name)
    if not query_tokens:
        return []
    found = []
    for item in services(only_active=False):
        item_tokens = _tokens(item["service"])
        if query_tokens <= item_tokens:
            found.append(item)
    return found


def service_names():
    return [item["service"] for item in services()]


def _norm(text):
    value = str(text or "").strip().lower().replace("ё", "е")
    value = re.sub(r"[^0-9a-zа-я]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def _tokens(text):
    return {word for word in _norm(text).split() if len(word) > 1}


# Синонимы по умолчанию — на случай, если файла синонимы.md нет.
DEFAULT_SYNONYMS = {
    "маникюр": "Маникюр с покрытием",
    "шеллак": "Маникюр с покрытием",
    "шерлак": "Маникюр с покрытием",
    "шелак": "Маникюр с покрытием",
    "гель лак": "Маникюр с покрытием",
    "покрытие": "Маникюр с покрытием",
    "ногти": "Маникюр с покрытием",
    "педикюр": "Педикюр с покрытием",
    "укрепление": "Маникюр с укреплением",
    "дизайн": "Дизайн (за один ноготь)",
    "spa": "SPA-уход для рук",
    "спа": "SPA-уход для рук",
    "стрижка": "Женская стрижка",
    "подстричь": "Женская стрижка",
    "укладка": "Укладка",
    "тонирование": "Тонирование",
    "мелирование": "Мелирование",
    "ботокс": "Ботокс волос",
    "окрашивание волос": "Окрашивание в один тон",
    "брови": "Коррекция бровей",
    "коррекция": "Коррекция бровей",
    "ресницы": "Наращивание ресниц",
    "наращивание": "Наращивание ресниц",
    "ламинирование": "Ламинирование ресниц",
    "чистка": "Чистка лица",
    "пилинг": "Пилинг",
    "уход": "Уход для лица",
    "массаж": "Массаж лица",
}


_syn_cache = {"stamp": None, "map": {}}


def synonyms():
    """Как люди называют услуги: таблица из синонимы.md.

    Файл читают при изменении, поэтому владелец правит словарь без программиста.
    Нет файла — работают синонимы по умолчанию.
    """
    try:
        stamp = os.stat(SYNONYMS_FILE)
        stamp = (stamp.st_mtime_ns, stamp.st_size)
    except OSError:
        return dict(DEFAULT_SYNONYMS)
    with _lock:
        if _syn_cache["stamp"] == stamp:
            return dict(_syn_cache["map"])

        result = {}
        try:
            with open(SYNONYMS_FILE, encoding="utf-8") as handle:
                lines = handle.read().splitlines()
        except OSError:
            return dict(DEFAULT_SYNONYMS)

        for line in lines:
            text = line.strip()
            if not text.startswith("|"):
                continue
            cells = [cell.strip() for cell in text.strip("|").split("|")]
            if len(cells) < 2:
                continue
            if set(cells[0]) <= set("-: "):
                continue
            alias, target = _norm(cells[0]), cells[1].strip()
            if not alias or not target:
                continue
            if alias in ("как говорят клиенты", "как говорят", "синоним"):
                continue
            result[alias] = target

        if not result:
            result = dict(DEFAULT_SYNONYMS)
        _syn_cache["stamp"] = stamp
        _syn_cache["map"] = result
        return dict(result)


def master_by_name(name):
    if not name:
        return None
    target = str(name).strip().lower()
    for item in masters(only_active=False):
        if item["name"].strip().lower() == target:
            return item
    return None


def reference_text():
    """Короткая справка о салоне — добавляется к системному промпту."""
    lines = ["## Данные из базы знаний салона (таблица)"]
    conf = settings()
    if conf:
        for key in ("Название салона", "Город", "Адрес", "Телефон", "WhatsApp",
                    "Сайт", "ВКонтакте", "Telegram", "Часы работы"):
            if conf.get(key):
                lines.append("- {}: {}".format(key, conf[key]))

    lines.append("\n### Услуги (название | категория | минут | цена от, ₽)")
    for item in services():
        lines.append("- {} | {} | {} | {}".format(item["service"], item["category"], item["duration"], item["price"]))

    lines.append("\n### Мастера (имя | роль | категории)")
    for item in masters():
        lines.append("- {} | {} | {}".format(item["name"], item["role"], ", ".join(item["categories"])))

    lines.append("\n### Что предложить заодно (основная услуга → дополнительная | когда)")
    extra_rows = addons()
    if extra_rows:
        for row in extra_rows:
            when = " — {}".format(row["when"]) if row.get("when") else ""
            lines.append("- {} → {}{}".format(row["main"], row["extra"], when))
    else:
        lines.append("- дополнений нет")

    lines.append("\n### Как считается свободное время")
    lines.append("- шаг сетки 30 минут, буфер после услуги 15 минут, перерыв мастера не занимается;")
    lines.append("- окна берутся только инструментом find_slots, придумывать нельзя;")
    lines.append("- бот смотрит только в лист «Смены». Нет строки мастера на дату — значит он не работает.")
    return "\n".join(lines)
