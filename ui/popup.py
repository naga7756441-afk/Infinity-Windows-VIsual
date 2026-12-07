"""Красивое всплывающее меню Infinity (размытие, скругление, плавное появление)."""
from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer
from PySide6.QtWidgets import QMenu

from core import win32
from . import anim

MENU_QSS = """
QMenu { background: rgba(28,28,36,215); border: 1px solid rgba(255,255,255,0.10); border-radius: 12px; padding: 6px; }
QMenu::item { padding: 8px 26px 8px 10px; border-radius: 7px; color: #EDEDF2; background: transparent; }
QMenu::item:selected { background: HOVER; color: white; }
QMenu::item:disabled { color: #77778a; }
QMenu::icon { padding-left: 8px; }
QMenu::separator { height: 1px; background: rgba(255,255,255,0.10); margin: 5px 10px; }
QMenu::right-arrow { width: 10px; height: 10px; }
"""


def infinity_menu(parent=None, hover="#5A7F8CFF"):
    m = QMenu(parent)
    m.setAttribute(Qt.WA_TranslucentBackground)
    m.setWindowFlag(Qt.FramelessWindowHint, True)
    m.setWindowFlag(Qt.NoDropShadowWindowHint, True)
    from PySide6.QtGui import QColor
    c = QColor(hover)
    m.setStyleSheet(MENU_QSS.replace("HOVER", f"rgba({c.red()},{c.green()},{c.blue()},{max(c.alpha(), 60)})"))
    m.aboutToShow.connect(lambda: QTimer.singleShot(0, lambda: _decorate(m)))
    return m


def _decorate(m):
    try:
        h = int(m.winId())
        win32.set_window_accent(h, 3, 0)
        win32.set_round_corners(h, True)
    except Exception:
        pass
    if anim._cfg["enabled"]:
        m.setWindowOpacity(0.0)
        a = QPropertyAnimation(m, b"windowOpacity", m)
        a.setDuration(anim._dur(0.7))
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.setEasingCurve(QEasingCurve.OutCubic)
        a.start()


def submenu(parent_menu, title, icon=None):
    sm = infinity_menu(parent_menu)
    sm.setTitle(title)
    if icon is not None:
        sm.setIcon(icon)
    parent_menu.addMenu(sm)
    return sm
