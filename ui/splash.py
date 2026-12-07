"""Экран загрузки Infinity (анимация boot.gif)."""
from PySide6.QtCore import QPropertyAnimation, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QMovie, QPainter, QPainterPath
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from core.paths import asset


class Splash(QWidget):
    def __init__(self, duration=2600):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.SplashScreen)
        self.setAttribute(Qt.WA_TranslucentBackground)
        w, h = 640, 360
        self.resize(w, h)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel()
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setStyleSheet("background: transparent;")
        lay.addWidget(self.label)
        self.movie = QMovie(asset("boot.gif"))
        self.movie.setScaledSize(QSize(w, h))
        self.label.setMovie(self.movie)
        scr = QGuiApplication.primaryScreen().geometry()
        self.move(scr.center().x() - w // 2, scr.center().y() - h // 2)
        self.duration = duration
        self._fade = QPropertyAnimation(self, b"windowOpacity", self)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 22, 22)
        p.fillPath(path, QColor(0, 0, 0))

    def run(self, on_done):
        """Показывает заставку, потом плавно скрывает и вызывает on_done."""
        self.setWindowOpacity(0.0)
        self.show()
        self.movie.start()
        self._fade.setDuration(250)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._fade.start()

        def finish():
            self._fade.stop()
            self._fade.setDuration(350)
            self._fade.setStartValue(1.0)
            self._fade.setEndValue(0.0)
            self._fade.finished.connect(lambda: (self.movie.stop(), self.close(), on_done()))
            self._fade.start()

        QTimer.singleShot(self.duration, finish)
