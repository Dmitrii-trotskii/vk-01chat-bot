# -*- coding: utf-8 -*-
"""
Демонстрационный режим бота «Ирина».

Зачем нужен: показать работу покупателю без ВКонтакте, без ключей и без оплаты
модели. Открывается в браузере, разговор идёт в окне, как в переписке.

Что здесь настоящее: услуги и цены из таблицы, график смен, расчёт свободных
окон, проверка занятости, запись в базу, правила защиты данных.
Что заменено: вместо нейросети — простые правила разговора. Поэтому в окне
честно написано, что это демонстрация.

Запуск: python bot/demo.py
"""
import datetime
import http.server
import json
import os
import re
import shutil
import socket
import sys
import threading
import urllib.parse
import webbrowser

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

import config  # noqa: E402
import knowledge  # noqa: E402
import schedule  # noqa: E402
import security  # noqa: E402
import storage  # noqa: E402
import tools  # noqa: E402

PAGE_FILE = os.path.join(BASE_DIR, "demo-page.html")
PEER = "демо-клиент"

# Демо не трогает рабочие данные и рабочую таблицу.
DEMO_DATA = os.path.join(BASE_DIR, "data")
DEMO_DB = os.path.join(DEMO_DATA, "demo.sqlite3")


def prepare():
    """Отдельная пустая база для демонстрации. Каждый запуск — с чистого листа."""
    os.makedirs(DEMO_DATA, exist_ok=True)
    for suffix in ("", "-wal", "-shm"):
        try:
            os.remove(DEMO_DB + suffix)
        except OSError:
            pass
    storage.DATA_DIR = DEMO_DATA
    storage.DB_PATH = DEMO_DB
    config.EXCEL_SYNC = False          # не переписывать рабочую таблицу
    config.NOTIFY_CHANNELS = ()        # ничего никуда не отправлять
    knowledge.reload_if_changed(force=True)
    storage.connect()


# ── Состояние разговора ──────────────────────────────────────────

STATE = {}


def reset():
    STATE.clear()
    STATE.update({
        "step": "wait_service",
        "service": None,
        "slots": [],
        "chosen": None,
        "candidates": [],
        "events": [],
    })


def _event(name, args, result):
    """Короткая запись о вызове инструмента — её видно в правой колонке."""
    summary = result
    if name == "find_slots" and result.get("ok"):
        summary = {"ok": True, "окон": len(result.get("slots") or [])}
    elif name == "create_booking":
        summary = {"ok": result.get("ok"), "статус": result.get("status"),
                   "ошибка": result.get("error")}
    STATE["events"].append({"tool": name, "args": args, "result": summary})


def _call(name, args):
    result = tools.dispatch(name, args, {"peer_id": PEER})
    _event(name, args, result)
    return result


def _money(value):
    return "{:,}".format(int(value)).replace(",", " ") + " ₽"


def _slot_text(slot):
    day = datetime.date.fromisoformat(slot["date"])
    return "{} {} в {}".format(slot.get("weekday") or "", day.strftime("%d.%m"), slot["time"])


def _settings():
    return knowledge.settings()


def _find_service(text):
    """Одна услуга по словам клиента или список подсказок."""
    found = knowledge.service_matches(text)
    names = sorted({item["service"] for item in found})
    return names


def _offer(service_name):
    """Найти три ближайших окна и предложить их."""
    today = storage.now_local().date()
    result = _call("find_slots", {
        "service": service_name,
        "date_from": today.isoformat(),
        "date_to": (today + datetime.timedelta(days=10)).isoformat(),
        "limit": 3,
    })
    if not result.get("ok"):
        return None, result.get("message") or "Не получилось посчитать окна."

    slots = result.get("slots") or []
    if not slots:
        return None, ("На ближайшие дни свободных окон не видно. "
                      "График на эти даты, похоже, ещё не заполнен.")

    price = slots[0].get("price_from") or 0
    top = slots[:3]

    # Группируем по дню, чтобы не повторять «суббота 05.12» три раза.
    by_day = []
    for slot in top:
        day = datetime.date.fromisoformat(slot["date"])
        caption = "{} {}".format(slot.get("weekday") or "", day.strftime("%d.%m")).strip()
        for group in by_day:
            if group["caption"] == caption:
                group["times"].append(slot["time"])
                break
        else:
            by_day.append({"caption": caption, "times": [slot["time"]]})

    chunks = ["{} в {}".format(group["caption"], ", ".join(group["times"]))
              for group in by_day]
    if len(chunks) == 1:
        when = chunks[0]
    else:
        when = "; ".join(chunks[:-1]) + " или " + chunks[-1]

    masters = sorted({slot.get("master") for slot in top if slot.get("master")})
    who = ""
    if len(masters) == 1:
        who = ", мастер {}".format(masters[0])
    elif masters:
        who = ", мастера {}".format(ministries(masters))

    text = "«{}» — от {}. Есть {}{}. Что удобнее?".format(
        service_name, _money(price), when, who
    )
    return top, text


