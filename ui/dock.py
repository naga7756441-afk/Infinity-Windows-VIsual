"""Своя панель задач (док): закреплённые и открытые программы, Пуск, язык, быстрые настройки, часы.
Фон: размытие, цвет или картинка/GIF. Плавающая по центру или во всю ширину."""
import os

from PySide6.QtCore import (QDateTime, QFileInfo, QRectF, QSize, Qt, QTimer, QVariantAnimation, Signal)
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QImage, QMovie, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QFileIconProvider, QHBoxLayout, QMenu, QToolButton, QWidget

from core import win32
from core.i18n import T
from .icons import set_icon
from .wallpaper import cover_source

QSS = ("QWidget { background: transparent; color: #F2F2F7; font-family: 'Segoe UI'; }"
       " QMenu { background: #20202a; border: 1px solid #343445; padding: 4px; }"
       " QMenu::item { padding: 6px 18px; border-radius: 5px; }"
       " QMenu::item:selected { background: #7F8CFF; color: #0f0f16; }"
       " QToolTip { background: #20202a; color: #ECECF4; border: 1px solid #343445; }")


def _rgba(hex_color):
    c = QColor(hex_color)
    return f"rgba({c.red()},{c.green()},{c.blue()},{c.alpha()})"


def btn_css(hover):
    return ("QToolButton { background: transparent; border: none; border-radius: 10px; }"
            f" QToolButton:hover {{ background: {_rgba(hover)}; }}")


def txt_css(hover):
    return ("QToolButton { background: transparent; border: none; border-radius: 8px; padding: 2px 8px;"
            f" font-size: 9pt; }} QToolButton:hover {{ background: {_rgba(hover)}; }}")


BTN = btn_css("#2EFFFFFF")
TXT = txt_css("#2EFFFFFF")


