"""Фоновый поток: музыка (что играет) и Bluetooth.

Музыка и Bluetooth берутся из WinRT API Windows (пакеты winrt-*).
Если пакетов нет — эти блоки просто показывают «недоступно».
"""
import asyncio
import importlib
import queue
import socket
import subprocess

from PySide6.QtCore import QThread, Signal

NO_WINDOW = 0x08000000


def _imp(name):
    for root in ("winrt", "winsdk"):
        try:
            return importlib.import_module(f"{root}.{name}")
        except Exception:
            continue
    return None


def wifi_status():
    try:
        raw = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True,
                             timeout=4, creationflags=NO_WINDOW).stdout
    except Exception:
        return None
    text = None
    for enc in ("oem", "cp866", "utf-8"):
        try:
            text = raw.decode(enc)
            break
        except Exception:
            continue
    if text is None:
        text = raw.decode("utf-8", "ignore")
    ssid, signal = None, None
    for line in text.splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k, v = k.strip(), v.strip()
        if k == "SSID" and v:
            ssid = v
        elif v.endswith("%") and v[:-1].strip().isdigit():
            signal = int(v[:-1])
    return {"ssid": ssid, "signal": signal} if ssid else None


VIRTUAL_WORDS = ("vethernet", "virtual", "vmware", "virtualbox", "hyper-v", "loopback", "bluetooth", "tap",
                 "tun", "wsl", "docker", "vpn", "npcap", "zerotier", "hamachi", "radmin", "teredo", "isatap")
WIFI_WORDS = ("wi-fi", "wifi", "wlan", "wireless", "беспровод")


def ethernet_status():
    """Активное подключение кабелем: {'name', 'speed'} или None."""
    try:
        import psutil
    except ImportError:
        return None
    try:
        stats = psutil.net_if_stats()
        addrs = psutil.net_if_addrs()
    except Exception:
        return None
    for name, st in stats.items():
        low = name.lower()
        if not st.isup or any(w in low for w in VIRTUAL_WORDS) or any(w in low for w in WIFI_WORDS):
            continue
        ipv4 = [a.address for a in addrs.get(name, []) if getattr(a.family, "name", str(a.family)) in ("AF_INET", "2")
                or a.family == 2]
        if not any(ip and not ip.startswith(("127.", "169.254.")) for ip in ipv4):
            continue
        if "ethernet" in low or "lan" in low or "kabel" in low or "подключение по локальной" in low or st.speed:
            return {"name": name, "speed": st.speed or None}
    return None


def internet_ok():
    for host in ("1.1.1.1", "8.8.8.8"):
        try:
            socket.create_connection((host, 53), timeout=1.5).close()
            return True
        except OSError:
            continue
    return False


