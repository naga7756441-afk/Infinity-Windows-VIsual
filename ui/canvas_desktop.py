"""Infinity Desktop — рабочий стол как бесконечное пространство.

Все окна лежат на огромном «холсте». Экран — это окошко камеры на этот холст.
• Обзор (Ctrl+Alt+Z): видно всё пространство с «живыми» окнами (миниатюры DWM, обновляются в реальном
  времени). Колесо — приблизить/отдалить, перетаскивание пустого места — двигаться, перетаскивание окна —
  переставить его, двойной клик по окну — перелететь к нему, Esc — вернуться туда, где сейчас камера.
• Ctrl+Alt+стрелки — переехать на соседний «экран» пространства.
• Если открыть окно, которое сейчас за пределами экрана (например, с панели задач), камера сама к нему
  переедет."""
import ctypes
import math
import time
from ctypes import wintypes as wt

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QGuiApplication, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from core import win32
from core.i18n import T
from core.sysanim import DWM_THUMBNAIL_PROPERTIES, WINEVENTPROC

dwm = win32.dwmapi
LIMIT = 28000            # Windows не любит окна дальше ±32000 пикселей


def _ease(t):
    return 1 - (1 - t) ** 3


class CanvasModel(QObject):
    """Положение камеры (смещение экрана в пространстве) и перемещение настоящих окон."""
    moved = Signal()

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        off = cfg["canvas"].get("offset", [0, 0])
        self.off = [int(off[0]), int(off[1])]
        self._anim = None
        self._timer = QTimer(self, interval=15, timeout=self._step)
        self._hook = None
        self._proc = WINEVENTPROC(self._on_foreground)

    def windows(self):
        """[(hwnd, title, (x, y, w, h)) ] — окна, которые живут в пространстве (без развёрнутых и свёрнутых)."""
        out = []
        for h, title, _exe in win32.list_app_windows(exclude_pids=()):
            if win32.window_pid(h) == __import__("os").getpid():
                continue
            if win32.is_minimized(h) or win32.is_maximized(h):
                continue
            r = win32.window_outer_rect(h)
            if r:
                out.append((h, title, r))
        return out

    def save(self):
        self.cfg.data["canvas"]["offset"] = list(self.off)
        self.cfg.save()

    def shift(self, dx, dy, windows=None):
        """Сдвинуть камеру на (dx, dy): все окна едут в обратную сторону."""
        dx = max(-LIMIT - self.off[0], min(LIMIT - self.off[0], dx))
        dy = max(-LIMIT - self.off[1], min(LIMIT - self.off[1], dy))
        if not dx and not dy:
            return
        wins = windows if windows is not None else self.windows()
        win32.move_windows([(h, r[0] - dx, r[1] - dy) for h, _t, r in wins])
        self.off[0] += dx
        self.off[1] += dy

    def travel(self, dx, dy, duration=0.28):
        """Плавно переехать на (dx, dy) пикселей пространства."""
        if self._anim:
            return
        wins = self.windows()
        self._anim = {"wins": [(h, r[0], r[1]) for h, _t, r in wins], "dx": dx, "dy": dy, "t0": time.monotonic(),
                      "dur": duration, "start": list(self.off)}
        self._timer.start()

    def _step(self):
        a = self._anim
        if not a:
            self._timer.stop()
            return
        t = min(1.0, (time.monotonic() - a["t0"]) / a["dur"])
        k = _ease(t)
        cx, cy = a["dx"] * k, a["dy"] * k
        win32.move_windows([(h, x - cx, y - cy) for h, x, y in a["wins"]])
        if t >= 1.0:
            self.off = [a["start"][0] + a["dx"], a["start"][1] + a["dy"]]
            self._anim = None
            self._timer.stop()
            self.save()
            self.moved.emit()

    def travel_screen(self, kx, ky):
        """Ctrl+Alt+стрелка: переехать на ширину/высоту экрана."""
        mon = next((m for m in win32.monitors() if m["primary"]), None)
        if mon:
            self.travel(kx * mon["w"], ky * mon["h"])

    def gather(self):
        """Вернуть все окна на «домашний» экран (смещение 0, 0)."""
        if self.off != [0, 0]:
            self.shift(-self.off[0], -self.off[1])
            self.save()
            self.moved.emit()

    # ---------------------------------------------------- камера следует за активным окном
    def set_follow(self, on):
        if on and not self._hook:
            self._hook = win32.user32.SetWinEventHook(0x0003, 0x0003, None, self._proc, 0, 0, 0x0002)
        elif not on and self._hook:
            win32.user32.UnhookWinEvent(self._hook)
            self._hook = None

    def _on_foreground(self, _h, _ev, hwnd, id_obj, _child, _thr, _t):
        if id_obj == 0 and hwnd:
            QTimer.singleShot(60, lambda: self._ensure_visible(hwnd))

    def _ensure_visible(self, hwnd):
        if self._anim or not win32.is_app_window(hwnd) or win32.is_maximized(hwnd):
            return
        r = win32.window_outer_rect(hwnd)
        if not r:
            return
        cx, cy = r[0] + r[2] / 2, r[1] + r[3] / 2
        mons = win32.monitors()
        if any(m["x"] <= cx <= m["x"] + m["w"] and m["y"] <= cy <= m["y"] + m["h"] for m in mons):
            return
        mon = next((m for m in mons if m["primary"]), mons[0])
        self.travel(int(cx - (mon["x"] + mon["w"] / 2)), int(cy - (mon["y"] + mon["h"] / 2)))


