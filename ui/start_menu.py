"""Меню Infinity — своё окно вместо «Пуска»: поиск, закреплённые, все программы, питание."""
import ctypes
import getpass
import os
import subprocess
import time

from PySide6.QtCore import QFileInfo, QPoint, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QFileIconProvider, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMenu, QMessageBox, QToolButton,
                               QVBoxLayout, QWidget)

from core import win32
from core.i18n import T
from . import anim
from .icons import icon, set_icon
from .style import logo_pixmap

QSS = """
QWidget { background: transparent; color: #F2F2F7; font-family: 'Segoe UI'; font-size: 10pt; }
QLineEdit { background: rgba(255,255,255,0.08); border: 1px solid rgba(255,255,255,0.10);
            border-radius: 18px; padding: 8px 14px 8px 38px; font-size: 11pt; }
QLineEdit:focus { border: 1px solid #7F8CFF; }
QListWidget { background: transparent; border: none; outline: none; }
QListWidget::item { padding: 6px 8px; border-radius: 8px; }
QListWidget::item:hover { background: HOVER; }
QListWidget::item:selected { background: rgba(127,140,255,0.45); }
QLabel#section { color: #a8a8c0; font-size: 9pt; font-weight: 600; }
QToolButton#tile { background: transparent; border: none; border-radius: 10px; padding: 6px; font-size: 8.5pt; }
QToolButton#tile:hover { background: HOVER; }
QToolButton#bar { background: transparent; border: none; border-radius: 8px; padding: 7px; }
QToolButton#bar:hover { background: HOVER; }
QMenu { background: #20202a; border: 1px solid #343445; padding: 4px; }
QMenu::item { padding: 6px 18px; border-radius: 5px; }
QMenu::item:selected { background: #7F8CFF; color: #0f0f16; }
QScrollBar:vertical { background: transparent; width: 6px; }
QScrollBar::handle:vertical { background: rgba(255,255,255,0.25); border-radius: 3px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
"""

SKIP_WORDS = ("uninstall", "удалить", "readme", "help", "справка", "license", "лиценз", "website")


def system_apps():
    return [
        (T("Параметры", "Settings"), "ms-settings:"),
        (T("Проводник", "File Explorer"), "explorer.exe"),
        (T("Диспетчер задач", "Task Manager"), "taskmgr.exe"),
        (T("Терминал", "Terminal"), "wt.exe"),
        (T("Калькулятор", "Calculator"), "calc.exe"),
        (T("Блокнот", "Notepad"), "notepad.exe"),
        (T("Панель управления", "Control Panel"), "control.exe"),
    ]


