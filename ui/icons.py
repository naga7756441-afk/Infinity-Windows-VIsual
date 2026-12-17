"""Системные значки Windows (шрифт Segoe Fluent Icons / Segoe MDL2 Assets) вместо эмодзи."""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap

G = {
    "prev": "", "next": "", "play": "", "pause": "",
    "volume": "", "pin": "", "unpin": "", "settings": "",
    "add": "", "folder": "", "note": "", "close": "",
    "minimize": "", "color": "", "monitor": "", "refresh": "",
    "video": "", "delete": "", "search": "", "power": "",
    "lock": "", "sleep": "", "restart": "", "user": "",
    "explorer": "", "apps": "", "keyboard": "", "music": "",
    "terminal": "\uE756", "chart": "\uE9D2", "down": "\uE70D", "download": "\uE896", "github": "\uE774",
    "windows": "", "open": "", "check": "", "warning": "",
}


def glyph_font(px):
    f = QFont()
    f.setFamilies(["Segoe Fluent Icons", "Segoe MDL2 Assets"])
    f.setPixelSize(px)
    return f


def icon(name, color="#ECECF4", size=32):
    """QIcon из системного значка. Размер — в пикселях картинки (рисуется с запасом для чёткости)."""
    ch = G.get(name, name if len(name) == 1 else "\uE946")
    pm = QPixmap(size * 2, size * 2)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    p.setFont(glyph_font(int(size * 2 * 0.72)))
    p.setPen(QColor(color))
    p.drawText(QRectF(0, 0, size * 2, size * 2), Qt.AlignCenter, ch)
    p.end()
    pm.setDevicePixelRatio(2)
    return QIcon(pm)


def set_icon(btn, name, size=16, color="#ECECF4"):
    from PySide6.QtCore import QSize
    btn.setIcon(icon(name, color, size))
    btn.setIconSize(QSize(size, size))
