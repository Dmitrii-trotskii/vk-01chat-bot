# -*- coding: utf-8 -*-
"""
ВКонтакте: вызовы методов и Bots Long Poll API.
Только чтение событий и отправка сообщений. Ничего лишнего.
"""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import certs
import config

ALLOWED_LOCAL = ("127.0.0.1", "localhost", "::1")
API_VERSION = "5.199"


class VkError(Exception):
    pass


def _url(method):
    base = getattr(config, "VK_API_URL", "https://api.vk.com/method").rstrip("/")
    parsed = urllib.parse.urlparse(base)
    if not (parsed.scheme == "https" or (parsed.scheme == "http" and parsed.hostname in ALLOWED_LOCAL)):
        raise VkError("Разрешены только защищённые адреса https")
    return "{}/{}".format(base, method)


def call(method, **params):
    """Вызов метода ВКонтакте. Ошибки ВК превращаются в VkError."""
    token = getattr(config, "VK_TOKEN", "")
    if not token:
        raise VkError("Не вписан ключ доступа ВКонтакте (VK_TOKEN в config.py)")

    data = dict(params)
    data["access_token"] = token
    data["v"] = API_VERSION
    body = urllib.parse.urlencode(data, doseq=True).encode("utf-8")

    for attempt in range(3):
        request = urllib.request.Request(_url(method), data=body, method="POST")
        request.add_header("Content-Type", "application/x-www-form-urlencoded")
        try:
            with urllib.request.urlopen(request, timeout=40, context=certs.context()) as response:
                payload = json.loads(response.read().decode("utf-8", errors="replace"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            if attempt < 2:
                time.sleep(2 + attempt * 3)
                continue
            raise VkError("Сеть недоступна: {}".format(type(error).__name__))

        if "error" in payload:
            error = payload["error"]
            code = error.get("error_code")
            if code == 6 and attempt < 2:  # слишком много запросов
                time.sleep(3 + attempt * 3)
                continue
            raise VkError("ВК ошибка {}: {}".format(code, error.get("error_msg", "")))
        return payload.get("response")
    raise VkError("ВК не ответил")


def send(peer_id, text, keyboard=None):
    """Отправка сообщения. Длинный текст режется на части по 4000 знаков."""
    if not text:
        return None
    parts = []
    while text:
        parts.append(text[:4000])
        text = text[4000:]
    result = None
    for index, part in enumerate(parts):
        params = {
            "peer_id": int(peer_id),
            "random_id": int(time.time() * 1000) % 2147483647 + index,
            "message": part,
            "dont_parse_links": 1,
        }
        if keyboard and index == len(parts) - 1:
            params["keyboard"] = json.dumps(keyboard, ensure_ascii=False)
        result = call("messages.send", **params)
        if index < len(parts) - 1:
            time.sleep(0.4)
    return result


_TYPING_WARNED = {"done": False}


def set_typing(peer_id):
    """Показывает «печатает…». Если прав нет — один раз предупреждаем и молчим."""
    try:
        call("messages.setActivity", peer_id=int(peer_id), type="typing")
    except VkError as error:
        if not _TYPING_WARNED["done"]:
            _TYPING_WARNED["done"] = True
            try:
                print("ВК: статус «печатает» не показывается: {}".format(error))
            except UnicodeEncodeError:
                print("VK: typing status unavailable")


def split_message(text, min_len=300, max_len=400):
    """Режет ответ на части по 300–400 знаков, не разрывая предложения."""
    value = " ".join(str(text or "").split())
    if not value:
        return []
    if len(value) <= max_len:
        return [value]

    sentences = re.split(r"(?<=[.!?…])\s+", value)
    parts, current = [], ""
    for sentence in sentences:
        if len(sentence) > max_len:
            for word in sentence.split(" "):
                if current and len(current) + len(word) + 1 > max_len:
                    parts.append(current)
                    current = word
                else:
                    current = (current + " " + word).strip()
            continue
        if current and len(current) + len(sentence) + 1 > max_len:
            parts.append(current)
            current = sentence
        else:
            current = (current + " " + sentence).strip()
    if current:
        parts.append(current)

    # мелкие хвосты приклеиваем к предыдущей части
    merged = []
    for part in parts:
        if merged and len(part) < min_len // 2 and len(merged[-1]) + len(part) + 1 <= max_len:
            merged[-1] = merged[-1] + " " + part
        else:
            merged.append(part)
    return merged


def send_long(peer_id, text, min_len=None, max_len=None, cps=None):
    """Отправка «как живая»: печатает, пауза по длине, потом часть текста."""
    min_len = int(min_len if min_len is not None else getattr(config, "REPLY_PART_MIN", 300))
    max_len = int(max_len if max_len is not None else getattr(config, "REPLY_PART_MAX", 400))
    cps = int(cps if cps is not None else getattr(config, "TYPING_CPS", 55))
    if max_len <= 0:
        max_len = 400

    parts = split_message(text, min_len, max_len)
    result = None
    for index, part in enumerate(parts):
        set_typing(peer_id)
        if cps > 0:
            delay = 0.6 if index == 0 else min(4.0, max(0.6, len(part) / float(cps)))
            time.sleep(delay)
        result = send(peer_id, part)
    return result


def enable_long_poll(group_id):
    """Включает Long Poll и нужные события. Требует прав управления сообществом."""
    try:
        call(
            "groups.setLongPollSettings",
            group_id=int(group_id),
            enabled=1,
            api_version=API_VERSION,
            message_new=1,
            message_reply=1,
            message_typing_state=0,
        )
        return True, ""
    except VkError as error:
        return False, str(error)


def get_long_poll_server(group_id):
    response = call("groups.getLongPollServer", group_id=int(group_id))
    if not response or "server" not in response:
        raise VkError("Не удалось получить адрес Long Poll. Проверьте, что он включён в сообществе.")
    return response


def listen(group_id, on_update, on_error=None):
    """Бесконечный цикл Long Poll. Возвращает управление только при остановке."""
    session = get_long_poll_server(group_id)
    server, key, ts = session["server"], session["key"], session["ts"]
    wait = 25

    while True:
        url = "{}?act=a_check&key={}&ts={}&wait={}".format(
            server, urllib.parse.quote(str(key)), urllib.parse.quote(str(ts)), wait
        )
        request = urllib.request.Request(url, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=wait + 20, context=certs.context()) as response:
                payload = json.loads(response.read().decode("utf-8", errors="replace"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            if on_error:
                on_error("сеть Long Poll: {} {}".format(type(error).__name__, str(error)[:120]))
            time.sleep(3)
            continue

        failed = payload.get("failed")
        if failed == 1:
            ts = payload.get("ts", ts)
            continue
        if failed in (2, 3):
            session = get_long_poll_server(group_id)
            server, key, ts = session["server"], session["key"], session["ts"]
            continue

        ts = payload.get("ts", ts)
        for update in payload.get("updates") or []:
            try:
                on_update(update)
            except Exception as error:  # noqa: BLE001 — одно событие не должно ронять цикл
                if on_error:
                    on_error("обработка события: {}: {}".format(type(error).__name__, error))


def whoami():
    """Проверка ключа: возвращает имя сообщества или ошибку."""
    try:
        response = call("groups.getById", group_id=int(getattr(config, "VK_GROUP_ID", 0)))
        groups = response.get("groups") if isinstance(response, dict) else response
        if groups:
            return True, groups[0].get("name", "")
        return True, ""
    except VkError as error:
        return False, str(error)
