# -*- coding: utf-8 -*-
"""
Удаление тестовых записей.

Перед удалением делает полную копию базы рядом с ней:
    bot/data/salon-до-очистки-ГГГГ-ММ-ДД_ЧЧ-ММ.sqlite3

Запуск:
    python bot/cleanup_test.py          — спросит подтверждение
    python bot/cleanup_test.py --yes    — без вопросов
"""
import datetime
import os
import shutil
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import storage

TABLES = ("bookings", "clients", "turns", "events", "plans", "plan_items", "dialogs")


def counts():
    result = {}
    for table in TABLES:
        try:
            result[table] = storage._rows("SELECT COUNT(*) AS n FROM {}".format(table))[0]["n"]
        except Exception:  # noqa: BLE001 — таблицы может ещё не быть
            result[table] = 0
    return result


def backup():
    if not os.path.isfile(storage.DB_PATH):
        return ""
    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H-%M")
    target = os.path.join(os.path.dirname(storage.DB_PATH), "salon-до-очистки-{}.sqlite3".format(stamp))
    shutil.copy2(storage.DB_PATH, target)
    return target


def main(argv):
    storage.connect()
    before = counts()
    print("Сейчас в базе:")
    for table, value in before.items():
        print("  {:<12} {}".format(table, value))

    if not any(before.values()):
        print("Удалять нечего.")
        return 0

    auto = "--yes" in argv
    if not auto:
        answer = input("\nУдалить всё перечисленное? Напишите «да»: ").strip().lower()
        if answer not in ("да", "д", "yes", "y"):
            print("Отменено, ничего не тронуто.")
            return 1

    saved = backup()
    if saved:
        print("Резервная копия: {}".format(saved))
    else:
        print("Базы ещё нет — копировать нечего.")

    with storage._lock:
        conn = storage.connect()
        for table in TABLES:
            conn.execute("DELETE FROM {}".format(table))
        conn.execute("DELETE FROM sqlite_sequence WHERE name IN "
                     "('bookings','turns','plans','plan_items')")
        conn.commit()

    after = counts()
    print("\nПосле очистки:")
    for table, value in after.items():
        print("  {:<12} {}".format(table, value))

    try:
        import excel_sync
        result = excel_sync.sync()
        if result.get("ok"):
            print("\nТаблица обновлена: листы «Записи» и «Клиенты» пусты.")
        else:
            print("\nТаблицу обновить не удалось: {}".format(result.get("error")))
    except Exception as error:  # noqa: BLE001
        print("\nТаблицу обновить не удалось: {}".format(type(error).__name__))

    print("\nГотово.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
