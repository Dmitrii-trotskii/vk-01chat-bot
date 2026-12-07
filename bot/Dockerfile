# Образ бота «Ирина». Собирать из папки bot/:
#   docker build -t irina-bot bot
#
# ВНИМАНИЕ: файл config.py должен лежать рядом (в нём настройки, без ключей).
# Ключи передаются переменными окружения или томом с secrets-файлом.

FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    LANG=C.UTF-8

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p /app/data /app/logs

# start.py — правильный вход. Раньше здесь стоял bot.py, которого нет.
CMD ["python", "start.py"]
