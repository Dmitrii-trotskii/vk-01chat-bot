# -*- coding: utf-8 -*-
"""
Хранилище: база SQLite рядом с ботом. Наружу данные не уходят.
Персональные данные (имя, телефон) лежат только в этом файле.
"""
import os
import sqlite3
import threading
import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "salon.sqlite3")

_lock = threading.RLock()
_conn = None

ACTIVE_STATUSES = ("новая", "подтверждена", "пришёл")

SCHEMA = """
CREATE TABLE IF NOT EXISTS bookings (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at  TEXT NOT NULL,
    channel     TEXT NOT NULL DEFAULT 'ВКонтакте',
    name        TEXT NOT NULL DEFAULT '',
    phone       TEXT NOT NULL DEFAULT '',
    service     TEXT NOT NULL DEFAULT '',
    category    TEXT NOT NULL DEFAULT '',
    master      TEXT NOT NULL DEFAULT '',
    visit_date  TEXT NOT NULL DEFAULT '',
    start       TEXT NOT NULL DEFAULT '',
    end         TEXT NOT NULL DEFAULT '',
    duration    INTEGER NOT NULL DEFAULT 0,
    price       INTEGER NOT NULL DEFAULT 0,
    status      TEXT NOT NULL DEFAULT 'новая',
    consent     TEXT NOT NULL DEFAULT '',
    comment     TEXT NOT NULL DEFAULT '',
    author      TEXT NOT NULL DEFAULT 'Ирина (бот)',
    dialog_id   TEXT NOT NULL DEFAULT '',
    reminder    TEXT NOT NULL DEFAULT 'нет'
);
CREATE INDEX IF NOT EXISTS idx_book_date  ON bookings(visit_date);
CREATE INDEX IF NOT EXISTS idx_book_phone ON bookings(phone);

CREATE TABLE IF NOT EXISTS clients (
    phone        TEXT PRIMARY KEY,
    name         TEXT NOT NULL DEFAULT '',
    first_visit  TEXT NOT NULL DEFAULT '',
    last_visit   TEXT NOT NULL DEFAULT '',
    visits       INTEGER NOT NULL DEFAULT 0,
    fav_master   TEXT NOT NULL DEFAULT '',
    notes        TEXT NOT NULL DEFAULT '',
    consent      TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS turns (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    peer_id    TEXT NOT NULL,
    role       TEXT NOT NULL,
    content    TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_turns_peer ON turns(peer_id, id);

CREATE TABLE IF NOT EXISTS events (
    event_id   TEXT PRIMARY KEY,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dialogs (
    peer_id     TEXT PRIMARY KEY,
    name        TEXT NOT NULL DEFAULT '',
    contact     TEXT NOT NULL DEFAULT '',
    consent_at  TEXT NOT NULL DEFAULT '',
    plan_id     INTEGER NOT NULL DEFAULT 0,
    greeted     INTEGER NOT NULL DEFAULT 0,
    updated_at  TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS plans (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    peer_id    TEXT NOT NULL,
    created_at TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'черновик',
    comment    TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_plans_peer ON plans(peer_id);

CREATE TABLE IF NOT EXISTS plan_items (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    plan_id    INTEGER NOT NULL,
    position   INTEGER NOT NULL DEFAULT 0,
    service    TEXT NOT NULL,
    category   TEXT NOT NULL DEFAULT '',
    master     TEXT NOT NULL DEFAULT '',
    visit_date TEXT NOT NULL,
    start      TEXT NOT NULL,
    end        TEXT NOT NULL,
    duration   INTEGER NOT NULL DEFAULT 0,
    price      INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_plan_items ON plan_items(plan_id, position);
"""


def now_local():
    """Текущее время салона (часовой пояс из настроек)."""
    try:
        from config import SALON_TZ_OFFSET
    except Exception:
        SALON_TZ_OFFSET = 5
    return datetime.datetime.utcnow() + datetime.timedelta(hours=float(SALON_TZ_OFFSET))


