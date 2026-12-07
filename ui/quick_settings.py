"""Быстрые настройки Infinity: музыка, Wi-Fi, Bluetooth, громкость и другие плитки."""
import os
import time

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QSlider, QToolButton,
                               QVBoxLayout, QWidget)

from core import audio, win32
from core.i18n import T
from . import anim
from .icons import G, icon, set_icon

QSS = """
QWidget { background: transparent; color: #F2F2F7; font-family: 'Segoe UI'; }
QFrame#media { background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.08); border-radius: 16px; }
QToolButton#tile { background: rgba(255,255,255,0.08); border: none; border-radius: 14px; padding: 10px;
                   text-align: left; font-size: 9pt; }
QToolButton#tile:hover { background: rgba(255,255,255,0.14); }
QToolButton#tile:checked { background: ACCENT; color: #0f0f16; }
QToolButton#round { background: rgba(255,255,255,0.08); border: none; border-radius: 17px; }
QToolButton#round:hover { background: rgba(255,255,255,0.16); }
QToolButton#flat { background: transparent; border: none; border-radius: 8px; padding: 6px; }
QToolButton#flat:hover { background: rgba(255,255,255,0.12); }
QSlider::groove:horizontal { height: 6px; background: rgba(255,255,255,0.15); border-radius: 3px; }
QSlider::sub-page:horizontal { background: ACCENT; border-radius: 3px; }
QSlider::handle:horizontal { background: white; width: 18px; margin: -6px 0; border-radius: 9px; }
"""


