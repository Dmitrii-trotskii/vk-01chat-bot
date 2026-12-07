# -*- coding: utf-8 -*-
"""Уведомления администратору: ВКонтакте, Telegram, MAX.

Правила:
- один сломанный канал не мешает остальным;
- если ключ не вписан, текст не теряется: он уходит в файл-заглушку
  `data\\notify-<канал>.log`, чтобы потом можно было проверить и дослать;
- личные данные наружу не выводим: для Telegram и MAX телефон маскируется.

Настройка — в `config.py`, раздел «Уведомления».
"""
import json
import os
import urllib.parse
import urllib.request

import certs
import config
import vk_client

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
TIMEOUT = 15


def _stub(channel, text, reason):
    """Положить текст в файл вместо отправки. Ничего не выбрасываем."""
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        path = os.path.join(DATA_DIR, "notify-{}.log".format(channel))
        stamp = ""
        try:
            import storage
            stamp = storage.now_local().strftime("%Y-%m-%d %H:%M:%S")
        except Exception:  # noqa: BLE001
            pass
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("=== {} ({}) ===\n{}\n\n".format(stamp or "без времени", reason, text))
        return "заглушка: {}".format(path)
    except OSError as error:
        return "не удалось записать заглушку: {}".format(error)


def _opener():
    """Открывалка HTTPS с прокси (если задан) и проверкой сертификата.

    Прокси нужен для Telegram и MAX: эти сервисы часто заблокированы,
    а локальный VPN работает через прокси (например 127.0.0.1:10809).
    """
    handlers = [urllib.request.HTTPSHandler(context=certs.context())]
    proxy = str(getattr(config, "PROXY_URL", "") or "").strip()
    if proxy:
        handlers.insert(0, urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    return urllib.request.build_opener(*handlers)


def _post_json(url, payload, headers):
    """Отправка JSON через HTTPS с проверкой сертификата (и прокси, если задан)."""
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url, data=data, method="POST",
        headers={"Content-Type": "application/json; charset=utf-8", **headers},
    )
    with _opener().open(request, timeout=TIMEOUT) as response:
        body = response.read().decode("utf-8", "replace")
    return body


def _send_vk(text):
    """Беседа администраторов (основное) и личка владельца (дубль)."""
    targets = []
    chat = int(getattr(config, "ADMIN_VK_PEER_ID", 0) or 0)
    owner = int(getattr(config, "ADMIN_VK_ID", 0) or 0)
    if chat:
        targets.append(chat)
    if owner and owner not in targets:
        targets.append(owner)
    if not targets:
        return _stub("vk", text, "не указаны ADMIN_VK_ID и ADMIN_VK_PEER_ID")

    problems = []
    sent = 0
    for peer_id in targets:
        try:
            vk_client.send(peer_id, text)
            sent += 1
        except vk_client.VkError as error:
            problems.append("{}: {}".format(peer_id, error))
    if sent and not problems:
        return "отправлено: {}".format(sent)
    if sent:
        return "частично ({}), ошибки: {}".format(sent, "; ".join(problems))
    if getattr(config, "VK_TOKEN", ""):
        return "ошибка: {}".format("; ".join(problems))
    return _stub("vk", text, "нет VK_TOKEN")


def _send_telegram(text):
    token = str(getattr(config, "TELEGRAM_BOT_TOKEN", "") or "").strip()
    chat_id = str(getattr(config, "TELEGRAM_CHAT_ID", "") or "").strip()
    if not token or not chat_id:
        return _stub("telegram", text, "не вписаны TELEGRAM_BOT_TOKEN и TELEGRAM_CHAT_ID")
    url = "https://api.telegram.org/bot{}/sendMessage".format(token)
    try:
        body = _post_json(url, {"chat_id": chat_id, "text": text[:4000]}, {})
        if '"ok":true' in body.replace(" ", ""):
            return "отправлено"
        return "ответ Telegram: {}".format(body[:200])
    except Exception as error:  # noqa: BLE001
        return "ошибка: {}".format(error)


def _send_max(text):
    token = str(getattr(config, "MAX_TOKEN", "") or "").strip()
    user_id = str(getattr(config, "MAX_USER_ID", "") or "").strip()
    chat_id = str(getattr(config, "MAX_CHAT_ID", "") or "").strip()
    if not token or not (user_id or chat_id):
        return _stub("max", text, "не вписаны MAX_TOKEN и MAX_USER_ID/MAX_CHAT_ID")
    base = str(getattr(config, "MAX_API_URL", "https://platform-api2.max.ru")).rstrip("/")
    query = urllib.parse.urlencode(
        {"user_id": user_id} if user_id else {"chat_id": chat_id}
    )
    url = "{}/messages?{}".format(base, query)
    try:
        body = _post_json(url, {"text": text[:4000]}, {"Authorization": token})
        return "отправлено"
    except Exception as error:  # noqa: BLE001
        # Запасной путь: не теряем уведомление.
        return "ошибка: {} — {}".format(error, _stub("max", text, "MAX не ответил"))


CHANNELS = {
    "vk": _send_vk,
    "telegram": _send_telegram,
    "max": _send_max,
}


def notify(text, phone_mask=None):
    """Отправить текст во все включённые каналы. Возвращает отчёт по каналам.

    phone_mask=True — принудительно закрыть телефоны (для Telegram и MAX).
    По умолчанию берётся `config.MASK_PHONE_IN_MESSENGERS`.
    """
    text = (text or "").strip()
    if not text:
        return {}

    enabled = getattr(config, "NOTIFY_CHANNELS", ("vk",))
    if isinstance(enabled, str):
        enabled = (enabled,)
    default_mask = getattr(config, "MASK_PHONE_IN_MESSENGERS", True)
    if phone_mask is None:
        phone_mask = default_mask

    report = {}
    for name in enabled:
        send = CHANNELS.get(str(name).strip().lower())
        if not send:
            report[name] = "неизвестный канал"
            continue
        body = text
        # ВК — внутри России, полный телефон допустим. Telegram и MAX закрываем.
        if name != "vk" and phone_mask:
            try:
                import cards
                body = cards.mask_phone_text(text)
            except Exception:  # noqa: BLE001
                pass
        try:
            report[name] = send(body)
        except Exception as error:  # noqa: BLE001
            report[name] = "сбой: {}".format(error)
    return report
