"""Экспериментальные анимации окон ВСЕХ программ: сворачивание, разворачивание, открытие.

Как это работает: Windows сообщает о событиях окон (SetWinEventHook), стандартная анимация
Windows на это время выключается, а Infinity рисует свою — «живую» миниатюру окна (DWM thumbnail)
в прозрачном окне поверх экрана: при сворачивании она улетает вниз и тает, при разворачивании
вылетает снизу. Никакого внедрения в чужие программы."""
import ctypes
import time
from ctypes import wintypes as wt

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QCursor

from . import win32

user32 = win32.user32
dwmapi = win32.dwmapi
gdi32 = ctypes.WinDLL("gdi32")
kernel32 = win32.kernel32

WINEVENTPROC = ctypes.WINFUNCTYPE(None, wt.HANDLE, wt.DWORD, wt.HWND, wt.LONG, wt.LONG, wt.DWORD, wt.DWORD)
WNDPROC = ctypes.WINFUNCTYPE(wt.LPARAM, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

user32.SetWinEventHook.argtypes = [wt.DWORD, wt.DWORD, wt.HMODULE, WINEVENTPROC, wt.DWORD, wt.DWORD, wt.DWORD]
user32.SetWinEventHook.restype = wt.HANDLE
user32.UnhookWinEvent.argtypes = [wt.HANDLE]
user32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
user32.DefWindowProcW.restype = wt.LPARAM
user32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
user32.CreateWindowExW.restype = wt.HWND
user32.DestroyWindow.argtypes = [wt.HWND]
user32.GetWindowPlacement.argtypes = [wt.HWND, ctypes.c_void_p]
user32.MonitorFromRect.argtypes = [ctypes.POINTER(wt.RECT), wt.DWORD]
user32.MonitorFromRect.restype = wt.HMONITOR
gdi32.GetStockObject.argtypes = [ctypes.c_int]
gdi32.GetStockObject.restype = wt.HGDIOBJ


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
                ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
                ("lpszClassName", wt.LPCWSTR), ("hIconSm", wt.HICON)]


class WINDOWPLACEMENT(ctypes.Structure):
    _fields_ = [("length", wt.UINT), ("flags", wt.UINT), ("showCmd", wt.UINT), ("ptMinPosition", wt.POINT),
                ("ptMaxPosition", wt.POINT), ("rcNormalPosition", wt.RECT)]


class MARGINS(ctypes.Structure):
    _fields_ = [("l", ctypes.c_int), ("r", ctypes.c_int), ("t", ctypes.c_int), ("b", ctypes.c_int)]


class DWM_THUMBNAIL_PROPERTIES(ctypes.Structure):
    _fields_ = [("dwFlags", wt.DWORD), ("rcDestination", wt.RECT), ("rcSource", wt.RECT),
                ("opacity", ctypes.c_ubyte), ("fVisible", wt.BOOL), ("fSourceClientAreaOnly", wt.BOOL)]


class ANIMATIONINFO(ctypes.Structure):
    _fields_ = [("cbSize", wt.UINT), ("iMinAnimate", ctypes.c_int)]


user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
dwmapi.DwmExtendFrameIntoClientArea.argtypes = [wt.HWND, ctypes.POINTER(MARGINS)]
dwmapi.DwmRegisterThumbnail.argtypes = [wt.HWND, wt.HWND, ctypes.POINTER(wt.HANDLE)]
dwmapi.DwmUpdateThumbnailProperties.argtypes = [wt.HANDLE, ctypes.POINTER(DWM_THUMBNAIL_PROPERTIES)]
dwmapi.DwmUnregisterThumbnail.argtypes = [wt.HANDLE]


def get_native_animation():
    ai = ANIMATIONINFO(ctypes.sizeof(ANIMATIONINFO), 0)
    user32.SystemParametersInfoW(0x0048, ai.cbSize, ctypes.byref(ai), 0)
    return bool(ai.iMinAnimate)


