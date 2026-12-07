# -*- coding: utf-8 -*-
import urllib.request, urllib.parse, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config, certs

p = urllib.parse.urlencode({
    "access_token": config.VK_TOKEN,
    "v": "5.199",
    "group_id": config.VK_GROUP_ID,
    "user_ids": "37414338",
    "title": "Ирина — уведомления салона",
})
r = urllib.request.urlopen("https://api.vk.com/method/messages.createChat?" + p, timeout=25, context=certs.context())
print(r.read().decode("utf-8")[:500])
