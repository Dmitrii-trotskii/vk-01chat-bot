@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Выгрузка записей в Excel
echo.
python bot\export.py
echo.
pause