class CanvasOverview(QWidget):
    """Обзор пространства во весь экран."""

    def __init__(self, model):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setMouseTracking(True)
        self.model = model
        self.items = []          # dict: hwnd, title, x, y, w, h (в пространстве), thumb
        self.cam = [0.0, 0.0]
        self.zoom = 1.0
        self._drag = None
        self._fly = None
        self._timer = QTimer(self, interval=15, timeout=self._fly_step)
        self.mon = None
        self.dpr = 1.0
        self.hover = None

    # ------------------------------------------------------------ открыть / закрыть
    def open(self):
        if self.isVisible():
            self.close_to_camera()
            return
        pos = QCursor.pos()
        scr = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
        self.dpr = scr.devicePixelRatio()
        g = scr.geometry()
        mons = win32.monitors()
        px, py = pos.x() * self.dpr, pos.y() * self.dpr
        self.mon = next((m for m in mons if m["x"] <= px < m["x"] + m["w"] and m["y"] <= py < m["y"] + m["h"]),
                        next((m for m in mons if m["primary"]), mons[0]))
        off = self.model.off
        self.items = []
        for h, title, r in self.model.windows():
            self.items.append({"hwnd": h, "title": title, "x": r[0] + off[0], "y": r[1] + off[1],
                               "w": r[2], "h": r[3], "thumb": None})
        self.cam = [off[0] + self.mon["x"] + self.mon["w"] / 2, off[1] + self.mon["y"] + self.mon["h"] / 2]
        self.zoom = 1.0
        self.setGeometry(g)
        self.show()
        self.raise_()
        self.activateWindow()
        win32.activate_window(int(self.winId()))
        hwnd = int(self.winId())
        for it in self.items:
            th = wt.HANDLE()
            if dwm.DwmRegisterThumbnail(hwnd, it["hwnd"], ctypes.byref(th)) == 0:
                it["thumb"] = th
        self._update_thumbs()
        # плавно отдаляемся, чтобы было видно всё пространство
        self._fly_to(self.cam[0], self.cam[1], self._fit_zoom(), 0.35)

    def _fit_zoom(self):
        if not self.items:
            return 0.5
        xs = [it["x"] for it in self.items] + [self.cam[0] - self.mon["w"] / 2]
        ys = [it["y"] for it in self.items] + [self.cam[1] - self.mon["h"] / 2]
        xe = [it["x"] + it["w"] for it in self.items] + [self.cam[0] + self.mon["w"] / 2]
        ye = [it["y"] + it["h"] for it in self.items] + [self.cam[1] + self.mon["h"] / 2]
        span_x = max(xe) - min(xs) + 400
        span_y = max(ye) - min(ys) + 400
        return max(0.08, min(0.6, self.mon["w"] / span_x, self.mon["h"] / span_y))

    def _cleanup(self):
        for it in self.items:
            if it["thumb"]:
                dwm.DwmUnregisterThumbnail(it["thumb"])
                it["thumb"] = None
        self.hide()

    def _apply_and_close(self, activate=None):
        """Камера встала — двигаем настоящие окна так, как они лежат в пространстве."""
        new_off = [int(self.cam[0] - self.mon["x"] - self.mon["w"] / 2),
                   int(self.cam[1] - self.mon["y"] - self.mon["h"] / 2)]
        new_off = [max(-LIMIT, min(LIMIT, new_off[0])), max(-LIMIT, min(LIMIT, new_off[1]))]
        self._cleanup()
        win32.move_windows([(it["hwnd"], it["x"] - new_off[0], it["y"] - new_off[1]) for it in self.items])
        self.model.off = new_off
        self.model.save()
        self.model.moved.emit()
        if activate:
            QTimer.singleShot(60, lambda: win32.activate_window(activate))

    def close_to_camera(self):
        self._fly_to(self.cam[0], self.cam[1], 1.0, 0.3, on_done=self._apply_and_close)

    def go_to(self, it):
        cx, cy = it["x"] + it["w"] / 2, it["y"] + it["h"] / 2
        self._fly_to(cx, cy, 1.0, 0.4, on_done=lambda: self._apply_and_close(it["hwnd"]))

    # ------------------------------------------------------------ преобразования
    def to_screen(self, x, y):
        """Пространство -> пиксели окна обзора (физические)."""
        return ((x - self.cam[0]) * self.zoom + self.mon["w"] / 2,
                (y - self.cam[1]) * self.zoom + self.mon["h"] / 2)

    def to_canvas(self, sx, sy):
        return ((sx - self.mon["w"] / 2) / self.zoom + self.cam[0],
                (sy - self.mon["h"] / 2) / self.zoom + self.cam[1])

    def _phys(self, e):
        p = e.position()
        return p.x() * self.dpr, p.y() * self.dpr

    def _item_at(self, sx, sy):
        cx, cy = self.to_canvas(sx, sy)
        for it in reversed(self.items):
            if it["x"] <= cx <= it["x"] + it["w"] and it["y"] <= cy <= it["y"] + it["h"]:
                return it
        return None

    def _update_thumbs(self):
        for it in self.items:
            if not it["thumb"]:
                continue
            x1, y1 = self.to_screen(it["x"], it["y"])
            x2, y2 = self.to_screen(it["x"] + it["w"], it["y"] + it["h"])
            p = DWM_THUMBNAIL_PROPERTIES()
            p.dwFlags = 0x1 | 0x4 | 0x8
            p.rcDestination = wt.RECT(int(x1), int(y1), int(x2), int(y2))
            p.opacity = 255
            p.fVisible = True
            dwm.DwmUpdateThumbnailProperties(it["thumb"], ctypes.byref(p))
        self.update()

    # ------------------------------------------------------------ полёт камеры
    def _fly_to(self, x, y, zoom, dur, on_done=None):
        self._fly = {"from": (self.cam[0], self.cam[1], self.zoom), "to": (x, y, zoom), "t0": time.monotonic(),
                     "dur": dur, "done": on_done}
        self._timer.start()

    def _fly_step(self):
        f = self._fly
        if not f:
            self._timer.stop()
            return
        t = min(1.0, (time.monotonic() - f["t0"]) / f["dur"])
        k = _ease(t)
        (x0, y0, z0), (x1, y1, z1) = f["from"], f["to"]
        self.cam = [x0 + (x1 - x0) * k, y0 + (y1 - y0) * k]
        self.zoom = math.exp(math.log(z0) + (math.log(z1) - math.log(z0)) * k)
        self._update_thumbs()
        if t >= 1.0:
            self._fly = None
            self._timer.stop()
            if f["done"]:
                f["done"]()

    # ------------------------------------------------------------ мышь и клавиши
    def wheelEvent(self, e):
        if self._fly:
            return
        sx, sy = self._phys(e)
        before = self.to_canvas(sx, sy)
        k = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
        self.zoom = max(0.04, min(1.5, self.zoom * k))
        after = self.to_canvas(sx, sy)
        self.cam[0] += before[0] - after[0]
        self.cam[1] += before[1] - after[1]
        self._update_thumbs()

    def mousePressEvent(self, e):
        if self._fly:
            return
        sx, sy = self._phys(e)
        it = self._item_at(sx, sy) if e.button() == Qt.LeftButton else None
        self._drag = {"item": it, "sx": sx, "sy": sy, "cam": list(self.cam),
                      "pos": (it["x"], it["y"]) if it else None, "moved": False}

    def mouseMoveEvent(self, e):
        sx, sy = self._phys(e)
        d = self._drag
        if not d:
            it = self._item_at(sx, sy)
            if it is not self.hover:
                self.hover = it
                self.setCursor(Qt.OpenHandCursor if it else Qt.ArrowCursor)
                self.update()
            return
        dx, dy = (sx - d["sx"]) / self.zoom, (sy - d["sy"]) / self.zoom
        if abs(sx - d["sx"]) + abs(sy - d["sy"]) > 4:
            d["moved"] = True
        if d["item"]:
            d["item"]["x"] = d["pos"][0] + dx
            d["item"]["y"] = d["pos"][1] + dy
            self.setCursor(Qt.ClosedHandCursor)
        else:
            self.cam = [d["cam"][0] - dx, d["cam"][1] - dy]
            self.setCursor(Qt.SizeAllCursor)
        self._update_thumbs()

    def mouseReleaseEvent(self, e):
        self._drag = None
        self.setCursor(Qt.OpenHandCursor if self.hover else Qt.ArrowCursor)

    def mouseDoubleClickEvent(self, e):
        sx, sy = self._phys(e)
        it = self._item_at(sx, sy)
        if it:
            self.go_to(it)
        else:
            cx, cy = self.to_canvas(sx, sy)
            self._fly_to(cx, cy, 1.0, 0.35, on_done=self._apply_and_close)

    def keyPressEvent(self, e):
        k = e.key()
        step = 300 / self.zoom
        if k == Qt.Key_Escape:
            self.close_to_camera()
        elif k in (Qt.Key_Left, Qt.Key_A):
            self._fly_to(self.cam[0] - step, self.cam[1], self.zoom, 0.18)
        elif k in (Qt.Key_Right, Qt.Key_D):
            self._fly_to(self.cam[0] + step, self.cam[1], self.zoom, 0.18)
        elif k in (Qt.Key_Up, Qt.Key_W):
            self._fly_to(self.cam[0], self.cam[1] - step, self.zoom, 0.18)
        elif k in (Qt.Key_Down, Qt.Key_S):
            self._fly_to(self.cam[0], self.cam[1] + step, self.zoom, 0.18)
        elif k in (Qt.Key_Plus, Qt.Key_Equal):
            self._fly_to(self.cam[0], self.cam[1], min(1.5, self.zoom * 1.3), 0.18)
        elif k == Qt.Key_Minus:
            self._fly_to(self.cam[0], self.cam[1], max(0.04, self.zoom / 1.3), 0.18)
        elif k == Qt.Key_Home:
            # домой: смещение 0,0
            self._fly_to(self.mon["x"] + self.mon["w"] / 2, self.mon["y"] + self.mon["h"] / 2, self.zoom, 0.35)

    # ------------------------------------------------------------ рисование
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        g = QRadialGradient(QPointF(w / 2, h / 2), max(w, h) * 0.8)
        g.setColorAt(0, QColor("#1a1a28"))
        g.setColorAt(1, QColor("#0b0b12"))
        p.fillRect(self.rect(), g)
        d = self.dpr
        # сетка точек, которая масштабируется вместе с пространством
        step = 200
        while step * self.zoom < 28:
            step *= 4
        x0, y0 = self.to_canvas(0, 0)
        x1, y1 = self.to_canvas(self.mon["w"], self.mon["h"])
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 34))
        gx = math.floor(x0 / step) * step
        r = max(1.0, 1.6 * min(1.0, self.zoom * 3))
        while gx <= x1:
            gy = math.floor(y0 / step) * step
            while gy <= y1:
                sx, sy = self.to_screen(gx, gy)
                p.drawEllipse(QPointF(sx / d, sy / d), r, r)
                gy += step
            gx += step
        # «домашний» экран и текущая камера
        home = self.to_screen(self.mon["x"], self.mon["y"]) + self.to_screen(self.mon["x"] + self.mon["w"],
                                                                             self.mon["y"] + self.mon["h"])
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(95, 248, 255, 70), 1.5, Qt.DashLine))
        p.drawRoundedRect(QRectF(home[0] / d, home[1] / d, (home[2] - home[0]) / d, (home[3] - home[1]) / d), 8, 8)
        p.setPen(QColor(95, 248, 255, 120))
        p.setFont(QFont("Segoe UI", 9))
        p.drawText(QPointF(home[0] / d + 6, home[1] / d - 6), T("Дом", "Home"))
        # подписи окон и подсветка
        p.setFont(QFont("Segoe UI", 10))
        for it in self.items:
            ax, ay = self.to_screen(it["x"], it["y"])
            bx, by = self.to_screen(it["x"] + it["w"], it["y"] + it["h"])
            rect = QRectF(ax / d, ay / d, (bx - ax) / d, (by - ay) / d)
            if it is self.hover:
                p.setPen(QPen(QColor("#8C7BFF"), 3))
                p.drawRoundedRect(rect.adjusted(-4, -4, 4, 4), 10, 10)
            p.setPen(QColor(230, 230, 245, 220))
            fm = p.fontMetrics()
            title = fm.elidedText(it["title"], Qt.ElideRight, int(max(60, rect.width())))
            p.drawText(QPointF(rect.left(), rect.bottom() + 18), title)
        # подсказка
        p.setPen(QColor(200, 200, 220, 170))
        p.setFont(QFont("Segoe UI", 9))
        p.drawText(QRectF(0, h - 34, w, 24), Qt.AlignCenter,
                   T("Колесо — приблизить/отдалить  ·  тянуть пустое место — двигаться  ·  тянуть окно — переставить"
                     "  ·  двойной клик — перелететь  ·  Home — домой  ·  Esc — остаться здесь",
                     "Wheel — zoom  ·  drag empty space — move  ·  drag a window — rearrange  ·  double-click — fly"
                     " there  ·  Home — home  ·  Esc — stay here"))
        p.setPen(QColor(140, 123, 255, 200))
        p.setFont(QFont("Segoe UI", 11, QFont.Bold))
        p.drawText(QPointF(24, 34), "Infinity Desktop")
        p.setPen(QColor(170, 170, 190, 160))
        p.setFont(QFont("Segoe UI", 9))
        p.drawText(QPointF(24, 54), f"{int(self.zoom * 100)}%   ·   x {int(self.cam[0])}  y {int(self.cam[1])}")
