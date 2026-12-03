# -*- coding: utf-8 -*-
"""Находит номер чата Telegram сам. Ключ берёт из secrets\уведомления.env.

Что делать:
1. Написать своему боту в Telegram любое сообщение, например «привет».
2. Заполнить в secrets\уведомления.env строку TELEGRAM_BOT_TOKEN=ключ.
3. Двойным щелчком запустить файл найти-чат-telegram.cmd.
Программа покажет номер чата. Его нужно вписать в TELEGRAM_CHAT_ID=.
"""
import json
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import certs  # noqa: E402
import config  # noqa: E402

URL = "https://api.telegram.org/bot{}/getUpdates"


def main():
    token = str(getattr(config, "TELEGRAM_BOT_TOKEN", "") or "").strip()
    if not token or token.startswith("ВПИШИ"):
        print("Ключ бота не найден.")
        print("Откройте secrets\\уведомления.env и заполните строку:")
        print("TELEGRAM_BOT_TOKEN=ключ-от-BotFather")
        print("Ключ выдаёт @BotFather командой /newbot.")
        return 1

    handlers = [urllib.request.HTTPSHandler(context=certs.context())]
    proxy = str(getattr(config, "PROXY_URL", "") or "").strip()
    if proxy:
        handlers.insert(0, urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    opener = urllib.request.build_opener(*handlers)

    print("Спрашиваю у Telegram список сообщений вашему боту...")
    try:
        request = urllib.request.Request(URL.format(token))
        with opener.open(request, timeout=25) as response:
            body = response.read().decode("utf-8", "replace")
    except Exception as error:  # noqa: BLE001
        text = str(error)
        print()
        print("Не удалось связаться с Telegram.")
        print("Причина по ответу программы:", text[:200])
        if any(mark in text for mark in ("timed out", "Timeout", "10060", "10061", "безуспешн")):
            print()
            print("Похоже, Telegram заблокирован на этом компьютере или в этой сети.")
            print("Проверка показала: сайт api.telegram.org не отвечает.")
            print("Тогда рабочие каналы — ВКонтакте и MAX. Telegram — только через VPN.")
        else:
            print("Проверьте ключ и интернет, затем запустите файл снова.")
        return 1

    try:
        data = json.loads(body)
    except ValueError:
        print("Telegram ответил не текстом-данными. Ответ:", body[:300])
        return 1

    if not data.get("ok"):
        print("Telegram отказал:", data.get("description", "без пояснения"))
        return 1

    updates = data.get("result") or []
    if not updates:
        print("Сообщений пока нет.")
        print("Напишите своему боту в Telegram «привет» и запустите файл снова.")
        return 1

    seen = []
    for item in updates:
        message = item.get("message") or item.get("edited_message") or {}
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        if chat_id is None or chat_id in seen:
            continue
        seen.append(chat_id)

    if not seen:
        print("В ответах нет номера чата. Напишите боту «привет» и повторите.")
        return 1

    print()
    print("Готово. Найденные номера чатов:")
    for chat_id in seen:
        print("  TELEGRAM_CHAT_ID={}".format(chat_id))
    print()
    print("Возьмите нужный номер (для лички — первый) и впишите в")
    print("secrets\\уведомления.env в строку TELEGRAM_CHAT_ID=.")
    print("Затем запустите проверить-уведомления.cmd")
    return 0


if __name__ == "__main__":
    sys.exit(main())
