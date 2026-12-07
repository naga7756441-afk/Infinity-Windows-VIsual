"""Фон для Windows Terminal (картинка или GIF) через его settings.json."""
import glob
import json
import os
import re
import shutil
import time

from .config import MEDIA_DIR

LOCAL = os.environ.get("LOCALAPPDATA", "")
CANDIDATES = [
    os.path.join(LOCAL, r"Packages\Microsoft.WindowsTerminal_8wekyb3d8bbwe\LocalState\settings.json"),
    os.path.join(LOCAL, r"Packages\Microsoft.WindowsTerminalPreview_8wekyb3d8bbwe\LocalState\settings.json"),
    os.path.join(LOCAL, r"Microsoft\Windows Terminal\settings.json"),
]
KEYS = ("backgroundImage", "backgroundImageOpacity", "backgroundImageStretchMode",
        "backgroundImageAlignment", "opacity", "useAcrylic")


def find_settings_files():
    return [p for p in CANDIDATES if os.path.isfile(p)]


def strip_jsonc(s):
    """Убирает // и /* */ комментарии и висячие запятые (settings.json — это JSONC)."""
    out, i, n, in_str = [], 0, len(s), False
    while i < n:
        c = s[i]
        if in_str:
            out.append(c)
            if c == "\\" and i + 1 < n:
                out.append(s[i + 1])
                i += 2
                continue
            if c == '"':
                in_str = False
            i += 1
            continue
        if c == '"':
            in_str = True
            out.append(c)
            i += 1
        elif s.startswith("//", i):
            j = s.find("\n", i)
            i = n if j < 0 else j
        elif s.startswith("/*", i):
            j = s.find("*/", i + 2)
            i = n if j < 0 else j + 2
        else:
            out.append(c)
            i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def _load(path):
    with open(path, "r", encoding="utf-8-sig") as f:
        data = json.loads(strip_jsonc(f.read()))
    profiles = data.get("profiles")
    if isinstance(profiles, list):          # очень старый формат
        profiles = {"list": profiles}
    if not isinstance(profiles, dict):
        profiles = {}
    data["profiles"] = profiles
    profiles.setdefault("defaults", {})
    return data


def _save(path, data):
    backup = path + ".winvisual-backup"
    if not os.path.exists(backup):
        shutil.copy2(path, backup)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)
    os.replace(tmp, path)


def current_settings():
    for p in find_settings_files():
        try:
            return _load(p)["profiles"]["defaults"]
        except Exception:
            continue
    return {}


def apply(image_path, image_opacity=35, stretch="uniformToFill", window_opacity=100, acrylic=False):
    """Копирует картинку в папку WinVisual и прописывает её во все найденные settings.json."""
    files = find_settings_files()
    if not files:
        raise FileNotFoundError("Windows Terminal не найден (нет settings.json).")
    ext = os.path.splitext(image_path)[1].lower()
    for old in glob.glob(os.path.join(MEDIA_DIR, "terminal_bg_*")):
        try:
            os.remove(old)
        except OSError:
            pass
    dest = os.path.join(MEDIA_DIR, f"terminal_bg_{int(time.time())}{ext}")
    shutil.copy2(image_path, dest)

    done = []
    for p in files:
        data = _load(p)
        d = data["profiles"]["defaults"]
        d["backgroundImage"] = dest
        d["backgroundImageOpacity"] = round(image_opacity / 100, 2)
        d["backgroundImageStretchMode"] = stretch
        d["backgroundImageAlignment"] = "center"
        d["opacity"] = int(window_opacity)
        d["useAcrylic"] = bool(acrylic)
        _save(p, data)
        done.append(p)
    return done


def remove():
    done = []
    for p in find_settings_files():
        data = _load(p)
        d = data["profiles"]["defaults"]
        for k in KEYS:
            d.pop(k, None)
        _save(p, data)
        done.append(p)
    return done
