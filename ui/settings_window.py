"""Главное окно настроек Infinity Windows Visual."""
import os
import subprocess

from PySide6.QtCore import QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QIcon, QDesktopServices
from PySide6.QtWidgets import (QApplication, QCheckBox, QColorDialog, QComboBox, QFileDialog, QFrame,
                               QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox, QPushButton, QScrollArea,
                               QSlider, QTabWidget, QVBoxLayout, QWidget)

from core import terminal, win32
from core.i18n import T
from .monitor_picker import MonitorPicker
from .hotkeys import KEYS, actions
from .icons import icon, set_icon
from .style import logo_pixmap, make_app_icon
from .sysmon_tab import SysMonTab
from .settings_pages import PagesMixin
from .sidetabs import SideTabs
from .wallpaper import kind_of, media_filter


def img_filter():
    return T("Картинки и GIF", "Images and GIF") + " (*.png *.jpg *.jpeg *.bmp *.gif)"


def card(title=None, hint=None):
    f = QFrame(objectName="card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(16, 14, 16, 14)
    lay.setSpacing(9)
    if title:
        lay.addWidget(QLabel(title, objectName="title"))
    if hint:
        h = QLabel(hint, objectName="hint")
        h.setWordWrap(True)
        lay.addWidget(h)
    return f, lay


def page(*widgets):
    """Страница в стиле GNOME: колонка по центру с карточками."""
    col = QWidget()
    col.setMaximumWidth(780)
    lay = QVBoxLayout(col)
    lay.setContentsMargins(0, 18, 0, 24)
    lay.setSpacing(14)
    for x in widgets:
        lay.addWidget(x)
    lay.addStretch(1)
    outer = QWidget()
    ol = QHBoxLayout(outer)
    ol.setContentsMargins(28, 0, 28, 0)
    ol.addStretch(1)
    ol.addWidget(col, 100)
    ol.addStretch(1)
    sc = QScrollArea()
    sc.setWidgetResizable(True)
    sc.setWidget(outer)
    return sc


def row(*items):
    h = QHBoxLayout()
    h.setSpacing(8)
    for it in items:
        if it == "stretch":
            h.addStretch(1)
        elif isinstance(it, QWidget):
            h.addWidget(it)
        else:
            h.addLayout(it)
    return h


def button(text, slot, primary=False, ico=None):
    b = QPushButton(text)
    if ico:
        b.setIcon(icon(ico, "#0f0f16" if primary else "#ECECF4", 16))
        b.setIconSize(QSize(16, 16))
    if primary:
        b.setObjectName("primary")
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(slot)
    return b


def slider(minv, maxv, val):
    s = QSlider(Qt.Horizontal)
    s.setRange(minv, maxv)
    s.setValue(int(val))
    return s


def labeled_slider(minv, maxv, val, fmt):
    s = slider(minv, maxv, val)
    lbl = QLabel()
    s.valueChanged.connect(lambda v: lbl.setText(fmt(v)))
    lbl.setText(fmt(s.value()))
    return lbl, s


def combo(items, current):
    c = QComboBox()
    for key, text in items:
        c.addItem(text, key)
    c.setCurrentIndex(max(0, c.findData(current)))
    return c


class ColorButton(QPushButton):
    def __init__(self, argb, alpha=True):
        super().__init__()
        self.alpha = alpha
        self.setFixedSize(QSize(80, 32))
        self.setCursor(Qt.PointingHandCursor)
        self.color = QColor(argb)
        self.clicked.connect(self._pick)
        self._paint()

    def _paint(self):
        c = self.color
        self.setStyleSheet(f"QPushButton {{ background: rgba({c.red()},{c.green()},{c.blue()},{c.alpha()});"
                           f" border: 2px solid #44445a; border-radius: 8px; }}")
        self.setToolTip(self.hex())

    def hex(self):
        return self.color.name(QColor.HexArgb) if self.alpha else self.color.name(QColor.HexRgb)

    def _pick(self):
        if self.alpha:
            c = QColorDialog.getColor(self.color, self, T("Цвет", "Color"), QColorDialog.ShowAlphaChannel)
        else:
            c = QColorDialog.getColor(self.color, self, T("Цвет", "Color"))
        if c.isValid():
            self.color = c
            self._paint()


class HotkeyRow(QFrame):
    """Одна строка редактора горячих клавиш."""

    def __init__(self, hk, on_delete):
        super().__init__(objectName="card")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 6)
        lay.setSpacing(6)
        self.mods = {}
        for m, txt in (("ctrl", "Ctrl"), ("alt", "Alt"), ("shift", "Shift"), ("win", "Win")):
            cb = QCheckBox(txt)
            cb.setChecked(m in hk.get("mods", []))
            self.mods[m] = cb
            lay.addWidget(cb)
        self.key = QComboBox()
        for name, _vk in KEYS:
            self.key.addItem(name, name)
        self.key.setCurrentIndex(max(0, self.key.findData(hk.get("key", "A"))))
        self.key.setFixedWidth(100)
        lay.addWidget(self.key)
        self.action = combo(actions(), hk.get("action", "open"))
        lay.addWidget(self.action, 1)
        self.arg = QLineEdit(hk.get("arg", ""))
        self.arg.setPlaceholderText(T("путь к программе, файлу или https://…", "path to app, file or https://…"))
        lay.addWidget(self.arg, 2)
        self.browse = QPushButton()
        set_icon(self.browse, "folder", 14)
        self.browse.setToolTip(T("Выбрать файл", "Choose file"))
        self.browse.clicked.connect(self._browse)
        lay.addWidget(self.browse)
        dele = QPushButton()
        set_icon(dele, "delete", 14)
        dele.setToolTip(T("Удалить", "Delete"))
        dele.clicked.connect(lambda: on_delete(self))
        lay.addWidget(dele)
        self.action.currentIndexChanged.connect(self._sync)
        self._sync()

    def _sync(self):
        is_open = self.action.currentData() == "open"
        self.arg.setVisible(is_open)
        self.browse.setVisible(is_open)

    def _browse(self):
        f, _ = QFileDialog.getOpenFileName(self, T("Что открывать", "What to open"))
        if f:
            self.arg.setText(f)

    def to_dict(self):
        return {"mods": [m for m, cb in self.mods.items() if cb.isChecked()], "key": self.key.currentData(),
                "action": self.action.currentData(), "arg": self.arg.text().strip()}


