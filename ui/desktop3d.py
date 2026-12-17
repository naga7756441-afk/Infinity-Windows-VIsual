"""3D-режим рабочего стола: открытые окна — панели в 3D-комнате (Qt Quick 3D).

WASD — ходить, правая кнопка — смотреть, R/F — вверх/вниз, Shift — быстрее,
левая кнопка — двигать окно, колесо — ближе/дальше, двойной клик или E — открыть окно,
Tab — цвета и свет, Esc — выйти."""
import math
import os

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QImage, QPainter, QPen
from PySide6.QtQml import QQmlImageProviderBase
from PySide6.QtQuick import QQuickImageProvider, QQuickView

from core import win32
from core.i18n import T
from core.log import log
from core.paths import asset


class WindowImages(QQuickImageProvider):
    def __init__(self):
        super().__init__(QQmlImageProviderBase.ImageType.Image)

    def requestImage(self, id_, size, requested):
        key = id_.split("?")[0]
        if key == "grid":
            img = QImage(256, 256, QImage.Format_RGB32)
            img.fill(QColor(255, 255, 255))
            p = QPainter(img)
            p.setPen(QPen(QColor(150, 150, 170), 3))
            p.drawRect(0, 0, 255, 255)
            p.end()
            return img
        try:
            cap = win32.capture_window(int(key))
        except Exception:
            cap = None
        if not cap:
            img = QImage(320, 200, QImage.Format_RGB32)
            img.fill(QColor(30, 30, 40))
            return img
        w, h, data = cap
        img = QImage(data, w, h, w * 4, QImage.Format_RGB32).copy()
        if w > 1280:
            img = img.scaledToWidth(1280)
        return img


