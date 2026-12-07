@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Остановка бота
echo.
python bot\stop.py
echo.
pause