def connect():
    global _conn
    with _lock:
        if _conn is None:
            os.makedirs(DATA_DIR, exist_ok=True)
            _conn = sqlite3.connect(DB_PATH, check_same_thread=False)
            _conn.row_factory = sqlite3.Row
            _conn.execute("PRAGMA journal_mode=WAL")
            _conn.execute("PRAGMA synchronous=NORMAL")
            _conn.executescript(SCHEMA)
            _conn.commit()
        return _conn


def _rows(sql, params=()):
    with _lock:
        return [dict(r) for r in connect().execute(sql, params).fetchall()]


def _exec(sql, params=()):
    with _lock:
        conn = connect()
        cur = conn.execute(sql, params)
        conn.commit()
        return cur.lastrowid


# ── События (защита от двойного ответа) ──────────────────────────

def mark_event(event_id):
    """True — событие новое, False — уже обрабатывали."""
    if not event_id:
        return True
    with _lock:
        conn = connect()
        cur = conn.execute(
            "INSERT OR IGNORE INTO events(event_id, created_at) VALUES (?, ?)",
            (str(event_id), now_local().isoformat(timespec="seconds")),
        )
        conn.commit()
        return cur.rowcount == 1


# ── История диалога ──────────────────────────────────────────────

def add_turn(peer_id, role, content):
    with _lock:
        _exec(
            "INSERT INTO turns(peer_id, role, content, created_at) VALUES (?,?,?,?)",
            (str(peer_id), role, content, now_local().isoformat(timespec="seconds")),
        )


def last_turns(peer_id, limit=16):
    rows = _rows(
        "SELECT role, content FROM turns WHERE peer_id=? ORDER BY id DESC LIMIT ?",
        (str(peer_id), int(limit)),
    )
    return list(reversed(rows))


def user_turns(peer_id, limit=40):
    """Последние сообщения клиента — только его слова, без ответов бота."""
    rows = _rows(
        "SELECT content FROM turns WHERE peer_id=? AND role='user' ORDER BY id DESC LIMIT ?",
        (str(peer_id), int(limit)),
    )
    return [row["content"] for row in rows]


def purge_old(days=30):
    """Удаляет старые реплики и отметки событий: меньше данных — меньше риска."""
    border = (now_local() - datetime.timedelta(days=int(days))).isoformat(timespec="seconds")
    with _lock:
        conn = connect()
        conn.execute("DELETE FROM turns  WHERE created_at < ?", (border,))
        conn.execute("DELETE FROM events WHERE created_at < ?", (border,))
        conn.commit()


# ── Записи ───────────────────────────────────────────────────────

def add_booking(data):
    fields = [
        "created_at", "channel", "name", "phone", "service", "category", "master",
        "visit_date", "start", "end", "duration", "price", "status", "consent",
        "comment", "author", "dialog_id", "reminder",
    ]
    values = [data.get(f, "") for f in fields]
    sql = "INSERT INTO bookings({}) VALUES ({})".format(
        ", ".join(fields), ", ".join(["?"] * len(fields))
    )
    return _exec(sql, values)


def get_booking(booking_id):
    rows = _rows("SELECT * FROM bookings WHERE id=?", (int(booking_id),))
    return rows[0] if rows else None


def update_booking(booking_id, **changes):
    allowed = {
        "name", "phone", "service", "category", "master", "visit_date", "start",
        "end", "duration", "price", "status", "consent", "comment", "reminder",
    }
    keys = [k for k in changes if k in allowed]
    if not keys:
        return False
    sql = "UPDATE bookings SET {} WHERE id=?".format(", ".join(k + "=?" for k in keys))
    _exec(sql, [changes[k] for k in keys] + [int(booking_id)])
    return True


