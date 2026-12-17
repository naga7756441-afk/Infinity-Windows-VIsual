"""Хранение настроек в %APPDATA%\\Infinity\\config.json"""
import copy
import json
import os
import shutil

APP_NAME = "Infinity Windows Visual"
_ROAMING = os.environ.get("APPDATA", os.path.expanduser("~"))
APP_DIR = os.path.join(_ROAMING, "Infinity")
OLD_DIR = os.path.join(_ROAMING, "WinVisual")
MEDIA_DIR = os.path.join(APP_DIR, "media")
CONFIG_PATH = os.path.join(APP_DIR, "config.json")

DEFAULTS = {
    "language": "ru",
    "wallpaper": {
        # "ALL" — для всех мониторов, или имя монитора ("\\\\.\\DISPLAY2") — для одного
        "targets": {},
        "style": "fill",
        "pause_fullscreen": True,
    },
    "terminal": {
        "path": "",
        "image_opacity": 35,     # 0..100
        "stretch": "uniformToFill",
        "window_opacity": 100,   # 0..100
        "acrylic": False,
    },
    "taskbar": {
        "mode": "normal",        # normal / clear / tint / blur / acrylic
        "color": "#40000000",    # #AARRGGBB
    },
    "panel": {
        "enabled": True,
        "width": 860,
        "blur": True,
        "hide_fullscreen": True,
        "pinned": [],
    },
    "dock": {
        "enabled": False,
        "style": "floating",      # floating / full
        "bg": "blur",             # blur / color / image
        "color": "#B4141420",
        "image": "",
        "icon_size": 32,
        "radius": 16,
        "win_taskbar": "autohide",  # keep / autohide / hide
        "reserve": True,
        "show_start": True,
        "show_clock": True,
        "show_lang": True,
        "hover_zoom": True,
        "hover_color": "#2EFFFFFF",
        "indicator_color": "#FF7F8CFF",
        "start_icon": "",
        "pinned": [],
        "prev_autohide": None,
    },
    "menu": {
        "win_key": False,          # клавиша Win открывает меню Infinity
        "pinned": [],
    },
    "hotkeys": [
        {"mods": ["ctrl", "alt"], "key": "Space", "action": "menu", "arg": ""},
        {"mods": ["ctrl", "alt"], "key": "N", "action": "new_note", "arg": ""},
        {"mods": ["ctrl", "alt"], "key": "P", "action": "top_panel", "arg": ""},
    ],
    "animations": {
        "infinity": True,          # анимации окон Infinity
        "speed": "normal",         # fast / normal / slow
        "system_minimize": False,  # своя анимация сворачивания/разворачивания всех окон (эксперимент)
        "system_open": False,      # своя анимация открытия окон (эксперимент)
        "hide_during": True,
    },
    "desktop_menu": {"enabled": False, "windows_entry": True},
    "win_combos": {"explorer": False, "quick": False, "settings": False, "taskmgr": True},
    "explorer": {"pinned": [], "view": "grid", "hidden": False, "folders_in_infinity": True, "sort": [3, 1]},
    "perf": {"eco": False},
    "cursor": {"files": {}, "size": 48, "hotspot": "topleft", "original": None},
    "canvas": {"offset": [0, 0], "follow": True, "arrows": True},
    "appearance": None,        # сохранённое «Оформление» (возвращается при запуске)
    "close_fx": {"enabled": False, "effect": "explode", "speed": 1.0},
    "splash": True,
    "check_updates": True,
    "notes": [],
    "autostart": False,
}


def _merge(data, defaults):
    out = copy.deepcopy(defaults)
    if not isinstance(data, dict):
        return out
    for k, v in data.items():
        if k in out and isinstance(out[k], dict) and isinstance(v, dict):
            out[k] = _merge(v, out[k])
        else:
            out[k] = v
    return out


class Config:
    def __init__(self):
        # перенос настроек со старого названия WinVisual
        if not os.path.exists(APP_DIR) and os.path.isdir(OLD_DIR):
            try:
                shutil.copytree(OLD_DIR, APP_DIR, ignore=shutil.ignore_patterns("*.lock"))
            except OSError:
                pass
        os.makedirs(MEDIA_DIR, exist_ok=True)
        self.data = copy.deepcopy(DEFAULTS)
        self.load()

    def load(self):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                raw = json.load(f)
            # перенос со старой версии (один файл обоев на всё)
            w = raw.get("wallpaper", {})
            if "path" in w:
                if w.get("live") and w.get("path"):
                    w.setdefault("targets", {})["ALL"] = w["path"]
                w.pop("path", None)
                w.pop("live", None)
            self.data = _merge(raw, DEFAULTS)
            self.data["desktop_menu"]["enabled"] = False      # старый перехват правого клика (1.4) выключен
            self.data["hotkeys"] = [h for h in self.data.get("hotkeys", [])
                                    if h.get("action") not in ("infinity_desktop", "desktop3d")]
            self.data["animations"].pop("jelly", None)
            self.data["animations"].pop("jelly_strength", None)
        except Exception:
            self.data = copy.deepcopy(DEFAULTS)

    def save(self):
        tmp = CONFIG_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, indent=2, ensure_ascii=False)
        os.replace(tmp, CONFIG_PATH)

    def __getitem__(self, key):
        return self.data[key]
