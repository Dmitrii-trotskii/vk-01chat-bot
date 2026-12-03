# -*- coding: utf-8 -*-
"""Добавляет человека в беседу сообщества. Аргументы: chat_id user_id"""
import sys
import json
import urllib.request
import urllib.parse

sys.path.insert(0, r"C:\Users\Dima\Друг\Фабрика\шаблоны\11-чатбот-вВК\bot")
import config
import certs

chat_id = sys.argv[1]
user_id = sys.argv[2]

for method in ("messages.addChatUser", "messages.addChatMembers"):
    params = {
        "access_token": config.VK_TOKEN,
        "v": "5.199",
        "group_id": config.VK_GROUP_ID,
        "chat_id": chat_id,
    }
    if method == "messages.addChatUser":
        params["user_id"] = user_id
    else:
        params["member_ids"] = user_id
    p = urllib.parse.urlencode(params)
    try:
        r = urllib.request.urlopen(
            "https://api.vk.com/method/" + method + "?" + p,
            timeout=25,
            context=certs.context(),
        )
        print(method, r.read().decode("utf-8")[:400])
    except Exception as exc:
        print(method, "ОШИБКА", exc)
