# -*- coding: utf-8 -*-
"""
Расчёт свободных окон.

Главное правило: бот не выдумывает график. Он смотрит только в лист «Смены».
- мастер есть в списке на этот день  → работает по указанным часам;
- дата есть, мастера нет               → у него выходной;
- даты нет вообще                      → «графика пока нет», а не «работает».

Окно выдаётся, только если:
- смена целиком покрывает услугу и буфер после неё;
- окно не пересекает перерыв;
- до и после соседней записи не меньше 15 минут;
- до начала не меньше 2 часов;
- окно не в прошлом и не занято.

На каждого мастера в день возвращается до трёх окон: утро, день, вечер.
Раньше возвращалось одно (самое раннее) — из-за этого бот врал,
что вечером свободного времени нет.
"""
import datetime

import knowledge
import storage

STEP_MIN = 30
BUFFER_MIN = 15
MIN_GAP_MIN = 15
MIN_LEAD_HOURS = 2
MAX_DAYS_AHEAD = 60
NEAR_MIN = 120
WINDOWS_PER_DAY = 3

WEEKDAYS = ("понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье")

MORNING = 12 * 60
EVENING = 17 * 60


def to_minutes(text):
    if not text:
        return None
    parts = str(text).strip().split(":")
    try:
        return int(parts[0]) * 60 + int(parts[1])
    except (ValueError, IndexError):
        return None