def ministries(masters):
    if len(masters) == 1:
        return masters[0]
    return ", ".join(masters[:-1]) + " и " + masters[-1]


def _pick_slot(text):
    """Понять, какое из предложенных окон выбрал человек."""
    slots = STATE["slots"]
    if not slots:
        return None
    low = text.lower()

    for word, index in (("перв", 0), ("втор", 1), ("трет", 2)):
        if word in low and index < len(slots):
            return slots[index]

    for slot in slots:
        weekday = (slot.get("weekday") or "").lower()
        if weekday and weekday in low:
            return slot

    digits = re.findall(r"\d{1,2}(?:[:.]\d{2})?", low)
    for raw in digits:
        hour = raw.replace(".", ":").split(":")[0]
        for slot in slots:
            if slot["time"].split(":")[0] == hour.zfill(2) or slot["time"] == raw:
                return slot
    return None


NAME_RE = re.compile(r"^[А-Яа-яЁёA-Za-z][А-Яа-яЁёA-Za-z\-]{1,19}$")
PHONE_RE = re.compile(r"(?:\+7|8)?[\s\-\(]*\d{3}[\s\-\)]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}")
YES = ("да", "верно", "хорошо", "согласна", "согласен", "записывайте", "подтверждаю", "ага", "угу")


def _greeting():
    name = _settings().get("Название салона") or "салон"
    return ("Здравствуйте! Я — Ирина, {}. Подскажите, что хотите сделать — "
            "подберу мастера и время 😊".format(name))


def handle(text):
    """Один ответ на одну реплику человека. Возвращает список сообщений бота."""
    text = security.clean_text(text, 500)
    low = text.lower().strip()
    step = STATE.get("step")

    if not low:
        return ["Напишите, пожалуйста, ещё раз."]

    # Как и настоящий бот: сначала запоминаем слова клиента в истории.
    # Проверка «имя и телефон взяты из слов клиента» читает именно эту историю.
    storage.add_turn(PEER, "user", text)

    if low in ("сброс", "начать заново", "заново", "/start"):
        reset()
        return [_greeting()]

    if any(low.startswith(word) for word in ("здравств", "привет", "добрый", "доброе", "хай")):
        if step == "wait_service" and not STATE.get("service"):
            return [_greeting()]

    # Общие вопросы работают на любом шаге.
    if any(word in low for word in ("адрес", "где вы", "как добраться")):
        return ["Мы в {}. {}".format(
            _settings().get("Адрес") or "адрес уточню у администратора",
            "Если удобнее, подберу время визита.")]

    if any(word in low for word in ("телефон", "позвонить", "номер")):
        return ["Наш телефон {}. Можно и здесь записаться — подберу время.".format(
            _settings().get("Телефон") or "уточню у администратора")]

    if step == "wait_service":
        # Сначала смотрим на уточнение к прошлому вопросу: клиент ответил
        # «с покрытием» — значит выбираем из тех услуг, что мы назвали.
        names = [name for name in STATE.get("candidates") or []
                 if any(word in low for word in name.lower().split() if len(word) > 3)]
        if len(names) != 1:
            names = _find_service(low)
        if len(names) == 1:
            STATE["service"] = names[0]
            STATE["candidates"] = []
            slots, reply = _offer(names[0])
            if not slots:
                STATE["step"] = "wait_service"
                return [reply]
            STATE["slots"] = slots
            STATE["step"] = "wait_slot"
            return [reply]
        if len(names) > 1:
            STATE["candidates"] = names
            short = names[:4]
            return ["Уточните, пожалуйста: {}?".format(", ".join(short))]
        return ["Подскажите, что хотите сделать: волосы, ногти, брови и ресницы "
                "или лицо? Назову цену и свободное время."]

    if step == "wait_slot":
        slot = _pick_slot(low)
        if slot:
            STATE["chosen"] = slot
            STATE["step"] = "wait_name"
            day = datetime.date.fromisoformat(slot["date"])
            master = slot.get("master")
            return ["Отлично: {} {} в {}{}. Как Вас зовут?".format(
                slot.get("weekday") or "", day.strftime("%d.%m"), slot["time"],
                (", мастер " + master) if master else "")]
        return ["Не поняла, какое время Вы выбрали. Скажите, например, «пятница» "
                "или «в 10:00» — и запишу."]

    if step == "wait_name":
        clean = text.strip(" .,!?")
        if NAME_RE.match(clean):
            _call("remember_client", {"name": clean})
            STATE["step"] = "wait_phone"
            return ["Очень приятно, {} 😊 Оставьте номер телефона — запишу и передам "
                    "администратору.".format(clean)]
        return ["Простите, не разобрала имя. Напишите, пожалуйста, как Вас зовут."]

    if step == "wait_phone":
        match = PHONE_RE.search(text)
        if not match:
            return ["Номер не разобрала. Напишите цифрами, например 8 912 345-67-89."]
        result = _call("remember_client", {"contact": text})
        if not result.get("ok"):
            return [result.get("message") or "Номер не подошёл, напишите ещё раз."]
        STATE["step"] = "wait_consent"
        return ["Спасибо. И подтвердите, пожалуйста: имя и телефон сохраню только "
                "для записи и напоминания. Хорошо?"]

    if step == "wait_consent":
        if low.strip(" .,!") in YES or low.startswith(("да", "конечно", "хорошо")):
            _call("remember_client", {"consent": True})
            slot = STATE["chosen"]
            result = _call("create_booking", {
                "service": STATE["service"],
                "date": slot["date"],
                "time": slot["time"],
                "master": slot.get("master") or "",
            })
            if not result.get("ok"):
                STATE["step"] = "wait_slot"
                return ["Секунду, это время только что заняли. Есть другие окна — "
                        "подскажите, когда удобно?"]
            STATE["step"] = "done"
            day = datetime.date.fromisoformat(slot["date"])
            return [
                "Записала: {}, {} {} в {}{}.\nАдрес — {}. За день до визита "
                "администратор напомнит. Если планы изменятся — напишите за 24 часа, "
                "отменим без штрафа.".format(
                    STATE["service"], slot.get("weekday") or "", day.strftime("%d.%m"),
                    slot["time"], (", мастер " + slot["master"]) if slot.get("master") else "",
                    _settings().get("Адрес") or "уточню у администратора"),
                "Может, сразу подберём следующее окно через 3–4 недели?",
            ]
        return ["Без Вашего «да» запись не создаю — так требует закон о персональных "
                "данных. Подтверждаете?"]

    # step == "done"
    names = _find_service(low)
    if len(names) == 1:
        STATE["service"] = names[0]
        STATE["step"] = "wait_service"
        slots, reply = _offer(names[0])
        if slots:
            STATE["slots"] = slots
            STATE["step"] = "wait_slot"
            return [reply]
        return [reply]
    return ["Хорошо. Напишите «сброс», если хотите начать разговор заново."]


