# Образ бота «Ирина» для запуска в Docker.
# Собирать из корня проекта:  docker build -t irina-bot .
# Запускать:                  docker run --rm --env-file secrets\уведомления.env irina-bot

FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    LANG=C.UTF-8

WORKDIR /app

# Сначала зависимости — так слой кешируется и пересборка идёт быстрее.
COPY bot/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Затем сам код.
COPY bot/ ./bot/

# Папки для базы и журналов. Их стоит подключать томами, чтобы данные не терялись.
RUN mkdir -p /app/bot/data /app/bot/logs

WORKDIR /app/bot

# start.py — единственный правильный вход. Файла bot.py не существует.
CMD ["python", "start.py"]