def to_text(minutes):
    minutes = int(minutes)
    return "{:02d}:{:02d}".format(minutes // 60, minutes % 60)


def parse_date(text):
    try:
        return datetime.date.fromisoformat(str(text)[:10])
    except ValueError:
        return None


def _moment(day, minutes):
    """Полный момент времени: дата + минуты от полуночи.

    Нужен вместо сравнения «часы и минуты», иначе теряется переход через полночь:
    в 23:00 «сейчас + 2 часа» — это уже завтра, а не 01:00 сегодня.
    Возвращает None, если время вне суток.
    """
    if day is None or minutes is None:
        return None
    value = int(minutes)
    if value < 0 or value >= 24 * 60:
        return None
    return datetime.datetime.combine(day, datetime.time(value // 60, value % 60))


def _russian_date(day):
    return "{} {}".format(day.day, MONTHS[day.month - 1])


def _gen(name):
    """Родительный падеж имени мастера: «Ольга» → «у Ольги».

    Нужен только для человеческих фраз вроде «у Ольги перерыв».
    Незнакомое имя возвращается как есть — лучше так, чем с ошибкой.
    """
    value = str(name or "").strip()
    if not value:
        return value
    low = value.lower()
    if low.endswith("я"):
        return value[:-1] + "и"
    if low.endswith("а"):
        stem = low[-2:-1]
        return value[:-1] + ("и" if stem in "гкхжчшщ" else "ы")
    return value


MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня",
          "июля", "августа", "сентября", "октября", "ноября", "декабря")


# ── График ───────────────────────────────────────────────────────

def shifts_on(day):
    """Все строки смен на дату. Пусто — значит дня в таблице нет."""
    key = day.isoformat()
    return [row for row in knowledge.shifts() if row["date"] == key]


def shift_for(day, master_name):
    """Смена мастера на дату или None.

    None означает «не работает»: либо выходной, либо дня нет в таблице.
    Отличить одно от другого можно через day_state().
    """
    rows = shifts_on(day)
    if not rows:
        return None
    for row in rows:
        if row["master"] != master_name:
            continue
        if row["day_off"] or not row["start"] or not row["end"]:
            return None
        return {
            "start": row["start"],
            "end": row["end"],
            "break_from": row["break_from"],
            "break_to": row["break_to"],
            "source": "таблица",
        }
    return None


def day_state(day):
    """Что вообще известно про день."""
    rows = shifts_on(day)
    if not rows:
        return {"known": False, "closed": False, "working": [], "off": []}
    working, off = [], []
    for row in rows:
        if row["day_off"] or not row["start"] or not row["end"]:
            off.append(row["master"])
        else:
            working.append(row["master"])
    return {"known": True, "closed": not working, "working": working, "off": off}


def can_do(master, category):
    return category in master.get("categories", [])


def _overlaps(a_from, a_to, b_from, b_to):
    return a_from < b_to and b_from < a_to


# ── Свободные окна ───────────────────────────────────────────────

def _busy_minutes(day, master_name, ignore_id=0):
    busy = []
    for row in storage.busy_intervals(day.isoformat(), master_name, ignore_id=ignore_id):
        start = to_minutes(row["start"])
        end = to_minutes(row["end"]) or (start or 0) + 60
        if start is not None:
            busy.append((start, end))
    return busy


def _valid_starts(shift, busy, duration, buffer_min, earliest_at, day):
    """Все моменты, когда услуга целиком помещается в смену.

    earliest_at — самый ранний допустимый момент (обычно «сейчас + 2 часа»).
    Сравниваем полные дата-время, а не часы с минутами: иначе после полуночи
    бот предложит время, которое уже прошло.
    """
    shift_start = to_minutes(shift["start"])
    shift_end = to_minutes(shift["end"])
    if shift_start is None or shift_end is None:
        return []
    br_from = to_minutes(shift["break_from"]) if shift["break_from"] else None
    br_to = to_minutes(shift["break_to"]) if shift["break_to"] else None

    total = duration + buffer_min
    starts = []
    start = shift_start
    while start + total <= shift_end:
        finish = start + duration
        end_with_buffer = finish + buffer_min

        if earliest_at is not None:
            moment = _moment(day, start)
            if moment is None or moment < earliest_at:
                start += STEP_MIN
                continue
        if br_from is not None and br_to is not None and _overlaps(start, end_with_buffer, br_from, br_to):
            start += STEP_MIN
            continue
        clash = any(_overlaps(start - MIN_GAP_MIN, end_with_buffer, b_start, b_end) for b_start, b_end in busy)
        if clash:
            start += STEP_MIN
            continue
        starts.append(start)
        start += STEP_MIN
    return starts


def _pick_starts(starts, wanted):
    """Выбрать до трёх окон: рядом с желаемым временем или утро/день/вечер."""
    if not starts:
        return []
    if wanted is None:
        chosen = []
        for low, high in ((0, MORNING), (MORNING, EVENING), (EVENING, 24 * 60)):
            for value in starts:
                if low <= value < high:
                    chosen.append(value)
                    break
        return chosen[:WINDOWS_PER_DAY] or starts[:1]

    ordered = sorted(starts, key=lambda value: (abs(value - wanted), value))
    chosen = []
    for value in ordered:
        if abs(value - wanted) > NEAR_MIN:
            break
        if any(abs(value - other) < 60 for other in chosen):
            continue
        chosen.append(value)
        if len(chosen) >= WINDOWS_PER_DAY:
            break
    if chosen:
        return sorted(chosen)
    return _pick_starts(starts, None)


def free_slots(service_name, date_from="", date_to="", master_name="", limit=4, now=None, preferred_time=""):
    """Свободные окна: [{'date','time','end','master','duration','price_from','exact'}].

    preferred_time — желаемое время клиента («17:00»). Тогда сначала ищутся
    окна рядом с ним, а если рядом ничего нет — обычные окна дня.
    """
    item = knowledge.service_by_name(service_name)
    if not item:
        return {"ok": False, "error": "unknown_service", "message": "Такой услуги нет в прайсе."}

    now = now or storage.now_local()
    today = now.date()
    start_day = parse_date(date_from) or today
    if date_to:
        end_day = parse_date(date_to) or start_day
    else:
        end_day = start_day + datetime.timedelta(days=6 if preferred_time else 13)
    if start_day < today:
        start_day = today
    if end_day < start_day:
        end_day = start_day
    if (end_day - start_day).days > MAX_DAYS_AHEAD:
        end_day = start_day + datetime.timedelta(days=MAX_DAYS_AHEAD)

    duration = int(item["duration"])
    buffer_min = int(item["buffer"] if item["buffer"] is not None else BUFFER_MIN)
    earliest = now + datetime.timedelta(hours=MIN_LEAD_HOURS)
    wanted = to_minutes(preferred_time) if preferred_time else None

    candidates = []
    for master in knowledge.masters():
        if master_name and master["name"].lower() != str(master_name).strip().lower():
            continue
        if not can_do(master, item["category"]):
            continue
        candidates.append(master["name"])
    if not candidates:
        return {"ok": False, "error": "no_master", "message": "Нет мастера с такой специализацией."}

    result = []
    empty_days = 0
    day = start_day
    while day <= end_day and len(result) < int(limit):
        state = day_state(day)
        if not state["known"]:
            empty_days += 1
            day += datetime.timedelta(days=1)
            continue

        day_slots = []
        for name in candidates:
            shift = shift_for(day, name)
            if not shift:
                continue
            starts = _valid_starts(
                shift, _busy_minutes(day, name), duration, buffer_min,
                earliest if day == today else None, day,
            )
            for begin in _pick_starts(starts, wanted):
                day_slots.append({
                    "date": day.isoformat(),
                    "weekday": WEEKDAYS[day.weekday()],
                    "time": to_text(begin),
                    "end": to_text(begin + duration),
                    "master": name,
                    "duration": duration,
                    "price_from": int(item["price"]),
                    "exact": bool(wanted is not None and abs(begin - wanted) <= STEP_MIN),
                })
        if wanted is not None:
            day_slots.sort(key=lambda slot: (abs(to_minutes(slot["time"]) - wanted), slot["time"]))
        else:
            day_slots.sort(key=lambda slot: (slot["time"], slot["master"]))
        result.extend(day_slots[: max(1, int(limit) - len(result))])
        day += datetime.timedelta(days=1)

    if wanted is not None:
        result.sort(key=lambda slot: (slot["date"], abs(to_minutes(slot["time"]) - wanted), slot["time"]))
    else:
        result.sort(key=lambda slot: (slot["date"], slot["time"]))

    answer = {"ok": True, "service": item["service"], "slots": result[: int(limit)]}
    if not result:
        if empty_days:
            answer["note"] = "На эти даты графика ещё нет: администратор не заполнил лист «Смены»."
        else:
            answer["note"] = "В эти дни свободного времени нет."
    return answer


# ── Проверка конкретного окна ────────────────────────────────────

def check_slot(service_name, master_name, visit_date, start_time, ignore_id=0):
    """Проверка окна с человеческой причиной отказа."""
    item = knowledge.service_by_name(service_name)
    if not item:
        return {"free": False, "code": "unknown_service", "text": "Такой услуги нет в прайсе."}

    day = parse_date(visit_date)
    if not day:
        return {"free": False, "code": "bad_date", "text": "Дата непонятна."}

    start = to_minutes(start_time)
    if start is None:
        return {"free": False, "code": "bad_time", "text": "Время непонятно."}

    master = knowledge.master_by_name(master_name)
    if not master:
        return {"free": False, "code": "unknown_master", "text": "Такого мастера нет."}
    if not can_do(master, item["category"]):
        return {"free": False, "code": "wrong_category",
                "text": "{} не делает «{}».".format(master_name, item["service"])}

    state = day_state(day)
    if not state["known"]:
        return {"free": False, "code": "no_data",
                "text": "На {} графика ещё нет — администратор его не заполнил.".format(_russian_date(day))}

    shift = shift_for(day, master_name)
    if not shift:
        return {"free": False, "code": "day_off",
                "text": "У {} в этот день выходной.".format(_gen(master_name))}

    now = storage.now_local()
    if day < now.date() or (day == now.date() and start < now.hour * 60 + now.minute):
        return {"free": False, "code": "past", "text": "Это время уже прошло."}

    duration = int(item["duration"])
    buffer_min = int(item["buffer"] if item["buffer"] is not None else BUFFER_MIN)
    finish = start + duration
    shift_start = to_minutes(shift["start"])
    shift_end = to_minutes(shift["end"])

    if start < shift_start or finish + buffer_min > shift_end:
        return {"free": False, "code": "outside_shift",
                "text": "{} работает {}–{}, а «{}» идёт {} минут — в {} уже не успеваем.".format(
                    master_name, shift["start"], shift["end"], item["service"],
                    duration, to_text(start))}

    br_from = to_minutes(shift["break_from"]) if shift["break_from"] else None
    br_to = to_minutes(shift["break_to"]) if shift["break_to"] else None
    if br_from is not None and br_to is not None and _overlaps(start, finish, br_from, br_to):
        return {"free": False, "code": "break",
                "text": "В {}–{} у {} перерыв.".format(
                    shift["break_from"], shift["break_to"], _gen(master_name))}

    for row in storage.busy_intervals(day.isoformat(), master_name, ignore_id=ignore_id):
        b_start = to_minutes(row["start"])
        b_end = to_minutes(row["end"]) or (b_start or 0) + 60
        if b_start is None:
            continue
        if _overlaps(start - MIN_GAP_MIN, finish + buffer_min, b_start, b_end):
            return {"free": False, "code": "busy",
                    "text": "В {} у {} уже запись до {}.".format(
                        row["start"], _gen(master_name), row["end"])}

    moment = _moment(day, start)
    if moment is None:
        return {"free": False, "code": "bad_time", "text": "Время непонятно."}

    if day == now.date():
        earliest = now + datetime.timedelta(hours=MIN_LEAD_HOURS)
        if moment < earliest:
            return {"free": False, "code": "too_soon",
                    "text": "До этого времени меньше двух часов — не успеем подготовиться."}

    return {"free": True, "code": "", "text": ""}


def is_slot_free(service_name, master_name, visit_date, start_time):
    """Короткая обёртка: (свободно?, причина словами)."""
    verdict = check_slot(service_name, master_name, visit_date, start_time)
    return verdict["free"], verdict["text"]


def free_starts(service_name, master_name, visit_date, ignore_id=0, now=None):
    """Все свободные начала для услуги у мастера в этот день. В минутах."""
    item = knowledge.service_by_name(service_name)
    if not item:
        return []
    day = parse_date(visit_date)
    if not day:
        return []
    shift = shift_for(day, master_name)
    if not shift:
        return []

    now = now or storage.now_local()
    if day < now.date():
        return []
    # Самый ранний допустимый момент: только для сегодняшнего дня.
    # В _valid_starts он сравнивается с полной датой-временем, поэтому
    # передаём дату-время, а не «минуты от полуночи» и не признак «сегодня».
    earliest = now + datetime.timedelta(hours=MIN_LEAD_HOURS) if day == now.date() else None

    duration = int(item["duration"])
    buffer_min = int(item["buffer"] if item["buffer"] is not None else BUFFER_MIN)
    return _valid_starts(
        shift,
        _busy_minutes(day, master_name, ignore_id=ignore_id),
        duration,
        buffer_min,
        earliest,
        day,
    )


# ── Обзор дня ────────────────────────────────────────────────────

def day_overview(day_text):
    """Смены и занятость на дату — для администратора и модели."""
    day = parse_date(day_text)
    if not day:
        return {"ok": False, "error": "bad_date"}

    state = day_state(day)
    if not state["known"]:
        return {"ok": True, "date": day.isoformat(), "weekday": WEEKDAYS[day.weekday()],
                "known": False, "closed": False,
                "note": "графика на этот день нет", "masters": []}

    rows = []
    for master in knowledge.masters():
        shift = shift_for(day, master["name"])
        booked = storage.busy_intervals(day.isoformat(), master["name"])
        rows.append({
            "master": master["name"],
            "shift": "{}–{}".format(shift["start"], shift["end"]) if shift else "выходной",
            "busy": [{"start": item["start"], "end": item["end"], "service": item["service"]} for item in booked],
        })
    return {"ok": True, "date": day.isoformat(), "weekday": WEEKDAYS[day.weekday()],
            "known": True, "closed": state["closed"], "masters": rows}