class SettingsWindow(PagesMixin, QMainWindow):
    restart_requested = Signal()

    def __init__(self, cfg, panel, notes, wallpaper, taskbar, dock, hotkeys, menu, worker=None, explorer=None,
                 animator=None):
        super().__init__()
        self.cfg, self.panel, self.notes, self.wall = cfg, panel, notes, wallpaper
        self.taskbar, self.dock, self.hotkeys, self.menu = taskbar, dock, hotkeys, menu
        self.worker, self.explorer, self.animator = worker, explorer, animator
        self.setWindowTitle(T("Infinity — настройки", "Infinity — settings"))
        self.setWindowIcon(make_app_icon())
        self.resize(1040, 760)
        from core.sysmon import SysMonWorker
        self.sysmon = SysMonWorker()
        self.sysmon.start()
        head = QLabel()
        head.setPixmap(logo_pixmap(height=28))
        head.setStyleSheet("background: transparent; padding: 14px 16px 6px 18px;")
        self.tabs = SideTabs(head)
        g = "#d6d6e0"
        self.tabs.addSection("Infinity")
        for build, ico, ru, en, key in (
                (self._tab_wallpaper, "monitor", "Обои", "Wallpaper", "wallpaper"),
                (self._tab_taskbar, "apps", "Панель задач", "Taskbar", "taskbar"),
                (self._tab_hotkeys, "keyboard", "Меню и клавиши", "Menu & hotkeys", "hotkeys"),
                (self._tab_anim, "\uE945", "Анимации и рабочий стол", "Animations & desktop", "anim"),
                (self._tab_cursor, "\uE8B0", "Курсор", "Cursor", "cursor"),
                (self._tab_panel, "down", "Верхняя панель", "Top panel", "panel"),
                (self._tab_explorer, "explorer", "Проводник", "File explorer", "explorer"),
                (self._tab_terminal, "terminal", "Терминал", "Terminal", "terminal")):
            self.tabs.addTab(build(), icon(ico, g, 18), T(ru, en), key)
        self.tabs.addSection(T("Система", "System"))
        for build, ico, ru, en, key in (
                (self._tab_network, "\uE701", "Сеть и Bluetooth", "Network & Bluetooth", "network"),
                (self._tab_sound, "volume", "Звук", "Sound", "sound"),
                (self._tab_theme, "color", "Оформление", "Appearance", "theme"),
                (self._tab_optimize, "\uEC4A", "Оптимизация", "Optimization", "optimize"),
                (self._tab_sysmon, "chart", "Монитор системы", "System monitor", "sysmon"),
                (self._tab_about, "\uE946", "О системе", "About", "about"),
                (self._tab_general, "settings", "Общие", "General", "general")):
            self.tabs.addTab(build(), icon(ico, g, 18), T(ru, en), key)
        self.setCentralWidget(self.tabs)
        self.tabs.currentChanged.connect(lambda _i: self._sysmon_active())
        self.wall.status.connect(lambda s: self.lbl_wall_status.setText(s))

    def show_tab(self, index):
        if isinstance(index, str):
            if index:
                self.tabs.setCurrentKey(index)
        elif index is not None:
            self.tabs.setCurrentIndex(index)

    def open_animated(self):
        if not self.isVisible():
            from . import anim
            anim.fade_in_window(self)
        else:
            self.showNormal()
        win32.set_dark_titlebar(int(self.winId()), True)

    def closeEvent(self, e):
        e.ignore()
        self.hide()   # живём в трее

    def showEvent(self, e):
        super().showEvent(e)
        self._sysmon_active()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.sysmon.active = False

    def _sysmon_active(self):
        self.sysmon.active = self.isVisible() and self.tabs.currentWidget() is getattr(self, "sysmon_tab", None)

    def _tab_sysmon(self):
        self.sysmon_tab = SysMonTab()
        self.sysmon.updated.connect(self.sysmon_tab.update_data)
        return self.sysmon_tab

    # ================================================================ обои
    def _tab_wallpaper(self):
        c, lay = card(T("Обои рабочего стола", "Desktop wallpaper"),
                      T("Выбери монитор на схеме (или «Все мониторы») и файл для него. Картинка, GIF или "
                        "видео (mp4, webm, mkv…). У каждого монитора могут быть свои обои. В играх и "
                        "полноэкранных видео анимация на этом мониторе ставится на паузу.",
                        "Pick a monitor on the map (or “All monitors”) and a file for it: image, GIF or "
                        "video (mp4, webm, mkv…). Every monitor can have its own wallpaper. Animation pauses "
                        "on a monitor while a game or fullscreen video is running there."))
        self.picker = MonitorPicker()
        self.picker.selected.connect(self._on_monitor_selected)
        self.btn_all = button(T("Все мониторы", "All monitors"), lambda: self.picker.select("ALL"), ico="monitor")
        self.btn_refresh_mons = button(T("Обновить мониторы", "Refresh monitors"), self._load_monitors, ico="refresh")
        self.lbl_target = QLabel(objectName="title")
        self.lbl_file = QLabel(objectName="hint")
        self.lbl_file.setWordWrap(True)
        self.style_combo = combo((("fill", T("Заполнение", "Fill")), ("fit", T("По размеру", "Fit")),
                                  ("stretch", T("Растянуть", "Stretch")), ("center", T("По центру", "Center")),
                                  ("span", T("Расширение", "Span"))), self.cfg["wallpaper"].get("style", "fill"))
        self.lbl_style = QLabel(T("Положение картинки:", "Image position:"))
        self.chk_pause = QCheckBox(T("Пауза, когда открыта полноэкранная программа или игра",
                                     "Pause while a fullscreen app or game is open"))
        self.chk_pause.setChecked(self.cfg["wallpaper"]["pause_fullscreen"])
        self.chk_pause.toggled.connect(self._save_pause)
        self.lbl_wall_status = QLabel("", objectName="hint")

        lay.addLayout(row(self.btn_all, self.btn_refresh_mons, "stretch"))
        lay.addWidget(self.picker)
        lay.addWidget(self.lbl_target)
        lay.addWidget(self.lbl_file)
        lay.addLayout(row(button(T("Выбрать файл…", "Choose file…"), self._pick_wall),
                          self.lbl_style, self.style_combo, "stretch"))
        lay.addLayout(row(button(T("Применить", "Apply"), self._apply_wall, True),
                          button(T("Убрать с этого монитора", "Remove from this monitor"), self._remove_wall),
                          button(T("Остановить все живые обои", "Stop all live wallpapers"), self._stop_all),
                          "stretch"))
        lay.addWidget(self.chk_pause)
        lay.addWidget(self.lbl_wall_status)
        self.pending = {}          # выбранные, но ещё не применённые файлы
        self._load_monitors()
        self.picker.select("ALL")
        return page(c)

    def _load_monitors(self):
        self.mons = win32.monitors()
        self.picker.set_monitors(self.mons)
        self.picker.thumbs.clear()
        for name, path in self.cfg["wallpaper"]["targets"].items():
            self.picker.set_thumb(name, path)
        if "ALL" not in self.cfg["wallpaper"]["targets"]:
            self.picker.set_thumb("ALL", win32.get_wallpaper())

    def _target_name(self, name):
        if name == "ALL":
            return T("Все мониторы", "All monitors")
        m = next((m for m in self.mons if m["name"] == name), None)
        if not m:
            return name
        return T("Монитор", "Monitor") + f' {m["num"]}  ({m["w"]}×{m["h"]})'

    def _on_monitor_selected(self, name):
        self.sel = name
        self.lbl_target.setText(T("Выбрано: ", "Selected: ") + self._target_name(name))
        path = self.pending.get(name) or self.cfg["wallpaper"]["targets"].get(name, "")
        self._show_file(path, name in self.pending)

    def _show_file(self, path, pending=False):
        if not path:
            txt = T("Файл не выбран", "No file chosen")
        else:
            txt = path + (T("   (не применено)", "   (not applied)") if pending else "")
        self.lbl_file.setText(txt)
        is_all_image = self.sel == "ALL" and path and kind_of(path) == "image"
        self.style_combo.setVisible(bool(is_all_image))
        self.lbl_style.setVisible(bool(is_all_image))

    def _pick_wall(self):
        f, _ = QFileDialog.getOpenFileName(self, T("Выбери обои", "Choose wallpaper"), "", media_filter())
        if f:
            self.pending[self.sel] = f
            self.picker.set_thumb(self.sel, f)
            self._show_file(f, True)

    def _save_pause(self, on):
        self.cfg.data["wallpaper"]["pause_fullscreen"] = on
        self.cfg.save()

    def _apply_wall(self):
        path = self.pending.pop(self.sel, None) or self.cfg["wallpaper"]["targets"].get(self.sel, "")
        if not path or not os.path.isfile(path):
            QMessageBox.warning(self, "Infinity", T("Сначала выбери файл.", "Choose a file first."))
            return
        w = self.cfg.data["wallpaper"]
        w["targets"][self.sel] = path
        w["style"] = self.style_combo.currentData()
        self.cfg.save()
        if self.sel == "ALL" and kind_of(path) == "image":
            self.wall.stop(refresh=False)
            win32.set_static_wallpaper(path, w["style"])
            QTimer.singleShot(1200, self.wall.reload)
        else:
            self.wall.reload()
        self._show_file(path)

    def _remove_wall(self):
        self.pending.pop(self.sel, None)
        self.cfg.data["wallpaper"]["targets"].pop(self.sel, None)
        self.cfg.save()
        self.wall.reload()
        self._load_monitors()
        self._on_monitor_selected(self.sel)

    def _stop_all(self):
        self.cfg.data["wallpaper"]["targets"] = {k: v for k, v in self.cfg["wallpaper"]["targets"].items()
                                                if k == "ALL" and kind_of(v) == "image"}
        self.cfg.save()
        self.wall.stop()
        self._load_monitors()
        self.lbl_wall_status.setText(T("Живые обои остановлены", "Live wallpapers stopped"))

    # ================================================================ панель задач
    def _tab_taskbar(self):
        d = self.cfg["dock"]
        c, lay = card(T("Своя панель задач Infinity", "Infinity taskbar (dock)"),
                      T("Красивая замена панели задач: закреплённые и открытые программы, кнопка Пуск, "
                        "раскладка, звук/Wi-Fi/Bluetooth (Win+A), часы. Фон — размытие, цвет или своя "
                        "картинка/GIF. Перетащи программу или файл на панель, чтобы закрепить. "
                        "Правый клик по значку — меню.",
                        "A stylish taskbar replacement: pinned and open apps, Start button, keyboard layout, "
                        "sound/Wi-Fi/Bluetooth (Win+A), clock. Background: blur, color or your own image/GIF. "
                        "Drop an app or file on it to pin. Right-click an icon for a menu."))
        self.chk_dock = QCheckBox(T("Включить свою панель задач", "Enable Infinity taskbar"))
        self.chk_dock.setChecked(d["enabled"])
        self.cmb_dstyle = combo((("floating", T("Плавающая, по центру", "Floating, centered")),
                                 ("full", T("Во всю ширину", "Full width"))), d["style"])
        self.cmb_dbg = combo((("blur", T("Размытие", "Blur")), ("color", T("Цвет", "Color")),
                              ("image", T("Картинка / GIF", "Image / GIF"))), d["bg"])
        self.dock_color = ColorButton(d["color"])
        self.dock_img = d.get("image", "")
        self.lbl_dimg = QLabel(self.dock_img or T("Картинка не выбрана", "No image chosen"), objectName="hint")
        self.lbl_dimg.setWordWrap(True)
        self.lbl_isize, self.sl_isize = labeled_slider(22, 48, d["icon_size"],
                                                       lambda v: T("Размер значков: ", "Icon size: ") + f"{v}px")
        self.lbl_rad, self.sl_rad = labeled_slider(0, 28, d["radius"],
                                                   lambda v: T("Скругление углов: ", "Corner radius: ") + f"{v}px")
        self.cmb_wintb = combo((("autohide", T("Автоскрытие (появится, если навести вниз)",
                                               "Auto-hide (shows when you hover the bottom)")),
                                ("hide", T("Скрыть полностью", "Hide completely")),
                                ("keep", T("Оставить как есть", "Leave as is"))), d["win_taskbar"])
        self.chk_reserve = QCheckBox(T("Окна не заходят под панель", "Windows don't go under the dock"))
        self.chk_reserve.setChecked(d["reserve"])
        self.chk_dstart = QCheckBox(T("Кнопка Пуск", "Start button"))
        self.chk_dstart.setChecked(d["show_start"])
        self.chk_dlang = QCheckBox(T("Раскладка клавиатуры", "Keyboard layout"))
        self.chk_dlang.setChecked(d["show_lang"])
        self.chk_dclock = QCheckBox(T("Часы", "Clock"))
        self.chk_dclock.setChecked(d["show_clock"])
        self.chk_zoom = QCheckBox(T("Увеличение значков при наведении", "Zoom icons on hover"))
        self.chk_zoom.setChecked(d["hover_zoom"])
        self.hover_color = ColorButton(d.get("hover_color", "#2EFFFFFF"))
        self.ind_color = ColorButton(d.get("indicator_color", "#FF7F8CFF"))
        self.start_icon = d.get("start_icon", "")
        self.start_preview = QLabel()
        self.start_preview.setFixedSize(40, 40)
        self.start_preview.setStyleSheet("background: #0e0e14; border-radius: 8px;")
        self.start_preview.setAlignment(Qt.AlignCenter)
        self._update_start_preview()

        lay.addWidget(self.chk_dock)
        lay.addLayout(row(QLabel(T("Вид:", "Style:")), self.cmb_dstyle, QLabel(T("Фон:", "Background:")),
                          self.cmb_dbg, QLabel(T("Цвет:", "Color:")), self.dock_color, "stretch"))
        lay.addWidget(self.lbl_dimg)
        lay.addLayout(row(button(T("Картинка / GIF для фона…", "Background image / GIF…"), self._pick_dock_img),
                          "stretch"))
        for w in (self.lbl_isize, self.sl_isize, self.lbl_rad, self.sl_rad):
            lay.addWidget(w)
        lay.addLayout(row(QLabel(T("Панель Windows:", "Windows taskbar:")), self.cmb_wintb, "stretch"))
        lay.addWidget(self.chk_reserve)
        lay.addLayout(row(self.chk_dstart, self.chk_dlang, self.chk_dclock, self.chk_zoom, "stretch"))
        lay.addLayout(row(QLabel(T("Цвет наведения:", "Hover color:")), self.hover_color,
                          QLabel(T("Цвет активной программы:", "Active app color:")), self.ind_color, "stretch"))
        lay.addLayout(row(QLabel(T("Значок кнопки меню (слева):", "Menu button icon (left):")), self.start_preview,
                          button(T("Выбрать картинку…", "Choose image…"), self._pick_start_icon, ico="folder"),
                          button(T("Вернуть лого Infinity", "Reset to Infinity logo"), self._reset_start_icon),
                          "stretch"))
        lay.addLayout(row(button(T("Применить", "Apply"), self._apply_dock, True), "stretch"))

        c2, lay2 = card(T("Панель задач Windows", "Windows taskbar"),
                        T("Эффекты как в TranslucentTB. На Windows 10 работают полностью, на новых сборках "
                          "Windows 11 эффект может быть слабым — тогда лучше включить свою панель выше.",
                          "TranslucentTB-style effects. Fully working on Windows 10; on recent Windows 11 "
                          "builds the effect may be weak — then use the Infinity taskbar above."))
        t = self.cfg["taskbar"]
        self.cmb_tb = combo((("normal", T("Обычная", "Normal")), ("clear", T("Прозрачная", "Clear")),
                             ("tint", T("Полупрозрачная с цветом", "Tinted")), ("blur", T("Размытие", "Blur")),
                             ("acrylic", T("Акрил", "Acrylic"))), t["mode"])
        self.tb_color = ColorButton(t["color"])
        lay2.addLayout(row(QLabel(T("Эффект:", "Effect:")), self.cmb_tb, QLabel(T("Цвет:", "Color:")),
                           self.tb_color, button(T("Применить", "Apply"), self._apply_tb, True), "stretch"))
        if win32.is_windows11():
            self.cmb_search = combo(((0, T("Скрыть", "Hidden")), (1, T("Только значок", "Icon only")),
                                     (3, T("Значок и надпись", "Icon and label")),
                                     (2, T("Поле поиска", "Search box"))), win32.get_search_mode())
            self.cmb_search.currentIndexChanged.connect(
                lambda _i: self._safe(win32.set_search_mode, self.cmb_search.currentData()))
            lay2.addLayout(row(QLabel(T("Поиск:", "Search:")), self.cmb_search, "stretch"))
            chk_tv = QCheckBox(T("Кнопка «Представление задач»", "Task View button"))
            chk_tv.setChecked(win32.get_taskview())
            chk_tv.toggled.connect(lambda on: self._safe(win32.set_taskview, on))
            chk_wd = QCheckBox(T("Виджеты", "Widgets"))
            chk_wd.setChecked(win32.get_widgets())
            chk_wd.toggled.connect(lambda on: self._safe(win32.set_widgets, on))
            chk_left = QCheckBox(T("Значки слева", "Icons on the left"))
            chk_left.setChecked(win32.get_taskbar_left())
            chk_left.toggled.connect(lambda on: self._safe(win32.set_taskbar_left, on))
            lay2.addLayout(row(chk_tv, chk_wd, chk_left, "stretch"))
        return page(c, c2)

    def _safe(self, fn, *a):
        try:
            fn(*a)
        except PermissionError:
            QMessageBox.warning(self, "Infinity", T("Windows запретила менять эту настройку. Поменяй её в "
                                                     "«Параметры → Персонализация → Панель задач».",
                                                     "Windows blocked this setting. Change it in "
                                                     "Settings → Personalization → Taskbar."))
        except Exception as ex:
            QMessageBox.critical(self, "Infinity", str(ex))

    def _pick_dock_img(self):
        f, _ = QFileDialog.getOpenFileName(self, T("Фон панели", "Dock background"), "", img_filter())
        if f:
            self.dock_img = f
            self.lbl_dimg.setText(f)
            self.cmb_dbg.setCurrentIndex(self.cmb_dbg.findData("image"))

    def _apply_dock(self):
        d = self.cfg.data["dock"]
        d.update(enabled=self.chk_dock.isChecked(), style=self.cmb_dstyle.currentData(),
                 bg=self.cmb_dbg.currentData(), color=self.dock_color.hex(), image=self.dock_img,
                 icon_size=self.sl_isize.value(), radius=self.sl_rad.value(),
                 win_taskbar=self.cmb_wintb.currentData(), reserve=self.chk_reserve.isChecked(),
                 show_start=self.chk_dstart.isChecked(), show_lang=self.chk_dlang.isChecked(),
                 show_clock=self.chk_dclock.isChecked(), hover_zoom=self.chk_zoom.isChecked(),
                 hover_color=self.hover_color.hex(), indicator_color=self.ind_color.hex(),
                 start_icon=self.start_icon)
        self.cfg.save()
        if d["enabled"]:
            if self.dock.isVisible() or self.dock._enabled:
                self.dock.apply_settings()
            else:
                self.dock.set_enabled(True)
        else:
            self.dock.set_enabled(False)

    def _update_start_preview(self):
        ic = QIcon(self.start_icon) if self.start_icon and os.path.isfile(self.start_icon) else make_app_icon()
        self.start_preview.setPixmap(ic.pixmap(28, 28))

    def _pick_start_icon(self):
        f, _ = QFileDialog.getOpenFileName(self, T("Значок кнопки меню", "Menu button icon"), "",
                                           T("Картинки", "Images") + " (*.png *.ico *.jpg *.jpeg *.bmp *.svg *.gif)")
        if f:
            self.start_icon = f
            self._update_start_preview()

    def _reset_start_icon(self):
        self.start_icon = ""
        self._update_start_preview()

    def _apply_tb(self):
        self.taskbar.set(self.cmb_tb.currentData(), self.tb_color.hex())

    # ================================================================ меню и горячие клавиши
    def _tab_hotkeys(self):
        c, lay = card(T("Меню Infinity", "Infinity menu"),
                      T("Своё окно вместо «Пуска»: поиск программ, закреплённые, все программы, питание. "
                        "Открывается кнопкой с логотипом на своей панели задач, горячей клавишей или клавишей Win. "
                        "Сочетания Win+E, Win+D, Win+Shift+S и другие продолжают работать. Обычный «Пуск» "
                        "Windows — кнопкой в меню Infinity или Ctrl+Esc.",
                        "Your own window instead of Start: app search, pinned apps, all apps, power. Opens with "
                        "the logo button on the Infinity taskbar, a hotkey or the Win key. Win+E, Win+D, "
                        "Win+Shift+S and other combos keep working. The normal Windows Start is a button in the "
                        "Infinity menu or Ctrl+Esc."))
        self.chk_winkey = QCheckBox(T("Клавиша Win открывает меню Infinity", "Win key opens the Infinity menu"))
        self.chk_winkey.setChecked(self.cfg["menu"]["win_key"])
        self.chk_winkey.toggled.connect(self._toggle_winkey)
        lay.addWidget(self.chk_winkey)
        lay.addLayout(row(button(T("Открыть меню", "Open menu"), self.menu.open, ico="apps"), "stretch"))

        c2, lay2 = card(T("Горячие клавиши", "Hotkeys"),
                        T("Отметь модификаторы, выбери клавишу и действие. Для «Открыть…» укажи программу, "
                          "файл, папку или ссылку на сайт. Нажми «Сохранить».",
                          "Tick modifiers, choose a key and an action. For “Open…” set an app, file, folder "
                          "or website link. Press Save."))
        self.hk_box = QVBoxLayout()
        self.hk_box.setSpacing(6)
        self.hk_rows = []
        for hk in self.cfg["hotkeys"]:
            self._add_hk_row(hk)
        lay2.addLayout(self.hk_box)
        self.lbl_hk = QLabel("", objectName="hint")
        self.lbl_hk.setWordWrap(True)
        lay2.addLayout(row(button(T("Добавить", "Add"), lambda: self._add_hk_row({}), ico="add"),
                           button(T("Сохранить", "Save"), self._save_hotkeys, True, ico="check"), "stretch"))
        lay2.addWidget(self.lbl_hk)
        return page(c, c2)

    def _add_hk_row(self, hk):
        r = HotkeyRow(hk, self._del_hk_row)
        self.hk_rows.append(r)
        self.hk_box.addWidget(r)

    def _del_hk_row(self, r):
        self.hk_rows.remove(r)
        r.deleteLater()

    def _save_hotkeys(self):
        self.cfg.data["hotkeys"] = [r.to_dict() for r in self.hk_rows]
        self.cfg.save()
        failed = self.hotkeys.apply()
        if failed:
            self.lbl_hk.setText(T("Эти сочетания уже заняты другой программой или Windows: ",
                                  "These combos are already used by Windows or another app: ") + ", ".join(failed))
        else:
            self.lbl_hk.setText(T("Сохранено, все сочетания работают.", "Saved, all hotkeys are active."))

    def _toggle_winkey(self, on):
        self.cfg.data["menu"]["win_key"] = on
        self.cfg.save()
        self.hotkeys.apply()

    # ================================================================ терминал
    def _tab_terminal(self):
        t = self.cfg["terminal"]
        found = terminal.find_settings_files()
        c, lay = card(T("Фон Windows Terminal", "Windows Terminal background"),
                      T("Картинка или анимированный GIF на фоне Windows Terminal. Старое окно cmd без "
                        "Terminal так не умеет. Перед первым изменением создаётся резервная копия settings.json.",
                        "An image or animated GIF behind Windows Terminal. The old cmd window without "
                        "Terminal can't do this. A backup of settings.json is made before the first change."))
        st = QLabel((T("Найден Terminal:\n", "Terminal found:\n") + "\n".join(found)) if found else
                    T("Windows Terminal не найден", "Windows Terminal not found"), objectName="hint")
        st.setWordWrap(True)
        lay.addWidget(st)
        self.term_path = t["path"]
        self.lbl_term = QLabel(self.term_path or T("Картинка не выбрана", "No image chosen"), objectName="hint")
        self.lbl_term.setWordWrap(True)
        lay.addWidget(self.lbl_term)
        lay.addLayout(row(button(T("Выбрать картинку / GIF…", "Choose image / GIF…"), self._pick_term), "stretch"))
        self.lbl_img, self.sl_img = labeled_slider(5, 100, t["image_opacity"],
                                                   lambda v: T("Яркость картинки: ", "Image brightness: ") + f"{v}%")
        self.lbl_win, self.sl_win = labeled_slider(20, 100, t["window_opacity"],
                                                   lambda v: T("Непрозрачность окна: ", "Window opacity: ") + f"{v}%")
        self.cmb_stretch = combo((("uniformToFill", T("Заполнить", "Fill")), ("uniform", T("Вписать", "Fit")),
                                  ("fill", T("Растянуть", "Stretch")), ("none", T("Оригинал", "Original"))),
                                 t["stretch"])
        self.chk_acr = QCheckBox(T("Акриловое размытие окна", "Acrylic window blur"))
        self.chk_acr.setChecked(t["acrylic"])
        for w in (self.lbl_img, self.sl_img, self.lbl_win, self.sl_win):
            lay.addWidget(w)
        lay.addLayout(row(QLabel(T("Масштаб:", "Scale:")), self.cmb_stretch, "stretch"))
        lay.addWidget(self.chk_acr)
        lay.addLayout(row(button(T("Применить", "Apply"), self._apply_term, True),
                          button(T("Убрать фон", "Remove background"), self._remove_term),
                          button(T("Открыть Terminal", "Open Terminal"), self._open_term), "stretch"))
        return page(c)

    def _pick_term(self):
        f, _ = QFileDialog.getOpenFileName(self, T("Фон терминала", "Terminal background"), "", img_filter())
        if f:
            self.term_path = f
            self.lbl_term.setText(f)

    def _apply_term(self):
        if not self.term_path or not os.path.isfile(self.term_path):
            QMessageBox.warning(self, "Infinity", T("Сначала выбери картинку или GIF.", "Choose an image or GIF first."))
            return
        try:
            terminal.apply(self.term_path, self.sl_img.value(), self.cmb_stretch.currentData(),
                           self.sl_win.value(), self.chk_acr.isChecked())
        except Exception as ex:
            QMessageBox.critical(self, "Infinity", T("Не получилось: ", "Failed: ") + str(ex))
            return
        self.cfg.data["terminal"].update(path=self.term_path, image_opacity=self.sl_img.value(),
                                         window_opacity=self.sl_win.value(), acrylic=self.chk_acr.isChecked(),
                                         stretch=self.cmb_stretch.currentData())
        self.cfg.save()
        QMessageBox.information(self, "Infinity", T("Готово! Открытый Terminal обновится сам.",
                                                     "Done! An open Terminal updates by itself."))

    def _remove_term(self):
        try:
            terminal.remove()
            QMessageBox.information(self, "Infinity", T("Фон убран.", "Background removed."))
        except Exception as ex:
            QMessageBox.critical(self, "Infinity", T("Не получилось: ", "Failed: ") + str(ex))

    def _open_term(self):
        try:
            subprocess.Popen(["wt.exe"])
        except OSError:
            QMessageBox.warning(self, "Infinity", T("wt.exe не найден.", "wt.exe not found."))

    # ================================================================ тема / параметры
    def _tab_theme(self):
        th = win32.get_theme()
        c, lay = card(T("Фон окна «Параметры» Windows", "Windows Settings background"),
                      T("Windows не разрешает ставить свою картинку в окно «Параметры». Но его вид меняют "
                        "тема, цвет акцента и обои: в Windows 11 фон «Параметров» подкрашивается цветом обоев.",
                        "Windows doesn't allow a custom picture in the Settings window. Its look follows the "
                        "theme, accent color and wallpaper: on Windows 11 Settings is tinted by your wallpaper."))
        self.chk_apps_dark = QCheckBox(T("Тёмная тема для программ (и «Параметров»)", "Dark mode for apps (and Settings)"))
        self.chk_apps_dark.setChecked(not th["apps_light"])
        self.chk_sys_dark = QCheckBox(T("Тёмная тема для системы (Пуск, панель задач)", "Dark mode for Windows (Start, taskbar)"))
        self.chk_sys_dark.setChecked(not th["system_light"])
        self.chk_transp = QCheckBox(T("Эффекты прозрачности", "Transparency effects"))
        self.chk_transp.setChecked(th["transparency"])
        self.chk_acc_tb = QCheckBox(T("Цвет акцента на Пуске и панели задач", "Accent color on Start and taskbar"))
        self.chk_acc_tb.setChecked(th["accent_taskbar"])
        self.acc_color = ColorButton(th["accent"], alpha=False)
        for w in (self.chk_apps_dark, self.chk_sys_dark, self.chk_transp, self.chk_acc_tb):
            lay.addWidget(w)
        lay.addLayout(row(QLabel(T("Цвет акцента:", "Accent color:")), self.acc_color, "stretch"))
        self.sel_color = ColorButton(win32.get_selection_color(), alpha=False)
        lay.addLayout(row(QLabel(T("Цвет выделения (рамка мышкой, выделенный текст):",
                                   "Selection color (mouse drag box, selected text):")), self.sel_color,
                          button(T("По умолчанию", "Default"), self._reset_sel_color), "stretch"))
        h2 = QLabel(T("Цвет выделения полностью применится после выхода из учётной записи и входа обратно.",
                      "The selection color fully applies after you sign out and back in."), objectName="hint")
        h2.setWordWrap(True)
        lay.addWidget(h2)
        lay.addLayout(row(button(T("Применить", "Apply"), self._apply_theme, True),
                          button(T("Открыть «Параметры»", "Open Settings"),
                                 lambda: os.startfile("ms-settings:personalization")),
                          button(T("Перезапустить проводник", "Restart Explorer"), self._restart_explorer),
                          "stretch"))
        return page(c)

    def _apply_theme(self):
        self.wall.suspend_for_system_change(1800)
        try:
            win32.set_accent(self.acc_color.hex())
            win32.set_theme(not self.chk_apps_dark.isChecked(), not self.chk_sys_dark.isChecked(),
                            self.chk_transp.isChecked(), self.chk_acc_tb.isChecked())
            win32.set_selection_color(self.sel_color.hex())
            # запоминаем — Windows сбрасывает это при выходе из учётной записи, Infinity вернёт при запуске
            self.cfg.data["appearance"] = {
                "accent": self.acc_color.hex(), "apps_light": not self.chk_apps_dark.isChecked(),
                "system_light": not self.chk_sys_dark.isChecked(), "transparency": self.chk_transp.isChecked(),
                "accent_taskbar": self.chk_acc_tb.isChecked(), "selection": self.sel_color.hex()}
            self.cfg.save()
        except Exception as ex:
            QMessageBox.critical(self, "Infinity", T("Не получилось: ", "Failed: ") + str(ex))

    def _reset_sel_color(self):
        self.wall.suspend_for_system_change(1500)
        win32.reset_selection_color()
        self.sel_color.color = QColor(win32.get_selection_color())
        self.sel_color._paint()

    def _restart_explorer(self):
        r = QMessageBox.question(self, "Infinity", T("Перезапустить проводник? Панель задач на секунду пропадёт.",
                                                      "Restart Explorer? The taskbar will disappear for a second."))
        if r == QMessageBox.Yes:
            self.wall.suspend_for_system_change(4000)
            win32.restart_explorer()

    # ================================================================ верхняя панель
    def _tab_panel(self):
        p = self.cfg["panel"]
        c, lay = card(T("Верхняя выезжающая панель", "Top slide-down panel"),
                      T("Наведи мышку на полоску сверху по центру экрана — панель выедет: что играет, "
                        "Bluetooth, закреплённые программы/файлы/папки (перетащи их на панель) и заметки.",
                        "Hover the strip at the top center of the screen and the panel slides down: now playing, "
                        "Bluetooth, pinned apps/files/folders (drag them onto the panel) and notes."))
        self.chk_panel = QCheckBox(T("Включить панель", "Enable panel"))
        self.chk_panel.setChecked(p["enabled"])
        self.chk_blur = QCheckBox(T("Размытие фона под панелью", "Blur behind the panel"))
        self.chk_blur.setChecked(p["blur"])
        self.chk_hidefs = QCheckBox(T("Прятать полоску в играх и полноэкранных программах",
                                      "Hide the strip in games and fullscreen apps"))
        self.chk_hidefs.setChecked(p["hide_fullscreen"])
        self.lbl_width, self.sl_width = labeled_slider(600, 1400, p["width"],
                                                       lambda v: T("Ширина: ", "Width: ") + f"{v}px")
        for w in (self.chk_panel, self.chk_blur, self.chk_hidefs, self.lbl_width, self.sl_width):
            lay.addWidget(w)
        lay.addLayout(row(button(T("Применить", "Apply"), self._apply_panel, True), "stretch"))

        c2, lay2 = card(T("Заметки поверх экрана", "On-screen notes"),
                        T("Заметки висят поверх всех окон: двигай за верх, меняй размер за правый нижний угол, "
                          "цвет — кнопкой палитры. Всё сохраняется само.",
                          "Notes stay on top of all windows: drag by the top, resize from the bottom-right "
                          "corner, change color with the palette button. Everything saves automatically."))
        lay2.addLayout(row(button(T("Новая заметка", "New note"), self.notes.new_note, True, ico="add"),
                           button(T("Показать / скрыть все", "Show / hide all"), self.notes.toggle), "stretch"))
        return page(c, c2)

    def _apply_panel(self):
        p = self.cfg.data["panel"]
        p.update(enabled=self.chk_panel.isChecked(), blur=self.chk_blur.isChecked(),
                 hide_fullscreen=self.chk_hidefs.isChecked(), width=self.sl_width.value())
        self.cfg.save()
        self.panel.apply_settings()
        self.panel.set_enabled(p["enabled"])

    # ================================================================ общие
    def _tab_general(self):
        c, lay = card(T("Общие", "General"))
        self.cmb_lang = combo((("ru", "Русский"), ("en", "English")), self.cfg["language"])
        lay.addLayout(row(QLabel(T("Язык приложения:", "App language:")), self.cmb_lang,
                          button(T("Сменить", "Change"), self._change_lang), "stretch"))
        self.chk_splash = QCheckBox(T("Показывать экран загрузки при запуске", "Show boot screen on start"))
        self.chk_splash.setChecked(self.cfg["splash"])
        self.chk_splash.toggled.connect(lambda on: (self.cfg.data.__setitem__("splash", on), self.cfg.save()))
        lay.addWidget(self.chk_splash)
        self.chk_auto = QCheckBox(T("Запускать Infinity вместе с Windows", "Start Infinity with Windows"))
        self.chk_auto.setChecked(self.cfg["autostart"])
        self.chk_auto.toggled.connect(self._toggle_autostart)
        lay.addWidget(self.chk_auto)
        hint = QLabel(T("Закрытие этого окна не выключает программу — она остаётся в трее (значок ∞).",
                        "Closing this window doesn't quit the app — it stays in the tray (∞ icon)."), objectName="hint")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        lay.addLayout(row(button(T("Выйти из Infinity", "Quit Infinity"), QApplication.quit, ico="power"), "stretch"))

        from core.version import REPO, VERSION
        c2, lay2 = card(T("Обновления", "Updates"),
                        T("Новые версии берутся с GitHub: ", "New versions come from GitHub: ") + f"github.com/{REPO}")
        lay2.addWidget(QLabel(T("Установлена версия: ", "Installed version: ") + VERSION))
        self.chk_upd = QCheckBox(T("Проверять обновления при запуске", "Check for updates on start"))
        self.chk_upd.setChecked(self.cfg["check_updates"])
        self.chk_upd.toggled.connect(lambda on: (self.cfg.data.__setitem__("check_updates", on), self.cfg.save()))
        lay2.addWidget(self.chk_upd)
        self.lbl_upd = QLabel("", objectName="hint")
        self.lbl_upd.setWordWrap(True)
        self.btn_upd_get = button(T("Скачать обновление", "Download update"), self._open_update, True, ico="download")
        self.btn_upd_get.hide()
        lay2.addLayout(row(button(T("Проверить обновления", "Check for updates"), self.check_updates, ico="refresh"),
                           self.btn_upd_get,
                           button(T("Открыть GitHub", "Open GitHub"),
                                  lambda: QDesktopServices.openUrl(QUrl(f"https://github.com/{REPO}"))),
                           "stretch"))
        lay2.addWidget(self.lbl_upd)
        self._upd_info = None
        return page(c, c2)

    def check_updates(self):
        from core.updater import UpdateChecker
        self.lbl_upd.setText(T("Проверяю…", "Checking…"))
        self._checker = UpdateChecker()
        self._checker.done.connect(self.show_update_result)
        self._checker.start()

    def show_update_result(self, info):
        self._upd_info = info
        if not info.get("ok"):
            self.lbl_upd.setText(T("Не удалось проверить: ", "Check failed: ") + info.get("error", ""))
            self.btn_upd_get.hide()
        elif info.get("newer"):
            notes = info.get("notes", "").strip()
            self.lbl_upd.setText(T("Доступна новая версия ", "New version available: ") + info["version"]
                                 + (("\n\n" + notes[:600]) if notes else ""))
            self.btn_upd_get.show()
        elif not info.get("version"):
            self.lbl_upd.setText(T("На GitHub пока нет опубликованной версии.", "No version published on GitHub yet."))
            self.btn_upd_get.hide()
        else:
            self.lbl_upd.setText(T("У тебя последняя версия.", "You have the latest version."))
            self.btn_upd_get.hide()

    def _open_update(self):
        if self._upd_info:
            QDesktopServices.openUrl(QUrl(self._upd_info.get("download") or self._upd_info.get("url")))

    def _change_lang(self):
        lang = self.cmb_lang.currentData()
        if lang == self.cfg["language"]:
            return
        self.cfg.data["language"] = lang
        self.cfg.save()
        self.restart_requested.emit()

    def _toggle_autostart(self, on):
        try:
            win32.set_autostart(on)
            self.cfg.data["autostart"] = on
            self.cfg.save()
        except Exception as ex:
            QMessageBox.critical(self, "Infinity", T("Не получилось: ", "Failed: ") + str(ex))
