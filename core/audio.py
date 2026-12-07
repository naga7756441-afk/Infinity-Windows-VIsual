"""Громкость системы (pycaw). Если пакета нет — функции возвращают None."""
_vol = None


def _endpoint():
    global _vol
    if _vol is not None:
        return _vol
    try:
        from pycaw.pycaw import AudioUtilities
        dev = AudioUtilities.GetSpeakers()
        ev = getattr(dev, "EndpointVolume", None)        # новые версии pycaw
        if ev is None:                                    # старые версии
            from ctypes import POINTER, cast
            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import IAudioEndpointVolume
            iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            ev = cast(iface, POINTER(IAudioEndpointVolume))
        _vol = ev
    except Exception:
        _vol = None
    return _vol


def get_volume():
    v = _endpoint()
    try:
        return int(round(v.GetMasterVolumeLevelScalar() * 100)) if v else None
    except Exception:
        return None


def set_volume(pct):
    v = _endpoint()
    if v:
        try:
            v.SetMasterVolumeLevelScalar(max(0, min(100, pct)) / 100, None)
        except Exception:
            pass


def get_mute():
    v = _endpoint()
    try:
        return bool(v.GetMute()) if v else False
    except Exception:
        return False


def set_mute(on):
    v = _endpoint()
    if v:
        try:
            v.SetMute(1 if on else 0, None)
        except Exception:
            pass