def busy_intervals(visit_date, master, ignore_id=0):
    """Занятые промежутки мастера на дату. ignore_id — не считать эту запись."""
    marks = ",".join("?" * len(ACTIVE_STATUSES))
    sql = (
        "SELECT id, start, end, status, service FROM bookings "
        "WHERE visit_date=? AND master=? AND status IN ({})".format(marks)
    )
    params = (visit_date, master) + ACTIVE_STATUSES
    if ignore_id:
        sql += " AND id<>?"
        params += (int(ignore_id),)
    return _rows(sql, params)


def client_day_intervals(phone, visit_date):
    """Все действующие записи одного клиента на дату — у любого мастера.

    Нужно, чтобы не поставить человека в два кресла одновременно.
    """
    if not phone:
        return []
    marks = ",".join("?" * len(ACTIVE_STATUSES))
    return _rows(
        "SELECT id, start, end, service, master, status FROM bookings "
        "WHERE phone=? AND visit_date=? AND status IN ({})".format(marks),
        (phone, visit_date) + ACTIVE_STATUSES,
    )


def load_for_date(visit_date):
    marks = ",".join("?" * len(ACTIVE_STATUSES))
    return _rows(
        "SELECT * FROM bookings WHERE visit_date=? AND status IN ({})".format(marks),
        (visit_date,) + ACTIVE_STATUSES,
    )


def bookings_by_phone(phone):
    return _rows(
        "SELECT * FROM bookings WHERE phone=? ORDER BY visit_date DESC, start DESC",
        (phone,),
    )


def all_bookings(limit=5000):
    return _rows("SELECT * FROM bookings ORDER BY id DESC LIMIT ?", (int(limit),))


def all_clients(limit=5000):
    return _rows("SELECT * FROM clients ORDER BY last_visit DESC LIMIT ?", (int(limit),))


# ── Клиенты ──────────────────────────────────────────────────────

def get_client(phone):
    rows = _rows("SELECT * FROM clients WHERE phone=?", (phone,))
    return rows[0] if rows else None


def upsert_client(phone, **changes):
    client = get_client(phone)
    allowed = {"name", "first_visit", "last_visit", "visits", "fav_master", "notes", "consent"}
    if not client:
        data = {k: v for k, v in changes.items() if k in allowed}
        data.setdefault("name", "")
        data.setdefault("first_visit", "")
        data.setdefault("last_visit", "")
        data.setdefault("visits", 0)
        data.setdefault("fav_master", "")
        data.setdefault("notes", "")
        data.setdefault("consent", "")
        cols = ["phone"] + list(data.keys())
        _exec(
            "INSERT INTO clients({}) VALUES ({})".format(", ".join(cols), ", ".join(["?"] * len(cols))),
            [phone] + list(data.values()),
        )
        return

    data = {k: v for k, v in changes.items() if k in allowed}
    if not data:
        return
    sql = "UPDATE clients SET {} WHERE phone=?".format(", ".join(k + "=?" for k in data))
    _exec(sql, list(data.values()) + [phone])


def stats():
    row = _rows("SELECT COUNT(*) AS n FROM bookings")[0]
    row2 = _rows("SELECT COUNT(*) AS n FROM clients")[0]
    return {"bookings": row["n"], "clients": row2["n"], "db": DB_PATH}


def create_bookings(items):
    """Несколько записей одной операцией: либо все, либо ни одной."""
    fields = [
        "created_at", "channel", "name", "phone", "service", "category", "master",
        "visit_date", "start", "end", "duration", "price", "status", "consent",
        "comment", "author", "dialog_id", "reminder",
    ]
    sql = "INSERT INTO bookings({}) VALUES ({})".format(
        ", ".join(fields), ", ".join(["?"] * len(fields))
    )
    with _lock:
        conn = connect()
        ids = []
        try:
            for item in items:
                cur = conn.execute(sql, [item.get(field, "") for field in fields])
                ids.append(cur.lastrowid)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        return ids


