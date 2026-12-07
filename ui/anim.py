"""Анимации появления/скрытия окон Infinity."""
from PySide6.QtCore import QEasingCurve, QParallelAnimationGroup, QPoint, QPropertyAnimation, QTimer

DURATION = {"fast": 120, "normal": 200, "slow": 320}
_cfg = {"enabled": True, "speed": "normal"}
_running = {}


def configure(enabled=True, speed="normal"):
    _cfg["enabled"] = enabled
    _cfg["speed"] = speed


def _dur(scale=1.0):
    return int(DURATION.get(_cfg["speed"], 200) * scale)


def show(w, mode="pop", offset=18):
    """Показать окно с анимацией. mode: pop (снизу + проявление), down (сверху), fade."""
    if not _cfg["enabled"]:
        w.setWindowOpacity(1.0)
        w.show()
        return
    old = _running.pop(id(w), None)
    if old:
        old.stop()
    end = w.pos()
    start = QPoint(end)
    if mode == "pop":
        start.setY(end.y() + offset)
    elif mode == "down":
        start.setY(end.y() - offset)
    w.setWindowOpacity(0.0)
    w.move(start)
    w.show()
    g = QParallelAnimationGroup(w)
    a = QPropertyAnimation(w, b"windowOpacity", w)
    a.setDuration(_dur())
    a.setStartValue(0.0)
    a.setEndValue(1.0)
    a.setEasingCurve(QEasingCurve.OutCubic)
    g.addAnimation(a)
    if mode != "fade":
        b = QPropertyAnimation(w, b"pos", w)
        b.setDuration(_dur())
        b.setStartValue(start)
        b.setEndValue(end)
        b.setEasingCurve(QEasingCurve.OutBack if mode == "pop" else QEasingCurve.OutCubic)
        g.addAnimation(b)
    _running[id(w)] = g
    g.finished.connect(lambda: _running.pop(id(w), None))
    g.start()


def hide(w, mode="pop", offset=14, after=None):
    """Скрыть окно с анимацией (после — вызвать after, если передан)."""
    if not _cfg["enabled"] or not w.isVisible():
        w.hide()
        w.setWindowOpacity(1.0)
        if after:
            after()
        return
    old = _running.pop(id(w), None)
    if old:
        old.stop()
    start = w.pos()
    end = QPoint(start)
    if mode == "pop":
        end.setY(start.y() + offset)
    elif mode == "down":
        end.setY(start.y() - offset)
    g = QParallelAnimationGroup(w)
    a = QPropertyAnimation(w, b"windowOpacity", w)
    a.setDuration(_dur(0.75))
    a.setStartValue(w.windowOpacity())
    a.setEndValue(0.0)
    g.addAnimation(a)
    if mode != "fade":
        b = QPropertyAnimation(w, b"pos", w)
        b.setDuration(_dur(0.75))
        b.setStartValue(start)
        b.setEndValue(end)
        b.setEasingCurve(QEasingCurve.InCubic)
        g.addAnimation(b)

    def done():
        _running.pop(id(w), None)
        w.hide()
        w.move(start)
        w.setWindowOpacity(1.0)
        if after:
            after()
    g.finished.connect(done)
    _running[id(w)] = g
    g.start()


def fade_in_window(w):
    """Для обычных окон (настройки, проводник): мягкое проявление."""
    if not _cfg["enabled"]:
        w.show()
        return
    w.setWindowOpacity(0.0)
    w.show()
    a = QPropertyAnimation(w, b"windowOpacity", w)
    a.setDuration(_dur())
    a.setStartValue(0.0)
    a.setEndValue(1.0)
    a.setEasingCurve(QEasingCurve.OutCubic)
    a.start()
    _running[id(w)] = a
    QTimer.singleShot(_dur() + 50, lambda: _running.pop(id(w), None))
