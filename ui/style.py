from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPixmap

ACCENT = "#7F8CFF"

# Стиль в духе Linux (GNOME / Adwaita, тёмный)
BG = "#1d1d22"
SIDEBAR = "#25252c"
CARD = "#2c2c34"
BORDER = "#383842"
APP_QSS = f"""
QWidget {{ background: {BG}; color: #EDEDF2; font-family: 'Segoe UI Variable Text', 'Segoe UI'; font-size: 10pt; }}
QListWidget#sidebar {{ background: {SIDEBAR}; border: none; border-right: 1px solid {BORDER}; padding: 8px 6px; outline: none; }}
QListWidget#sidebar::item {{ padding: 8px 10px; border-radius: 9px; margin: 1px 0; color: #d6d6e0; }}
QListWidget#sidebar::item:hover {{ background: rgba(255,255,255,0.06); }}
QListWidget#sidebar::item:selected {{ background: rgba(127,140,255,0.22); color: white; }}
QListWidget#sidebar::item:disabled {{ color: #7d7d90; background: transparent; padding-top: 14px; font-size: 8.5pt; font-weight: 600; }}
QLabel#pageTitle {{ font-size: 15pt; font-weight: 600; background: transparent; }}
QPushButton {{ background: #34343e; border: 1px solid #40404c; border-radius: 9px; padding: 7px 14px; }}
QPushButton:hover {{ background: #3d3d49; border-color: {ACCENT}; }}
QPushButton:pressed {{ background: #2e2e37; }}
QPushButton#primary {{ background: {ACCENT}; color: #0f0f16; border: none; font-weight: 600; }}
QPushButton#primary:hover {{ background: #9aa4ff; }}
QPushButton#danger {{ background: #5a2630; border: 1px solid #7a3340; }}
QComboBox, QLineEdit, QSpinBox {{ background: #26262e; border: 1px solid #40404c; border-radius: 8px; padding: 6px 9px; }}
QComboBox:focus, QLineEdit:focus {{ border-color: {ACCENT}; }}
QComboBox QAbstractItemView {{ background: #26262e; selection-background-color: {ACCENT}; border: 1px solid #40404c; }}
QCheckBox {{ spacing: 8px; background: transparent; }}
QCheckBox::indicator {{ width: 34px; height: 18px; border-radius: 9px; background: #44444f; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; }}
QRadioButton {{ background: transparent; }}
QSlider::groove:horizontal {{ height: 4px; background: #44444f; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: white; width: 16px; margin: -6px 0; border-radius: 8px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QLabel#hint {{ color: #9a9aae; font-size: 9pt; background: transparent; }}
QLabel#title {{ font-size: 11.5pt; font-weight: 600; background: transparent; }}
QFrame#card {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 12px; }}
QFrame#card QLabel, QFrame#card QCheckBox, QFrame#card QRadioButton {{ background: transparent; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: rgba(255,255,255,0.18); border-radius: 4px; min-height: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 8px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: rgba(255,255,255,0.18); border-radius: 4px; min-width: 30px; }}
QMenu {{ background: #26262e; border: 1px solid #40404c; padding: 5px; border-radius: 10px; }}
QMenu::item {{ padding: 7px 22px 7px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {ACCENT}; color: #0f0f16; }}
QMenu::separator {{ height: 1px; background: #40404c; margin: 4px 8px; }}
QToolTip {{ background: #26262e; color: #EDEDF2; border: 1px solid #40404c; padding: 4px; }}
QTreeView, QListView {{ background: {BG}; border: none; outline: none; }}
QTreeView::item, QListView::item {{ border-radius: 6px; padding: 3px; }}
QTreeView::item:hover, QListView::item:hover {{ background: rgba(255,255,255,0.06); }}
QTreeView::item:selected, QListView::item:selected {{ background: rgba(127,140,255,0.35); color: white; }}
QHeaderView::section {{ background: {BG}; color: #9a9aae; border: none; border-bottom: 1px solid {BORDER}; padding: 6px; }}
QStatusBar {{ background: {SIDEBAR}; color: #9a9aae; }}
"""



def make_app_icon(size=64):
    from core.paths import asset
    pm = QPixmap(asset("logo.png"))
    if not pm.isNull():
        return QIcon(pm)
    # запасной вариант, если файла нет
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(0, 0, size, size)
    g.setColorAt(0, QColor("#5FF8FF"))
    g.setColorAt(1, QColor("#8C7BFF"))
    path = QPainterPath()
    path.addRoundedRect(QRectF(2, 2, size - 4, size - 4), size * 0.2, size * 0.2)
    p.fillPath(path, g)
    f = QFont("Segoe UI", int(size * 0.5))
    p.setFont(f)
    p.setPen(QColor("white"))
    p.drawText(pm.rect(), Qt.AlignCenter, "\u221E")
    p.end()
    return QIcon(pm)


def logo_pixmap(name="logo_text.png", height=40):
    from core.paths import asset
    pm = QPixmap(asset(name))
    if pm.isNull():
        return pm
    pm = pm.scaledToHeight(height * 2, Qt.SmoothTransformation)
    pm.setDevicePixelRatio(2)
    return pm


def build_qss():
    """APP_QSS + переключатели в стиле GNOME (картинки рисуются при запуске)."""
    import os
    from core.config import MEDIA_DIR
    os.makedirs(MEDIA_DIR, exist_ok=True)
    paths = {}
    for name, on in (("sw_on", True), ("sw_off", False)):
        pm = QPixmap(76, 40)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(ACCENT if on else "#4a4a56"))
        p.drawRoundedRect(QRectF(2, 4, 72, 32), 16, 16)
        p.setBrush(QColor("white"))
        p.drawEllipse(QRectF(44 if on else 6, 8, 24, 24))
        p.end()
        path = os.path.join(MEDIA_DIR, name + ".png")
        pm.save(path)
        paths[name] = path.replace("\\", "/")
    return APP_QSS + (
        "QCheckBox::indicator { width: 38px; height: 20px; background: transparent; border: none; }"
        f" QCheckBox::indicator:unchecked {{ image: url({paths['sw_off']}); }}"
        f" QCheckBox::indicator:checked {{ image: url({paths['sw_on']}); }}")