def scan_start_menu():
    roots = [os.path.join(os.environ.get("ProgramData", r"C:\ProgramData"), r"Microsoft\Windows\Start Menu\Programs"),
             os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs")]
    apps = {}
    for root in roots:
        for dirpath, _dirs, files in os.walk(root):
            for f in files:
                name, ext = os.path.splitext(f)
                if ext.lower() not in (".lnk", ".url", ".appref-ms"):
                    continue
                low = name.lower()
                if any(w in low for w in SKIP_WORDS):
                    continue
                apps.setdefault(low, (name, os.path.join(dirpath, f)))
    for name, target in system_apps():
        apps.setdefault(name.lower(), (name, target))
    return sorted(apps.values(), key=lambda x: x[0].lower())


class StartMenu(QWidget):
    pin_to_dock = Signal(str)
    open_settings = Signal()
    open_explorer = Signal(str)
    open_store = Signal()

    def __init__(self, cfg):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.cfg = cfg
        self._apply_style()
        self.icons = QFileIconProvider()
        self._icon_cache = {}
        self.apps = []
        self._scanned = 0
        self._hidden_at = 0.0
        self.resize(640, 620)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 14)
        lay.setSpacing(10)

        head = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(logo_pixmap(height=24))
        head.addWidget(logo)
        head.addStretch(1)
        lay.addLayout(head)

        self.search = QLineEdit()
        self.search.setPlaceholderText(T("Поиск программ…", "Search apps…"))
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._launch_first)
        self.search.installEventFilter(self)
        self._search_icon = QLabel(self.search)
        self._search_icon.setPixmap(icon("search", "#a8a8c0", 16).pixmap(16, 16))
        self._search_icon.move(14, 11)
        lay.addWidget(self.search)

        self.lbl_pinned = QLabel(T("ЗАКРЕПЛЁННЫЕ", "PINNED"), objectName="section")
        lay.addWidget(self.lbl_pinned)
        self.pin_host = QWidget()
        self.grid = QGridLayout(self.pin_host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(4)
        lay.addWidget(self.pin_host)

        self.lbl_all = QLabel(T("ВСЕ ПРОГРАММЫ", "ALL APPS"), objectName="section")
        lay.addWidget(self.lbl_all)
        self.list = QListWidget()
        self.list.setIconSize(QSize(24, 24))
        self.list.itemActivated.connect(lambda it: self._launch(it.data(Qt.UserRole)))
        self.list.itemClicked.connect(lambda it: self._launch(it.data(Qt.UserRole)))
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._list_menu)
        lay.addWidget(self.list, 1)

        bar = QHBoxLayout()
        bar.setSpacing(4)
        user = QToolButton(objectName="bar")
        set_icon(user, "user", 18)
        user.setText("  " + getpass.getuser())
        user.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        user.clicked.connect(lambda: self._launch("ms-settings:accounts"))
        bar.addWidget(user)
        bar.addStretch(1)
        for name, tip, fn in (
                ("windows", T("Пуск Windows", "Windows Start"), self._windows_start),
                ("explorer", "Infinity Explorer", self._explorer),
                ("\uE719", "W1X Store", lambda: (self.hide(), self.open_store.emit())),
                ("settings", T("Параметры Windows", "Windows Settings"), lambda: self._launch("ms-settings:")),
                ("color", T("Настройки Infinity", "Infinity settings"), self._infinity_settings),
                ("power", T("Питание", "Power"), self._power_menu)):
            b = QToolButton(objectName="bar")
            set_icon(b, name, 18)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            bar.addWidget(b)
            if name == "power":
                self.btn_power = b
        lay.addLayout(bar)

    # ================================================================ показ
    def _explorer(self):
        self.hide()
        self.open_explorer.emit("")

    def toggle(self):
        if self.isVisible():
            anim.hide(self, "pop")
        elif time.monotonic() - self._hidden_at > 0.25:   # клик по кнопке, которая и закрыла меню
            self.open()

    def _apply_style(self):
        c = QColor(self.cfg["dock"].get("hover_color", "#2EFFFFFF"))
        self.setStyleSheet(QSS.replace("HOVER", f"rgba({c.red()},{c.green()},{c.blue()},{max(c.alpha(), 30)})"))

    def open(self):
        self._apply_style()
        if not self.apps or time.monotonic() - self._scanned > 60:
            self.apps = scan_start_menu()
            self._scanned = time.monotonic()
        self.search.clear()
        self._rebuild_pins()
        self._filter("")
        ag = QGuiApplication.primaryScreen().availableGeometry()
        x = ag.x() + (ag.width() - self.width()) // 2
        y = ag.y() + ag.height() - self.height() - 14
        dock = self.cfg["dock"]
        if dock.get("enabled") and not dock.get("reserve", True):
            y -= int(dock.get("icon_size", 32)) + 40
        self.move(x, max(ag.y() + 10, y))
        anim.show(self, "pop", 26)
        hwnd = int(self.winId())
        win32.set_window_accent(hwnd, 3, 0)
        win32.set_round_corners(hwnd, True)
        win32.activate_window(hwnd)
        self.raise_()
        self.activateWindow()
        self.search.setFocus()

    def hideEvent(self, e):
        self._hidden_at = time.monotonic()
        super().hideEvent(e)

    def changeEvent(self, e):
        if e.type() == e.Type.ActivationChange and not self.isActiveWindow():
            QTimer.singleShot(60, self._maybe_hide)
        super().changeEvent(e)

    def _maybe_hide(self):
        from PySide6.QtWidgets import QApplication
        if self.isVisible() and not self.isActiveWindow() and QApplication.activePopupWidget() is None \
                and QApplication.activeModalWidget() is None:
            anim.hide(self, "pop")

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            anim.hide(self, "pop")
        else:
            super().keyPressEvent(e)

    def eventFilter(self, obj, e):
        if obj is self.search and e.type() == e.Type.KeyPress and e.key() == Qt.Key_Down:
            self.list.setFocus()
            self.list.setCurrentRow(0)
            return True
        return super().eventFilter(obj, e)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 18, 18)
        p.setCompositionMode(QPainter.CompositionMode_Source)
        p.fillRect(self.rect(), Qt.transparent)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        p.fillPath(path, QColor(16, 16, 24, 205))
        p.setPen(QPen(QColor(255, 255, 255, 30), 1))
        p.drawPath(path)

    # ================================================================ данные
    def _icon(self, target):
        if target not in self._icon_cache:
            if target.endswith(":"):
                ic = icon("settings", "#ECECF4", 32)
            elif os.path.exists(target):
                ic = self.icons.icon(QFileInfo(target))
            else:
                exe = target if os.path.isabs(target) else os.path.join(os.environ.get("WINDIR", r"C:\Windows"),
                                                                        "System32", target)
                ic = self.icons.icon(QFileInfo(exe)) if os.path.exists(exe) else icon("apps", "#ECECF4", 32)
            self._icon_cache[target] = ic
        return self._icon_cache[target]

    def _name_of(self, target):
        for n, t in self.apps:
            if t == target:
                return n
        return os.path.splitext(os.path.basename(target))[0] or target

    def _rebuild_pins(self):
        while self.grid.count():
            it = self.grid.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        pins = [p for p in self.cfg["menu"]["pinned"] if p.endswith(":") or os.path.exists(p)
                or not os.path.isabs(p)]
        if not pins:
            hint = QLabel(T("Правый клик по программе → «Закрепить в меню»",
                            "Right-click an app → “Pin to menu”"))
            hint.setStyleSheet("color: #8e8ea6; font-size: 9pt;")
            self.grid.addWidget(hint, 0, 0)
            return
        for i, target in enumerate(pins[:18]):
            b = QToolButton(objectName="tile")
            b.setIcon(self._icon(target))
            b.setIconSize(QSize(34, 34))
            b.setText(b.fontMetrics().elidedText(self._name_of(target), Qt.ElideRight, 84))
            b.setToolTip(self._name_of(target))
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setFixedSize(94, 78)
            b.clicked.connect(lambda _=False, t=target: self._launch(t))
            b.setContextMenuPolicy(Qt.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda pos, t=target, w=b: self._item_menu(t, w.mapToGlobal(pos)))
            self.grid.addWidget(b, i // 6, i % 6)

    def _filter(self, text):
        text = text.strip().lower()
        searching = bool(text)
        self.lbl_pinned.setVisible(not searching)
        self.pin_host.setVisible(not searching)
        self.lbl_all.setText(T("РЕЗУЛЬТАТЫ", "RESULTS") if searching else T("ВСЕ ПРОГРАММЫ", "ALL APPS"))
        self.list.clear()
        items = self.apps
        if searching:
            starts = [a for a in items if a[0].lower().startswith(text)]
            contains = [a for a in items if text in a[0].lower() and a not in starts]
            items = starts + contains
        for name, target in items:
            it = QListWidgetItem(self._icon(target), name)
            it.setData(Qt.UserRole, target)
            self.list.addItem(it)
        if searching and self.list.count():
            self.list.setCurrentRow(0)

    # ================================================================ действия
    def _launch(self, target):
        if not target:
            return
        self.hide()
        try:
            os.startfile(target)
        except OSError:
            try:
                subprocess.Popen(target, shell=True)
            except OSError:
                pass

    def _launch_first(self):
        it = self.list.currentItem() or self.list.item(0)
        if it:
            self._launch(it.data(Qt.UserRole))

    def _list_menu(self, pos):
        it = self.list.itemAt(pos)
        if it:
            self._item_menu(it.data(Qt.UserRole), self.list.viewport().mapToGlobal(pos))

    def _item_menu(self, target, gpos):
        m = QMenu(self)
        m.addAction(T("Открыть", "Open"), lambda: self._launch(target))
        pins = self.cfg.data["menu"]["pinned"]
        if target in pins:
            m.addAction(T("Открепить из меню", "Unpin from menu"), lambda: self._unpin(target))
        else:
            m.addAction(T("Закрепить в меню", "Pin to menu"), lambda: self._pin(target))
        if os.path.isabs(target):
            m.addAction(T("Закрепить на панели задач", "Pin to taskbar"), lambda: self.pin_to_dock.emit(target))
            m.addAction(T("Расположение файла", "Open file location"),
                        lambda: subprocess.Popen(["explorer", "/select,", os.path.normpath(target)]))
        m.exec(gpos)

    def _pin(self, target):
        self.cfg.data["menu"]["pinned"].append(target)
        self.cfg.save()
        self._rebuild_pins()

    def _unpin(self, target):
        self.cfg.data["menu"]["pinned"] = [p for p in self.cfg["menu"]["pinned"] if p != target]
        self.cfg.save()
        self._rebuild_pins()

    def _windows_start(self):
        self.hide()
        QTimer.singleShot(150, win32.open_start_real)

    def _infinity_settings(self):
        self.hide()
        self.open_settings.emit()

    def _power_menu(self):
        m = QMenu(self)
        m.addAction(icon("lock"), T("Заблокировать", "Lock"), lambda: ctypes.windll.user32.LockWorkStation())
        m.addAction(icon("sleep"), T("Спящий режим", "Sleep"),
                    lambda: ctypes.windll.powrprof.SetSuspendState(False, False, False))
        m.addAction(icon("restart"), T("Перезагрузка", "Restart"), lambda: self._power("/r"))
        m.addAction(icon("power"), T("Завершение работы", "Shut down"), lambda: self._power("/s"))
        pt = self.btn_power.mapToGlobal(QPoint(0, 0))
        pt.setY(pt.y() - m.sizeHint().height() - 4)
        m.exec(pt)

    def _power(self, flag):
        text = T("Перезагрузить компьютер?", "Restart the computer?") if flag == "/r" else \
            T("Выключить компьютер?", "Shut down the computer?")
        if QMessageBox.question(None, "Infinity", text) == QMessageBox.Yes:
            subprocess.Popen(["shutdown", flag, "/t", "0"], creationflags=0x08000000)