# ── Веб-сервер ───────────────────────────────────────────────────

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _json(self, payload, code=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            try:
                with open(PAGE_FILE, encoding="utf-8") as handle:
                    body = handle.read().encode("utf-8")
            except OSError:
                body = "Не найден файл демонстрационной страницы.".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.startswith("/api/start"):
            reset()
            return self._json({
                "messages": [_greeting()],
                "events": [],
                "bookings": [],
            })
        return self._json({"error": "не найдено"}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        if not self.path.startswith("/api/say"):
            return self._json({"error": "не найдено"}, 404)
        try:
            data = json.loads(raw or "{}")
        except json.JSONDecodeError:
            return self._json({"error": "плохой запрос"}, 400)

        STATE["events"] = []
        try:
            messages = handle(str(data.get("text", "")))
        except Exception as error:  # noqa: BLE001
            messages = ["Внутренняя ошибка демонстрации: {}".format(type(error).__name__)]

        return self._json({
            "messages": messages,
            "events": STATE["events"],
            "bookings": _bookings(),
        })


def _bookings():
    rows = []
    try:
        for row in storage.all_bookings(limit=20):
            rows.append({
                "name": row.get("name"),
                "phone": row.get("phone"),
                "service": row.get("service"),
                "master": row.get("master"),
                "date": row.get("visit_date"),
                "start": row.get("start"),
                "status": row.get("status"),
            })
    except Exception:  # noqa: BLE001
        pass
    return rows


def free_port(preferred=8765):
    for port in range(preferred, preferred + 40):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            if probe.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return 0


def main():
    prepare()
    port = free_port()
    address = "http://127.0.0.1:{}".format(port)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    print("Демонстрация бота «Ирина»")
    print("Адрес: " + address)
    print("Окно браузера откроется само. Закрыть — Ctrl+C или просто закройте это окно.")
    try:
        webbrowser.open(address)
    except Exception:  # noqa: BLE001
        pass
    try:
        while True:
            thread.join(1)
    except KeyboardInterrupt:
        print("\nОстановлено.")
    finally:
        server.shutdown()


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):
        pass
    sys.exit(main())
