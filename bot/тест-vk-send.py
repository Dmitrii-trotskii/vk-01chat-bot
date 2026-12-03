# -*- coding: utf-8 -*-
import urllib.request, urllib.parse, json, random, sys, os
sys.path.insert(0, r"C:\Users\Dima\Друг\Фабрика\шаблоны\11-чатбот-вВК\bot")
import config, certs

peer = int(sys.argv[1]) if len(sys.argv) > 1 else 2000000002
text = sys.argv[2] if len(sys.argv) > 2 else "Тест уведомлений от Ирины. Если видите это в беседе — канал ВК готов."

p = urllib.parse.urlencode({
    "access_token": config.VK_TOKEN,
    "v": "5.199",
    "group_id": config.VK_GROUP_ID,
    "peer_id": peer,
    "message": text,
    "random_id": random.randint(1, 2000000000),
})
r = urllib.request.urlopen("https://api.vk.com/method/messages.send?" + p, timeout=25, context=certs.context())
print(r.read().decode("utf-8")[:400])
