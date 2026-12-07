"""Свой курсор из картинки или GIF.

Картинка превращается в настоящий курсор Windows (.cur), GIF — в анимированный (.ani).
Курсор прописывается в стандартной схеме курсоров (HKCU\\Control Panel\\Cursors), поэтому работает
во всех программах и даже без запущенной Infinity. «По умолчанию» возвращает исходные курсоры."""
import os
import struct
import time

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImage, QImageReader

from .config import MEDIA_DIR

ROLES = {   # ключ в реестре -> (русское, английское название)
    "Arrow": ("Обычный указатель", "Normal pointer"),
    "Hand": ("Рука (ссылка)", "Hand (link)"),
    "AppStarting": ("Работа в фоне", "Working in background"),
    "Wait": ("Занят", "Busy"),
    "IBeam": ("Текст", "Text"),
}
REG = r"Control Panel\Cursors"


def _frame_to_cur(img, size, hotspot):
    """QImage -> байты .cur (32-битный рисунок с прозрачностью)."""
    img = img.scaled(QSize(size, size), Qt.KeepAspectRatio, Qt.SmoothTransformation)
    canvas = QImage(size, size, QImage.Format_ARGB32)
    canvas.fill(Qt.transparent)
    from PySide6.QtGui import QPainter
    p = QPainter(canvas)
    p.drawImage(0 if hotspot == "topleft" else (size - img.width()) // 2,
                0 if hotspot == "topleft" else (size - img.height()) // 2, img)
    p.end()
    w = h = size
    hx, hy = (0, 0) if hotspot == "topleft" else (w // 2, h // 2)
    raw = bytes(canvas.constBits())[: canvas.sizeInBytes()]
    bpl = canvas.bytesPerLine()
    xor = bytearray()
    for y in range(h - 1, -1, -1):                       # строки снизу вверх
        xor += raw[y * bpl: y * bpl + w * 4]
    mask_row = ((w + 31) // 32) * 4
    and_mask = bytes(mask_row * h)                       # прозрачность берётся из альфа-канала
    bih = struct.pack("<IiiHHIIiiII", 40, w, h * 2, 1, 32, 0, len(xor) + len(and_mask), 0, 0, 0, 0)
    data = bih + bytes(xor) + and_mask
    header = struct.pack("<HHH", 0, 2, 1)
    entry = struct.pack("<BBBBHHII", w % 256, h % 256, 0, 0, hx, hy, len(data), 6 + 16)
    return header + entry + data


def _chunk(cid, payload):
    out = cid + struct.pack("<I", len(payload)) + payload
    return out + (b"\0" if len(payload) % 2 else b"")


def build(path, size=48, hotspot="topleft"):
    """Создаёт файл курсора из картинки/GIF и возвращает путь к нему."""
    reader = QImageReader(path)
    frames, delays = [], []
    while True:
        img = reader.read()
        if img.isNull():
            break
        frames.append(img)
        delays.append(max(20, reader.nextImageDelay() or 100))
        if not reader.supportsAnimation() or len(frames) >= 90:
            break
    if not frames:
        raise ValueError("не удалось открыть картинку")
    os.makedirs(MEDIA_DIR, exist_ok=True)
    stamp = int(time.time() * 1000)
    if len(frames) == 1:
        out = os.path.join(MEDIA_DIR, f"cursor_{stamp}.cur")
        with open(out, "wb") as f:
            f.write(_frame_to_cur(frames[0], size, hotspot))
        return out
    curs = [_frame_to_cur(fr, size, hotspot) for fr in frames]
    jiffies = [max(1, round(d / (1000 / 60))) for d in delays]
    anih = struct.pack("<9I", 36, len(curs), len(curs), 0, 0, 0, 0, jiffies[0], 1)    # AF_ICON
    fram = b"fram" + b"".join(_chunk(b"icon", c) for c in curs)
    body = b"ACON" + _chunk(b"anih", anih) + _chunk(b"rate", struct.pack(f"<{len(jiffies)}I", *jiffies)) \
        + _chunk(b"LIST", fram)
    out = os.path.join(MEDIA_DIR, f"cursor_{stamp}.ani")
    with open(out, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", len(body)) + body)
    return out


def _reload():
    import ctypes
    ctypes.windll.user32.SystemParametersInfoW(0x0057, 0, None, 0x3)     # SPI_SETCURSORS


def apply(cfg):
    """Применяет курсоры из настроек. Сохраняет исходные значения один раз."""
    import winreg
    c = cfg.data["cursor"]
    if c.get("original") is None:
        orig = {}
        for role in ROLES:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG) as k:
                    orig[role] = winreg.QueryValueEx(k, role)[0]
            except OSError:
                orig[role] = ""
        c["original"] = orig
    built = {}
    for role in ROLES:
        src = c["files"].get(role, "")
        if src and os.path.isfile(src):
            built[role] = build(src, int(c.get("size", 48)), c.get("hotspot", "topleft"))
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, REG, 0, winreg.KEY_SET_VALUE) as k:
        for role in ROLES:
            value = built.get(role, c["original"].get(role, ""))
            winreg.SetValueEx(k, role, 0, winreg.REG_EXPAND_SZ, value)
    cfg.save()
    _reload()
    # старые сгенерированные файлы больше не нужны
    keep = set(built.values())
    for f in os.listdir(MEDIA_DIR):
        p = os.path.join(MEDIA_DIR, f)
        if f.startswith("cursor_") and p not in keep:
            try:
                os.remove(p)
            except OSError:
                pass


def restore(cfg):
    import winreg
    c = cfg.data["cursor"]
    orig = c.get("original") or {}
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, REG, 0, winreg.KEY_SET_VALUE) as k:
        for role in ROLES:
            winreg.SetValueEx(k, role, 0, winreg.REG_EXPAND_SZ, orig.get(role, ""))
    c["files"] = {}
    c["original"] = None
    cfg.save()
    _reload()
