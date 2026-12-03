# -*- coding: utf-8 -*-
"""
Заполнение листа «Смены» в Шаблон_записей.xlsx.

Что делает:
1. делает резервную копию таблицы;
2. читает уже записанные смены — их не трогает;
3. дописывает недостающие строки на каждый день по недельному правилу;
4. сортирует по дате и мастеру.

Запуск: python bot/fill-schedule.py   (или заполнить-график.cmd)
"""
import datetime
import os
import shutil
import sys
import warnings

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR)
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import graf

BOOK = os.path.join(ROOT_DIR, "Шаблон_записей.xlsx")
SHEET = "Смены"

DATE_FORMAT = "DD.MM.YYYY"
TIME_FORMAT = "HH:MM"


def to_date(value):
    if value is None:
        return ""
    if hasattr(value, "strftime"):
        return value.strftime("%Y-%m-%d")
    return str(value).strip()[:10]


def to_time(value):
    if value is None:
        return ""
    if hasattr(value, "strftime"):
        return value.strftime("%H:%M")
    text = str(value).strip()
    return text[:5] if len(text) >= 5 else ""


def read_existing(ws):
    """Уже записанные строки: {(дата, мастер): строка}."""
    rows = {}
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row or not row[0] or not row[1]:
            continue
        key = (to_date(row[0]), str(row[1]).strip())
        day_off = str(row[6] or "нет").strip().lower() in ("да", "true", "1")
        rows[key] = {
            "date": key[0],
            "master": key[1],
            "start": to_time(row[2]),
            "end": to_time(row[3]),
            "break_from": to_time(row[4]),
            "break_to": to_time(row[5]),
            "day_off": day_off,
        }
    return rows


def make_backup():
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M")
    target = os.path.join(ROOT_DIR, "Шаблон_записей-до-графика-{}.xlsx".format(stamp))
    shutil.copy2(BOOK, target)
    return target


def main():
    if not os.path.isfile(BOOK):
        print("Не нашла файл таблицы: {}".format(BOOK))
        return 1

    warnings.filterwarnings("ignore")
    try:
        import openpyxl
        from copy import copy
    except ImportError:
        print("Не установлен openpyxl. Выполните: python -m pip install openpyxl")
        return 1

    try:
        workbook = openpyxl.load_workbook(BOOK)
    except PermissionError:
        print("Файл «Шаблон_записей.xlsx» открыт в Excel. Закройте его и запустите снова.")
        return 1

    if SHEET not in workbook.sheetnames:
        print("В таблице нет листа «{}».".format(SHEET))
        return 1

    ws = workbook[SHEET]
    existing = read_existing(ws)
    print("Уже записано строк: {}".format(len(existing)))

    rows = graf.build(existing)
    print("Станет строк: {} (с {} по {})".format(len(rows), graf.START, graf.END))

    # запоминаем оформление второй строки, чтобы новые ячейки выглядели так же
    styles = []
    for column in range(1, 8):
        styles.append(copy(ws.cell(row=2, column=column)._style))

    try:
        backup = make_backup()
        print("Резервная копия: {}".format(os.path.basename(backup)))
    except OSError as error:
        print("Не удалось сделать резервную копию: {}".format(error))
        return 1

    if ws.max_row > 1:
        ws.delete_rows(2, ws.max_row - 1)

    for index, row in enumerate(rows, start=2):
        day = datetime.datetime.strptime(row["date"], "%Y-%m-%d")
        values = [
            day,
            row["master"],
            row["start"] and datetime.time(int(row["start"][:2]), int(row["start"][3:5])),
            row["end"] and datetime.time(int(row["end"][:2]), int(row["end"][3:5])),
            row["break_from"] and datetime.time(int(row["break_from"][:2]), int(row["break_from"][3:5])),
            row["break_to"] and datetime.time(int(row["break_to"][:2]), int(row["break_to"][3:5])),
            "да" if row["day_off"] else "нет",
        ]
        for column, value in enumerate(values, start=1):
            cell = ws.cell(row=index, column=column, value=value if value != "" else None)
            cell._style = copy(styles[column - 1])
            if column == 1:
                cell.number_format = DATE_FORMAT
            elif 3 <= column <= 6:
                cell.number_format = TIME_FORMAT

    try:
        workbook.save(BOOK)
    except PermissionError:
        print("Не удалось сохранить: файл открыт в Excel. Закройте его и запустите снова.")
        return 1

    print("Готово. Лист «Смены» заполнен.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
