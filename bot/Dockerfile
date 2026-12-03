# Используем официальный образ Python
FROM python:3.9-slim

# Установка рабочей директории
WORKDIR /app

# Копирование файлов в контейнер
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# Запуск приложения
CMD ["python", "bot.py"]