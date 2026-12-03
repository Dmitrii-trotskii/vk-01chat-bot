@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Проверка уведомлений бота
set PYTHONIOENCODING=utf-8
echo.
echo  Отправка тестовой карточки во включённые каналы.
echo  Ключи берутся из secrets\уведомления.env
echo.
python bot\check_notify.py
echo.
pause
