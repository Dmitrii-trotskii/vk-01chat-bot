# -*- coding: utf-8 -*-
"""
Инструменты бота. Модель просит — код проверяет и делает.

Главные правила:
- имя, контакт и согласие берутся только из слов клиента, а не из ответа модели;
- время считает schedule.py по листу «Смены», а не модель;
- несколько услуг собираются в черновик (план) и записываются одной операцией;
- повторная запись той же услуги на то же время возвращает существующую,
  а не ошибку «занято».
"""
import datetime
import json
import re

import excel_sync
import knowledge
import schedule
import security
import storage

CHANNEL = "ВКонтакте"

STATUSES = ("лид", "думает", "новая", "подтверждена", "пришёл", "не пришёл",
            "отменена", "перенесена", "нужен менеджер")

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "remember_client",
            "description": (
                "Запомнить то, что клиент сам сказал: имя, телефон или другой контакт, "
                "согласие на обработку данных. Вызывай сразу, как только клиент это назвал. "
                "Имя и контакт код сверит со словами клиента: выдуманные не примутся."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Имя так, как его назвал клиент"},
                    "contact": {"type": "string", "description": "Телефон, почта, ник в Telegram — как назвал клиент"},
                    "consent": {"type": "boolean", "description": "true только если клиент явно согласился на обработку данных"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_slots",
            "description": (
                "Найти свободные окна у мастеров на услугу. Только этот инструмент "
                "даёт право называть время клиенту."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "service": {"type": "string", "description": "Название услуги из прайса"},
                    "date_from": {"type": "string", "description": "С какого дня искать, 2026-12-03"},
                    "date_to": {"type": "string", "description": "По какой день искать, 2026-12-10"},
                    "master": {"type": "string", "description": "Имя мастера или пустая строка — любой"},
                    "limit": {"type": "integer", "description": "Сколько окон вернуть, 2–6"},
                    "time": {"type": "string", "description": "Желаемое время клиента, 17:00"},
                },
                "required": ["service"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "plan_visit",
            "description": (
                "Собрать черновик визита из одной или нескольких услуг. Время не занимает, "
                "поэтому можно спокойно проверять варианты. Возвращает номер черновика и "
                "готовое расписание по каждой услуге."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "description": "Услуги по порядку",
                        "items": {
                            "type": "object",
                            "properties": {
                                "service": {"type": "string", "description": "Название услуги"},
                                "date": {"type": "string", "description": "2026-12-04"},
                                "time": {"type": "string", "description": "10:00"},
                                "master": {"type": "string", "description": "Имя мастера или пусто"},
                            },
                            "required": ["service", "date"],
                        },
                    },
                },
                "required": ["items"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "confirm_plan",
            "description": (
                "Записать весь черновик: создаёт записи по всем услугам разом. "
                "Только после того, как клиент назвал имя, контакт и подтвердил запись."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "plan_id": {"type": "integer", "description": "Номер черновика из plan_visit"},
                },
                "required": ["plan_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "create_booking",
            "description": "Записать на одну услугу. Для двух и более услуг используй plan_visit.",
            "parameters": {
                "type": "object",
                "properties": {
                    "service": {"type": "string"},
                    "master": {"type": "string"},
                    "date": {"type": "string", "description": "2026-12-03"},
                    "time": {"type": "string", "description": "13:30"},
                    "comment": {"type": "string"},
                },
                "required": ["service", "date", "time"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_plan_item",
            "description": "Сдвинуть одну услугу в черновике, не ломая остальные.",
            "parameters": {
                "type": "object",
                "properties": {
                    "plan_id": {"type": "integer"},
                    "item_id": {"type": "integer"},
                    "date": {"type": "string"},
                    "time": {"type": "string"},
                    "master": {"type": "string"},
                },
                "required": ["plan_id", "item_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_booking",
            "description": "Перенести, отменить или подтвердить уже созданную запись.",
            "parameters": {
                "type": "object",
                "properties": {
                    "booking_id": {"type": "integer"},
                    "action": {"type": "string", "enum": ["reschedule", "cancel", "confirm"]},
                    "date": {"type": "string"},
                    "time": {"type": "string"},
                    "master": {"type": "string"},
                    "comment": {"type": "string"},
                },
                "required": ["booking_id", "action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "find_client",
            "description": "Найти клиента и его прошлые визиты по номеру телефона.",
            "parameters": {
                "type": "object",
                "properties": {"phone": {"type": "string"}},
                "required": ["phone"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "save_lead",
            "description": "Сохранить контакт человека, который не записался: «лид» или «думает».",
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "phone": {"type": "string"},
                    "service": {"type": "string"},
                    "status": {"type": "string", "enum": ["лид", "думает"]},
                    "comment": {"type": "string"},
                },
                "required": ["status"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "handoff",
            "description": "Передать разговор администратору: жалоба, конфликт, медицина, просьба о человеке.",
            "parameters": {
                "type": "object",
                "properties": {
                    "reason": {"type": "string"},
                    "summary": {"type": "string"},
                    "phone": {"type": "string"},
                },
                "required": ["reason", "summary"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_schedule",
            "description": "Посмотреть смены и занятость мастеров на дату или диапазон дат.",
            "parameters": {
                "type": "object",
                "properties": {
                    "date_from": {"type": "string"},
                    "date_to": {"type": "string"},
                    "master": {"type": "string"},
                },
                "required": ["date_from"],
            },
        },
    },
]


# ── Разбор значений ──────────────────────────────────────────────

def _norm_date(value):
    text = str(value or "").strip()
    if not text:
        return ""
    if re.match(r"^\d{4}-\d{2}-\d{2}$", text):
        return text
    match = re.match(r"^(\d{1,2})[.\-/](\d{1,2})[.\-/](\d{4})$", text)
    if match:
        return "{}-{:02d}-{:02d}".format(match.group(3), int(match.group(2)), int(match.group(1)))
    match = re.match(r"^(\d{1,2})[.\-/](\d{1,2})$", text)
    if match:
        today = storage.now_local().date()
        try:
            result = datetime.date(today.year, int(match.group(2)), int(match.group(1)))
        except ValueError:
            return ""
        if result < today:
            try:
                result = datetime.date(today.year + 1, int(match.group(2)), int(match.group(1)))
            except ValueError:
                return ""
        return result.isoformat()
    return ""


def _norm_time(value):
    text = str(value or "").strip()
    match = re.match(r"^(\d{1,2})[:.\-]?(\d{2})$", text)
    if not match:
        return ""
    hours, minutes = int(match.group(1)), int(match.group(2))
    if hours > 23 or minutes > 59:
        return ""
    return "{:02d}:{:02d}".format(hours, minutes)


def _resolve_service(name):
    """Услуга строго: точное название, синоним или единственное совпадение."""
    item = knowledge.service_by_name(name)
    if item:
        return item, None
    matches = knowledge.service_matches(name)
    if len(matches) > 1:
        return None, {
            "error": "ambiguous_service",
            "message": "Под это подходит несколько услуг. Уточни у клиента.",
            "options": [match["service"] for match in matches],
        }
    return None, {
        "error": "unknown_service",
        "message": "Такой услуги нет в прайсе.",
        "known": knowledge.service_names(),
    }


def _client_state(peer_id):
    dialog = storage.get_dialog(peer_id) or {}
    return {
        "name": dialog.get("name", ""),
        "contact": dialog.get("contact", ""),
        "consent": dialog.get("consent_at", ""),
    }


# ── Подбор места ─────────────────────────────────────────────────

def _place(item, date_text, time_text, master_hint="", not_before=None, contact=""):
    """Найти мастера и точное время.

    Строго: время, которое назвал клиент, либо свободно, либо отказ с вариантами.
    Сдвигать молча нельзя — иначе бот запишет на 16:00, когда просили 17:00.
    Исключение — цепочка услуг: там вторая услуга ставится после первой.
    """
    day = schedule.parse_date(date_text)
    if not day:
        return {"error": "bad_date", "message": "Дата непонятна."}

    state = schedule.day_state(day)
    if not state["known"]:
        return {"error": "no_data", "message": "На {} графика ещё нет.".format(date_text)}
    if state["closed"]:
        return {"error": "closed", "message": "В этот день салон не работает."}

    wanted = schedule.to_minutes(time_text)
    if wanted is None:
        return {"error": "bad_time", "message": "Время непонятно."}

    candidates = []
    for master in knowledge.masters():
        if master_hint and master["name"].lower() != master_hint.lower():
            continue
        if not schedule.can_do(master, item["category"]):
            continue
        candidates.append(master["name"])
    if not candidates:
        return {"error": "no_master",
                "message": "Нет мастера, который делает «{}».".format(item["service"])}

    # Клиент уже записан на это время — возвращаем существующую запись.
    if contact:
        existing = storage.find_active_booking(contact, item["service"], date_text, time_text)
        if existing:
            return {
                "master": existing["master"],
                "start": schedule.to_minutes(existing["start"]),
                "end": schedule.to_minutes(existing["end"]),
                "already": True,
            }

    if not_before is not None:
        best = None
        for name in candidates:
            starts = schedule.free_starts(item["service"], name, date_text)
            later = [value for value in starts if value >= not_before]
            if not later:
                continue
            pick = min(later)
            if best is None or pick < best["start"]:
                best = {"master": name, "start": pick}
        if not best:
            return {"error": "no_window",
                    "message": "На {} после предыдущей услуги времени не остаётся.".format(date_text)}
        return {"master": best["master"], "start": best["start"],
                "end": best["start"] + int(item["duration"])}

    verdicts = []
    for name in candidates:
        verdict = schedule.check_slot(item["service"], name, date_text, time_text)
        verdicts.append(verdict)
        if verdict["free"]:
            return {"master": name, "start": wanted, "end": wanted + int(item["duration"])}

    first = verdicts[0]
    alternatives = schedule.free_slots(item["service"], date_text, date_text,
                                       master_hint, 3, preferred_time=time_text)
    return {
        "error": first["code"] or "busy",
        "message": first["text"],
        "alternatives": alternatives.get("slots", []),
    }


def _client_intervals(contact, date_text):
    """Все занятые промежутки клиента в этот день — у любого мастера."""
    spans = []
    if not contact:
        return spans
    for row in storage.client_day_intervals(contact, date_text):
        start = schedule.to_minutes(row["start"])
        end = schedule.to_minutes(row["end"]) or (start or 0) + 60
        if start is not None:
            spans.append({"start": start, "end": end, "service": row["service"]})
    return spans


def _client_clash(contact, date_text, span, made_today=None):
    """Пересечение с другими услугами этого же клиента в тот же день.

    Мастера могут быть разные, а человек один: в 18:30 он не может быть
    и у Светланы, и у Виктории.
    """
    for row in _client_intervals(contact, date_text):
        if span[0] < row["end"] and row["start"] < span[1]:
            return row
    for row in made_today or []:
        if span[0] < row["end"] and row["start"] < span[1]:
            return {"start": row["start"], "end": row["end"],
                    "service": row.get("service", "")}
    return None


def _client_alternatives(item, date_text, hint, contact, made_today=None):
    """Свободные окна дня, где сам клиент ещё не занят другой услугой."""
    found = schedule.free_slots(item["service"], date_text, date_text, hint, 6)
    if not found.get("ok"):
        return []
    busy = _client_intervals(contact, date_text) + list(made_today or [])
    result = []
    for slot in found.get("slots", []):
        start = schedule.to_minutes(slot["time"])
        end = schedule.to_minutes(slot["end"]) or (start or 0) + 60
        if any(start < row["end"] and row["start"] < end for row in busy):
            continue
        result.append(slot)
        if len(result) >= 3:
            break
    return result


def _build_plan(peer_id, items):
    """Собрать черновик визита. Ничего не записывает."""
    if not isinstance(items, list) or not items:
        return {"ok": False, "error": "no_items", "message": "Не указано ни одной услуги."}

    contact = _client_state(peer_id)["contact"]
    resolved, already_items, problems = [], [], []
    occupied = {}

    for raw in items:
        if not isinstance(raw, dict):
            continue
        service_raw = security.clean_text(raw.get("service", ""), 80)
        item, error = _resolve_service(service_raw)
        if error:
            problems.append({"service": service_raw, "error": error["error"], "message": error["message"]})
            continue

        date_text = _norm_date(raw.get("date")) or storage.now_local().date().isoformat()
        time_text = _norm_time(raw.get("time")) or "10:00"
        hint = security.clean_name(raw.get("master", ""))

        not_before = None
        made_today = occupied.get(date_text) or []
        if made_today:
            last = made_today[-1]
            if not hint or hint.lower() == last["master"].lower():
                not_before = last["end"] + int(item["buffer"] if item["buffer"] is not None else 15)
                hint = last["master"]

        placed = _place(item, date_text, time_text, hint, not_before, contact)
        if placed.get("error"):
            problems.append({
                "service": item["service"], "date": date_text,
                "error": placed["error"], "message": placed["message"],
                "alternatives": placed.get("alternatives", []),
            })
            continue

        span = (placed["start"], placed["end"])
        clash = None if placed.get("already") else _client_clash(contact, date_text, span, made_today)
        if clash:
            problems.append({
                "service": item["service"], "date": date_text,
                "error": "client_overlap",
                "message": "У клиента в {} уже стоит «{}» в {}–{}. Придумай другое время: "
                           "один человек не может быть в двух креслах.".format(
                               date_text, clash.get("service") or "услуга",
                               schedule.to_text(clash["start"]), schedule.to_text(clash["end"])),
                "alternatives": _client_alternatives(item, date_text, hint, contact, made_today),
            })
            continue

        made_today.append({"master": placed["master"], "start": span[0], "end": span[1],
                           "service": item["service"]})
        occupied[date_text] = made_today
        row = {
            "service": item["service"],
            "category": item["category"],
            "master": placed["master"],
            "visit_date": date_text,
            "start": schedule.to_text(placed["start"]),
            "end": schedule.to_text(placed["end"]),
            "duration": int(item["duration"]),
            "price": int(item["price"]),
        }
        if placed.get("already"):
            already_items.append(row)
        else:
            resolved.append(row)

    if not resolved:
        if already_items:
            return {
                "ok": True,
                "already_booked": True,
                "plan_id": 0,
                "items": [_public_item(row) for row in already_items],
                "problems": problems,
                "total_price": sum(row["price"] for row in already_items),
                "total_minutes": sum(row["duration"] for row in already_items),
                "message": "Это время у клиента уже занято — запись уже есть, повторно не нужна.",
            }
        if len(problems) == 1:
            only = problems[0]
            return {
                "ok": False,
                "error": only.get("error") or "nothing_found",
                "message": only.get("message") or "Не нашла подходящего времени.",
                "service": only.get("service"),
                "date": only.get("date"),
                "alternatives": only.get("alternatives", []),
                "problems": problems,
            }
        return {"ok": False, "error": "nothing_found", "problems": problems,
                "message": "Не нашла ни одного подходящего времени."}

    plan_id = storage.add_plan(peer_id, comment="")
    for position, row in enumerate(resolved):
        row["id"] = storage.add_plan_item(plan_id, position, row)
    storage.upsert_dialog(peer_id, plan_id=plan_id)

    answer = {
        "ok": True,
        "plan_id": plan_id,
        "items": [_public_item(row) for row in resolved],
        "problems": problems,
        "total_price": sum(row["price"] for row in resolved),
        "total_minutes": sum(row["duration"] for row in resolved),
    }
    if already_items:
        answer["already"] = [_public_item(row) for row in already_items]
    return answer


def _public_item(row):
    return {
        "item_id": row.get("id"),
        "service": row.get("service"),
        "master": row.get("master"),
        "date": row.get("visit_date"),
        "time": row.get("start"),
        "end": row.get("end"),
        "price": row.get("price"),
    }


def _confirm_plan(plan_id, peer_id):
    """Записать черновик. Все проверки заново, потом одна операция."""
    plan = storage.get_plan(plan_id)
    if not plan or str(plan["peer_id"]) != str(peer_id):
        return {"ok": False, "error": "no_plan", "message": "Черновик не найден."}

    client = _client_state(peer_id)
    if not client["name"]:
        return {"ok": False, "error": "need_name", "message": "Сначала спроси имя клиента."}
    if not client["contact"]:
        return {"ok": False, "error": "need_contact", "message": "Сначала спроси телефон или другой контакт."}
    if not client["consent"]:
        return {"ok": False, "error": "no_consent", "message": "Клиент ещё не подтвердил запись и обработку данных."}

    items = storage.plan_items(plan_id)
    if not items:
        return {"ok": False, "error": "empty_plan", "message": "В черновике нет услуг."}

    created_at = storage.now_local().isoformat(timespec="seconds")
    to_create, reused = [], []
    taken = {}
    client_spans = {}

    for item in items:
        existing = storage.find_active_booking(client["contact"], item["service"],
                                               item["visit_date"], item["start"])
        if existing:
            reused.append(_public_item({**item, "id": existing["id"]}))
            taken.setdefault((item["visit_date"], item["master"]), []).append(
                (schedule.to_minutes(item["start"]), schedule.to_minutes(item["end"])))
            continue

        verdict = schedule.check_slot(item["service"], item["master"], item["visit_date"], item["start"])
        if not verdict["free"]:
            return {
                "ok": False, "error": verdict["code"], "message": verdict["text"],
                "item": _public_item(item),
            }

        span = (schedule.to_minutes(item["start"]), schedule.to_minutes(item["end"]))

        day_spans = client_spans.setdefault(
            item["visit_date"], _client_intervals(client["contact"], item["visit_date"]))
        for row in day_spans:
            if span[0] < row["end"] and row["start"] < span[1]:
                return {"ok": False, "error": "client_overlap",
                        "message": "У клиента в {} уже запись «{}» в {}–{}. "
                                   "Один человек не может быть в двух креслах.".format(
                                       item["visit_date"], row.get("service") or "услуга",
                                       schedule.to_text(row["start"]), schedule.to_text(row["end"])),
                        "item": _public_item(item)}
        day_spans.append({"start": span[0], "end": span[1], "service": item["service"]})

        for other_from, other_to in taken.get((item["visit_date"], item["master"]), []):
            if span[0] < other_to and other_from < span[1]:
                return {"ok": False, "error": "plan_overlap",
                        "message": "Услуги в черновике накладываются друг на друга.",
                        "item": _public_item(item)}
        taken.setdefault((item["visit_date"], item["master"]), []).append(span)

        to_create.append({
            "created_at": created_at,
            "channel": CHANNEL,
            "name": client["name"],
            "phone": client["contact"],
            "service": item["service"],
            "category": item["category"],
            "master": item["master"],
            "visit_date": item["visit_date"],
            "start": item["start"],
            "end": item["end"],
            "duration": int(item["duration"]),
            "price": int(item["price"]),
            "status": "новая",
            "consent": "да, " + client["consent"],
            "comment": "",
            "author": "Ирина (бот)",
            "dialog_id": str(peer_id),
            "reminder": "нет",
        })

    ids = storage.create_bookings(to_create) if to_create else []
    storage.set_plan_status(plan_id, "записан")

    made = []
    for row, booking_id in zip(to_create, ids):
        made.append({
            "id": booking_id, "service": row["service"], "master": row["master"],
            "date": row["visit_date"], "time": row["start"], "end": row["end"],
            "price": row["price"], "already": False,
        })
    made.extend([dict(item, already=True) for item in reused])

    _refresh_client(client["contact"], client["name"], made)
    excel_sync.sync()

    return {
        "ok": True,
        "plan_id": plan_id,
        "bookings": made,
        "total_price": sum(int(item.get("price") or 0) for item in made),
        "already_booked": bool(reused) and not to_create,
    }


def _refresh_client(contact, name, made):
    client = storage.get_client(contact) or {}
    visits = int(client.get("visits") or 0)
    last = max((item.get("date") or "") for item in made) if made else ""
    storage.upsert_client(
        contact,
        name=name,
        first_visit=client.get("first_visit") or (min((item.get("date") or "") for item in made) if made else ""),
        last_visit=last,
        visits=visits + len([item for item in made if not item.get("already")]),
        fav_master=(made[0].get("master") if made else ""),
        consent="да, " + storage.now_local().strftime("%d.%m.%Y %H:%M"),
    )


# ── Инструменты ──────────────────────────────────────────────────

def tool_remember_client(args, ctx):
    peer_id = str(ctx.get("peer_id", ""))
    texts = storage.user_turns(peer_id, 40)
    joined = " \n ".join(texts)
    latest = texts[0] if texts else ""
    dialog = storage.get_dialog(peer_id) or {}
    changes = {}

    name = security.clean_name(args.get("name", ""))
    if name:
        if not security.name_in_text(name, joined):
            return {"ok": False, "error": "name_not_from_user",
                    "message": "Клиент не называл такое имя. Спроси имя ещё раз, не придумывай."}
        if dialog.get("name") and dialog["name"].lower() != name.lower() \
                and not security.name_in_text(name, latest):
            name = ""
        if name:
            changes["name"] = name

    contact_raw = str(args.get("contact", "") or "").strip()
    if contact_raw:
        phone = security.normalize_phone(contact_raw)
        if phone:
            if not security.phone_in_text(phone, joined):
                return {"ok": False, "error": "contact_not_from_user",
                        "message": "Клиент не называл такой номер. Спроси телефон ещё раз, не придумывай."}
            changes["contact"] = phone
        else:
            cleaned = security.clean_text(contact_raw, 80)
            if cleaned and cleaned.lower() in joined.lower():
                changes["contact"] = cleaned
            else:
                return {"ok": False, "error": "contact_not_from_user",
                        "message": "Клиент не называл такой контакт. Спроси ещё раз."}

    if args.get("consent") is True:
        if not security.is_affirmative(latest):
            return {"ok": False, "error": "consent_not_confirmed",
                    "message": "Клиент не сказал «да». Спроси подтверждение ещё раз."}
        changes["consent_at"] = storage.now_local().strftime("%d.%m.%Y %H:%M")

    if changes:
        storage.upsert_dialog(peer_id, **changes)

    state = _client_state(peer_id)
    return {
        "ok": True,
        "name": state["name"],
        "contact": state["contact"],
        "consent": bool(state["consent"]),
        "missing": [key for key in ("name", "contact", "consent") if not state[key]],
    }


def tool_find_slots(args, ctx):
    service = security.clean_text(args.get("service", ""), 80)
    limit = args.get("limit", 4)
    try:
        limit = max(1, min(6, int(limit)))
    except (TypeError, ValueError):
        limit = 4
    return schedule.free_slots(
        service,
        _norm_date(args.get("date_from")),
        _norm_date(args.get("date_to")),
        security.clean_name(args.get("master", "")),
        limit,
        preferred_time=_norm_time(args.get("time", "")),
    )


def tool_plan_visit(args, ctx):
    services = [item["service"] for item in args.get("items", [])]
    incompatibilities = check_service_compatibility(services)
    
    if incompatibilities:
        return {
            "ok": False,
            "error": "incompatible_services",
            "message": "Обнаружены несовместимые услуги: {}".format(
                ", ".join(["{} и {}".format(*pair) for pair in incompatibilities])
            ),
        }
    return _build_plan(str(ctx.get("peer_id", "")), args.get("items"))


def tool_confirm_plan(args, ctx):
    try:
        plan_id = int(args.get("plan_id"))
    except (TypeError, ValueError):
        return {"ok": False, "error": "bad_plan", "message": "Не поняла номер черновика."}
    return _confirm_plan(plan_id, str(ctx.get("peer_id", "")))


def tool_create_booking(args, ctx):
    peer_id = str(ctx.get("peer_id", ""))
    client = _client_state(peer_id)
    if not client["name"]:
        return {"ok": False, "error": "need_name", "message": "Сначала спроси имя клиента."}
    if not client["contact"]:
        return {"ok": False, "error": "need_contact",
                "message": "Сначала спроси телефон или другой контакт."}
    if not client["consent"]:
        return {"ok": False, "error": "no_consent",
                "message": "Клиент ещё не подтвердил запись и обработку данных."}

    built = _build_plan(peer_id, [args])
    if not built.get("ok"):
        return built
    if built.get("already_booked"):
        return {
            "ok": True,
            "already_booked": True,
            "bookings": [dict(item, already=True) for item in built.get("items", [])],
            "total_price": built.get("total_price", 0),
        }
    result = _confirm_plan(built["plan_id"], peer_id)
    if not result.get("ok"):
        result["plan_id"] = built["plan_id"]
        result["draft"] = built.get("items")
    return result


def tool_update_plan_item(args, ctx):
    peer_id = str(ctx.get("peer_id", ""))
    try:
        plan_id = int(args.get("plan_id"))
        item_id = int(args.get("item_id"))
    except (TypeError, ValueError):
        return {"ok": False, "error": "bad_id", "message": "Не поняла, какую услугу двигать."}

    plan = storage.get_plan(plan_id)
    if not plan or str(plan["peer_id"]) != peer_id:
        return {"ok": False, "error": "no_plan", "message": "Черновик не найден."}
    item = storage.get_plan_item(item_id)
    if not item or int(item["plan_id"]) != plan_id:
        return {"ok": False, "error": "no_item", "message": "Такой услуги в черновике нет."}

    service_item = knowledge.service_by_name(item["service"])
    if not service_item:
        return {"ok": False, "error": "unknown_service", "message": "Услуга пропала из прайса."}

    date_text = _norm_date(args.get("date")) or item["visit_date"]
    time_text = _norm_time(args.get("time")) or item["start"]
    hint = security.clean_name(args.get("master", "")) or item["master"]

    placed = _place(service_item, date_text, time_text, hint)
    if placed.get("error"):
        return {"ok": False, "error": placed["error"], "message": placed["message"]}

    storage.update_plan_item(
        item_id,
        master=placed["master"],
        visit_date=date_text,
        start=schedule.to_text(placed["start"]),
        end=schedule.to_text(placed["end"]),
    )
    rows = storage.plan_items(plan_id)
    return {"ok": True, "plan_id": plan_id, "items": [_public_item(row) for row in rows]}


def tool_update_booking(args, ctx):
    try:
        booking_id = int(args.get("booking_id"))
    except (TypeError, ValueError):
        return {"ok": False, "error": "bad_id", "message": "Не поняла, о какой записи речь."}

    booking = storage.get_booking(booking_id)
    if not booking:
        return {"ok": False, "error": "not_found", "message": "Запись не найдена."}

    action = str(args.get("action", "")).strip().lower()
    comment = security.clean_text(args.get("comment", ""), 200)

    if action == "cancel":
        storage.update_booking(booking_id, status="отменена",
                               comment=(booking["comment"] + " | отмена: " + comment).strip(" |"))
        excel_sync.sync()
        return {"ok": True, "id": booking_id, "status": "отменена"}

    if action == "confirm":
        storage.update_booking(booking_id, status="подтверждена")
        excel_sync.sync()
        return {"ok": True, "id": booking_id, "status": "подтверждена"}

    if action == "reschedule":
        date_text = _norm_date(args.get("date"))
        time_text = _norm_time(args.get("time"))
        if not date_text or not time_text:
            return {"ok": False, "error": "bad_datetime", "message": "Нужны новая дата и время."}
        master = security.clean_name(args.get("master", "")) or booking["master"]
        verdict = schedule.check_slot(booking["service"], master, date_text, time_text,
                                      ignore_id=booking_id)
        if not verdict["free"]:
            alternatives = schedule.free_slots(booking["service"], date_text, "", master, 3)
            return {"ok": False, "error": verdict["code"], "message": verdict["text"],
                    "alternatives": alternatives.get("slots", [])}
        start_min = schedule.to_minutes(time_text)
        end_text = schedule.to_text(start_min + int(booking["duration"] or 60))
        mark = "перенос с {} {}".format(booking["visit_date"], booking["start"])
        storage.update_booking(
            booking_id, visit_date=date_text, start=time_text, end=end_text, master=master,
            comment=(booking["comment"] + " | " + mark + (" " + comment if comment else "")).strip(" |"),
        )
        excel_sync.sync()
        return {"ok": True, "id": booking_id, "date": date_text, "time": time_text, "master": master}

    return {"ok": False, "error": "bad_action", "message": "Неизвестное действие."}


def tool_find_client(args, ctx):
    phone = security.normalize_phone(args.get("phone", ""))
    if not phone:
        return {"ok": False, "error": "bad_phone", "message": "Телефон не распознан."}
    client = storage.get_client(phone)
    visits = storage.bookings_by_phone(phone)
    if not client and not visits:
        return {"found": False, "phone": phone}
    last = visits[0] if visits else {}
    return {
        "found": True,
        "name": (client or {}).get("name") or last.get("name", ""),
        "visits": int((client or {}).get("visits") or len(visits)),
        "last_visit": last.get("visit_date", ""),
        "last_service": last.get("service", ""),
        "favorite_master": (client or {}).get("fav_master") or last.get("master", ""),
        "notes": (client or {}).get("notes", ""),
    }


def tool_save_lead(args, ctx):
    peer_id = str(ctx.get("peer_id", ""))
    client = _client_state(peer_id)
    name = security.clean_name(args.get("name", "")) or client["name"]
    phone = security.normalize_phone(args.get("phone", "")) or ""
    if phone and not security.phone_in_text(phone, " ".join(storage.user_turns(peer_id, 40))):
        phone = ""
    if not phone and client["contact"].startswith("+7"):
        phone = client["contact"]

    status = str(args.get("status", "лид")).strip().lower()
    if status not in ("лид", "думает"):
        status = "лид"
    if not name and not phone:
        return {"ok": False, "error": "no_contact", "message": "Нет ни имени, ни телефона."}

    booking_id = storage.add_booking({
        "created_at": storage.now_local().isoformat(timespec="seconds"),
        "channel": CHANNEL,
        "name": name,
        "phone": phone,
        "service": security.clean_text(args.get("service", ""), 80),
        "category": "",
        "master": "",
        "visit_date": "",
        "start": "",
        "end": "",
        "duration": 0,
        "price": 0,
        "status": status,
        "consent": "",
        "comment": security.clean_text(args.get("comment", ""), 300),
        "author": "Ирина (бот)",
        "dialog_id": peer_id,
        "reminder": "нет",
    })
    if phone:
        storage.upsert_client(phone, name=name)
    excel_sync.sync()
    return {"ok": True, "id": booking_id, "status": status}


def tool_handoff(args, ctx):
    peer_id = str(ctx.get("peer_id", ""))
    client = _client_state(peer_id)
    reason = security.clean_text(args.get("reason", ""), 120)
    summary = security.clean_text(args.get("summary", ""), 500)
    phone = security.normalize_phone(args.get("phone", "")) or client["contact"]

    # Что клиент хотел записать: берём черновик визита, если он есть.
    # Без этого администратор видел только «Передача администратору» и не знал,
    # какие услуги и на когда просил человек.
    dialog = storage.get_dialog(peer_id) or {}
    plan_id = int(dialog.get("plan_id") or 0)
    draft = storage.plan_items(plan_id) if plan_id else []

    comment = "передан администратору"
    if reason:
        comment += ": {}".format(reason)
    if summary:
        comment += ". {}".format(summary)

    created = []
    if draft:
        for item in draft:
            created.append(storage.add_booking({
                "created_at": storage.now_local().isoformat(timespec="seconds"),
                "channel": CHANNEL,
                "name": client["name"],
                "phone": phone,
                "service": item["service"],
                "category": item["category"],
                "master": item["master"],
                "visit_date": item["visit_date"],
                "start": item["start"],
                "end": item["end"],
                "duration": int(item["duration"] or 0),
                "price": int(item["price"] or 0),
                "status": "нужен менеджер",
                "consent": ("да, " + dialog["consent_at"]) if dialog.get("consent_at") else "",
                "comment": comment,
                "author": "Ирина (бот)",
                "dialog_id": peer_id,
                "reminder": "нет",
            }))
    else:
        created.append(storage.add_booking({
            "created_at": storage.now_local().isoformat(timespec="seconds"),
            "channel": CHANNEL,
            "name": client["name"],
            "phone": phone,
            "service": "Передача администратору",
            "category": "",
            "master": "",
            "visit_date": "",
            "start": "",
            "end": "",
            "duration": 0,
            "price": 0,
            "status": "нужен менеджер",
            "consent": ("да, " + dialog["consent_at"]) if dialog.get("consent_at") else "",
            "comment": comment,
            "author": "Ирина (бот)",
            "dialog_id": peer_id,
            "reminder": "нет",
        }))
    excel_sync.sync()
    return {
        "ok": True,
        "id": created[0],
        "ids": created,
        "status": "нужен менеджер",
        "name": client["name"],
        "phone": phone,
        "consent": ("да, " + dialog["consent_at"]) if dialog.get("consent_at") else "",
        "items": [_public_item(item) for item in draft],
        "reason": reason,
        "summary": summary,
    }


def tool_get_schedule(args, ctx):
    date_from = _norm_date(args.get("date_from"))
    date_to = _norm_date(args.get("date_to")) or date_from
    master = security.clean_name(args.get("master", ""))
    if not date_from:
        return {"ok": False, "error": "bad_date"}

    day = schedule.parse_date(date_from)
    last = schedule.parse_date(date_to) or day
    if not day:
        return {"ok": False, "error": "bad_date"}
    if (last - day).days > 14:
        last = day + datetime.timedelta(days=14)

    days = []
    while day <= last:
        overview = schedule.day_overview(day.isoformat())
        if overview.get("ok"):
            if master:
                overview["masters"] = [row for row in overview["masters"]
                                       if row["master"].lower() == master.lower()]
            days.append(overview)
        day += datetime.timedelta(days=1)
    return {"ok": True, "days": days}


HANDLERS = {
    "remember_client": tool_remember_client,
    "find_slots": tool_find_slots,
    "plan_visit": tool_plan_visit,
    "confirm_plan": tool_confirm_plan,
    "create_booking": tool_create_booking,
    "update_plan_item": tool_update_plan_item,
    "update_booking": tool_update_booking,
    "find_client": tool_find_client,
    "save_lead": tool_save_lead,
    "handoff": tool_handoff,
    "get_schedule": tool_get_schedule,
}


def dispatch(name, arguments, ctx=None):
    """Вызов инструмента по имени. Неизвестные имена и кривой JSON отклоняются."""
    ctx = ctx or {}
    handler = HANDLERS.get(str(name))
    if handler is None:
        return {"ok": False, "error": "unknown_tool", "message": "Такого действия у меня нет."}
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments or "{}")
        except json.JSONDecodeError:
            return {"ok": False, "error": "bad_json", "message": "Не разобрала параметры действия."}
    if not isinstance(arguments, dict):
        return {"ok": False, "error": "bad_arguments", "message": "Неверные параметры действия."}
    try:
        return handler(arguments, ctx)
    except Exception as error:  # noqa: BLE001 — бот не должен падать из-за одного запроса
        return {"ok": False, "error": "internal",
                "message": "Внутренняя ошибка: {}".format(type(error).__name__)}
