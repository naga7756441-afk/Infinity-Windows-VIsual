"""Анимации закрытия окон: взрыв, испарение, торнадо, матрица.

Windows не показывает окно после закрытия, поэтому Infinity раз в секунду делает снимок активного окна
(и сразу, когда окно становится активным). Когда окно закрывается, этот снимок «разлетается»
в прозрачном окне поверх экрана. Окно эффекта не мешает кликам."""
import math
import random
import time

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPixmap, QRadialGradient
from PySide6.QtWidgets import QWidget

from core import win32
from core.sysanim import WINEVENTPROC

EFFECTS = ["explode", "evaporate", "tornado", "matrix"]


def effect_names(T):
    return [("explode", T("Взрыв", "Explosion")), ("evaporate", T("Испарение", "Evaporate")),
            ("tornado", T("Торнадо", "Tornado")), ("matrix", T("Матрица", "Matrix")),
            ("random", T("Случайная", "Random"))]


class FxWindow(QWidget):
    """Прозрачное окно поверх экрана, в котором проигрывается эффект."""

    def __init__(self, pixmap, rect_logical, effect, speed=1.0):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint
                         | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.effect = effect
        self.duration = {"explode": 0.9, "evaporate": 1.1, "tornado": 1.2, "matrix": 1.4}[effect] / max(0.3, speed)
        pad = 260 if effect in ("explode", "tornado") else 120
        x, y, w, h = rect_logical
        self.win = QRectF(pad, pad, w, h)
        self.setGeometry(int(x - pad), int(y - pad), int(w + pad * 2), int(h + pad * 2))
        self.pm = pixmap.scaled(int(w), int(h), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        self.t0 = time.monotonic()
        self._prepare()
        self.timer = QTimer(self, interval=16, timeout=self._tick)
        self.timer.start()
        self.show()

    # ---------------------------------------------------- подготовка частиц
    def _prepare(self):
        w, h = self.win.width(), self.win.height()
        rnd = random.Random()
        if self.effect == "explode":
            cols, rows = 14, max(6, int(14 * h / max(w, 1)))
        elif self.effect == "tornado":
            cols, rows = 18, max(8, int(18 * h / max(w, 1)))
        elif self.effect == "evaporate":
            size = max(10, int(math.sqrt(w * h / 1400)))
            cols, rows = max(1, int(w // size)), max(1, int(h // size))
        else:   # matrix
            cols, rows = max(1, int(w // 14)), 1
        self.cols, self.rows = cols, rows
        tw, th = w / cols, h / rows
        cx, cy = w / 2, h / 2
        self.parts = []
        for r in range(rows):
            for c in range(cols):
                x, y = c * tw, r * th
                p = {"sx": x, "sy": y, "w": tw, "h": th, "src": QRectF(x, y, tw, th)}
                if self.effect == "explode":
                    dx, dy = x + tw / 2 - cx, y + th / 2 - cy
                    d = math.hypot(dx, dy) or 1
                    sp = rnd.uniform(500, 1300)
                    p.update(vx=dx / d * sp + rnd.uniform(-200, 200), vy=dy / d * sp - rnd.uniform(100, 500),
                             rot=rnd.uniform(-720, 720))
                elif self.effect == "evaporate":
                    p.update(delay=(1 - (y / h)) * 0.35 + rnd.uniform(0, 0.25), drift=rnd.uniform(-30, 30),
                             rise=rnd.uniform(80, 200), phase=rnd.uniform(0, 6.28))
                elif self.effect == "tornado":
                    ang = math.atan2(y + th / 2 - h, x + tw / 2 - cx)
                    p.update(delay=rnd.uniform(0, 0.3) + (1 - y / h) * 0.15, ang=ang,
                             rad=math.hypot(x + tw / 2 - cx, y + th / 2 - h * 0.9) + 20, spin=rnd.uniform(5, 9))
                else:
                    p.update(speed=rnd.uniform(0.6, 1.4), delay=rnd.uniform(0, 0.35),
                             chars=[chr(rnd.choice([rnd.randint(0x30A0, 0x30FF), rnd.randint(48, 57)]))
                                    for _ in range(int(h // 16) + 8)])
                self.parts.append(p)

    def _tick(self):
        if time.monotonic() - self.t0 > self.duration:
            self.timer.stop()
            self.close()
            self.deleteLater()
            return
        self.update()

    # ---------------------------------------------------- рисование
    def paintEvent(self, _e):
        t = min(1.0, (time.monotonic() - self.t0) / self.duration)
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setRenderHint(QPainter.Antialiasing)
        getattr(self, "_" + self.effect)(p, t)

    def _explode(self, p, t):
        ox, oy = self.win.left(), self.win.top()
        if t < 0.25:   # вспышка
            g = QRadialGradient(QPointF(ox + self.win.width() / 2, oy + self.win.height() / 2),
                                max(self.win.width(), self.win.height()) * (0.4 + t * 2))
            g.setColorAt(0, QColor(255, 240, 200, int(200 * (1 - t / 0.25))))
            g.setColorAt(1, QColor(255, 120, 40, 0))
            p.fillRect(self.rect(), g)
        tt = t * self.duration
        for q in self.parts:
            x = ox + q["sx"] + q["vx"] * tt
            y = oy + q["sy"] + q["vy"] * tt + 900 * tt * tt          # гравитация
            p.save()
            p.setOpacity(max(0.0, 1 - max(0.0, t - 0.35) / 0.65))
            p.translate(x + q["w"] / 2, y + q["h"] / 2)
            p.rotate(q["rot"] * t)
            sc = 1 - 0.4 * t
            p.scale(sc, sc)
            p.drawPixmap(QRectF(-q["w"] / 2, -q["h"] / 2, q["w"], q["h"]), self.pm, q["src"])
            p.restore()

    def _evaporate(self, p, t):
        ox, oy = self.win.left(), self.win.top()
        for q in self.parts:
            k = max(0.0, min(1.0, (t - q["delay"]) / 0.55))
            if k >= 1:
                continue
            e = k * k
            x = ox + q["sx"] + q["drift"] * e + math.sin(q["phase"] + k * 8) * 6 * k
            y = oy + q["sy"] - q["rise"] * e
            sc = 1 + 0.6 * k
            p.setOpacity(1 - k)
            p.drawPixmap(QRectF(x - q["w"] * (sc - 1) / 2, y - q["h"] * (sc - 1) / 2, q["w"] * sc, q["h"] * sc),
                         self.pm, q["src"])
            if k > 0.2:   # дымка
                p.setOpacity((1 - k) * 0.25)
                p.setBrush(QColor(255, 255, 255))
                p.setPen(Qt.NoPen)
                p.drawEllipse(QPointF(x + q["w"] / 2, y), q["w"] * k, q["w"] * k)

    def _tornado(self, p, t):
        ox, oy = self.win.left(), self.win.top()
        w, h = self.win.width(), self.win.height()
        cx, base = ox + w / 2, oy + h * 0.9
        for q in self.parts:
            k = max(0.0, min(1.0, (t - q["delay"]) / 0.7))
            if k <= 0:
                p.setOpacity(1)
                p.drawPixmap(QRectF(ox + q["sx"], oy + q["sy"], q["w"], q["h"]), self.pm, q["src"])
                continue
            if k >= 1:
                continue
            e = k * k
            ang = q["ang"] + q["spin"] * e * 2.2
            height = e * (h * 0.9 + 180)                      # поднимается вверх по воронке
            rad = q["rad"] * (1 - e) * 0.55 + (14 + height * 0.35)   # воронка шире кверху
            x = cx + math.cos(ang) * rad
            y = base - height + math.sin(ang) * rad * 0.18
            sc = max(0.08, 1 - k * 0.9)
            p.save()
            p.setOpacity(1 - k * 0.85)
            p.translate(x, y)
            p.rotate(math.degrees(ang) * 0.5)
            p.scale(sc, sc)
            p.drawPixmap(QRectF(-q["w"] / 2, -q["h"] / 2, q["w"], q["h"]), self.pm, q["src"])
            p.restore()

    def _matrix(self, p, t):
        ox, oy = self.win.left(), self.win.top()
        w, h = self.win.width(), self.win.height()
        cw = w / self.cols
        f = QFont("Consolas", 12)
        f.setBold(True)
        p.setFont(f)
        for i, q in enumerate(self.parts):
            k = max(0.0, (t - q["delay"]) / 0.65) * q["speed"]
            front = min(h, k * h)                  # линия, выше которой окно уже «рассыпалось»
            x = ox + i * cw
            if front < h:   # нижняя часть столбца — ещё окно
                p.setOpacity(1)
                p.drawPixmap(QRectF(x, oy + front, cw + 0.5, h - front), self.pm,
                             QRectF(i * cw, front, cw + 0.5, h - front))
            # зелёные символы падают над линией
            n = len(q["chars"])
            for j in range(n):
                cy = front - j * 16
                if cy < -16 or cy > h + 16:
                    continue
                fade = max(0.0, 1 - j / 14) * max(0.0, 1 - max(0.0, t - 0.75) / 0.25)
                if fade <= 0:
                    continue
                p.setOpacity(fade)
                p.setPen(QColor(200, 255, 200) if j == 0 else QColor(40, 230, 90))
                p.drawText(QPointF(x + 1, oy + cy), q["chars"][(j + int(t * 30)) % n])


class CloseFx(QObject):
    """Следит за окнами и проигрывает эффект, когда окно закрывается."""

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.snaps = {}          # hwnd -> (QPixmap, rect физический, время)
        self.hooks = []
        self._proc = WINEVENTPROC(self._on_event)
        self._timer = QTimer(self, interval=1000, timeout=self._snap_foreground)
        self._played = {}
        self.windows = []

    def apply(self):
        on = self.cfg["close_fx"].get("enabled")
        for h in self.hooks:
            win32.user32.UnhookWinEvent(h)
        self.hooks = []
        if on:
            for lo, hi in ((0x0003, 0x0003), (0x8001, 0x8001), (0x8003, 0x8003)):   # FOREGROUND, DESTROY, HIDE
                h = win32.user32.SetWinEventHook(lo, hi, None, self._proc, 0, 0, 0x0002)
                if h:
                    self.hooks.append(h)
            self._timer.start()
        else:
            self._timer.stop()
            self.snaps.clear()

    def shutdown(self):
        for h in self.hooks:
            win32.user32.UnhookWinEvent(h)
        self.hooks = []
        self._timer.stop()

    def _snap(self, hwnd, force=False):
        try:
            if (not force and not win32.is_app_window(hwnd)) or win32.is_minimized(hwnd):
                return
            rect = win32.window_rect(hwnd)
            cap = win32.capture_window(hwnd)
            if not cap or not rect:
                return
            w, h, data = cap
            img = QImage(data, w, h, w * 4, QImage.Format_RGB32)
            if w > 1400:
                img = img.scaledToWidth(1400, Qt.SmoothTransformation)
            outer = win32.window_outer_rect(hwnd) or rect
            # снимок PrintWindow — по внешней рамке; обрежем до видимой части окна
            sx = (rect[0] - outer[0]) * img.width() / max(1, outer[2])
            sy = (rect[1] - outer[1]) * img.height() / max(1, outer[3])
            sw = rect[2] * img.width() / max(1, outer[2])
            sh = rect[3] * img.height() / max(1, outer[3])
            pm = QPixmap.fromImage(img.copy(int(sx), int(sy), int(sw), int(sh)))
            self.snaps[hwnd] = (pm, rect, time.monotonic())
            if len(self.snaps) > 40:
                oldest = min(self.snaps, key=lambda k: self.snaps[k][2])
                self.snaps.pop(oldest, None)
        except Exception:
            pass

    def _snap_foreground(self):
        h = win32.foreground_window()
        if h:
            self._snap(h)

    def _on_event(self, _hook, event, hwnd, id_obj, id_child, _thr, _t):
        if id_obj != 0 or id_child != 0 or not hwnd:
            return
        if event == 0x0003:
            QTimer.singleShot(150, lambda: self._snap(hwnd))
        elif hwnd in self.snaps:
            snap = self.snaps.pop(hwnd)
            QTimer.singleShot(0, lambda: self._play(snap))

    def _play(self, snap):
        pm, rect, ts = snap
        if time.monotonic() - ts > 30:
            return
        effect = self.cfg["close_fx"].get("effect", "explode")
        if effect == "random" or effect not in EFFECTS:
            effect = random.choice(EFFECTS)
        cx, cy = rect[0] + rect[2] / 2, rect[1] + rect[3] / 2
        scr = None
        for s in QGuiApplication.screens():
            g = s.geometry()
            d = s.devicePixelRatio()
            if g.x() * d <= cx < (g.x() + g.width()) * d and g.y() * d <= cy < (g.y() + g.height()) * d:
                scr = s
                break
        dpr = scr.devicePixelRatio() if scr else 1.0
        logical = (rect[0] / dpr, rect[1] / dpr, rect[2] / dpr, rect[3] / dpr)
        w = FxWindow(pm, logical, effect, float(self.cfg["close_fx"].get("speed", 1.0)))
        self.windows.append(w)
        w.destroyed.connect(lambda *_: self.windows.remove(w) if w in self.windows else None)

    def preview(self, effect=None):
        """Показать эффект на окне настроек (кнопка «Посмотреть»)."""
        h = win32.foreground_window()
        self._snap(h, force=True)
        if h in self.snaps:
            pm, rect, _ = self.snaps[h]
            saved = self.cfg["close_fx"].get("effect")
            if effect:
                self.cfg.data["close_fx"]["effect"] = effect
            self.snaps.pop(h, None)
            self._play((pm, rect, time.monotonic()))
            self.cfg.data["close_fx"]["effect"] = saved