def set_native_animation(on):
    ai = ANIMATIONINFO(ctypes.sizeof(ANIMATIONINFO), 1 if on else 0)
    user32.SystemParametersInfoW(0x0049, ai.cbSize, ctypes.byref(ai), 0x2)


_CLASS = "InfinityAnimOverlay"
_wndproc = WNDPROC(lambda h, m, w, l: user32.DefWindowProcW(h, m, w, l))
_registered = False


def _register_class():
    global _registered
    if _registered:
        return
    wc = WNDCLASSEXW()
    wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
    wc.lpfnWndProc = _wndproc
    wc.hInstance = kernel32.GetModuleHandleW(None)
    wc.hbrBackground = gdi32.GetStockObject(4)      # чёрная кисть = прозрачно при «стекле» DWM
    wc.lpszClassName = _CLASS
    user32.RegisterClassExW(ctypes.byref(wc))
    _registered = True


def ease_out(t):
    return 1 - (1 - t) ** 3


def ease_in(t):
    return t ** 3


class _Anim:
    """Одна анимация: прозрачное окно + миниатюра окна-источника."""

    def __init__(self, src, start, end, op_from, op_to, duration, easing, on_done=None):
        start = tuple(int(v) for v in start)
        end = tuple(int(v) for v in end)
        self.src, self.start, self.end = src, start, end
        self.op_from, self.op_to = op_from, op_to
        self.duration, self.easing, self.on_done = duration, easing, on_done
        l = min(start[0], end[0]) - 4
        t = min(start[1], end[1]) - 4
        r = max(start[0] + start[2], end[0] + end[2]) + 4
        b = max(start[1] + start[3], end[1] + end[3]) + 4
        self.origin = (l, t)
        _register_class()
        self.hwnd = user32.CreateWindowExW(0x8 | 0x80 | 0x08000000 | 0x20, _CLASS, "", 0x80000000,
                                           l, t, r - l, b - t, None, None, kernel32.GetModuleHandleW(None), None)
        m = MARGINS(-1, -1, -1, -1)
        dwmapi.DwmExtendFrameIntoClientArea(self.hwnd, ctypes.byref(m))
        self.thumb = wt.HANDLE()
        self.ok = self.hwnd and dwmapi.DwmRegisterThumbnail(self.hwnd, src, ctypes.byref(self.thumb)) == 0
        self.t0 = time.monotonic()
        if self.ok:
            self._frame(0.0)
            user32.ShowWindow(self.hwnd, 4)       # SW_SHOWNOACTIVATE

    def _frame(self, t):
        k = self.easing(t)
        x, y, w, h = (a + (b - a) * k for a, b in zip(self.start, self.end))
        ox, oy = self.origin
        p = DWM_THUMBNAIL_PROPERTIES()
        p.dwFlags = 0x1 | 0x4 | 0x8
        p.rcDestination = wt.RECT(int(x - ox), int(y - oy), int(x - ox + max(w, 1)), int(y - oy + max(h, 1)))
        p.opacity = int(max(0, min(255, self.op_from + (self.op_to - self.op_from) * k)))
        p.fVisible = True
        dwmapi.DwmUpdateThumbnailProperties(self.thumb, ctypes.byref(p))

    def step(self):
        """True, пока анимация идёт."""
        if not self.ok:
            self.finish()
            return False
        t = min(1.0, (time.monotonic() - self.t0) / self.duration)
        self._frame(t)
        if t >= 1.0:
            self.finish()
            return False
        return True

    def finish(self):
        if self.thumb:
            dwmapi.DwmUnregisterThumbnail(self.thumb)
            self.thumb = None
        if self.hwnd:
            user32.DestroyWindow(self.hwnd)
            self.hwnd = None
        if self.on_done:
            cb, self.on_done = self.on_done, None
            try:
                cb()
            except Exception:
                pass


