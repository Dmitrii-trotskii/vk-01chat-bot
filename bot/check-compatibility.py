# -*- coding: utf-8 -*-
"""Проверка выполнимости услуг в один день."""
import datetime
import json
import sys

sys.path.insert(0, r"C:\Users\Dima\Друг\Фабрика\шаблоны\11-чатбот-вВК\bot")
import tools

# Пример вызова: python check_compatibility.py

services = [
    {"service": "Чистка лица", "date": "2026-12-08", "time": "16:00"},
    {"service": "Коррекция бровей", "date": "2026-12-09", "time": "17:00"},
    {"service": "Окрашивание бровей", "date": "2026-12-09", "time": "17:00"},
    {"service": "Ламинирование ресниц", "date": "2026-12-09", "time": "18:30"},
    {"service": "Женская стрижка", "date": "2026-12-10", "time": "16:00"}
]

class IncompatibilityChecker:
    def __init__(self, services):
        self.services = services

    def check_compatibility(self):
        incompatible_services = []
        for i in range(len(self.services)):
            for j in range(i + 1, len(self.services)):
                status = self.check_two_services(self.services[i], self.services[j])
                if status:
                    incompatible_services.append((self.services[i], self.services[j], status))
        return incompatible_services

    def check_two_services(self, service_a, service_b):
        """Здесь логика проверки совместимости процедур"""
        # Пример: если обе процедуры косметики, вернём ошибку
        if service_a["service"] in ["Чистка лица", "Уход"] and service_b["service"] in ["Чистка лица", "Уход"]:
            return "Несовместимые процедуры"
        # Для примера — вернём False, если услуги совместимы
        return None

checker = IncompatibilityChecker(services)
problems = checker.check_compatibility()
if problems:
    print("Есть несовместимые процедуры:")
    for item in problems:
        print(f"{item[0]['service']} и {item[1]['service']} - {item[2]}")
else:
    print("Все услуги совместимы. Можно записывать!")