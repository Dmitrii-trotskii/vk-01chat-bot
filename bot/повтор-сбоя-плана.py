# -*- coding: utf-8 -*-
"""Повтор сбоя plan_visit из тестового диалога 03.12.2026 (peer 2000000002)."""
import sys
import traceback

sys.path.insert(0, r"C:\Users\Dima\Друг\Фабрика\шаблоны\11-чатбот-вВК\bot")

import tools

PEER = "2000000002"

items = [
    {"service": "Чистка лица", "date": "2026-12-08", "time": "16:00", "master": "Ксения"},
    {"service": "Коррекция бровей", "date": "2026-12-09", "time": "17:00", "master": "Виктория"},
    {"service": "Окрашивание бровей", "date": "2026-12-09", "time": "17:00", "master": "Виктория"},
    {"service": "Ламинирование ресниц", "date": "2026-12-09", "time": "18:30", "master": "Виктория"},
    {"service": "Женская стрижка", "date": "2026-12-10", "time": "16:00", "master": "Марина"},
]

try:
    result = tools._build_plan(PEER, items)
    print("РЕЗУЛЬТАТ:")
    print(result)
except Exception:
    print("ИСКЛЮЧЕНИЕ:")
    traceback.print_exc()
