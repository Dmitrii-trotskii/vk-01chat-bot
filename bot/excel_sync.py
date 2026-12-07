# -*- coding: utf-8 -*-
"""
Синхронизация базы с таблицей Шаблон_записей.xlsx.

Главное хранилище — база SQLite. Таблица — то, что видит администратор.
После каждой записи, переноса и отмены листы «Записи» и «Клиенты»
переписываются заново из базы: так в таблице никогда не бывает расхождений.

Если файл открыт в Excel, Windows не даёт его сохранить. Тогда бот пишет
копию рядом и сообщает об этом в журнал — данные не теряются.
"""
import datetime
import os
import warnings

import knowledge

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.dirname(BASE_DIR)

# Имя таблицы берём из knowledge: оно задаётся в настройках, а не в коде.
BOOK_FILE = knowledge.BOOK_FILE

BOOKING_COLUMNS = 19
CLIENT_COLUMNS = 11

MONEY_FORMAT = '# ##0 "₽"'


def _enabled():
    try:
        import config
    except Exception:
        return True
    return bool(getattr(config, "EXCEL_SYNC", True))


def _ru_date(value):
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        return datetime.date.fromisoformat(text[:10]).strftime("%d.%m.%Y")
    except ValueError:
        return text


def _ru_datetime(value):
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        return datetime.datetime.fromisoformat(text[:19]).strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return text


def _sorted_bookings():
    rows = storage_rows()
    return sorted(
        rows,
        key=lambda row: (
            row.get("visit_date") or "9999-99-99",
            row.get("start") or "99:99",
            int(row.get("id") or 0),
        ),
    )


def storage_rows():
    import storage
    return storage.all_bookings()


def storage_clients():
    import storage
    return storage.all_clients()


def _booking_row(row):
    return [
        int(row.get("id") or 0),
        _ru_datetime(row.get("created_at")),
        row.get("channel") or "",
        row.get("name") or "",
        row.get("phone") or "",
        row.get("service") or "",
        row.get("category") or "",
        row.get("master") or "",
        _ru_date(row.get("visit_date")),
        row.get("start") or "",
        row.get("end") or "",
        int(row.get("duration") or 0),
        int(row.get("price") or 0),
        row.get("status") or "",
        row.get("consent") or "",
        row.get("comment") or "",
        row.get("author") or "",
        row.get("dialog_id") or "",
        row.get("reminder") or "",
    ]


def _client_row(row):
    return [
        row.get("phone") or "",
        row.get("name") or "",
        "",
        _ru_date(row.get("first_visit")),
        _ru_date(row.get("last_visit")),
        int(row.get("visits") or 0),
        row.get("fav_master") or "",
        "",
        "",
        row.get("consent") or "",
        row.get("notes") or "",
    ]


def _write_sheet(ws, rows, columns):
    if ws.max_row > 1:
        ws.delete_rows(2, ws.max_row - 1)
    for index, values in enumerate(rows, start=2):
        for column, value in enumerate(values, start=1):
            cell = ws.cell(row=index, column=column, value=value if value != "" else None)
            if column in (12, 13) and isinstance(value, int):
                cell.number_format = MONEY_FORMAT if column == 13 else "0"
    ws.freeze_panes = "A2"


def sync():
    """Переписать листы «Записи» и «Клиенты». Ошибки не роняют бота."""
    if not _enabled():
        return {"ok": True, "skipped": True}
    if not os.path.isfile(BOOK_FILE):
        return {"ok": False, "error": "no_file"}

    warnings.filterwarnings("ignore")
    try:
        import openpyxl
    except ImportError:
        return {"ok": False, "error": "no_openpyxl"}

    try:
        workbook = openpyxl.load_workbook(BOOK_FILE)
    except PermissionError:
        return {"ok": False, "error": "locked"}
    except OSError as error:
        return {"ok": False, "error": type(error).__name__}

    if "Записи" in workbook.sheetnames:
        _write_sheet(workbook["Записи"], [_booking_row(row) for row in _sorted_bookings()], BOOKING_COLUMNS)
    if "Клиенты" in workbook.sheetnames:
        _write_sheet(workbook["Клиенты"], [_client_row(row) for row in storage_clients()], CLIENT_COLUMNS)

    try:
        workbook.save(BOOK_FILE)
        return {"ok": True, "file": BOOK_FILE}
    except PermissionError:
        stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M")
        copy_path = os.path.join(ROOT_DIR, "Шаблон_записей-копия-{}.xlsx".format(stamp))
        try:
            workbook.save(copy_path)
            return {"ok": True, "file": copy_path, "copy": True}
        except OSError as error:
            return {"ok": False, "error": type(error).__name__}
