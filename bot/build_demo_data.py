# -*- coding: utf-8 -*-
"""Собирает данные для демонстрации, которая работает в браузере без Python.

Берёт услуги, мастеров и график смен из рабочей таблицы и раскладывает
в файл docs/data.js. Недельный шаблон смен считается по реальным сменам:
для каждого дня недели берётся самый частый вариант смены мастера.

Запуск: python bot/build_demo_data.py
"""
import json
import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import knowledge  # noqa: E402

OUT_DIR = os.path.join(os.path.dirname(BASE_DIR), "docs")
OUT_FILE = os.path.join(OUT_DIR, "data.js")

WEEK_KEYS = ("понедельник", "вторник", "среда", "четверг", "пятница",
             "суббота", "воскресенье")


def weekly_template():
    """Самый частый вариант смены мастера для каждого дня недели."""
    from collections import Counter
    import datetime

    counts = {}
    for row in knowledge.shifts():
        try:
            day = datetime.date.fromisoformat(row["date"])
        except ValueError:
            continue
        if row["day_off"] or not row["start"] or not row["end"]:
            key = ("выходной", "", "", "")
        else:
            key = (row["start"], row["end"], row["break_from"] or "", row["break_to"] or "")
        counts.setdefault(day.weekday(), {}).setdefault(row["master"], Counter())[key] += 1

    weekly = {}
    for weekday, per_master in counts.items():
        day_map = {}
        for master, counter in per_master.items():
            best = counter.most_common(1)[0][0]
            if best[0] == "выходной":
                continue
            day_map[master] = {
                "start": best[0],
                "end": best[1],
                "break_from": best[2],
                "break_to": best[3],
            }
        if day_map:
            weekly[str(weekday)] = day_map
    return weekly


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    settings = knowledge.settings()

    services = []
    for item in knowledge.services():
        services.append({
            "service": item["service"],
            "category": item["category"],
            "duration": int(item["duration"]),
            "price": int(item["price"]),
            "buffer": int(item["buffer"] or 15),
            "say": item.get("say") or "",
        })

    masters = []
    for master in knowledge.masters():
        masters.append({
            "name": master["name"],
            "role": master.get("role") or "",
            "categories": master.get("categories") or [],
        })

    paid = {
        "name": settings.get("Название салона") or "Салон красоты",
        "address": settings.get("Адрес") or "",
        "phone": settings.get("Телефон") or "",
        "hours": settings.get("Часы работы") or "",
        "site": settings.get("Сайт") or "",
    }

    payload = {
        "salon": paid,
        "services": services,
        "masters": masters,
        "synonyms": knowledge.synonyms(),
        "weekly": weekly_template(),
        "built": __import__("datetime").date.today().isoformat(),
    }

    body = "window.DEMO_DATA = " + json.dumps(payload, ensure_ascii=False, indent=1) + ";\n"
    with open(OUT_FILE, "w", encoding="utf-8") as handle:
        handle.write(body)

    print("Записано:", OUT_FILE)
    print("услуг: {}, мастеров: {}, дней недели в шаблоне: {}".format(
        len(services), len(masters), len(payload["weekly"])))
    for key in sorted(payload["weekly"], key=int):
        print("  {}: {}".format(WEEK_KEYS[int(key)], ", ".join(sorted(payload["weekly"][key]))))


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass
    main()
