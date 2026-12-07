"""Обычные (картинка) обои на каждый монитор — силами самой Windows (IDesktopWallpaper).
Никаких своих окон на рабочем столе, поэтому ничего не может стать чёрным."""
import ctypes
from ctypes import wintypes as wt

try:
    import comtypes
    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown
    from comtypes.client import CreateObject

    class IDesktopWallpaper(IUnknown):
        _iid_ = GUID("{B92B56A9-8B55-4E14-9A89-0199BBB6F93B}")
        _methods_ = [
            COMMETHOD([], HRESULT, "SetWallpaper", (["in"], wt.LPCWSTR, "monitorID"), (["in"], wt.LPCWSTR, "wallpaper")),
            COMMETHOD([], HRESULT, "GetWallpaper", (["in"], wt.LPCWSTR, "monitorID"),
                      (["out"], ctypes.POINTER(wt.LPWSTR), "wallpaper")),
            COMMETHOD([], HRESULT, "GetMonitorDevicePathAt", (["in"], wt.UINT, "monitorIndex"),
                      (["out"], ctypes.POINTER(wt.LPWSTR), "monitorID")),
            COMMETHOD([], HRESULT, "GetMonitorDevicePathCount", (["out"], ctypes.POINTER(wt.UINT), "count")),
            COMMETHOD([], HRESULT, "GetMonitorRECT", (["in"], wt.LPCWSTR, "monitorID"),
                      (["out"], ctypes.POINTER(wt.RECT), "displayRect")),
            COMMETHOD([], HRESULT, "SetBackgroundColor", (["in"], wt.DWORD, "color")),
            COMMETHOD([], HRESULT, "GetBackgroundColor", (["out"], ctypes.POINTER(wt.DWORD), "color")),
            COMMETHOD([], HRESULT, "SetPosition", (["in"], ctypes.c_int, "position")),
            COMMETHOD([], HRESULT, "GetPosition", (["out"], ctypes.POINTER(ctypes.c_int), "position")),
        ]

    CLSID = GUID("{C2CF3110-460E-4fc1-B9D0-8A1C0C9CC4BD}")
    AVAILABLE = True
except Exception:
    AVAILABLE = False

POSITIONS = {"center": 0, "tile": 1, "stretch": 2, "fit": 3, "fill": 4, "span": 5}


def _dw():
    comtypes.CoInitialize()
    return CreateObject(CLSID, interface=IDesktopWallpaper)


def set_for_monitor(rect, path, style="fill"):
    """rect = (x, y, w, h) монитора в пикселях. True, если получилось."""
    if not AVAILABLE:
        return False
    try:
        dw = _dw()
        n = dw.GetMonitorDevicePathCount()
        for i in range(n):
            mid = dw.GetMonitorDevicePathAt(i)
            r = dw.GetMonitorRECT(mid)
            if (r.left, r.top, r.right - r.left, r.bottom - r.top) == tuple(rect):
                dw.SetPosition(POSITIONS.get(style, 4))
                dw.SetWallpaper(mid, path)
                return True
    except Exception:
        return False
    return False
