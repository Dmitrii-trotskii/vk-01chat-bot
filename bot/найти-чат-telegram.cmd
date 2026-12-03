@echo off
chcp 65001 >nul
setlocal
title Поиск номера чата Telegram
set PYTHONIOENCODING=utf-8
set "HERE=%~dp0"
if exist "%HERE%bot\найти-чат-telegram.py" (
  set "SCRIPT=%HERE%bot\найти-чат-telegram.py"
) else (
  set "SCRIPT=%HERE%найти-чат-telegram.py"
)
echo.
echo  Ищу номер чата Telegram по ключу из secrets\уведомления.env
echo  Перед запуском напишите боту "привет" в Telegram.
echo.
python "%SCRIPT%"
echo.
echo  Окно не закроется, пока вы не нажмёте любую клавишу.
pause
