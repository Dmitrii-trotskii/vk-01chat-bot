# -*- coding: utf-8 -*-
"""Собирает чистые образцы таблиц для покупателя.

Берёт из рабочей таблицы услуги, мастеров и настройки, а график смен строит
заново на 60 дней вперёд по недельному шаблону. Листы «Записи» и «Клиенты»
остаются пустыми: там не должно быть ни одного настоящего клиента.

Куда пишет: образцы\\Шаблон_записей.xlsx

Запуск: python bot/сделать-образцы.py
"""
import datetime
import os
import shutil
import sys
from collections import Counter

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR)
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import openpyxl  # noqa: E402

SOURCE = os.path.join(ROOT_DIR, "Шаблон_записей.xlsx")
OUT_DIR = os.path.join(ROOT_DIR, "образцы")
OUT_FILE = os.path.join(OUT_DIR, "Шаблон_записей.xlsx")
SALON_FILE = os.path.join(ROOT_DIR, "Lumi_Beauty_Studio.xlsx")

DAYS_AHEAD = 60


def source_rows(name):
    book = openpyxl.load_workbook(SOURCE, read_only=True)
    rows = [list(row) for row in book[name].iter_rows(values_only=True)]
    book.close()
    return rows


def weekly_pattern(shift_rows):
    """Самый частый вариант смены каждого мастера по дням недели."""
    counts = {}
    for row in shift_rows[1:]:
        date, master = row[0], row[1]
        if not isinstance(date, datetime.datetime) or not master:
            continue
        off = str(row[6] or "нет").strip().lower() in ("да", "true", "1")
        if off:
            key = ("выходной", "", "", "")
        else:
            key = (str(row[2]), str(row[3]), str(row[4] or ""), str(row[5] or ""))
        counts.setdefault(date.weekday(), {}).setdefault(master, Counter())[key] += 1

    pattern = {}
    for weekday, per_master in counts.items():
        chosen = {}
        for master, counter in per_master.items():
            best = counter.most_common(1)[0][0]
            if best[0] != "выходной":
                chosen[master] = best
        pattern[weekday] = chosen
    return pattern


def parse_time(text):
    if not text or text == "None":
        return None
    hour, minute = text.split(":")[:2]
    return datetime.time(int(hour), int(minute))


def main():
    if not os.path.isfile(SOURCE):
        print("Нет рабочей таблицы:", SOURCE)
        return 1

    os.makedirs(OUT_DIR, exist_ok=True)
    book = openpyxl.Workbook()
    book.remove(book.active)

    for name in ("Записи", "Клиенты", "Мастера", "Услуги", "Допуслуги", "Настройки", "Инструкция"):
        rows = source_rows(name)
        sheet = book.create_sheet(name)
        if name in ("Записи", "Клиенты"):
            sheet.append(rows[0])          # только заголовки, без клиентов
        elif name == "Настройки":
            for row in rows:
                if row and row[0] == "Владелец таблицы":
                    row = [row[0], "вписать имя администратора"]
                sheet.append(row)
        else:
            for row in rows:
                sheet.append(row)

    shifts = source_rows("Смены")
    pattern = weekly_pattern(shifts)
    sheet = book.create_sheet("Смены")
    sheet.append(shifts[0])

    today = datetime.date.today()
    written = 0
    for offset in range(DAYS_AHEAD):
        day = today + datetime.timedelta(days=offset)
        for master, best in sorted(pattern.get(day.weekday(), {}).items()):
            start = parse_time(best[0])
            end = parse_time(best[1])
            if not start or not end:
                continue
            sheet.append([
                datetime.datetime(day.year, day.month, day.day),
                master, start, end,
                parse_time(best[2]), parse_time(best[3]), "нет",
            ])
            written += 1

    # Порядок листов как в рабочей книге.
    order = ["Записи", "Клиенты", "Мастера", "Услуги", "Допуслуги", "Смены", "Настройки", "Инструкция"]
    book._sheets = [book[name] for name in order]

    book.save(OUT_FILE)
    print("Записано:", OUT_FILE)
    print("строк смен: {}, дней: {}".format(written, DAYS_AHEAD))

    if os.path.isfile(SALON_FILE):
        shutil.copyfile(SALON_FILE, os.path.join(OUT_DIR, "Lumi_Beauty_Studio.xlsx"))
        print("Скопированы данные салона: образцы\\Lumi_Beauty_Studio.xlsx")
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass
    sys.exit(main())
