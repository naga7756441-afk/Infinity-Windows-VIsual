"""Выезжающая панель сверху экрана: музыка, Bluetooth,
закреплённые программы/файлы/папки, кнопки заметок."""
import os
import subprocess

from PySide6.QtCore import (QDateTime, QEasingCurve, QFileInfo, QPoint, QPropertyAnimation,
                            QRectF, QSize, Qt, QTimer, Signal)
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (QApplication, QFileDialog, QFileIconProvider, QFrame, QHBoxLayout,
                               QLabel, QMenu, QScrollArea, QToolButton, QVBoxLayout, QWidget)

from core import win32
from core.i18n import T
from .icons import G, set_icon
from .style import logo_pixmap

HANDLE = 8          # сколько пикселей панели видно, когда она спрятана
HEIGHT = 250
RADIUS = 20

CHIP = ("QLabel { background: rgba(255,255,255,0.08); border-radius: 11px; padding: 4px 11px;"
        " color: #ECECF4; font-size: 9.5pt; }")
CARD = ("QFrame#pcard { background: rgba(255,255,255,0.06); border: 1px solid rgba(255,255,255,0.08);"
        " border-radius: 14px; } QFrame#pcard QLabel { background: transparent; }")
TOOL = ("QToolButton { background: rgba(255,255,255,0.07); border: none; border-radius: 9px;"
        " color: #ECECF4; padding: 6px 10px; font-size: 10pt; }"
        " QToolButton:hover { background: rgba(127,140,255,0.55); }"
        " QToolButton:checked { background: rgba(127,140,255,0.85); color: #0f0f16; }")
PANEL_QSS = ("QWidget { background: transparent; color: #ECECF4; font-family: 'Segoe UI'; }"
             " QMenu { background: #20202a; border: 1px solid #343445; padding: 4px; }"
             " QMenu::item { padding: 6px 18px; border-radius: 5px; }"
             " QMenu::item:selected { background: #7F8CFF; color: #0f0f16; }"
             " QToolTip { background: #20202a; color: #ECECF4; border: 1px solid #343445; }")
TILE = ("QToolButton { background: transparent; border: none; border-radius: 10px; color: #ECECF4;"
        " font-size: 8.5pt; padding: 4px; } QToolButton:hover { background: rgba(255,255,255,0.10); }")


def _label(text="", size=None, bold=False, color=None):
    l = QLabel(text)
    css = "background: transparent;"
    if size:
        css += f" font-size: {size}pt;"
    if bold:
        css += " font-weight: 600;"
    if color:
        css += f" color: {color};"
    l.setStyleSheet(css)
    return l


class PinTile(QToolButton):
    remove_me = Signal(str)
    folder_opener = None      # функция открытия папок (Infinity Explorer)

    def __init__(self, path, icons):
        super().__init__()
        self.path = path
        info = QFileInfo(path)
        name = info.fileName() if info.isDir() else info.completeBaseName()
        self.setIcon(icons.icon(info))
        self.setIconSize(QSize(34, 34))
        fm = self.fontMetrics()
        self.setText(fm.elidedText(name or path, Qt.ElideRight, 76))
        self.setToolTip(path)
        self.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        self.setFixedSize(86, 72)
        self.setStyleSheet(TILE)
        self.clicked.connect(self.open)

    def open(self):
        if os.path.isdir(self.path) and PinTile.folder_opener:
            PinTile.folder_opener(self.path)
            return
        try:
            os.startfile(self.path)
        except OSError:
            pass

    def contextMenuEvent(self, e):
        m = QMenu(self)
        m.addAction(T("Открыть", "Open"), self.open)
        m.addAction(T("Показать в проводнике", "Show in Explorer"),
                    lambda: subprocess.Popen(["explorer", "/select,", os.path.normpath(self.path)]))
        m.addSeparator()
        m.addAction(T("Открепить", "Unpin"), lambda: self.remove_me.emit(self.path))
        m.exec(e.globalPos())


