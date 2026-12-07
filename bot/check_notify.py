# -*- coding: utf-8 -*-
"""Проверка уведомлений: отправить тестовую карточку во включённые каналы.

Ключи не печатаются — только «заполнен / пуст».
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cards
import config
import notifier


def _state(value):
    return "заполнен" if str(value or "").strip() else "пуст"


def main():
    print("Файл ключей:", config.SECRETS_FILE)
    print("Найден:", "да" if os.path.isfile(config.SECRETS_FILE) else "нет")
    print("Включённые каналы:", ", ".join(config.NOTIFY_CHANNELS) or "нет")
    print()
    print("ВКонтакте:  ADMIN_VK_ID={}  ADMIN_VK_PEER_ID={}".format(
        _state(getattr(config, "ADMIN_VK_ID", 0)) if getattr(config, "ADMIN_VK_ID", 0) else "пуст",
        config.ADMIN_VK_PEER_ID or "пуст"))
    print("Telegram:   ключ {}, чат {}".format(
        _state(config.TELEGRAM_BOT_TOKEN), _state(config.TELEGRAM_CHAT_ID)))
    print("MAX:        ключ {}, номер {} / чат {}".format(
        _state(config.MAX_TOKEN), _state(config.MAX_USER_ID), _state(config.MAX_CHAT_ID)))
    print()

    items = [{
        "id": 999, "service": "Маникюр с покрытием гель-лаком", "master": "Светлана",
        "date": "2026-12-10", "time": "14:00", "end": "15:30", "price": 5000,
    }]
    card = cards.admin_card(
        items, name="Проверка связи", contact="+79999999999",
        consent="да, проверка", channel="Проверка", dialog_id="ud-check",
    )
    print("Отправляю тестовую карточку...")
    report = notifier.notify(card)
    for channel, result in report.items():
        mark = "OK " if result.startswith(("отправлено", "частично")) else "!  "
        print("  [{}] {}: {}".format(mark, channel, result))
    print()
    if all(str(value).startswith(("отправлено", "частично")) for value in report.values()):
        print("Всё ушло. Проверьте каналы вживую.")
        return 0
    print("Где-то не ушло — смотрите причину выше и secrets\\КАК-ЗАПОЛНИТЬ.md.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
