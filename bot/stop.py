# -*- coding: utf-8 -*-
"""
Остановка бота.

Сначала берём номер процесса из файла-замка (bot/data/bot.lock).
Если его нет — ищем запущенный bot\\start.py среди процессов python.
"""
import os
import subprocess
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOCK_FILE = os.path.join(BASE_DIR, "data", "bot.lock")


def _run(args):
    return subprocess.run(args, capture_output=True, text=True,
                          encoding="cp866", errors="replace")


def pid_from_lock():
    try:
        text = open(LOCK_FILE, "r", encoding="utf-8", errors="ignore").read().strip()
    except OSError:
        return 0
    return int(text) if text.isdigit() else 0


def pid_from_processes():
    script = (
        "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | "
        "Where-Object { $_.CommandLine -like '*start.py*' } | "
        "ForEach-Object { $_.ProcessId }"
    )
    result = _run(["powershell", "-NoProfile", "-Command", script])
    for line in (result.stdout or "").splitlines():
        line = line.strip()
        if line.isdigit():
            return int(line)
    return 0


def is_python(pid):
    result = _run(["tasklist", "/FI", "PID eq {}".format(pid), "/FO", "CSV", "/NH"])
    return "python" in (result.stdout or "").lower()


def stop(pid):
    result = _run(["taskkill", "/PID", str(pid), "/F"])
    return result.returncode == 0


def main():
    pid = pid_from_lock()
    if not pid or not is_python(pid):
        pid = pid_from_processes()

    if not pid:
        print("Запущенного бота нет.")
        _cleanup()
        return 0

    if not is_python(pid):
        print("Процесс {} — не бот. Ничего не трогаю.".format(pid))
        _cleanup()
        return 0

    if stop(pid):
        print("Бот остановлен (процесс {}).".format(pid))
        _cleanup()
        return 0

    print("Не удалось остановить процесс {}. Закройте чёрное окно бота вручную.".format(pid))
    return 1


def _cleanup():
    try:
        if os.path.isfile(LOCK_FILE):
            os.remove(LOCK_FILE)
    except OSError:
        pass


if __name__ == "__main__":
    sys.exit(main())