class WindowAnimator(QObject):
    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.hooks = []
        self.anims = []
        self._proc = WINEVENTPROC(self._on_event)
        self._timer = QTimer(self, interval=12, timeout=self._tick)
        self._native_before = None
        self._recent = {}

    # ------------------------------------------------------------ вкл / выкл
    def apply(self):
        a = self.cfg["animations"]
        self.stop_hooks()
        ranges = []
        if a.get("system_minimize"):
            ranges.append((0x0016, 0x0017))          # MINIMIZESTART..MINIMIZEEND
        if a.get("system_open"):
            ranges.append((0x8002, 0x8002))          # OBJECT_SHOW
        for lo, hi in ranges:
            h = user32.SetWinEventHook(lo, hi, None, self._proc, 0, 0, 0x0002)  # OUTOFCONTEXT|SKIPOWNPROCESS
            if h:
                self.hooks.append(h)
        if a.get("system_minimize"):
            if self._native_before is None:
                self._native_before = get_native_animation()
            set_native_animation(False)
        elif self._native_before is not None:
            set_native_animation(self._native_before)
            self._native_before = None

    def stop_hooks(self):
        for h in self.hooks:
            user32.UnhookWinEvent(h)
        self.hooks = []

    def shutdown(self):
        self.stop_hooks()
        self.restore_hidden()
        for a in self.anims:
            a.finish()
        self.anims = []
        if self._native_before is not None:
            set_native_animation(self._native_before)
            self._native_before = None

    # ------------------------------------------------------------ события
    def _speed(self):
        return {"fast": 0.16, "normal": 0.24, "slow": 0.36}.get(self.cfg["animations"].get("speed", "normal"), 0.24)

    def _on_event(self, _hook, event, hwnd, id_obj, id_child, _thr, _time):
        if id_obj != 0 or id_child != 0 or not hwnd:
            return
        try:
            if not win32.is_app_window(hwnd):
                return
            a = self.cfg["animations"]
            if event == 0x0016 and a.get("system_minimize"):
                QTimer.singleShot(0, lambda: self._minimize(hwnd))
            elif event == 0x0017 and a.get("system_minimize"):
                QTimer.singleShot(0, lambda: self._restore(hwnd))
            elif event == 0x8002 and a.get("system_open"):
                now = time.monotonic()
                if now - self._recent.get(hwnd, 0) > 1.0:
                    self._recent[hwnd] = now
                    QTimer.singleShot(30, lambda: self._open(hwnd))
        except Exception:
            pass

    def _normal_rect(self, hwnd):
        wp = WINDOWPLACEMENT()
        wp.length = ctypes.sizeof(WINDOWPLACEMENT)
        if not user32.GetWindowPlacement(hwnd, ctypes.byref(wp)):
            return None
        r = wp.rcNormalPosition
        mon = user32.MonitorFromRect(ctypes.byref(r), 2)
        mi = win32._monitor_info(mon)
        if not mi:
            return None
        work, m = mi.rcWork, mi.rcMonitor
        if wp.flags & 0x2:                    # будет развёрнуто на весь экран
            return (work.left, work.top, work.right - work.left, work.bottom - work.top)
        dx, dy = work.left - m.left, work.top - m.top
        return (r.left + dx, r.top + dy, r.right - r.left, r.bottom - r.top)

    def _dock_point(self, rect):
        pos = QCursor.pos()
        dpr = 1.0
        try:
            from PySide6.QtGui import QGuiApplication
            dpr = QGuiApplication.primaryScreen().devicePixelRatio()
        except Exception:
            pass
        px, py = pos.x() * dpr, pos.y() * dpr
        mi = win32._monitor_info(user32.MonitorFromRect(ctypes.byref(wt.RECT(*[int(v) for v in (
            rect[0], rect[1], rect[0] + rect[2], rect[1] + rect[3])])), 2))
        if not mi:
            return rect[0] + rect[2] / 2, rect[1] + rect[3]
        m = mi.rcMonitor
        if py > m.bottom - 90 and m.left <= px <= m.right:
            return px, m.bottom - 24
        return (m.left + m.right) / 2, m.bottom - 24

    def _run(self, anim):
        if anim.ok:
            self.anims.append(anim)
            if not self._timer.isActive():
                self._timer.start()

    def _tick(self):
        alive = []
        for a in self.anims:
            try:
                if a.step():
                    alive.append(a)
            except Exception:
                a.finish()
        self.anims = alive
        if not self.anims:
            self._timer.stop()

    def _minimize(self, hwnd):
        r = self._normal_rect(hwnd)
        if not r:
            return
        cx, cy = self._dock_point(r)
        end = (cx - r[2] * 0.06, cy - r[3] * 0.06, r[2] * 0.12, r[3] * 0.12)
        try:
            self._run(_Anim(hwnd, r, end, 255, 0, self._speed(), ease_in))
        except Exception:
            pass

    def restore_hidden(self):
        """Вернуть видимость ТОЛЬКО тем окнам, которые спрятала сама Infinity."""
        n = 0
        for hwnd in list(getattr(self, "_layered_added", {})):
            try:
                if win32.is_window(hwnd):
                    self._set_alpha(hwnd, 255)
                    win32.redraw(hwnd)
                    n += 1
            except Exception:
                pass
            self._layered_added.pop(hwnd, None)
        return n

    def _set_alpha(self, hwnd, alpha):
        ex = win32._GetWL(hwnd, -20)
        if alpha >= 255:
            if ex & 0x80000 and getattr(self, "_layered_added", {}).pop(hwnd, False):
                win32.user32.SetLayeredWindowAttributes(hwnd, 0, 255, 0x2)
                win32._SetWL(hwnd, -20, ex & ~0x80000)
            elif ex & 0x80000:
                win32.user32.SetLayeredWindowAttributes(hwnd, 0, 255, 0x2)
            return
        if ex & 0x80000 and hwnd not in getattr(self, "_layered_added", {}):
            return            # чужое «слоистое» окно — не трогаем никогда
        if not ex & 0x80000:
            self.__dict__.setdefault("_layered_added", {})[hwnd] = True
            win32._SetWL(hwnd, -20, ex | 0x80000)
        win32.user32.SetLayeredWindowAttributes(hwnd, 0, alpha, 0x2)

    def _appear(self, hwnd, start, end):
        smooth = self.cfg["animations"].get("hide_during", True)
        state = {"done": False}

        def done():
            if state["done"]:
                return
            state["done"] = True
            if smooth:
                try:
                    self._set_alpha(hwnd, 255)
                    win32.redraw(hwnd)
                except Exception:
                    pass

        # окна, которые сами по себе «слоистые» (прозрачные/со своей отрисовкой), не трогаем —
        # иначе они могут остаться невидимыми
        if smooth and win32._GetWL(hwnd, -20) & 0x80000:
            smooth = False
        if smooth:
            try:
                self._set_alpha(hwnd, 0)
            except Exception:
                smooth = False
        # страховка: окно в любом случае станет видимым, даже если анимация сломается
        QTimer.singleShot(int(self._speed() * 1000) + 400, done)
        try:
            anim = _Anim(hwnd, start, end, 0, 255, self._speed(), ease_out, done)
        except Exception:
            done()
            return
        if anim.ok:
            self._run(anim)
        else:
            done()

    def _restore(self, hwnd):
        r = win32.window_rect(hwnd)
        if not r:
            return
        cx, cy = self._dock_point(r)
        start = (cx - r[2] * 0.06, cy - r[3] * 0.06, r[2] * 0.12, r[3] * 0.12)
        self._appear(hwnd, start, r)

    def _open(self, hwnd):
        r = win32.window_rect(hwnd)
        if not r or r[2] < 120 or r[3] < 80:
            return
        s = 0.9
        start = (r[0] + r[2] * (1 - s) / 2, r[1] + r[3] * (1 - s) / 2 + 20, r[2] * s, r[3] * s)
        self._appear(hwnd, start, r)
