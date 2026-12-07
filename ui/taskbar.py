"""Эффект нижней панели (панели задач). Проводник постоянно сбрасывает эффект,
поэтому он переприменяется по таймеру — так же делает TranslucentTB."""
from PySide6.QtCore import QObject, QTimer

from core import win32


class TaskbarController(QObject):
    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self._timer = QTimer(self, interval=100, timeout=self._apply)

    def apply_saved(self):
        mode = self.cfg["taskbar"]["mode"]
        if mode == "normal":
            self._timer.stop()
            win32.apply_taskbar_effect("normal", "#00000000")
        else:
            self._apply()
            self._timer.start()

    def set(self, mode, color):
        self.cfg.data["taskbar"]["mode"] = mode
        self.cfg.data["taskbar"]["color"] = color
        self.cfg.save()
        self.apply_saved()

    def restore(self):
        self._timer.stop()
        win32.apply_taskbar_effect("normal", "#00000000")

    def _apply(self):
        t = self.cfg["taskbar"]
        win32.apply_taskbar_effect(t["mode"], t["color"])
