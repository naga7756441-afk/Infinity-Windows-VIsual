"""Журнал ошибок: %APPDATA%\\Infinity\\error.log (пригодится, если что-то сломалось)."""
import datetime
import os
import sys
import traceback

from .config import APP_DIR

LOG_PATH = os.path.join(APP_DIR, "error.log")


def log(text):
    try:
        os.makedirs(APP_DIR, exist_ok=True)
        if os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > 512 * 1024:
            os.replace(LOG_PATH, LOG_PATH + ".old")
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"[{datetime.datetime.now():%Y-%m-%d %H:%M:%S}] {text.rstrip()}\n")
    except OSError:
        pass


def install():
    """Любая необработанная ошибка пишется в журнал, а не роняет программу молча."""
    def hook(exc_type, exc, tb):
        log("".join(traceback.format_exception(exc_type, exc, tb)))
    sys.excepthook = hook
