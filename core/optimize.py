"""Оптимизация: временные файлы, корзина, план питания, игровой режим, анимации, автозагрузка."""
import ctypes
import os
import re
import shutil
import subprocess
from ctypes import wintypes as wt

import winreg

from . import win32

NO_WINDOW = 0x08000000
HKCU, HKLM = winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE


# ---------------------------------------------------------------- временные файлы
def temp_dirs():
    out = [os.environ.get("TEMP", "")]
    win = os.environ.get("WINDIR", r"C:\Windows")
    out.append(os.path.join(win, "Temp"))
    return [d for d in dict.fromkeys(out) if d and os.path.isdir(d)]


def folder_size(path):
    total = 0
    for root, _dirs, files in os.walk(path, onerror=lambda e: None):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def clean_temp():
    """Удаляет то, что можно (занятые файлы пропускаются). Возвращает (байт освобождено, файлов)."""
    freed, count = 0, 0
    for d in temp_dirs():
        for name in os.listdir(d):
            if name.startswith("_MEI") or name.lower().startswith("onefile_"):
                continue        # временные папки работающих .exe (PyInstaller / Nuitka) — не трогаем
            p = os.path.join(d, name)
            try:
                size = folder_size(p) if os.path.isdir(p) else os.path.getsize(p)
                if os.path.isdir(p) and not os.path.islink(p):
                    shutil.rmtree(p)
                else:
                    os.remove(p)
                freed += size
                count += 1
            except OSError:
                continue
    return freed, count


# ---------------------------------------------------------------- корзина
class SHQUERYRBINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("i64Size", ctypes.c_longlong), ("i64NumItems", ctypes.c_longlong)]


_sh = ctypes.WinDLL("shell32")


def recycle_bin_info():
    info = SHQUERYRBINFO(ctypes.sizeof(SHQUERYRBINFO), 0, 0)
    if _sh.SHQueryRecycleBinW(None, ctypes.byref(info)) == 0:
        return info.i64Size, info.i64NumItems
    return 0, 0


def empty_recycle_bin():
    _sh.SHEmptyRecycleBinW(None, None, 0x1 | 0x2 | 0x4)


# ---------------------------------------------------------------- план питания
def power_plans():
    try:
        out = subprocess.run(["powercfg", "/list"], capture_output=True, creationflags=NO_WINDOW,
                             timeout=6).stdout.decode("oem", "ignore")
    except Exception:
        return []
    plans = []
    for line in out.splitlines():
        m = re.search(r"([0-9a-fA-F-]{36})\s+\((.+?)\)(\s*\*)?", line)
        if m:
            plans.append({"guid": m.group(1), "name": m.group(2), "active": bool(m.group(3))})
    return plans


def set_power_plan(guid):
    subprocess.run(["powercfg", "/setactive", guid], creationflags=NO_WINDOW, timeout=6)


def add_ultimate_plan():
    r = subprocess.run(["powercfg", "-duplicatescheme", "e9a42b02-d5df-448d-aa00-03f14749eb61"],
                       capture_output=True, creationflags=NO_WINDOW, timeout=8)
    return r.returncode == 0


# ---------------------------------------------------------------- игровой режим и визуальные эффекты
def get_game_mode():
    return win32.reg_get(r"Software\Microsoft\GameBar", "AutoGameModeEnabled", 1) != 0


def set_game_mode(on):
    win32.reg_set(r"Software\Microsoft\GameBar", "AutoGameModeEnabled", int(on))
    win32.reg_set(r"Software\Microsoft\GameBar", "AllowAutoGameMode", int(on))


def get_client_animations():
    v = wt.BOOL()
    win32.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(v), 0)
    return bool(v.value)


def set_client_animations(on):
    win32.user32.SystemParametersInfoW(0x1043, 0, ctypes.c_void_p(1 if on else 0), 0x2)


# ---------------------------------------------------------------- автозагрузка
RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"


def _approved(root, sub, name):
    try:
        with winreg.OpenKey(root, f"{APPROVED}\\{sub}") as k:
            data = winreg.QueryValueEx(k, name)[0]
            return not (data and data[0] & 1)          # 02/06 = включено, 03/07 = выключено
    except OSError:
        return True


def startup_items():
    items = []
    for root, scope in ((HKCU, "user"), (HKLM, "machine")):
        try:
            with winreg.OpenKey(root, RUN) as k:
                i = 0
                while True:
                    try:
                        name, cmd, _t = winreg.EnumValue(k, i)
                    except OSError:
                        break
                    i += 1
                    items.append({"name": name, "cmd": str(cmd), "scope": scope, "kind": "Run",
                                  "enabled": _approved(root, "Run", name), "editable": scope == "user"})
        except OSError:
            pass
    folder = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup")
    if os.path.isdir(folder):
        for f in os.listdir(folder):
            if f.lower() == "desktop.ini":
                continue
            items.append({"name": f, "cmd": os.path.join(folder, f), "scope": "user", "kind": "StartupFolder",
                          "enabled": _approved(HKCU, "StartupFolder", f), "editable": True})
    return items


def set_startup_enabled(item, on):
    data = bytes([2 if on else 3]) + bytes(11)
    with winreg.CreateKeyEx(HKCU, f"{APPROVED}\\{item['kind']}", 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, item["name"], 0, winreg.REG_BINARY, data)


# ---------------------------------------------------------------- о системе
def windows_info():
    key = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
    out = {}
    try:
        with winreg.OpenKey(HKLM, key) as k:
            for name in ("ProductName", "DisplayVersion", "CurrentBuild", "UBR", "EditionID"):
                try:
                    out[name] = winreg.QueryValueEx(k, name)[0]
                except OSError:
                    pass
    except OSError:
        pass
    try:
        if int(out.get("CurrentBuild", 0)) >= 22000 and "Windows 10" in out.get("ProductName", ""):
            out["ProductName"] = out["ProductName"].replace("Windows 10", "Windows 11")
    except ValueError:
        pass
    return out


def gpu_names():
    names = []
    base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    try:
        with winreg.OpenKey(HKLM, base) as k:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(k, i)
                except OSError:
                    break
                i += 1
                try:
                    with winreg.OpenKey(k, sub) as s:
                        n = winreg.QueryValueEx(s, "DriverDesc")[0]
                        if n not in names:
                            names.append(n)
                except OSError:
                    continue
    except OSError:
        pass
    return names
