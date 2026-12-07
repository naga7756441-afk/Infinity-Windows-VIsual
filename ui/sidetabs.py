"""Боковое меню разделов в стиле GNOME Settings (вместо вкладок)."""
from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QSize, Qt, Signal
from PySide6.QtWidgets import (QGraphicsOpacityEffect, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
                               QStackedWidget, QVBoxLayout, QWidget)

from . import anim


class SideTabs(QWidget):
    currentChanged = Signal(int)

    def __init__(self, header=None):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        left = QWidget()
        left.setFixedWidth(240)
        left.setStyleSheet("background: #25252c;")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.setSpacing(0)
        if header is not None:
            ll.addWidget(header)
        self.list = QListWidget(objectName="sidebar")
        self.list.setIconSize(QSize(18, 18))
        self.list.currentRowChanged.connect(self._row_changed)
        ll.addWidget(self.list, 1)
        lay.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)
        self.title = QLabel(objectName="pageTitle")
        self.title.setAlignment(Qt.AlignCenter)
        self.title.setFixedHeight(52)
        self.title.setStyleSheet("border-bottom: 1px solid #383842;")
        rl.addWidget(self.title)
        self.stack = QStackedWidget()
        rl.addWidget(self.stack, 1)
        lay.addWidget(right, 1)
        self._rows = {}      # строка списка -> индекс страницы
        self._keys = {}      # ключ -> индекс страницы
        self._titles = []

    def addSection(self, text):
        it = QListWidgetItem(text.upper())
        it.setFlags(Qt.NoItemFlags)
        self.list.addItem(it)

    def addTab(self, widget, icon, text, key=None):
        idx = self.stack.addWidget(widget)
        it = QListWidgetItem(icon, "  " + text)
        self.list.addItem(it)
        self._rows[self.list.count() - 1] = idx
        self._titles.append(text)
        if key:
            self._keys[key] = idx
        if self.list.currentRow() < 0:
            self.list.setCurrentRow(self.list.count() - 1)
        return idx

    def _row_changed(self, row):
        idx = self._rows.get(row)
        if idx is None:
            return
        self.stack.setCurrentIndex(idx)
        self.title.setText(self._titles[idx])
        w = self.stack.currentWidget()
        if anim._cfg["enabled"]:
            eff = QGraphicsOpacityEffect(w)
            w.setGraphicsEffect(eff)
            a = QPropertyAnimation(eff, b"opacity", w)
            a.setDuration(anim._dur(0.8))
            a.setStartValue(0.0)
            a.setEndValue(1.0)
            a.setEasingCurve(QEasingCurve.OutCubic)
            a.finished.connect(lambda: w.setGraphicsEffect(None))
            a.start()
        self.currentChanged.emit(idx)

    def setCurrentIndex(self, idx):
        for row, i in self._rows.items():
            if i == idx:
                self.list.setCurrentRow(row)
                return

    def setCurrentKey(self, key):
        if key in self._keys:
            self.setCurrentIndex(self._keys[key])

    def currentWidget(self):
        return self.stack.currentWidget()
