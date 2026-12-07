@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Чат-бот салона - Ирина
echo.
echo  Запуск чат-бота "Ирина" (ВКонтакте)
echo  Остановить: нажмите Ctrl+C
echo.
python bot\start.py
echo.
echo  Бот остановлен.
pause
