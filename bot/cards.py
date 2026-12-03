# -*- coding: utf-8 -*-
"""Две карточки записи: клиенту и администратору.

Собираются кодом из базы, а не моделью: иначе цена, мастер или дата
могут разойтись с тем, что реально записано.

Клиенту служебное не показываем: номер клиента, согласие на обработку,
номер диалога, источник и полный телефон. Для этого есть `looks_like_admin_text`.
"""
import datetime
import re

import config
import schedule

# Инструменты, после которых пора отдавать карточку.
BOOKING_TOOLS = ("create_booking", "confirm_plan")

# Признаки служебного текста: такому нельзя уходить клиенту.
SERVICE_MARKERS = (
    "согласие на обработку",
    "клиент №",
    "диалог ud",
    "источник:",
    "создано:",
    "новая запись",
)

PHONE_RE = re.compile(r"\+7[\s\-]?\(?\d{3}\)?[\s\-]?\d{3}[\s\-]?\d{2}[\s\-]?\d{2}")


def _pretty_phone(phone):
    """+79999999999 → +7 999 999-99-99."""
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 11 and digits[0] in "78":
        return "+7 {} {}-{}-{}".format(digits[1:4], digits[4:7], digits[7:9], digits[9:11])
    return phone or ""


def _money(value):
    return "{:,}".format(int(value or 0)).replace(",", " ") + " ₽"


def _parse_day(value):
    """Дата из базы: «2026-12-09» или «09.12.2026»."""
    day = schedule.parse_date(value)
    if day:
        return day
    parts = str(value or "").replace("-", ".").split(".")
    try:
        return datetime.date(int(parts[2]), int(parts[1]), int(parts[0]))
    except (ValueError, IndexError):
        return None


def _when(item):
    day = _parse_day(item.get("date") or item.get("visit_date"))
    time_text = item.get("time") or item.get("start") or ""
    if not day:
        return time_text
    return "{}, {} в {}".format(schedule.WEEKDAYS[day.weekday()], day.strftime("%d.%m"), time_text)


def _duration(item):
    try:
        start = schedule.to_minutes(item.get("time") or item.get("start"))
        end = schedule.to_minutes(item.get("end"))
        if start is not None and end is not None and end > start:
            return end - start
    except (TypeError, ValueError):
        pass
    return int(item.get("duration") or 0)


def _treat():
    """Фраза про угощение — только если она правда записана в настройках."""
    value = str(getattr(config, "TREAT", "") or "").strip()
    return value


def client_card(name, items):
    """Карточка для клиента: без телефона, согласия и номеров диалогов."""
    items = [item for item in (items or []) if item]
    if not items:
        return ""

    lines = []
    hello = "{}, рада Вашему обращению!".format(name) if name else "Рада Вашему обращению!"
    lines.append(hello)
    for item in items:
        if len(items) > 1:
            lines.append("")
        lines.append("Услуга: {}".format(item.get("service", "")))
        lines.append("Мастер: {}".format(item.get("master", "")))
        lines.append("Дата и время: {}".format(_when(item)))

    minutes = sum(_duration(item) for item in items)
    total = sum(int(item.get("price") or 0) for item in items)
    if minutes:
        lines.append("Длительность: {} мин".format(minutes))
    lines.append("Цена: {}".format(_money(total)))

    tail = "Приходите, ждём вас!"
    treat = _treat()
    if treat:
        tail += " {} — за счёт салона.".format(treat[0].upper() + treat[1:])
    lines.append(tail)
    return "\n".join(lines)


def admin_card(items, name="", contact="", client_no="", consent="", channel="",
               dialog_id="", created_by="Ирина (бот)", mask_phone=False):
    """Карточка для администратора: всё, что нужно для работы.

    mask_phone=True — телефон остаётся только последними цифрами.
    Так уходит в Telegram и MAX: там данные за границей, полный номер нельзя.
    """
    items = [item for item in (items or []) if item]
    if not items:
        return ""

    numbers = ", ".join("#{}".format(item["id"]) for item in items if item.get("id"))
    lines = ["НОВАЯ ЗАПИСЬ{}".format((" " + numbers) if numbers else "")]
    lines.append("Клиент: {}{}".format(name or "не назвал",
                                       (" (клиент №{})".format(client_no) if client_no else "")))
    phone = contact or ""
    if phone and mask_phone:
        digits = re.sub(r"\D", "", phone)
        phone = "+7 *** *** **{}".format(digits[-4:]) if len(digits) >= 4 else "***"
    lines.append("Телефон: {}".format(_pretty_phone(phone) if phone else "не назван"))
    if channel:
        lines.append("Связь: {}".format(channel))

    for index, item in enumerate(items):
        if index:
            lines.append("")
        lines.append("Услуга: {}".format(item.get("service", "")))
        lines.append("Мастер: {}".format(item.get("master", "")))
        lines.append("Дата и время: {}–{}".format(_when(item),
                                                  item.get("end") or
                                                  schedule.to_text((schedule.to_minutes(item.get("time") or
                                                                                        item.get("start")) or 0) +
                                                                   _duration(item))))
    lines.append("Цена: {}".format(_money(sum(int(item.get("price") or 0) for item in items))))
    if consent:
        lines.append("Согласие на обработку: {}".format(consent))
    if dialog_id:
        lines.append("Источник: ВКонтакте, диалог {}".format(dialog_id))
    lines.append("Создано: {}".format(created_by))
    return "\n".join(lines)


def handoff_card(items, name="", contact="", consent="", channel="ВКонтакте",
                 dialog_id="", reason="", summary=""):
    """Карточка «нужен администратор»: всё, чтобы перезвонить и записать.

    Без неё администратор получал только номер записи и номер диалога
    и не знал ни имени, ни телефона, ни услуг.
    """
    items = [item for item in (items or []) if item]
    lines = ["НУЖЕН АДМИНИСТРАТОР"]
    lines.append("Клиент: {}".format(name or "не назвал"))
    lines.append("Телефон: {}".format(_pretty_phone(contact) if contact else "не назван"))
    if channel:
        lines.append("Связь: {}".format(channel))
    if reason:
        lines.append("Почему: {}".format(reason))
    if summary:
        lines.append("Что нужно: {}".format(summary))

    if items:
        lines.append("Клиент хотел записаться:")
        for item in items:
            lines.append("- {} — {} у {} ({}–{})".format(
                item.get("service", ""),
                _when(item),
                item.get("master", ""),
                item.get("time") or item.get("start") or "",
                item.get("end") or "",
            ))
        total = sum(int(item.get("price") or 0) for item in items)
        if total:
            lines.append("Сумма: {}".format(_money(total)))
    else:
        lines.append("Услуги не выбраны — уточните у клиента.")

    if consent:
        lines.append("Согласие на обработку: {}".format(consent))
    if dialog_id:
        lines.append("Источник: ВКонтакте, диалог {}".format(dialog_id))
    lines.append("Записать и связаться с клиентом.")
    return "\n".join(lines)


def looks_like_admin_text(text):
    """Есть ли в тексте служебные данные, которых клиент видеть не должен."""
    value = text or ""
    low = value.lower()
    if any(marker in low for marker in SERVICE_MARKERS):
        return True
    return bool(PHONE_RE.search(value))


def mask_phone_text(text):
    """Маскирует телефоны в готовом тексте: +7 *** *** **99."""
    def _repl(match):
        digits = re.sub(r"\D", "", match.group(0))
        return "+7 *** *** **{}".format(digits[-4:])

    return PHONE_RE.sub(_repl, text or "")