class Bridge(QObject):
    panelsReady = Signal(list)
    refreshed = Signal(str, int)
    changed = Signal()
    closed = Signal(int)          # hwnd, который открыть после выхода (0 — ничего)

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.positions = {}       # hwnd -> (x, y, z, ry) на эту сессию
        self.rev = 0

    def _c(self):
        return self.cfg.data["desktop3d"]

    # ---- свойства для QML
    lightColor = Property(QColor, lambda s: QColor(s._c().get("light", "#5ff8ff")), notify=changed)
    lightColor2 = Property(QColor, lambda s: QColor(s._c().get("light2", "#8c7bff")), notify=changed)
    skyColor = Property(QColor, lambda s: QColor(s._c().get("sky", "#0b0b10")), notify=changed)
    floorColor = Property(QColor, lambda s: QColor(s._c().get("floor", "#1b1b26")), notify=changed)
    frameColor = Property(QColor, lambda s: QColor(s._c().get("frame", "#1b1b26")), notify=changed)
    lightPower = Property(float, lambda s: float(s._c().get("power", 3.0)), notify=changed)
    sunPower = Property(float, lambda s: float(s._c().get("sun", 0.8)), notify=changed)
    fog = Property(bool, lambda s: bool(s._c().get("fog", True)), notify=changed)

    hintText = Property(str, lambda s: T(
        "WASD — ходить   ·   ПКМ — смотреть   ·   R / F — вверх / вниз   ·   Shift — быстрее\n"
        "ЛКМ — двигать окно   ·   колесо — ближе / дальше\n"
        "Двойной клик или E (прицел на окне) — открыть окно   ·   Tab — цвета и свет   ·   Esc — выйти",
        "WASD — walk   ·   RMB — look   ·   R / F — up / down   ·   Shift — faster\n"
        "LMB — move a window   ·   wheel — closer / farther\n"
        "Double-click or E (aim at a window) — open it   ·   Tab — colors & light   ·   Esc — exit"), constant=True)
    tr_light = Property(str, lambda s: T("Цвета и свет", "Colors & light"), constant=True)
    tr_color1 = Property(str, lambda s: T("Свет 1", "Light 1"), constant=True)
    tr_color2 = Property(str, lambda s: T("Свет 2", "Light 2"), constant=True)
    tr_sky = Property(str, lambda s: T("Небо", "Sky"), constant=True)
    tr_floor = Property(str, lambda s: T("Пол", "Floor"), constant=True)
    tr_frame = Property(str, lambda s: T("Рамки", "Frames"), constant=True)
    tr_power = Property(str, lambda s: T("Яркость цветного света", "Colored light power"), constant=True)
    tr_sun = Property(str, lambda s: T("Основной свет", "Main light"), constant=True)
    tr_fog = Property(str, lambda s: T("Туман", "Fog"), constant=True)
    tr_tab = Property(str, lambda s: T("Tab — скрыть / показать эту панель", "Tab — hide / show this panel"),
                      constant=True)

    # ---- слоты из QML
    @Slot()
    def ready(self):
        self.send_panels()

    def send_panels(self):
        wins = []
        for h, title, _exe in win32.list_app_windows(exclude_pids={os.getpid()}):
            if win32.is_minimized(h):
                continue
            r = win32.window_outer_rect(h)
            if r:
                wins.append((h, title, r))
        n = len(wins)
        out = []
        for i, (h, title, r) in enumerate(wins):
            scale = 0.42
            w, hh = max(220, r[2] * scale), max(140, r[3] * scale)
            if str(h) in self.positions:
                x, y, z, ry = self.positions[str(h)]
            else:
                # дуга вокруг камеры
                spread = min(150, 34 * max(1, n - 1))
                ang = math.radians(-spread / 2 + (spread * i / max(1, n - 1) if n > 1 else 0))
                radius = 700 + (i % 2) * 140
                x, z = math.sin(ang) * radius, 760 - math.cos(ang) * radius
                y = hh / 2 + 90 + (i % 3) * 40
                ry = -math.degrees(ang)
            out.append({"hwnd": str(h), "title": title[:60], "x": x, "y": y, "z": z, "ry": ry,
                        "w": w, "h": hh, "rev": 0})
        self.panelsReady.emit(out)
        self._wins = [str(h) for h, _t, _r in wins]

    def refresh_next(self):
        """Обновляет снимки окон по очереди (живые, но без нагрузки)."""
        wins = getattr(self, "_wins", [])
        if not wins:
            return
        self.rev += 1
        i = self.rev % len(wins)
        self.refreshed.emit(wins[i], self.rev)

    @Slot(str, float, float, float, float)
    def panelMoved(self, hwnd, x, y, z, ry):
        self.positions[hwnd] = (x, y, z, ry)

    @Slot(str)
    def activate(self, hwnd):
        self.closed.emit(int(hwnd))

    @Slot()
    def exit(self):
        self.closed.emit(0)

    @Slot(str, str)
    def setColor(self, role, color):
        key = {"lightColor": "light", "lightColor2": "light2", "skyColor": "sky", "floorColor": "floor",
               "frameColor": "frame"}.get(role)
        if key:
            self._c()[key] = color
            self.cfg.save()
            self.changed.emit()

    @Slot(float)
    def setPower(self, v):
        self._c()["power"] = round(v, 2)
        self.cfg.save()
        self.changed.emit()

    @Slot(float)
    def setSun(self, v):
        self._c()["sun"] = round(v, 2)
        self.cfg.save()
        self.changed.emit()

    @Slot(bool)
    def setFog(self, on):
        self._c()["fog"] = on
        self.cfg.save()
        self.changed.emit()


class Desktop3D(QObject):
    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.view = None
        self.bridge = Bridge(cfg)
        self.bridge.closed.connect(self._close)
        self._timer = QTimer(self, interval=350, timeout=self.bridge.refresh_next)

    def toggle(self):
        if self.view and self.view.isVisible():
            self._close(0)
        else:
            self.open()

    def open(self):
        try:
            self.view = QQuickView()
            self.view.setTitle("Infinity 3D")
            self.view.engine().addImageProvider("win", WindowImages())
            self.view.rootContext().setContextProperty("bridge", self.bridge)
            self.view.setResizeMode(QQuickView.SizeRootObjectToView)
            self.view.setSource(QUrl.fromLocalFile(asset("desktop3d.qml")))
            if self.view.status() == QQuickView.Error:
                log("3D: " + "; ".join(e.toString() for e in self.view.errors()))
                self.view = None
                return False
            scr = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
            self.view.setScreen(scr)
            self.view.setGeometry(scr.geometry())
            self.view.showFullScreen()
            self.view.requestActivate()
            win32.activate_window(int(self.view.winId()))
            self._timer.start()
            return True
        except Exception:
            import traceback
            log("3D: " + traceback.format_exc())
            self.view = None
            return False

    def _close(self, hwnd):
        self._timer.stop()
        if self.view:
            v, self.view = self.view, None
            v.hide()
            v.deleteLater()
        if hwnd:
            QTimer.singleShot(80, lambda: win32.activate_window(hwnd))