class TopPanel(QWidget):
    open_settings = Signal()
    new_note = Signal()
    toggle_notes = Signal()

    def __init__(self, cfg, worker):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAcceptDrops(True)
        self.setStyleSheet(PANEL_QSS)
        self.cfg = cfg
        self.worker = worker
        self.icons = QFileIconProvider()
        self.expanded = False
        self._inside_since = None
        self._outside_since = None
        self._dragging_in = False
        self._cover_key = None
        self._blur_on = False

        self.anim = QPropertyAnimation(self, b"pos", self)
        self.anim.setDuration(230)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)

        self._build()
        self._place(collapsed=True)

        worker.updated.connect(self._on_info)
        self._poll = QTimer(self, interval=120, timeout=self._poll_mouse)
        self._fs = QTimer(self, interval=1000, timeout=self._check_fullscreen)

    # ================================================================ построение
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 14 + HANDLE)
        root.setSpacing(10)

        # --- верхняя строка: кнопки
        top = QHBoxLayout()
        top.setSpacing(8)
        logo = QLabel()
        logo.setPixmap(logo_pixmap(height=22))
        top.addWidget(logo)
        top.addStretch(1)

        self.btn_note = QToolButton(text=T("Заметка", "Note"))
        set_icon(self.btn_note, "add", 14)
        self.btn_note.clicked.connect(self.new_note)
        self.btn_notes = QToolButton(text=T("Заметки", "Notes"))
        set_icon(self.btn_notes, "note", 14)
        self.btn_notes.setToolTip(T("Показать / скрыть все заметки", "Show / hide all notes"))
        self.btn_notes.clicked.connect(self.toggle_notes)
        self.btn_pin = QToolButton()
        set_icon(self.btn_pin, "pin", 15)
        self.btn_pin.setToolTip(T("Не прятать панель", "Keep panel open"))
        self.btn_pin.setCheckable(True)
        self.btn_set = QToolButton()
        set_icon(self.btn_set, "settings", 15)
        self.btn_set.setToolTip(T("Настройки Infinity", "Infinity settings"))
        self.btn_set.clicked.connect(self.open_settings)
        for b in (self.btn_note, self.btn_notes):
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        for b in (self.btn_note, self.btn_notes, self.btn_pin, self.btn_set):
            b.setStyleSheet(TOOL)
            b.setCursor(Qt.PointingHandCursor)
            top.addWidget(b)
        root.addLayout(top)

        # --- средняя строка: музыка + bluetooth
        mid = QHBoxLayout()
        mid.setSpacing(10)

        music = QFrame(objectName="pcard")
        music.setStyleSheet(CARD)
        ml = QHBoxLayout(music)
        ml.setContentsMargins(10, 8, 12, 8)
        self.cover = QLabel()
        self.cover.setFixedSize(60, 60)
        self.cover.setAlignment(Qt.AlignCenter)
        self.cover.setStyleSheet("background: rgba(255,255,255,0.08); border-radius: 10px; color: #a8a8c0;"
                                 " font-family: 'Segoe Fluent Icons', 'Segoe MDL2 Assets'; font-size: 22px;")
        self.cover.setText(G["music"])
        ml.addWidget(self.cover)
        info = QVBoxLayout()
        info.setSpacing(1)
        self.lbl_title = _label(T("Ничего не играет", "Nothing playing"), 10.5, True)
        self.lbl_artist = _label("", 9, color="#a5a5bd")
        self.lbl_app = _label("", 8, color="#77778f")
        for l in (self.lbl_title, self.lbl_artist, self.lbl_app):
            l.setMinimumWidth(120)
            info.addWidget(l)
        ml.addLayout(info, 1)
        self.btn_prev = QToolButton()
        self.btn_play = QToolButton()
        self.btn_next = QToolButton()
        set_icon(self.btn_prev, "prev", 14)
        set_icon(self.btn_play, "play", 14)
        set_icon(self.btn_next, "next", 14)
        self.btn_prev.clicked.connect(lambda: self.worker.media_command("prev"))
        self.btn_play.clicked.connect(lambda: self.worker.media_command("toggle"))
        self.btn_next.clicked.connect(lambda: self.worker.media_command("next"))
        for b in (self.btn_prev, self.btn_play, self.btn_next):
            b.setStyleSheet(TOOL)
            b.setFixedSize(38, 34)
            b.setCursor(Qt.PointingHandCursor)
            ml.addWidget(b)
        mid.addWidget(music, 3)

        bt = QFrame(objectName="pcard")
        bt.setStyleSheet(CARD)
        bl = QVBoxLayout(bt)
        bl.setContentsMargins(12, 8, 12, 8)
        bl.setSpacing(2)
        bl.addWidget(_label(T("Bluetooth — подключено", "Bluetooth — connected"), 9, True, "#a5a5bd"))
        self.lbl_bt_list = _label("…", 9.5)
        self.lbl_bt_list.setWordWrap(True)
        bl.addWidget(self.lbl_bt_list, 1)
        mid.addWidget(bt, 2)
        root.addLayout(mid)

        # --- нижняя строка: закреплённое
        pins_card = QFrame(objectName="pcard")
        pins_card.setStyleSheet(CARD)
        pl = QHBoxLayout(pins_card)
        pl.setContentsMargins(8, 4, 8, 4)
        self.pin_scroll = QScrollArea()
        self.pin_scroll.setWidgetResizable(True)
        self.pin_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.pin_scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; }")
        self.pin_host = QWidget()
        self.pin_row = QHBoxLayout(self.pin_host)
        self.pin_row.setContentsMargins(0, 0, 0, 0)
        self.pin_row.setSpacing(4)
        self.pin_scroll.setWidget(self.pin_host)
        pl.addWidget(self.pin_scroll, 1)
        add = QToolButton()
        set_icon(add, "add", 16)
        add.setToolTip(T("Закрепить файл или программу", "Pin a file or app"))
        add.setStyleSheet(TOOL)
        add.setFixedSize(40, 40)
        add.clicked.connect(self._add_dialog)
        pl.addWidget(add)
        add_dir = QToolButton()
        set_icon(add_dir, "folder", 16)
        add_dir.setToolTip(T("Закрепить папку", "Pin a folder"))
        add_dir.setStyleSheet(TOOL)
        add_dir.setFixedSize(40, 40)
        add_dir.clicked.connect(self._add_folder_dialog)
        pl.addWidget(add_dir)
        pins_card.setFixedHeight(88)
        root.addWidget(pins_card)
        self._rebuild_pins()

    # ================================================================ геометрия / анимация
    def _geom(self):
        scr = QGuiApplication.primaryScreen().geometry()
        w = min(int(self.cfg["panel"].get("width", 860)), scr.width() - 40)
        x = scr.x() + (scr.width() - w) // 2
        return scr, w, x

    def _place(self, collapsed):
        scr, w, x = self._geom()
        self.resize(w, HEIGHT)
        y = scr.y() - HEIGHT + HANDLE if collapsed else scr.y()
        self.move(x, y)

    def apply_settings(self):
        self._place(collapsed=not self.expanded)
        self._apply_blur()
        self.update()

    def showEvent(self, e):
        super().showEvent(e)
        QTimer.singleShot(0, self._apply_blur)

    def _apply_blur(self):
        self._blur_on = bool(self.cfg["panel"].get("blur", True))
        hwnd = int(self.winId())
        if self._blur_on:
            win32.set_window_accent(hwnd, 3, 0)    # размытие фона под панелью
        else:
            win32.set_window_accent(hwnd, 0, 0)
        self.update()

    def set_enabled(self, on):
        if on:
            self._poll.start()
            self._fs.start()
            self._place(collapsed=True)
            self.expanded = False
            self.show()
        else:
            self._poll.stop()
            self._fs.stop()
            self.hide()

    def expand(self):
        if self.expanded:
            return
        self.expanded = True
        scr, _w, x = self._geom()
        self.anim.stop()
        self.anim.setStartValue(self.pos())
        self.anim.setEndValue(QPoint(x, scr.y()))
        self.anim.start()

    def collapse(self):
        if not self.expanded or self.btn_pin.isChecked():
            return
        self.expanded = False
        scr, _w, x = self._geom()
        self.anim.stop()
        self.anim.setStartValue(self.pos())
        self.anim.setEndValue(QPoint(x, scr.y() - HEIGHT + HANDLE))
        self.anim.start()

    def _poll_mouse(self):
        if not self.isVisible():
            return
        inside = self.frameGeometry().contains(QCursor.pos())
        now = QDateTime.currentMSecsSinceEpoch()
        if inside:
            self._outside_since = None
            if not self.expanded:
                if self._inside_since is None:
                    self._inside_since = now
                elif now - self._inside_since > 160:
                    self.expand()
        else:
            self._inside_since = None
            if self.expanded and not self.btn_pin.isChecked() and not self._dragging_in \
                    and QApplication.activePopupWidget() is None and QApplication.activeModalWidget() is None:
                if self._outside_since is None:
                    self._outside_since = now
                elif now - self._outside_since > 600:
                    self.collapse()

    def _check_fullscreen(self):
        if not self.cfg["panel"].get("hide_fullscreen", True):
            if not self.isVisible():
                self.show()
            return
        fs = win32.is_foreground_fullscreen(ignore=(int(self.winId()),))
        if fs and self.isVisible() and not self.expanded:
            self.hide()
        elif not fs and not self.isVisible():
            self.show()

    def mousePressEvent(self, e):
        # клик по полоске-ручке тоже открывает/закрывает
        if e.position().y() > HEIGHT - HANDLE - 6:
            if self.expanded:
                self.btn_pin.setChecked(False)
                self.collapse()
            else:
                self.expand()

    # ================================================================ отрисовка
    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        path = QPainterPath()
        path.moveTo(r.left(), r.top())
        path.lineTo(r.right(), r.top())
        path.lineTo(r.right(), r.bottom() - RADIUS)
        path.quadTo(r.right(), r.bottom(), r.right() - RADIUS, r.bottom())
        path.lineTo(r.left() + RADIUS, r.bottom())
        path.quadTo(r.left(), r.bottom(), r.left(), r.bottom() - RADIUS)
        path.closeSubpath()
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.fillRect(self.rect(), Qt.transparent)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        p.fillPath(path, QColor(18, 18, 26, 170 if self._blur_on else 235))
        p.setPen(QColor(255, 255, 255, 28))
        p.drawPath(path)
        # ручка
        hw = 110
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 150))
        p.drawRoundedRect(QRectF((r.width() - hw) / 2, r.height() - HANDLE + 2, hw, 4), 2, 2)

    # ================================================================ данные
    def _on_info(self, st):
        bt = st.get("bluetooth")
        if bt is None:
            self.lbl_bt_list.setText(T("Недоступно (нужны пакеты winrt, см. README)",
                                       "Unavailable (winrt packages needed, see README)"))
        else:
            self.lbl_bt_list.setText("\n".join("• " + n for n in bt[:5]) if bt else
                                     T("Нет подключённых устройств", "No connected devices"))

        m = st.get("media")
        if not st.get("media_available"):
            self.lbl_title.setText(T("Музыка недоступна", "Music unavailable"))
            self.lbl_artist.setText(T("установи пакеты winrt (README)", "install winrt packages (README)"))
            self.lbl_app.setText("")
        elif not m:
            self.lbl_title.setText(T("Ничего не играет", "Nothing playing"))
            self.lbl_artist.setText("")
            self.lbl_app.setText("")
            set_icon(self.btn_play, "play", 14)
            self._set_cover(None, None)
        else:
            fm = self.lbl_title.fontMetrics()
            self.lbl_title.setText(fm.elidedText(m["title"] or T("Без названия", "Untitled"), Qt.ElideRight, 260))
            self.lbl_artist.setText(m["artist"])
            self.lbl_app.setText(m["app"])
            set_icon(self.btn_play, "pause" if m["playing"] else "play", 14)
            self._set_cover(m.get("key"), m.get("cover"))

    def _set_cover(self, key, data):
        if key == self._cover_key:
            return
        self._cover_key = key
        pm = QPixmap()
        if data and pm.loadFromData(data):
            pm = pm.scaled(60, 60, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            rounded = QPixmap(60, 60)
            rounded.fill(Qt.transparent)
            p = QPainter(rounded)
            p.setRenderHint(QPainter.Antialiasing)
            clip = QPainterPath()
            clip.addRoundedRect(QRectF(0, 0, 60, 60), 10, 10)
            p.setClipPath(clip)
            p.drawPixmap((60 - pm.width()) // 2, (60 - pm.height()) // 2, pm)
            p.end()
            self.cover.setPixmap(rounded)
        else:
            self.cover.setPixmap(QPixmap())
            self.cover.setText(G["music"])

    # ================================================================ закреплённое
    def _rebuild_pins(self):
        while self.pin_row.count():
            it = self.pin_row.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        pins = [p for p in self.cfg["panel"]["pinned"] if os.path.exists(p)]
        if not pins:
            self.pin_row.addWidget(_label(T("Перетащи сюда программы, файлы или папки — или нажми +", "Drag apps, files or folders here — or press +"), 9.5,
                                          color="#8e8ea6"))
        for p in pins:
            t = PinTile(p, self.icons)
            t.remove_me.connect(self._unpin)
            self.pin_row.addWidget(t)
        self.pin_row.addStretch(1)

    def pin(self, paths):
        lst = self.cfg["panel"]["pinned"]
        for p in paths:
            p = os.path.normpath(p)
            if p not in lst:
                lst.append(p)
        self.cfg.save()
        self._rebuild_pins()

    def _unpin(self, path):
        lst = self.cfg["panel"]["pinned"]
        if path in lst:
            lst.remove(path)
            self.cfg.save()
        QTimer.singleShot(0, self._rebuild_pins)

    def _add_dialog(self):
        self.btn_pin.setChecked(True)
        files, _ = QFileDialog.getOpenFileNames(self, T("Закрепить файлы / программы", "Pin files / apps"))
        self.btn_pin.setChecked(False)
        if files:
            self.pin(files)

    def _add_folder_dialog(self):
        self.btn_pin.setChecked(True)
        d = QFileDialog.getExistingDirectory(self, T("Закрепить папку", "Pin a folder"))
        self.btn_pin.setChecked(False)
        if d:
            self.pin([d])

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            self._dragging_in = True
            self.expand()
            e.acceptProposedAction()

    def dragLeaveEvent(self, _e):
        self._dragging_in = False

    def dropEvent(self, e):
        self._dragging_in = False
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.pin(paths)
            e.acceptProposedAction()
