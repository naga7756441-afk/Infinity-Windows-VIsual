"""Подменю «Infinity» в обычном меню правого клика Windows (через реестр, без перехвата мышки)."""
from . import win32
from .i18n import T
from .paths import asset


def apply_desktop_entry(cfg):
    on = cfg["desktop_menu"].get("windows_entry", True)
    items = [
        ("settings", T("Настройки Infinity", "Infinity Settings"), "settings"),
        ("menu", T("Меню Infinity", "Infinity menu"), "menu"),
        ("explorer", "Infinity Explorer", "explorer"),
        ("quick", T("Быстрые настройки", "Quick settings"), "quick"),
        ("taskmgr", T("Диспетчер задач", "Task Manager"), "taskmgr"),
        ("store", "W1X Store", "store"),
        ("wallpaper", T("Сменить обои", "Change wallpaper"), "settings:wallpaper"),
    ]
    import sys
    icon = sys.executable if getattr(sys, "frozen", False) else asset("icon.ico")
    try:
        win32.set_desktop_menu_entry(on, items, icon)
    except OSError:
        pass
