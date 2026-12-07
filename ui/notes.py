"""Заметки поверх экрана (стикеры)."""
import uuid

from PySide6.QtCore import QObject, QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QGuiApplication, QPainter, QPainterPath
from PySide6.QtWidgets import (QHBoxLayout, QMenu, QMessageBox, QPlainTextEdit, QSizeGrip,
                               QToolButton, QVBoxLayout, QWidget)

from core.i18n import T
from .icons import set_icon


def colors():
    return {T("Жёлтая", "Yellow"): "#FFE57F", T("Зелёная", "Green"): "#A5E8B0",
            T("Голубая", "Blue"): "#9AD0FF", T("Розовая", "Pink"): "#FFA8CC",
            T("Фиолетовая", "Purple"): "#C9B5FF", T("Тёмная", "Dark"): "#24242E"}


def _is_dark(hex_color):
    c = QColor(hex_color)
    return (0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()) < 128


class NoteWindow(QWidget):
    changed = Signal()
    delete_requested = Signal(object)

    def __init__(self, data):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setStyleSheet("QWidget { background: transparent; }"
                           " QMenu { background: #20202a; color: #ECECF4; border: 1px solid #343445; padding: 4px; }"
                           " QMenu::item { padding: 6px 18px; } QMenu::item:selected { background: #7F8CFF; }")
        self.id = data.get("id") or uuid.uuid4().hex
        self.color = data.get("color", "#FFE57F")
        self._drag = None

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 6, 10, 8)
        lay.setSpacing(2)
        head = QHBoxLayout()
        head.setSpacing(2)
        self.btn_color = QToolButton()
        self.btn_color.setToolTip(T("Цвет заметки", "Note color"))
        self.btn_color.clicked.connect(self._pick_color)
        self.btn_hide = QToolButton()
        self.btn_hide.setToolTip(T("Скрыть (вернуть — через верхнюю панель)", "Hide (bring back from the top panel)"))
        self.btn_hide.clicked.connect(self.hide)
        self.btn_del = QToolButton()
        self.btn_del.setToolTip(T("Удалить заметку", "Delete note"))
        self.btn_del.clicked.connect(self._ask_delete)
        head.addWidget(self.btn_color)
        head.addStretch(1)
        head.addWidget(self.btn_hide)
        head.addWidget(self.btn_del)
        lay.addLayout(head)

        self.edit = QPlainTextEdit()
        self.edit.setPlaceholderText(T("Напиши заметку…", "Write a note…"))
        self.edit.setPlainText(data.get("text", ""))
        self.edit.textChanged.connect(self.changed)
        lay.addWidget(self.edit, 1)
        grip_row = QHBoxLayout()
        grip_row.addStretch(1)
        grip_row.addWidget(QSizeGrip(self))
        lay.addLayout(grip_row)

        self.setGeometry(data.get("x", 200), data.get("y", 200), data.get("w", 260), data.get("h", 220))
        self._apply_colors()

    def _apply_colors(self):
        fg = "#F2F2F7" if _is_dark(self.color) else "#1d1d24"
        btn = f"QToolButton {{ background: transparent; border: none; color: {fg}; font-size: 12pt; padding: 0 4px; }}" \
              f"QToolButton:hover {{ background: rgba(0,0,0,0.12); border-radius: 4px; }}"
        for b, name in ((self.btn_color, "color"), (self.btn_hide, "minimize"), (self.btn_del, "close")):
            b.setStyleSheet(btn)
            set_icon(b, name, 12, fg)
        self.edit.setStyleSheet(f"QPlainTextEdit {{ background: transparent; border: none; color: {fg};"
                                f" font-family: 'Segoe UI'; font-size: 11pt; }}")
        self.update()

    def _pick_color(self):
        m = QMenu(self)
        for name, c in colors().items():
            m.addAction(name, lambda c=c: self._set_color(c))
        m.exec(self.btn_color.mapToGlobal(QPoint(0, self.btn_color.height())))

    def _set_color(self, c):
        self.color = c
        self._apply_colors()
        self.changed.emit()

    def _ask_delete(self):
        if self.edit.toPlainText().strip():
            r = QMessageBox.question(None, T("Удалить заметку", "Delete note"),
                                     T("Удалить эту заметку навсегда?", "Delete this note forever?"))
            if r != QMessageBox.Yes:
                return
        self.delete_requested.emit(self)

    def to_dict(self):
        g = self.geometry()
        return {"id": self.id, "text": self.edit.toPlainText(), "color": self.color,
                "x": g.x(), "y": g.y(), "w": g.width(), "h": g.height()}

    # перетаскивание за верхнюю полоску
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and e.position().y() < 34:
            self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            self.move(e.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, _e):
        if self._drag is not None:
            self._drag = None
            self.changed.emit()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.changed.emit()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 12, 12)
        c = QColor(self.color)
        c.setAlpha(240)
        p.fillPath(path, c)
        p.setPen(QColor(0, 0, 0, 40))
        p.drawPath(path)


class NotesManager(QObject):
    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.windows = []
        self.visible = True
        self._save_timer = QTimer(self, singleShot=True, interval=700, timeout=self.save)
        for d in cfg["notes"]:
            self._create(d).show()

    def _create(self, data):
        w = NoteWindow(data)
        w.changed.connect(self._save_timer.start)
        w.delete_requested.connect(self._delete)
        self.windows.append(w)
        return w

    def new_note(self):
        scr = QGuiApplication.primaryScreen().availableGeometry()
        n = len(self.windows)
        data = {"x": scr.center().x() - 130 + (n % 6) * 30, "y": scr.top() + 120 + (n % 6) * 30}
        w = self._create(data)
        self.visible = True
        for x in self.windows:
            x.show()
        w.activateWindow()
        w.edit.setFocus()
        self.save()

    def toggle(self):
        # если хоть одна скрыта — показать все, иначе скрыть все
        self.visible = any(not w.isVisible() for w in self.windows)
        for w in self.windows:
            w.setVisible(self.visible)

    def _delete(self, w):
        self.windows.remove(w)
        w.close()
        w.deleteLater()
        self.save()

    def save(self):
        self.cfg.data["notes"] = [w.to_dict() for w in self.windows]
        self.cfg.save()
