@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Проверка бота без ключей
echo.
echo  Самопроверка: сообщение - поиск окна - запись - ответ.
echo  Ключи и интернет не нужны.
echo.
python bot\selftest.py
echo.
pause
