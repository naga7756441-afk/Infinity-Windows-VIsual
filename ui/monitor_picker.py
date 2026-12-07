"""Схема мониторов (как в «Параметры → Дисплей»): клик по монитору выбирает его."""
from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from core.i18n import T
from .icons import G, glyph_font
from .wallpaper import cover_source, first_frame, kind_of

ACCENT = QColor("#7F8CFF")


class MonitorPicker(QWidget):
    selected = Signal(str)     # "ALL" или имя монитора

    def __init__(self):
        super().__init__()
        self.mons = []
        self.sel = "ALL"
        self.thumbs = {}       # имя -> QImage | "video" | None
        self._rects = {}
        self.setMinimumHeight(200)
        self.setCursor(Qt.PointingHandCursor)

    def set_monitors(self, mons):
        self.mons = mons
        self.update()

    def set_thumb(self, name, path):
        if not path:
            self.thumbs.pop(name, None)
        elif kind_of(path) == "video":
            self.thumbs[name] = "video"
        else:
            self.thumbs[name] = first_frame(path)
        self.update()

    def select(self, name):
        self.sel = name
        self.update()
        self.selected.emit(name)

    def mousePressEvent(self, e):
        for name, r in self._rects.items():
            if r.contains(e.position()):
                self.select(name)
                return

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        self._rects = {}
        if not self.mons:
            p.setPen(QColor("#8e8ea6"))
            p.drawText(self.rect(), Qt.AlignCenter, T("Мониторы не найдены", "No monitors found"))
            return
        minx = min(m["x"] for m in self.mons)
        miny = min(m["y"] for m in self.mons)
        maxx = max(m["x"] + m["w"] for m in self.mons)
        maxy = max(m["y"] + m["h"] for m in self.mons)
        pad = 14
        sc = min((self.width() - pad * 2) / (maxx - minx), (self.height() - pad * 2) / (maxy - miny))
        ox = (self.width() - (maxx - minx) * sc) / 2
        oy = (self.height() - (maxy - miny) * sc) / 2

        for m in self.mons:
            r = QRectF(ox + (m["x"] - minx) * sc + 4, oy + (m["y"] - miny) * sc + 4,
                       m["w"] * sc - 8, m["h"] * sc - 8)
            self._rects[m["name"]] = r
            path = QPainterPath()
            path.addRoundedRect(r, 8, 8)
            p.fillPath(path, QColor("#0e0e14"))

            thumb = self.thumbs.get(m["name"], self.thumbs.get("ALL"))
            p.save()
            p.setClipPath(path)
            if thumb == "video":
                p.fillPath(path, QColor("#1f1a3a"))
                p.setPen(QColor("#c9c0ff"))
                p.setFont(glyph_font(22))
                p.drawText(r.adjusted(0, -40, 0, 0), Qt.AlignCenter, G["video"])
            elif thumb is not None and not thumb.isNull():
                p.drawImage(r, thumb, cover_source(thumb.width(), thumb.height(), r.width(), r.height()))
                p.fillRect(r, QColor(0, 0, 0, 60))
            p.restore()

            active = self.sel == "ALL" or self.sel == m["name"]
            p.setPen(QPen(ACCENT if active else QColor("#3a3a4e"), 3 if active else 1.5))
            p.drawPath(path)

            # номер монитора
            c = QRectF(r.center().x() - 18, r.center().y() - 18, 36, 36)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(ACCENT if active else QColor(40, 40, 56)))
            p.drawEllipse(c)
            f = QFont("Segoe UI", 13)
            f.setBold(True)
            p.setFont(f)
            p.setPen(QColor("#0f0f16" if active else "#ECECF4"))
            p.drawText(c, Qt.AlignCenter, str(m["num"]))
            # разрешение
            f.setPointSize(8)
            f.setBold(False)
            p.setFont(f)
            p.setPen(QColor("#d0d0e0"))
            label = f'{m["w"]}×{m["h"]}' + (T("  · основной", "  · main") if m["primary"] else "")
            p.drawText(r.adjusted(6, 0, -6, -5), Qt.AlignBottom | Qt.AlignHCenter, label)
