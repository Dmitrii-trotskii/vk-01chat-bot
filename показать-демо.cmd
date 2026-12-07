@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Демонстрация бота Ирина

where python >nul 2>nul
if errorlevel 1 (
  echo.
  echo На этом компьютере не найден Python.
  echo Демонстрацию можно посмотреть в видео или открыть страницу-витрину.
  echo.
  pause
  exit /b 1
)

echo Открываю демонстрацию в браузере...
echo Это окно закрывать не нужно: пока оно открыто, работает демонстрация.
echo Чтобы закончить — просто закройте это окно.
echo.
python "bot\demo.py"
if errorlevel 1 pause