def find_active_booking(phone, service, visit_date, start):
    """Уже существующая живая запись на те же услугу, дату и время."""
    marks = ",".join("?" * len(ACTIVE_STATUSES))
    rows = _rows(
        "SELECT * FROM bookings WHERE phone=? AND service=? AND visit_date=? AND start=? "
        "AND status IN ({}) LIMIT 1".format(marks),
        (phone, service, visit_date, start) + ACTIVE_STATUSES,
    )
    return rows[0] if rows else None


# ── Состояние диалога ────────────────────────────────────────────

def get_dialog(peer_id):
    rows = _rows("SELECT * FROM dialogs WHERE peer_id=?", (str(peer_id),))
    return rows[0] if rows else None


def upsert_dialog(peer_id, **changes):
    peer_id = str(peer_id)
    dialog = get_dialog(peer_id)
    allowed = {"name", "contact", "consent_at", "plan_id", "greeted"}
    data = {key: value for key, value in changes.items() if key in allowed}
    data["updated_at"] = now_local().isoformat(timespec="seconds")
    if not dialog:
        columns = ["peer_id"] + list(data.keys())
        _exec(
            "INSERT INTO dialogs({}) VALUES ({})".format(
                ", ".join(columns), ", ".join(["?"] * len(columns))
            ),
            [peer_id] + list(data.values()),
        )
        return get_dialog(peer_id)
    sql = "UPDATE dialogs SET {} WHERE peer_id=?".format(", ".join(key + "=?" for key in data))
    _exec(sql, list(data.values()) + [peer_id])
    return get_dialog(peer_id)


def clear_consents():
    """Сбросить согласия диалогов. Согласие даётся на каждый заказ."""
    _exec("UPDATE dialogs SET consent_at='' WHERE consent_at<>''")


# ── План визита (черновик) ───────────────────────────────────────

def add_plan(peer_id, comment=""):
    return _exec(
        "INSERT INTO plans(peer_id, created_at, status, comment) VALUES (?,?,?,?)",
        (str(peer_id), now_local().isoformat(timespec="seconds"), "черновик", comment),
    )


def get_plan(plan_id):
    rows = _rows("SELECT * FROM plans WHERE id=?", (int(plan_id),))
    return rows[0] if rows else None


def set_plan_status(plan_id, status):
    _exec("UPDATE plans SET status=? WHERE id=?", (status, int(plan_id)))


def add_plan_item(plan_id, position, data):
    fields = ["plan_id", "position", "service", "category", "master",
              "visit_date", "start", "end", "duration", "price"]
    values = [int(plan_id), int(position)] + [data.get(field, "") for field in fields[2:]]
    return _exec("INSERT INTO plan_items({}) VALUES ({})".format(
        ", ".join(fields), ", ".join(["?"] * len(fields))
    ), values)


def plan_items(plan_id):
    return _rows("SELECT * FROM plan_items WHERE plan_id=? ORDER BY position, id", (int(plan_id),))


def get_plan_item(item_id):
    rows = _rows("SELECT * FROM plan_items WHERE id=?", (int(item_id),))
    return rows[0] if rows else None


def update_plan_item(item_id, **changes):
    allowed = {"service", "category", "master", "visit_date", "start", "end", "duration", "price"}
    keys = [key for key in changes if key in allowed]
    if not keys:
        return False
    _exec("UPDATE plan_items SET {} WHERE id=?".format(", ".join(key + "=?" for key in keys)),
          [changes[key] for key in keys] + [int(item_id)])
    return True


def delete_plan_items(plan_id):
    _exec("DELETE FROM plan_items WHERE plan_id=?", (int(plan_id),))


def clear_turns(peer_id):
    """Сжать сессию: убрать историю диалога этого человека.

    Нужно, когда начинается новый заказ: старая переписка тянет за собой
    прошлые окна и записи, и модель путает новый заказ с прошлым.
    """
    _exec("DELETE FROM turns WHERE peer_id=?", (str(peer_id),))