class QuickSettings(QWidget):
    open_settings = Signal(str)
    toggle_notes = Signal()
    pause_wallpaper = Signal()
    theme_changing = Signal()

    def __init__(self, cfg, worker):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.cfg = cfg
        self.worker = worker
        self._hidden_at = 0.0
        self._cover_key = None
        self.setStyleSheet(QSS.replace("ACCENT", "#7F8CFF"))
        self.setFixedWidth(380)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 16, 16, 14)
        lay.setSpacing(12)

        # --- музыка
        media = QFrame(objectName="media")
        ml = QHBoxLayout(media)
        ml.setContentsMargins(12, 10, 12, 10)
        self.cover = QLabel(G["music"])
        self.cover.setFixedSize(56, 56)
        self.cover.setAlignment(Qt.AlignCenter)
        self.cover.setStyleSheet("background: rgba(255,255,255,0.08); border-radius: 10px; color: #a8a8c0;"
                                 " font-family: 'Segoe Fluent Icons','Segoe MDL2 Assets'; font-size: 20px;")
        ml.addWidget(self.cover)
        info = QVBoxLayout()
        info.setSpacing(0)
        self.lbl_app = QLabel("")
        self.lbl_app.setStyleSheet("color: #9a9aae; font-size: 8pt;")
        self.lbl_title = QLabel(T("Ничего не играет", "Nothing playing"))
        self.lbl_title.setStyleSheet("font-weight: 600; font-size: 10pt;")
        self.lbl_artist = QLabel("")
        self.lbl_artist.setStyleSheet("color: #b8b8c8; font-size: 9pt;")
        for l in (self.lbl_app, self.lbl_title, self.lbl_artist):
            info.addWidget(l)
        ml.addLayout(info, 1)
        self.btn_prev, self.btn_play, self.btn_next = QToolButton(), QToolButton(), QToolButton()
        for b, name, cmd in ((self.btn_prev, "prev", "prev"), (self.btn_play, "play", "toggle"),
                             (self.btn_next, "next", "next")):
            b.setObjectName("round")
            b.setFixedSize(34, 34)
            set_icon(b, name, 13)
            b.clicked.connect(lambda _=False, c=cmd: worker.media_command(c))
            ml.addWidget(b)
        lay.addWidget(media)

        # --- плитки
        grid = QGridLayout()
        grid.setSpacing(8)
        self.t_wifi = self._tile("", "Wi-Fi", lambda: worker.media_command("radio:WiFi"), "network")
        self.t_bt = self._tile("", "Bluetooth", lambda: worker.media_command("radio:Bluetooth"), "network")
        self.t_dark = self._tile("", T("Тёмная тема", "Dark mode"), self._toggle_dark, "theme")
        self.t_notes = self._tile(G["note"], T("Заметки", "Notes"), self.toggle_notes.emit, "panel", checkable=False)
        self.t_wall = self._tile(G["video"], T("Пауза обоев", "Pause wallpaper"), self.pause_wallpaper.emit,
                                 "wallpaper")
        self.t_eco = self._tile("", T("Экономный режим", "Eco mode"), self._toggle_eco, "optimize")
        for i, t in enumerate((self.t_wifi, self.t_bt, self.t_dark, self.t_notes, self.t_wall, self.t_eco)):
            grid.addWidget(t, i // 3, i % 3)
        lay.addLayout(grid)

        # --- громкость
        vol = QHBoxLayout()
        self.btn_mute = QToolButton(objectName="flat")
        set_icon(self.btn_mute, "volume", 16)
        self.btn_mute.clicked.connect(self._toggle_mute)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 100)
        self.slider.valueChanged.connect(self._set_volume)
        self.lbl_vol = QLabel("")
        self.lbl_vol.setFixedWidth(34)
        self.lbl_vol.setStyleSheet("color: #b8b8c8; font-size: 9pt;")
        vol.addWidget(self.btn_mute)
        vol.addWidget(self.slider, 1)
        vol.addWidget(self.lbl_vol)
        lay.addLayout(vol)

        # --- низ
        bottom = QHBoxLayout()
        self.lbl_net = QLabel("")
        self.lbl_net.setStyleSheet("color: #9a9aae; font-size: 8.5pt;")
        bottom.addWidget(self.lbl_net, 1)
        for name, tip, fn in (("settings", T("Настройки Infinity", "Infinity settings"),
                               lambda: self._go("")),
                              ("windows", T("Параметры Windows", "Windows Settings"),
                               lambda: (self.hide(), os.startfile("ms-settings:")))):
            b = QToolButton(objectName="flat")
            set_icon(b, name, 15)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            bottom.addWidget(b)
        lay.addLayout(bottom)

        worker.updated.connect(self._on_info)

    def _tile(self, glyph, text, fn, page, checkable=True):
        b = QToolButton(objectName="tile")
        b.setText(text)
        b.setIcon(icon(glyph, "#F2F2F7", 18))
        b.setIconSize(QSize(18, 18))
        b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        b.setCheckable(checkable)
        b.setFixedHeight(72)
        b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        b.clicked.connect(lambda _=False: fn())
        b.setContextMenuPolicy(Qt.CustomContextMenu)
        b.customContextMenuRequested.connect(lambda _p: self._go(page))
        b.setToolTip(T("Правый клик — настройки", "Right-click — settings"))
        return b

    def _go(self, page):
        self.hide()
        self.open_settings.emit(page)

    # ------------------------------------------------------------ показ
    def toggle(self):
        if self.isVisible():
            anim.hide(self, "pop")
        elif time.monotonic() - self._hidden_at > 0.25:
            self.open()

    def open(self):
        self._refresh_local()
        self.adjustSize()
        ag = QGuiApplication.primaryScreen().availableGeometry()
        self.move(ag.right() - self.width() - 12, ag.bottom() - self.height() - 12)
        anim.show(self, "pop")
        hwnd = int(self.winId())
        win32.set_window_accent(hwnd, 3, 0)
        win32.set_round_corners(hwnd, True)
        win32.activate_window(hwnd)
        self.activateWindow()

    def hideEvent(self, e):
        self._hidden_at = time.monotonic()
        super().hideEvent(e)

    def changeEvent(self, e):
        if e.type() == e.Type.ActivationChange and not self.isActiveWindow():
            QTimer.singleShot(80, self._maybe_hide)
        super().changeEvent(e)

    def _maybe_hide(self):
        if self.isVisible() and not self.isActiveWindow() and QApplication.activePopupWidget() is None:
            anim.hide(self, "pop")

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            anim.hide(self, "pop")

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 18, 18)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.fillRect(self.rect(), Qt.transparent)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        p.fillPath(path, QColor(18, 18, 26, 200))
        p.setPen(QPen(QColor(255, 255, 255, 30), 1))
        p.drawPath(path)

    # ------------------------------------------------------------ данные
    def _refresh_local(self):
        v = audio.get_volume()
        self.slider.blockSignals(True)
        self.slider.setEnabled(v is not None)
        self.slider.setValue(v or 0)
        self.slider.blockSignals(False)
        self.lbl_vol.setText(f"{v}%" if v is not None else "—")
        set_icon(self.btn_mute, "" if audio.get_mute() else "volume", 16)
        self.t_dark.setChecked(not win32.get_theme()["apps_light"])
        self.t_eco.setChecked(self.cfg["perf"].get("eco", False))

    def _set_volume(self, v):
        audio.set_volume(v)
        self.lbl_vol.setText(f"{v}%")

    def _toggle_mute(self):
        audio.set_mute(not audio.get_mute())
        set_icon(self.btn_mute, "" if audio.get_mute() else "volume", 16)

    def _toggle_dark(self):
        th = win32.get_theme()
        dark = self.t_dark.isChecked()
        self.theme_changing.emit()
        win32.set_theme(not dark, not dark, th["transparency"], th["accent_taskbar"])

    def _toggle_eco(self):
        self.cfg.data["perf"]["eco"] = self.t_eco.isChecked()
        self.cfg.save()

    def _on_info(self, st):
        if not self.isVisible():
            return
        radios = st.get("radios") or {}
        wifi = st.get("wifi")
        self.t_wifi.setChecked(radios.get("WiFi", bool(wifi)))
        self.t_wifi.setText(wifi["ssid"][:14] if wifi else "Wi-Fi")
        self.t_wifi.setEnabled("WiFi" in radios or bool(wifi))
        bt = st.get("bluetooth") or []
        self.t_bt.setChecked(radios.get("Bluetooth", False))
        self.t_bt.setEnabled("Bluetooth" in radios)
        self.t_bt.setText(f"Bluetooth · {len(bt)}" if bt else "Bluetooth")
        eth = st.get("ethernet")
        if eth:
            self.lbl_net.setText(T("Сеть: кабель (Ethernet)", "Network: cable (Ethernet)"))
        elif wifi:
            self.lbl_net.setText("Wi-Fi: " + wifi["ssid"])
        else:
            self.lbl_net.setText(T("Нет подключения", "Not connected"))

        m = st.get("media")
        if m:
            self.lbl_app.setText(m.get("app", ""))
            fm = self.lbl_title.fontMetrics()
            self.lbl_title.setText(fm.elidedText(m["title"] or "—", Qt.ElideRight, 170))
            self.lbl_artist.setText(fm.elidedText(m["artist"], Qt.ElideRight, 170))
            set_icon(self.btn_play, "pause" if m["playing"] else "play", 13)
            if m.get("key") != self._cover_key:
                self._cover_key = m.get("key")
                pm = QPixmap()
                if m.get("cover") and pm.loadFromData(m["cover"]):
                    pm = pm.scaled(56, 56, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
                    out = QPixmap(56, 56)
                    out.fill(Qt.transparent)
                    p = QPainter(out)
                    p.setRenderHint(QPainter.Antialiasing)
                    clip = QPainterPath()
                    clip.addRoundedRect(QRectF(0, 0, 56, 56), 10, 10)
                    p.setClipPath(clip)
                    p.drawPixmap((56 - pm.width()) // 2, (56 - pm.height()) // 2, pm)
                    p.end()
                    self.cover.setPixmap(out)
                else:
                    self.cover.setPixmap(QPixmap())
                    self.cover.setText(G["music"])
        else:
            self.lbl_app.setText("")
            self.lbl_title.setText(T("Ничего не играет", "Nothing playing"))
            self.lbl_artist.setText("")
            set_icon(self.btn_play, "play", 13)
