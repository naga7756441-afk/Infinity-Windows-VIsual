"""Сбор данных о системе: CPU, GPU, RAM, диски, сеть, процессы (раз в секунду, в фоне)."""
import subprocess
import time

from PySide6.QtCore import QThread, Signal

try:
    import psutil
except ImportError:
    psutil = None

try:
    import pynvml
except ImportError:
    pynvml = None

NO_WINDOW = 0x08000000


def cpu_name():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            return winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
    except OSError:
        return ""


class GPUReader:
    """NVIDIA через NVML (nvidia-ml-py), запасной путь — nvidia-smi."""

    def __init__(self):
        self.mode = None
        self.handles = []
        if pynvml:
            try:
                pynvml.nvmlInit()
                self.handles = [pynvml.nvmlDeviceGetHandleByIndex(i) for i in range(pynvml.nvmlDeviceGetCount())]
                self.mode = "nvml"
            except Exception:
                self.mode = None
        if self.mode is None and self._smi() is not None:
            self.mode = "smi"

    def _smi(self):
        try:
            out = subprocess.run(
                ["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu,"
                               "power.draw,clocks.gr,fan.speed", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=3, creationflags=NO_WINDOW).stdout
        except Exception:
            return None
        gpus = []
        for line in out.strip().splitlines():
            p = [x.strip() for x in line.split(",")]
            if len(p) < 8:
                continue

            def num(x):
                try:
                    return float(x)
                except ValueError:
                    return None
            gpus.append({"name": p[0], "util": num(p[1]), "mem_used": (num(p[2]) or 0) * 1024 ** 2,
                         "mem_total": (num(p[3]) or 0) * 1024 ** 2, "temp": num(p[4]), "power": num(p[5]),
                         "clock": num(p[6]), "fan": num(p[7])})
        return gpus or None

    def read(self):
        if self.mode == "nvml":
            out = []
            for h in self.handles:
                g = {}
                try:
                    name = pynvml.nvmlDeviceGetName(h)
                    g["name"] = name.decode() if isinstance(name, bytes) else name
                    g["util"] = pynvml.nvmlDeviceGetUtilizationRates(h).gpu
                    mem = pynvml.nvmlDeviceGetMemoryInfo(h)
                    g["mem_used"], g["mem_total"] = mem.used, mem.total
                    g["temp"] = pynvml.nvmlDeviceGetTemperature(h, 0)
                except Exception:
                    pass
                for key, fn in (("power", lambda: pynvml.nvmlDeviceGetPowerUsage(h) / 1000),
                                ("clock", lambda: pynvml.nvmlDeviceGetClockInfo(h, 0)),
                                ("fan", lambda: pynvml.nvmlDeviceGetFanSpeed(h))):
                    try:
                        g[key] = fn()
                    except Exception:
                        g[key] = None
                out.append(g)
            return out
        if self.mode == "smi":
            return self._smi()
        return None


class SysMonWorker(QThread):
    updated = Signal(dict)

    def __init__(self):
        super().__init__()
        self.active = False
        self._running = True

    def stop(self):
        self._running = False
        self.wait(3000)

    def run(self):
        if psutil is None:
            while self._running:
                if self.active:
                    self.updated.emit({"error": "psutil"})
                time.sleep(1)
            return
        gpu = GPUReader()
        name = cpu_name()
        psutil.cpu_percent(None)
        last_net = psutil.net_io_counters()
        last_disk = psutil.disk_io_counters()
        last_t = time.monotonic()
        procs = {}
        tick = 0
        while self._running:
            time.sleep(1)
            if not self.active:
                last_net, last_disk, last_t = psutil.net_io_counters(), psutil.disk_io_counters(), time.monotonic()
                continue
            now = time.monotonic()
            dt = max(now - last_t, 0.001)
            d = {"cpu_name": name}
            try:
                d["cpu"] = psutil.cpu_percent(None)
                d["cores"] = psutil.cpu_percent(None, percpu=True)
                f = psutil.cpu_freq()
                d["freq"] = f.current if f else None
                d["threads"] = psutil.cpu_count()
                vm = psutil.virtual_memory()
                d["ram"] = {"used": vm.used, "total": vm.total, "percent": vm.percent}
                sw = psutil.swap_memory()
                d["swap"] = {"used": sw.used, "total": sw.total}
                net = psutil.net_io_counters()
                d["net"] = {"down": (net.bytes_recv - last_net.bytes_recv) / dt,
                            "up": (net.bytes_sent - last_net.bytes_sent) / dt,
                            "total_down": net.bytes_recv, "total_up": net.bytes_sent}
                last_net = net
                disk = psutil.disk_io_counters()
                if disk and last_disk:
                    d["disk_io"] = {"read": (disk.read_bytes - last_disk.read_bytes) / dt,
                                    "write": (disk.write_bytes - last_disk.write_bytes) / dt}
                last_disk = disk
                disks = []
                for part in psutil.disk_partitions(all=False):
                    if "cdrom" in part.opts or not part.fstype:
                        continue
                    try:
                        u = psutil.disk_usage(part.mountpoint)
                        disks.append({"name": part.device.rstrip("\\"), "fs": part.fstype,
                                      "used": u.used, "total": u.total, "percent": u.percent})
                    except OSError:
                        continue
                d["disks"] = disks
                d["uptime"] = time.time() - psutil.boot_time()
                d["gpus"] = gpu.read()
                if tick % 2 == 0:
                    lst = []
                    for p in psutil.process_iter(["name", "memory_info"]):
                        if p.pid == 0:          # System Idle Process — это свободный процессор, а не программа
                            continue
                        try:
                            if p.pid not in procs:
                                procs[p.pid] = p
                                p.cpu_percent(None)
                                continue
                            lst.append((procs[p.pid].cpu_percent(None) / max(d["threads"] or 1, 1),
                                        p.info["memory_info"].rss if p.info["memory_info"] else 0,
                                        p.info["name"] or "?"))
                        except (psutil.NoSuchProcess, psutil.AccessDenied):
                            continue
                    alive = {p.pid for p in psutil.process_iter()}
                    for pid in list(procs):
                        if pid not in alive:
                            procs.pop(pid, None)
                    lst.sort(reverse=True)
                    self._procs = lst[:8]
                d["procs"] = getattr(self, "_procs", [])
            except Exception as ex:
                d["error"] = str(ex)
            last_t = now
            tick += 1
            self.updated.emit(d)