def launcher_icon(size=64):
    """Своя иконка кнопки «Пуск» — сетка из 9 точек."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    d = size / 5
    for i in range(3):
        for j in range(3):
            c = QColor("#7F8CFF") if (i + j) % 2 == 0 else QColor("#3DD6F5")
            p.setBrush(c)
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(QRectF(d * 0.5 + i * d * 1.5, d * 0.5 + j * d * 1.5, d, d), d * 0.3, d * 0.3)
    p.end()
    return QIcon(pm)


class DockButton(QToolButton):
    def __init__(self, dock, key, icon, base):
        super().__init__()
        self.dock = dock
        self.key = key
        self.path = ""         # что запускать (закреплённое или exe)
        self.windows = []      # [(hwnd, title)]
        self.active = False
        self.base = base
        self.setIcon(icon)
        self.setIconSize(QSize(base, base))
        self.setFixedSize(base + 16, base + 16)
        self.setStyleSheet(btn_css(dock.cfg["dock"].get("hover_color", "#2EFFFFFF")))
        self.setCursor(Qt.PointingHandCursor)
        self.anim = QVariantAnimation(self, duration=130)
        self.anim.valueChanged.connect(lambda v: self.setIconSize(QSize(int(v), int(v))))
        self.clicked.connect(self._click)

    def enterEvent(self, e):
        if self.dock.cfg["dock"].get("hover_zoom", True):
            self.anim.stop()
            self.anim.setStartValue(self.iconSize().width())
            self.anim.setEndValue(int(self.base * 1.22))
            self.anim.start()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.anim.stop()
        self.anim.setStartValue(self.iconSize().width())
        self.anim.setEndValue(self.base)
        self.anim.start()
        super().leaveEvent(e)

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.windows:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        w = 16 if self.active else 6
        p.setBrush(QColor(self.dock.cfg["dock"].get("indicator_color", "#FF7F8CFF")) if self.active
                   else QColor(255, 255, 255, 170))
        p.drawRoundedRect(QRectF((self.width() - w) / 2, self.height() - 4, w, 3), 1.5, 1.5)

    def _click(self):
        fg = win32.foreground_window()
        if not self.windows:
            self.launch()
        elif len(self.windows) == 1:
            h = self.windows[0][0]
            win32.minimize_window(h) if h == fg else win32.activate_window(h)
        else:
            m = QMenu(self)
            for h, title in self.windows:
                m.addAction(title[:70], lambda h=h: win32.activate_window(h))
            m.exec(self._menu_pos(m))

    def _menu_pos(self, m):
        pt = self.mapToGlobal(self.rect().topLeft())
        pt.setY(pt.y() - m.sizeHint().height() - 6)
        return pt

    def launch(self):
        if self.path:
            try:
                os.startfile(self.path)
            except OSError:
                pass

    def contextMenuEvent(self, e):
        m = QMenu(self)
        if self.path:
            m.addAction(T("Открыть", "Open") if not self.windows else T("Новое окно", "New window"), self.launch)
        pinned = self.dock.is_pinned(self.path)
        if self.path:
            if pinned:
                m.addAction(T("Открепить", "Unpin"), lambda: self.dock.unpin(self.path))
            else:
                m.addAction(T("Закрепить", "Pin"), lambda: self.dock.pin([self.path]))
        if self.windows:
            m.addSeparator()
            label = T("Закрыть окно", "Close window") if len(self.windows) == 1 else T("Закрыть все окна", "Close all windows")
            m.addAction(label, lambda: [win32.close_window(h) for h, _ in self.windows])
        m.exec(self._menu_pos(m))


class Dock(QWidget):
    open_settings = Signal()
    start_clicked = Signal()
    quick_clicked = Signal()
    task_manager = Signal()

    def __init__(self, cfg):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint
                         | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAcceptDrops(True)
        self.setStyleSheet(QSS)
        self.cfg = cfg
        self.icons = QFileIconProvider()
        self._icon_cache = {}
        self._buttons = {}
        self._order = []
        self._appbar_key = None
        self._bg_img = None
        self._bg_movie = None
        self._enabled = False

        self.lay = QHBoxLayout(self)
        self.lay.setSpacing(2)
        self.btn_start = QToolButton()
        from .style import make_app_icon
        self.btn_start.setIcon(make_app_icon())
        self.btn_start.setStyleSheet(BTN)
        self.btn_start.setToolTip(T("Меню Infinity", "Infinity menu"))
        self.btn_start.clicked.connect(self.start_clicked)
        self.btn_start.setCursor(Qt.PointingHandCursor)
        self.apps = QHBoxLayout()
        self.apps.setSpacing(2)
        self.btn_quick = QToolButton()
        set_icon(self.btn_quick, "volume", 16)
        self.btn_quick.setToolTip(T("Быстрые настройки: звук, Wi-Fi, Bluetooth", "Quick settings: sound, Wi-Fi, Bluetooth"))
        self.btn_quick.clicked.connect(self.quick_clicked)
        self.btn_lang = QToolButton(text="EN")
        self.btn_lang.setToolTip(T("Раскладка (Win+Пробел)", "Keyboard layout (Win+Space)"))
        self.btn_lang.clicked.connect(lambda: win32.press_keys(0x5B, 0x20))
        self.btn_clock = QToolButton()
        self.btn_clock.setToolTip(T("Уведомления и календарь (Win+N)", "Notifications and calendar (Win+N)"))
        self.btn_clock.clicked.connect(lambda: win32.press_keys(0x5B, 0x4E))
        for b in (self.btn_quick, self.btn_lang, self.btn_clock):
            b.setStyleSheet(TXT)
            b.setCursor(Qt.PointingHandCursor)

        self.lay.addWidget(self.btn_start)
        self.lay.addStretch(0)
        self.lay.addLayout(self.apps)
        self.lay.addStretch(0)
        self.lay.addWidget(self.btn_quick)
        self.lay.addWidget(self.btn_lang)
        self.lay.addWidget(self.btn_clock)

        self._timer = QTimer(self, interval=700, timeout=self.refresh)
        self._clock = QTimer(self, interval=1000, timeout=self._tick)
        self._rehide = QTimer(self, interval=500, timeout=self._keep_taskbar_hidden)
        self._fs = QTimer(self, interval=1000, timeout=self._check_fullscreen)

    # ================================================================ вкл / выкл
    def set_enabled(self, on):
        if on:
            self._enabled = True
            self.apply_settings()
            self.show()
            self._timer.start()
            self._clock.start()
            self._fs.start()
            self.refresh()
            self._tick()
        else:
            if not self._enabled:
                return
            self._enabled = False
            for t in (self._timer, self._clock, self._fs, self._rehide):
                t.stop()
            self._remove_appbar()
            self.hide()
            self.restore_windows_taskbar()

    def restore_windows_taskbar(self):
        d = self.cfg.data["dock"]
        win32.set_taskbar_visible(True)
        prev = d.get("prev_autohide")
        if prev is not None:
            win32.set_taskbar_autohide(bool(prev))
            d["prev_autohide"] = None
            self.cfg.save()

    def _apply_windows_taskbar(self):
        d = self.cfg.data["dock"]
        if d.get("prev_autohide") is None:
            d["prev_autohide"] = win32.get_taskbar_autohide()
            self.cfg.save()
        mode = d.get("win_taskbar", "autohide")
        if mode == "keep":
            self._rehide.stop()
            win32.set_taskbar_visible(True)
            win32.set_taskbar_autohide(bool(d["prev_autohide"]))
        elif mode == "autohide":
            self._rehide.stop()
            win32.set_taskbar_visible(True)
            win32.set_taskbar_autohide(True)
        else:
            win32.set_taskbar_autohide(True)
            win32.set_taskbar_visible(False)
            self._rehide.start()

    def _keep_taskbar_hidden(self):
        if win32.taskbar_is_visible():
            win32.set_taskbar_visible(False)

    # ================================================================ вид и размер
    def apply_settings(self):
        d = self.cfg["dock"]
        self._timer.setInterval(1500 if self.cfg["perf"].get("eco") else 700)
        size = int(d.get("icon_size", 32))
        hover = d.get("hover_color", "#2EFFFFFF")
        self.btn_start.setStyleSheet(btn_css(hover))
        for b in (self.btn_quick, self.btn_lang, self.btn_clock):
            b.setStyleSheet(txt_css(hover))
        for b in self._buttons.values():
            b.setStyleSheet(btn_css(hover))
        start_icon = d.get("start_icon", "")
        if start_icon and os.path.isfile(start_icon) and not QIcon(start_icon).isNull():
            self.btn_start.setIcon(QIcon(start_icon))
        else:
            from .style import make_app_icon
            self.btn_start.setIcon(make_app_icon())
        self.btn_start.setIconSize(QSize(size - 4, size - 4))
        self.btn_start.setFixedSize(size + 16, size + 16)
        self.btn_start.setVisible(d.get("show_start", True))
        self.btn_clock.setVisible(d.get("show_clock", True))
        self.btn_lang.setVisible(d.get("show_lang", True))
        full = d.get("style") == "full"
        self.lay.setStretch(1, 1 if full else 0)
        self.lay.setStretch(3, 1 if full else 0)
        self.lay.setContentsMargins(10, 4, 10, 4)

        # фон-картинка / GIF
        if self._bg_movie:
            self._bg_movie.stop()
            self._bg_movie = None
        self._bg_img = None
        img = d.get("image", "")
        if d.get("bg") == "image" and img and os.path.isfile(img):
            if img.lower().endswith(".gif"):
                self._bg_movie = QMovie(img)
                self._bg_movie.frameChanged.connect(self._on_bg_frame)
                self._bg_movie.start()
            else:
                self._bg_img = QImage(img)

        for b in self._buttons.values():
            if b.base != size:
                b.base = size
                b.setIconSize(QSize(size, size))
                b.setFixedSize(size + 16, size + 16)
        self._appbar_key = None
        if self._enabled:
            self._apply_windows_taskbar()
        self.refresh()
        self.update()
        QTimer.singleShot(0, self._apply_effects)

    def _on_bg_frame(self, _n):
        self._bg_img = self._bg_movie.currentImage()
        self.update()

    def _apply_effects(self):
        hwnd = int(self.winId())
        d = self.cfg["dock"]
        win32.set_window_accent(hwnd, 3 if d.get("bg") == "blur" else 0, 0)
        win32.set_round_corners(hwnd, d.get("style") != "full" and int(d.get("radius", 16)) > 0)
        self.place()
        self.update()
        self.repaint()

    def _remove_appbar(self):
        if self._appbar_key is not None:
            try:
                win32.appbar_remove(int(self.winId()))
            except Exception:
                pass
        self._appbar_key = None

    def place(self):
        d = self.cfg["dock"]
        scr = QGuiApplication.primaryScreen()
        g = scr.geometry()
        dpr = scr.devicePixelRatio()
        size = int(d.get("icon_size", 32))
        h = size + 24
        floating = d.get("style") != "full"
        margin = 8 if floating else 0
        bottom = g.y() + g.height()
        if self._enabled and d.get("reserve", True):
            prim = next((m for m in win32.monitors() if m["primary"]), None)
            if prim:
                key = (prim["x"], prim["y"], prim["w"], prim["h"], int((h + margin * 2) * dpr))
                if key != self._appbar_key:
                    self._appbar_rc = win32.appbar_set_bottom(int(self.winId()), key[:4], key[4])
                    self._appbar_key = key
                bottom = g.y() + (self._appbar_rc[3] - prim["y"]) / dpr
        else:
            self._remove_appbar()
        if floating:
            self.lay.activate()
            w = min(max(self.lay.sizeHint().width(), 200), g.width() - 20)
            x = g.x() + (g.width() - w) // 2
        else:
            w, x = g.width(), g.x()
        rect = (int(x), int(bottom - margin - h), int(w), int(h))
        if self.geometry().getRect() != rect:
            self.setGeometry(*rect)

    def _check_fullscreen(self):
        prim = next((m for m in win32.monitors() if m["primary"]), None)
        fs = win32.fullscreen_monitor(ignore=(int(self.winId()),))
        if prim and fs == prim["name"]:
            if self.isVisible():
                self.hide()
        elif not self.isVisible():
            self.show()

    def paintEvent(self, _e):
        d = self.cfg["dock"]
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        rad = 0 if d.get("style") == "full" else int(d.get("radius", 16))
        path = QPainterPath()
        path.addRoundedRect(r, rad, rad)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.fillRect(self.rect(), Qt.transparent)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        bg = d.get("bg", "blur")
        col = QColor(d.get("color", "#B4141420"))
        if bg == "image" and self._bg_img is not None and not self._bg_img.isNull():
            p.save()
            p.setClipPath(path)
            img = self._bg_img
            p.drawImage(r, img, cover_source(img.width(), img.height(), r.width(), r.height()))
            p.fillRect(r, QColor(0, 0, 0, 70))
            p.restore()
        elif bg == "blur":
            col.setAlpha(min(col.alpha(), 120))
            p.fillPath(path, col)
        else:
            p.fillPath(path, col)
        p.setPen(QPen(QColor(255, 255, 255, 35), 1))
        p.drawPath(path)

    # ================================================================ программы
    def _icon_for(self, key, path, hwnd):
        if key in self._icon_cache:
            return self._icon_cache[key]
        icon = None
        if path and "applicationframehost" not in path.lower() and os.path.exists(path):
            icon = self.icons.icon(QFileInfo(path))
        if (icon is None or icon.isNull()) and hwnd:
            try:
                hicon = win32.window_hicon(hwnd)
                if hicon:
                    img = QImage.fromHICON(hicon)
                    if not img.isNull():
                        icon = QIcon(QPixmap.fromImage(img))
            except Exception:
                icon = None
        if icon is None or icon.isNull():
            icon = self.icons.icon(QFileIconProvider.IconType.File)
        self._icon_cache[key] = icon
        return icon

    def refresh(self):
        if not self._enabled:
            return
        groups, order = {}, []
        for h, title, exe in win32.list_app_windows(exclude_pids={os.getpid()}):
            key = os.path.normcase(exe) if exe and "applicationframehost" not in exe.lower() else f"hwnd:{h}"
            if key not in groups:
                groups[key] = {"exe": exe, "windows": [], "hwnd": h}
                order.append(key)
            groups[key]["windows"].append((h, title))

        items = []
        pinned = [p for p in self.cfg["dock"]["pinned"] if os.path.exists(p)]
        for p in pinned:
            k = os.path.normcase(os.path.normpath(p))
            g = groups.pop(k, None)
            items.append((k, p, g))
        for k in order:
            if k in groups:
                g = groups[k]
                items.append((k, g["exe"], g))

        fg = win32.foreground_window()
        keys = [k for k, _p, _g in items]
        changed = False
        for k in list(self._buttons):
            if k not in keys:
                btn = self._buttons.pop(k)
                self.apps.removeWidget(btn)
                btn.deleteLater()
                changed = True
        size = int(self.cfg["dock"].get("icon_size", 32))
        for k, p, g in items:
            if k not in self._buttons:
                self._buttons[k] = DockButton(self, k, self._icon_for(k, p, g["hwnd"] if g else None), size)
                changed = True
        if changed or keys != self._order:
            for btn in self._buttons.values():
                self.apps.removeWidget(btn)
            for k in keys:
                self.apps.addWidget(self._buttons[k])
            self._order = keys
            if self.cfg["dock"].get("style") != "full":
                QTimer.singleShot(0, self.place)
        for k, p, g in items:
            b = self._buttons.get(k)
            if not b:
                continue
            b.path = "" if p.lower().endswith("applicationframehost.exe") else p
            had = bool(b.windows)
            b.windows = g["windows"] if g else []
            if had != bool(b.windows):
                b.update()
            active = any(h == fg for h, _ in b.windows)
            tip = "\n".join(t for _, t in b.windows) or os.path.splitext(os.path.basename(p))[0]
            if b.toolTip() != tip:
                b.setToolTip(tip)
            if active != b.active:
                b.active = active
                b.update()

    def _tick(self):
        now = QDateTime.currentDateTime()
        self.btn_clock.setText(now.toString("HH:mm") + "\n" + now.toString("dd.MM.yyyy"))
        lang = win32.keyboard_lang()
        if lang and self.btn_lang.text() != lang:
            self.btn_lang.setText(lang)

    # ================================================================ закрепление
    def is_pinned(self, path):
        if not path:
            return False
        n = os.path.normcase(os.path.normpath(path))
        return any(os.path.normcase(os.path.normpath(p)) == n for p in self.cfg["dock"]["pinned"])

    def pin(self, paths):
        lst = self.cfg.data["dock"]["pinned"]
        for p in paths:
            if p and not self.is_pinned(p):
                lst.append(os.path.normpath(p))
        self.cfg.save()
        self.refresh()

    def unpin(self, path):
        n = os.path.normcase(os.path.normpath(path))
        self.cfg.data["dock"]["pinned"] = [p for p in self.cfg["dock"]["pinned"]
                                           if os.path.normcase(os.path.normpath(p)) != n]
        self.cfg.save()
        QTimer.singleShot(0, self.refresh)

    def contextMenuEvent(self, e):
        m = QMenu(self)
        m.addAction(T("Настройки панели", "Dock settings"), self.open_settings)
        m.addAction(T("Быстрые настройки", "Quick settings"), self.quick_clicked)
        m.addAction(T("Диспетчер задач", "Task Manager"), self.task_manager)
        m.exec(e.globalPos())

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.pin(paths)
            e.acceptProposedAction()
