# -*- coding: utf-8 -*-
"""
Выгрузка записей и клиентов в таблицу Excel для администратора.
Запуск: python bot/export.py
"""
import os
import sys
import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR)
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import storage

BOOK_COLUMNS = [
    ("id", "№"), ("created_at", "Создано"), ("channel", "Канал"), ("name", "Имя"),
    ("phone", "Телефон"), ("service", "Услуга"), ("category", "Категория"),
    ("master", "Мастер"), ("visit_date", "Дата визита"), ("start", "Начало"),
    ("end", "Окончание"), ("duration", "Длительность, мин"), ("price", "Цена, ₽"),
    ("status", "Статус"), ("consent", "Согласие"), ("comment", "Комментарий"),
    ("author", "Кто оформил"), ("dialog_id", "Номер диалога"), ("reminder", "Напоминание"),
]

CLIENT_COLUMNS = [
    ("phone", "Телефон"), ("name", "Имя"), ("first_visit", "Первый визит"),
    ("last_visit", "Последний визит"), ("visits", "Визитов"),
    ("fav_master", "Любимый мастер"), ("notes", "Особенности"), ("consent", "Согласие"),
]


def export_xlsx(path):
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment

    workbook = openpyxl.Workbook()
    sheet = workbook.active
    sheet.title = "Записи"

    header_fill = PatternFill("solid", fgColor="E8D5C4")
    for column, (_, title) in enumerate(BOOK_COLUMNS, start=1):
        cell = sheet.cell(row=1, column=column, value=title)
        cell.font = Font(bold=True)
        cell.fill = header_fill
        cell.alignment = Alignment(vertical="center", wrap_text=True)

    for row_index, item in enumerate(storage.all_bookings(), start=2):
        for column, (key, _) in enumerate(BOOK_COLUMNS, start=1):
            sheet.cell(row=row_index, column=column, value=item.get(key, ""))

    widths = {"Имя": 18, "Телефон": 16, "Услуга": 26, "Комментарий": 40, "Согласие": 20}
    for column, (_, title) in enumerate(BOOK_COLUMNS, start=1):
        letter = openpyxl.utils.get_column_letter(column)
        sheet.column_dimensions[letter].width = widths.get(title, 14)
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = "A1:{}{}".format(
        openpyxl.utils.get_column_letter(len(BOOK_COLUMNS)),
        max(1, sheet.max_row),
    )

    clients = workbook.create_sheet("Клиенты")
    for column, (_, title) in enumerate(CLIENT_COLUMNS, start=1):
        cell = clients.cell(row=1, column=column, value=title)
        cell.font = Font(bold=True)
        cell.fill = header_fill
    for row_index, item in enumerate(storage.all_clients(), start=2):
        for column, (key, _) in enumerate(CLIENT_COLUMNS, start=1):
            clients.cell(row=row_index, column=column, value=item.get(key, ""))
    clients.freeze_panes = "A2"

    info = workbook.create_sheet("О файле")
    lines = [
        "Выгрузка из бота «Ирина»",
        "Создано: " + storage.now_local().strftime("%d.%m.%Y %H:%M"),
        "Записей: {}".format(len(storage.all_bookings())),
        "Клиентов: {}".format(len(storage.all_clients())),
        "",
        "В файле персональные данные: имена и телефоны. Не пересылайте его и не выкладывайте в общий доступ.",
        "Статусы «пришёл» и «не пришёл» ставит администратор вручную в этом файле или в базе.",
    ]
    for index, line in enumerate(lines, start=1):
        info.cell(row=index, column=1, value=line)
    info.column_dimensions["A"].width = 100

    workbook.save(path)
    return path


def export_csv(path):
    import csv
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, delimiter=";")
        writer.writerow([title for _, title in BOOK_COLUMNS])
        for item in storage.all_bookings():
            writer.writerow([item.get(key, "") for key, _ in BOOK_COLUMNS])
    return path


def main():
    storage.connect()
    stamp = storage.now_local().strftime("%Y-%m-%d_%H-%M")
    try:
        path = export_xlsx(os.path.join(ROOT_DIR, "выгрузка-{}.xlsx".format(stamp)))
        print("Готово. Записи выгружены в файл:")
        print(path)
    except ImportError:
        path = export_csv(os.path.join(ROOT_DIR, "выгрузка-{}.csv".format(stamp)))
        print("Excel-библиотека не найдена, сохранил в CSV:")
        print(path)
    print("Записей: {}, клиентов: {}".format(len(storage.all_bookings()), len(storage.all_clients())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