class SysInfoWorker(QThread):
    updated = Signal(dict)

    def __init__(self):
        super().__init__()
        self._q = queue.Queue()
        self._running = True
        self.state = {"media": None, "media_available": True, "wifi": None,
                      "internet": None, "bluetooth": None}
        self._cover_key = None
        self._cover = None
        self._mgr = None

    # вызывается из GUI-потока
    def media_command(self, cmd):
        self._q.put(cmd)

    def stop(self):
        self._running = False
        self.wait(3000)

    def run(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._main())
        finally:
            loop.close()

    async def _safe(self, coro_fn):
        try:
            return await coro_fn()
        except Exception:
            return None

    async def _main(self):
        # WinRT импортируем только в этом потоке (MTA), чтобы не конфликтовать с Qt
        self._mc = _imp("windows.media.control")
        self._bt = _imp("windows.devices.bluetooth")
        self._en = _imp("windows.devices.enumeration")
        self._st = _imp("windows.storage.streams")
        self._rd = _imp("windows.devices.radios")
        self._radios = None
        loop = asyncio.get_running_loop()
        self.state["media_available"] = self._mc is not None
        tick = 0
        while self._running:
            await self._process_commands()
            self.state["media"] = await self._safe(self._media)
            if tick % 4 == 0:
                self.state["bluetooth"] = await self._safe(self._bluetooth)
            if tick % 3 == 0:
                self.state["radios"] = await self._safe(self._radio_states)
                self.state["wifi"] = await loop.run_in_executor(None, wifi_status)
                self.state["ethernet"] = await loop.run_in_executor(None, ethernet_status)
                self.state["internet"] = await loop.run_in_executor(None, internet_ok)
            self.updated.emit(dict(self.state))
            tick += 1
            for _ in range(10):
                if not self._running or not self._q.empty():
                    break
                await asyncio.sleep(0.1)

    # ------------------------------------------------------------ музыка
    async def _session(self):
        if not self._mc:
            return None
        if self._mgr is None:
            self._mgr = await self._mc.GlobalSystemMediaTransportControlsSessionManager.request_async()
        return self._mgr.get_current_session()

    async def _media(self):
        s = await self._session()
        if s is None:
            return None
        props = await s.try_get_media_properties_async()
        info = s.get_playback_info()
        playing = int(info.playback_status) == 4
        title, artist = props.title or "", props.artist or ""
        key = (title, artist)
        if key != self._cover_key:
            self._cover_key = key
            self._cover = await self._read_thumb(props.thumbnail)
        app = (s.source_app_user_model_id or "").split("!")[0].replace(".exe", "")
        return {"title": title, "artist": artist, "playing": playing, "app": app,
                "cover": self._cover, "key": key}

    async def _read_thumb(self, ref):
        if ref is None or self._st is None:
            return None
        try:
            stream = await ref.open_read_async()
            size = int(stream.size)
            if size <= 0 or size > 10_000_000:
                return None
        except Exception:
            return None
        try:
            buf = self._st.Buffer(size)
            res = await stream.read_async(buf, size, self._st.InputStreamOptions.READ_AHEAD)
            return bytes(memoryview(res))
        except Exception:
            pass
        try:
            reader = self._st.DataReader(stream.get_input_stream_at(0))
            await reader.load_async(size)
            data = bytearray(size)
            reader.read_bytes(data)
            return bytes(data)
        except Exception:
            return None

    async def _process_commands(self):
        while not self._q.empty():
            cmd = self._q.get_nowait()
            if cmd.startswith("radio:"):
                await self._safe(lambda: self._toggle_radio(cmd[6:]))
                self.state["radios"] = await self._safe(self._radio_states)
                continue
            try:
                s = await self._session()
                if s is None:
                    continue
                if cmd == "toggle":
                    await s.try_toggle_play_pause_async()
                elif cmd == "next":
                    await s.try_skip_next_async()
                elif cmd == "prev":
                    await s.try_skip_previous_async()
            except Exception:
                pass

    # ------------------------------------------------------------ Bluetooth
    async def _find_all(self, selector):
        DI = self._en.DeviceInformation
        for meth in ("find_all_async_aqs_filter", "find_all_async"):
            f = getattr(DI, meth, None)
            if f is None:
                continue
            try:
                return await f(selector)
            except TypeError:
                continue
        return []

    async def _bluetooth(self):
        if not (self._bt and self._en):
            return None
        names = []
        for cls_name in ("BluetoothDevice", "BluetoothLEDevice"):
            cls = getattr(self._bt, cls_name, None)
            if cls is None:
                continue
            try:
                sel = cls.get_device_selector_from_connection_status(
                    self._bt.BluetoothConnectionStatus.CONNECTED)
            except Exception:
                continue
            for d in (await self._find_all(sel)) or []:
                n = d.name
                if n and n not in names:
                    names.append(n)
        return names

    # ------------------------------------------------------------ радио (Wi-Fi / Bluetooth вкл-выкл)
    async def _get_radios(self):
        if not self._rd:
            return []
        if self._radios is None:
            try:
                await self._rd.Radio.request_access_async()
            except Exception:
                pass
            self._radios = list(await self._rd.Radio.get_radios_async())
        return self._radios

    def _kind_name(self, r):
        k = int(r.kind)
        return {1: "WiFi", 3: "Bluetooth"}.get(k)

    async def _radio_states(self):
        out = {}
        for r in await self._get_radios():
            name = self._kind_name(r)
            if name:
                out[name] = int(r.state) == 1
        return out

    async def _toggle_radio(self, kind):
        for r in await self._get_radios():
            if self._kind_name(r) == kind:
                on = int(r.state) == 1
                await r.set_state_async(self._rd.RadioState.OFF if on else self._rd.RadioState.ON)
