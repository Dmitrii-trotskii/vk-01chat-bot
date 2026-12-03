# -*- coding: utf-8 -*-
"""Сторож речи: ловит и убирает то, чего бот говорить не должен.

Нормы взяты из `системный-промпт.md`, раздел 2.1.
Список пополняется по мере находок — это проще, чем каждый раз править модель.
"""
import re

# Уменьшительные от названий услуг и сюсюканье.
# Внимание: «педикюр» и «маникюр» — нормальные слова, их не трогаем.
BAD_WORDS = (
    (re.compile(r"манич(?!юр)", re.IGNORECASE), "маникюр"),
    (re.compile(r"педик(?!юр)", re.IGNORECASE), "педикюр"),
    (re.compile(r"бровк[аиуе]", re.IGNORECASE), "брови"),
    (re.compile(r"ресничк[аиуе]", re.IGNORECASE), "ресницы"),
    (re.compile(r"стрижечк[аиуе]", re.IGNORECASE), "стрижка"),
    (re.compile(r"няшно", re.IGNORECASE), "приятно"),
    (re.compile(r"супер-пупер", re.IGNORECASE), "отлично"),
    (re.compile(r"ням-ням", re.IGNORECASE), ""),
)

BAD_EMOJI = ("🔥", "💥", "😱")

# Многоточие и «!!!» в переписке тоже не нужны, но это не ошибка речи:
# их только считаем, чтобы видеть привычку.
NOISE = (
    (re.compile(r"!{2,}"), "«!!!»"),
    (re.compile(r"([а-яё])\1{2,}", re.IGNORECASE), "растянутые буквы"),
)


def problems(text):
    """Список замечаний к тексту. Пусто — всё в порядке."""
    found = []
    value = text or ""
    for pattern, good in BAD_WORDS:
        for match in pattern.finditer(value):
            found.append("«{}» → «{}»".format(match.group(0), good or "убрать"))
    for symbol in BAD_EMOJI:
        if symbol in value:
            found.append("эмодзи {}".format(symbol))
    for pattern, label in NOISE:
        if pattern.search(value):
            found.append(label)
    return found


def clean(text):
    """Заменяет недопустимое на нормальное. Возвращает исправленный текст."""
    value = text or ""
    for pattern, good in BAD_WORDS:
        value = pattern.sub(good, value)
    for symbol in BAD_EMOJI:
        value = value.replace(symbol, "")
    return re.sub(r"[ \t]{2,}", " ", value).strip()
