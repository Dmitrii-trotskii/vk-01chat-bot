# -*- coding: utf-8 -*-
"""
Недельное правило графика салона.

Этот файл нужен только для заполнения листа «Смены» и для проверки.
В рабочей логике бот его НЕ использует: он читает то, что реально записано
в таблице. Если строки нет — значит мастер не работает, и всё.

Правило снято с первой недели таблицы (25.11–01.12.2026), где расписание
заполнено полностью и без противоречий:

    25.11 среда      — Ксения выходная
    26.11 четверг    — Анна выходная
    27.11 пятница    — Виктория выходная
    30.11 понедельник— Ольга выходная
    01.12 вторник    — Светлана выходная

Значит: у каждого мастера один постоянный выходной в неделю,
утренняя смена 10:00–18:00 или вечерняя 14:00–22:00.
"""
import datetime

WEEK_TEMPLATE = {
    "Анна":     {"day_off": 3, "start": "10:00", "end": "18:00", "break": ("13:00", "13:30")},
    "Марина":   {"day_off": 6, "start": "14:00", "end": "22:00", "break": ("18:00", "18:30")},
    "Ольга":    {"day_off": 0, "start": "10:00", "end": "18:00", "break": ("13:00", "13:30")},
    "Светлана": {"day_off": 1, "start": "14:00", "end": "22:00", "break": ("18:00", "18:30")},
    "Ксения":   {"day_off": 2, "start": "10:00", "end": "18:00", "break": ("13:00", "13:30")},
    "Виктория": {"day_off": 4, "start": "14:00", "end": "22:00", "break": ("18:00", "18:30")},
}

MASTER_ORDER = ["Анна", "Марина", "Ольга", "Светлана", "Ксения", "Виктория"]

# Особые дни: короткий день и праздники. None — салон закрыт.
HOLIDAYS = {
    "2026-12-31": {"start": "10:00", "end": "16:00", "break": None},
    "2027-01-01": None,
    "2027-01-02": None,
    "2027-01-07": None,
    "2027-02-23": None,
}

START = datetime.date(2026, 11, 25)
END = datetime.date(2027, 2, 23)


def row_for(day, master):
    """Строка смены: что должно стоять в таблице на эту дату у этого мастера."""
    key = day.isoformat()
    if key in HOLIDAYS:
        special = HOLIDAYS[key]
        if special is None:
            return {"date": key, "master": master, "start": "", "end": "",
                    "break_from": "", "break_to": "", "day_off": True}
        return {"date": key, "master": master, "start": special["start"], "end": special["end"],
                "break_from": (special["break"] or ("", ""))[0],
                "break_to": (special["break"] or ("", ""))[1],
                "day_off": False}

    template = WEEK_TEMPLATE.get(master)
    if not template:
        return None
    if day.weekday() == template["day_off"]:
        return {"date": key, "master": master, "start": "", "end": "",
                "break_from": "", "break_to": "", "day_off": True}
    return {"date": key, "master": master, "start": template["start"], "end": template["end"],
            "break_from": template["break"][0], "break_to": template["break"][1],
            "day_off": False}


def days(start=None, end=None):
    start = start or START
    end = end or END
    day = start
    while day <= end:
        yield day
        day += datetime.timedelta(days=1)


def build(existing=None, masters=None):
    """Полный список строк графика.

    existing — уже записанные строки {(дата, мастер): {...}}.

    Правило простое: день, где заполнены все мастера, считается сделанным
    руками — его не трогаем. Неполный день пересобирается целиком, потому что
    одиночные строки-заготовки противоречат недельному правилу (например,
    «Ксения выходной» в воскресенье, хотя её выходной — среда).

    Праздники задаются правилом всегда: это не чья-то правка, а режим салона.
    """
    existing = existing or {}
    masters = masters or MASTER_ORDER

    by_day = {}
    for (date, master), row in existing.items():
        by_day.setdefault(date, {})[master] = row

    rows = []
    for day in days():
        key = day.isoformat()
        have = by_day.get(key, {})
        complete = all(master in have for master in masters)
        if complete and key not in HOLIDAYS:
            for master in masters:
                rows.append(dict(have[master]))
            continue
        for master in masters:
            row = row_for(day, master)
            if row:
                rows.append(row)
    return rows
