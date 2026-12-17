"""Глобальные горячие клавиши (RegisterHotKey) и перехват клавиши Win."""
from ctypes import wintypes as wt

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QWidget

from core import win32
from core.i18n import T

KEYS = ([(chr(c), c) for c in range(ord("A"), ord("Z") + 1)]
        + [(str(d), 0x30 + d) for d in range(10)]
        + [(f"F{i}", 0x6F + i) for i in range(1, 13)]
        + [("Space", 0x20), ("Enter", 0x0D), ("Tab", 0x09), ("Esc", 0x1B), ("Backspace", 0x08),
           ("Delete", 0x2E), ("Insert", 0x2D), ("Home", 0x24), ("End", 0x23), ("PageUp", 0x21),
           ("PageDown", 0x22), ("Left", 0x25), ("Up", 0x26), ("Right", 0x27), ("Down", 0x28),
           ("Num0", 0x60), ("Num1", 0x61), ("Num2", 0x62), ("Num3", 0x63), ("Num4", 0x64),
           ("Num5", 0x65), ("Num6", 0x66), ("Num7", 0x67), ("Num8", 0x68), ("Num9", 0x69),
           ("`", 0xC0), ("-", 0xBD), ("=", 0xBB), ("[", 0xDB), ("]", 0xDD), (";", 0xBA),
           ("'", 0xDE), (",", 0xBC), (".", 0xBE), ("/", 0xBF), ("\\", 0xDC),
           ("PrintScreen", 0x2C), ("Pause", 0x13)])
VK = dict(KEYS)


def actions():
    return [
        ("open", T("Открыть программу / файл / папку / сайт", "Open app / file / folder / website")),
        ("menu", T("Меню Infinity", "Infinity menu")),
        ("top_panel", T("Верхняя панель (открыть/закрыть)", "Top panel (toggle)")),
        ("new_note", T("Новая заметка", "New note")),
        ("toggle_notes", T("Показать / скрыть заметки", "Show / hide notes")),
        ("media_toggle", T("Музыка: пауза / играть", "Music: play / pause")),
        ("media_next", T("Музыка: следующий трек", "Music: next track")),
        ("media_prev", T("Музыка: предыдущий трек", "Music: previous track")),
        ("toggle_dock", T("Своя панель задач вкл/выкл", "Toggle Infinity taskbar")),
        ("wallpaper_pause", T("Живые обои: пауза / продолжить", "Live wallpaper: pause / resume")),
        ("settings", T("Настройки Infinity", "Infinity settings")),
        ("explorer", T("Infinity Explorer (файлы)", "Infinity Explorer (files)")),
        ("quick", T("Быстрые настройки", "Quick settings")),
        ("taskmgr", T("Диспетчер задач Infinity", "Infinity Task Manager")),
        ("store", "W1X Store"),
    ]


def combo_text(hk):
    names = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "win": "Win"}
    return " + ".join([names[m] for m in ("ctrl", "alt", "shift", "win") if m in hk.get("mods", [])]
                      + [hk.get("key", "")])


class HotkeyManager(QWidget):
    """Невидимое окно, которое получает WM_HOTKEY."""
    triggered = Signal(dict)
    win_pressed = Signal()
    win_combo = Signal(str)
    panic = Signal()
    task_manager = Signal()          # Ctrl+Shift+Esc
    desktop_right_click = Signal(int, int)

    def __init__(self, cfg):
        super().__init__(None, Qt.Tool)
        self.cfg = cfg
        self.hwnd = int(self.winId())
        self._ids = {}
        self.failed = []
        self.hook = win32.WinKeyHook(lambda: QTimer.singleShot(0, self.win_pressed.emit))
        self.mouse = win32.MouseRightHook(
            lambda x, y: QTimer.singleShot(0, lambda: self.desktop_right_click.emit(x, y)))

    def apply(self):
        for hid in list(self._ids):
            win32.unregister_hotkey(self.hwnd, hid)
        self._ids.clear()
        self.failed = []
        win32.unregister_hotkey(self.hwnd, 9999)
        win32.register_hotkey(self.hwnd, 9999, ["ctrl", "alt", "shift"], 0x53)
        for hid in (9001, 9002, 9003, 9004):
            win32.unregister_hotkey(self.hwnd, hid)
        for i, hk in enumerate(self.cfg["hotkeys"], 1):
            vk = VK.get(hk.get("key"))
            if not vk or not hk.get("mods"):
                continue
            if win32.register_hotkey(self.hwnd, i, hk["mods"], vk):
                self._ids[i] = hk
            else:
                self.failed.append(combo_text(hk))
        combos = {}
        wc = self.cfg["win_combos"]
        for key, vk in (("explorer", 0x45), ("quick", 0x41), ("settings", 0x49)):   # E, A, I
            if wc.get(key):
                combos[vk] = (lambda k=key: QTimer.singleShot(0, lambda: self.win_combo.emit(k)))
        self.hook.combos = combos
        self.hook.solo = bool(self.cfg["menu"].get("win_key"))
        tm = bool(self.cfg["win_combos"].get("taskmgr", True))
        self.hook.ctrl_shift_esc = (lambda: QTimer.singleShot(0, self.task_manager.emit)) if tm else None
        if self.hook.solo or combos or tm:
            self.hook.start()
        else:
            self.hook.stop()
        self.mouse.stop()      # перехват правого клика больше не используется (меню через реестр Windows)
        return self.failed

    def stop(self):
        for hid in list(self._ids):
            win32.unregister_hotkey(self.hwnd, hid)
        self._ids.clear()
        win32.unregister_hotkey(self.hwnd, 9999)
        self.hook.stop()
        self.mouse.stop()

    def nativeEvent(self, event_type, message):
        try:
            msg = wt.MSG.from_address(int(message))
            if msg.message == 0x0312 and int(msg.wParam) == 9999:
                self.panic.emit()
                return True, 0
            if msg.message == 0x0312:
                hk = self._ids.get(int(msg.wParam))
                if hk:
                    self.triggered.emit(dict(hk))
                    return True, 0
        except Exception:
            pass
        return False, 0
