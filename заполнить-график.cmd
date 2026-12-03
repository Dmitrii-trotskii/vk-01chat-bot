@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Заполнение графика смен
echo.
echo Заполняю лист «Смены» в Шаблон_записей.xlsx
echo Перед записью будет сделана резервная копия.
echo.
python bot\fill-schedule.py
echo.
pause
