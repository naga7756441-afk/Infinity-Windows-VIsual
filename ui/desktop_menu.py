"""Своё меню правого клика по рабочему столу."""
import os
import subprocess

from PySide6.QtCore import QObject, QPoint, QTimer, Signal
from PySide6.QtGui import QCursor

from core import win32
from core.i18n import T
from .icons import icon
from .popup import infinity_menu, submenu


def desktop_dir():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders") as k:
            return winreg.QueryValueEx(k, "Desktop")[0]
    except OSError:
        return os.path.join(os.path.expanduser("~"), "Desktop")


def unique_name(folder, base, ext=""):
    path = os.path.join(folder, base + ext)
    n = 2
    while os.path.exists(path):
        path = os.path.join(folder, f"{base} ({n}){ext}")
        n += 1
    return path


class DesktopMenu(QObject):
    open_settings = Signal(str)
    open_menu = Signal()
    open_explorer = Signal(str)
    open_quick = Signal()

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self._menu = None

    def handle_click(self, x, y):
        try:
            # клик по значку — отдаём обычному меню Windows
            if win32.desktop_icon_at(x, y):
                win32.native_right_click(x, y)
                return
            self.show_at(x, y)
        except Exception:
            import traceback
            from core.log import log
            log("desktop menu: " + traceback.format_exc())
            win32.native_right_click(x, y)      # если что-то сломалось — обычное меню Windows

    def _focus_desktop(self):
        dv = win32.desktop_defview()
        if dv:
            lv = win32.user32.FindWindowExW(dv, None, "SysListView32", None)
            win32.activate_window(win32.user32.GetParent(dv) or dv)
            return lv
        return None

    def _keys(self, *vks):
        self._focus_desktop()
        QTimer.singleShot(80, lambda: win32.press_keys(*vks))

    def show_at(self, x, y):
        m = infinity_menu(None, self.cfg["dock"].get("hover_color", "#5A7F8CFF"))
        self._menu = m

        view = submenu(m, T("Вид", "View"), icon("apps"))
        view.addAction(T("Крупные значки", "Large icons"), lambda: self._keys(0x11, 0x10, 0x32))
        view.addAction(T("Обычные значки", "Medium icons"), lambda: self._keys(0x11, 0x10, 0x33))
        view.addAction(T("Мелкие значки", "Small icons"), lambda: self._keys(0x11, 0x10, 0x34))
        view.addSeparator()
        view.addAction(T("Показать / скрыть значки", "Show / hide icons"), lambda: win32.desktop_command(0x7402))
        m.addAction(icon("refresh"), T("Обновить", "Refresh"), lambda: win32.desktop_command(0x7103))
        m.addSeparator()
        new = submenu(m, T("Создать", "New"), icon("add"))
        new.addAction(icon("folder"), T("Папку", "Folder"), self._new_folder)
        new.addAction(icon("note"), T("Текстовый документ", "Text document"), self._new_text)
        m.addSeparator()
        m.addAction(icon("monitor"), T("Сменить обои", "Change wallpaper"), lambda: self.open_settings.emit("wallpaper"))
        m.addAction(icon("color"), T("Персонализация Infinity", "Infinity personalization"),
                    lambda: self.open_settings.emit("theme"))
        m.addAction(icon("settings"), T("Параметры экрана", "Display settings"),
                    lambda: os.startfile("ms-settings:display"))
        m.addSeparator()
        m.addAction(icon("explorer"), T("Открыть в Infinity Explorer", "Open in Infinity Explorer"),
                    lambda: self.open_explorer.emit(desktop_dir()))
        m.addAction(icon("terminal"), T("Открыть в Терминале", "Open in Terminal"), self._terminal)
        m.addSeparator()
        m.addAction(icon("apps"), T("Меню Infinity", "Infinity menu"), self.open_menu.emit)
        m.addAction(icon("volume"), T("Быстрые настройки", "Quick settings"), self.open_quick.emit)
        m.addAction(icon("open"), T("Открыть Infinity", "Open Infinity"), lambda: self.open_settings.emit(""))
        m.addSeparator()
        m.addAction(icon("open"), T("Показать другие параметры (Windows)", "Show more options (Windows)"),
                    lambda: QTimer.singleShot(120, lambda: win32.native_right_click(x, y)))
        # чтобы меню не закрылось сразу, сначала делаем Infinity активной программой
        helper = self._helper()
        helper.show()
        win32.activate_window(int(helper.winId()))
        helper.activateWindow()
        pos = QCursor.pos()
        m.exec(QPoint(pos.x(), pos.y()))
        helper.hide()

    def _helper(self):
        if not hasattr(self, "_help_win"):
            from PySide6.QtCore import Qt
            from PySide6.QtWidgets import QWidget
            w = QWidget(None, Qt.FramelessWindowHint | Qt.Tool)
            w.setAttribute(Qt.WA_TranslucentBackground)
            w.setGeometry(-10, -10, 1, 1)
            self._help_win = w
        return self._help_win

    def _new_folder(self):
        p = unique_name(desktop_dir(), T("Новая папка", "New folder"))
        try:
            os.makedirs(p)
        except OSError:
            pass
        win32.desktop_command(0x7103)

    def _new_text(self):
        p = unique_name(desktop_dir(), T("Новый текстовый документ", "New Text Document"), ".txt")
        try:
            open(p, "w", encoding="utf-8").close()
        except OSError:
            pass
        win32.desktop_command(0x7103)

    def _terminal(self):
        try:
            subprocess.Popen(["wt.exe", "-d", desktop_dir()])
        except OSError:
            subprocess.Popen(["cmd.exe"], cwd=desktop_dir(), creationflags=0x10)
