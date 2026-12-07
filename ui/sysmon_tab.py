"""Вкладка «Монитор системы»: живые графики CPU, GPU, RAM, сети, дисков и список процессов."""
from collections import deque

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from core.i18n import T


def fmt_bytes(n, speed=False):
    if n is None:
        return "—"
    units = ["B", "KB", "MB", "GB", "TB"]
    i = 0
    n = float(n)
    while n >= 1024 and i < len(units) - 1:
        n /= 1024
        i += 1
    s = f"{n:.0f} {units[i]}" if i == 0 or n >= 100 else f"{n:.1f} {units[i]}"
    return s + ("/s" if speed else "")


def fmt_uptime(sec):
    sec = int(sec)
    d, h, m = sec // 86400, sec % 86400 // 3600, sec % 3600 // 60
    return (f"{d} " + T("д ", "d ") if d else "") + f"{h} " + T("ч ", "h ") + f"{m} " + T("мин", "min")


class Spark(QWidget):
    """Мини-график истории значений (одна или две линии)."""

    def __init__(self, colors=("#7F8CFF",), fixed_max=None, height=64):
        super().__init__()
        self.colors = [QColor(c) for c in colors]
        self.data = [deque([0.0] * 60, maxlen=60) for _ in colors]
        self.fixed_max = fixed_max
        self.setMinimumHeight(height)

    def push(self, *values):
        for dq, v in zip(self.data, values):
            dq.append(float(v or 0))
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        bg = QPainterPath()
        bg.addRoundedRect(r, 8, 8)
        p.fillPath(bg, QColor(255, 255, 255, 10))
        mx = self.fixed_max or max(1.0, max(max(dq) for dq in self.data) * 1.15)
        p.setClipPath(bg)
        for color, dq in zip(self.colors, self.data):
            n = len(dq)
            pts = [QPointF(r.left() + r.width() * i / (n - 1), r.bottom() - r.height() * min(v, mx) / mx)
                   for i, v in enumerate(dq)]
            area = QPainterPath(QPointF(r.left(), r.bottom()))
            for pt in pts:
                area.lineTo(pt)
            area.lineTo(r.right(), r.bottom())
            g = QLinearGradient(0, r.top(), 0, r.bottom())
            c1 = QColor(color)
            c1.setAlpha(90)
            c2 = QColor(color)
            c2.setAlpha(0)
            g.setColorAt(0, c1)
            g.setColorAt(1, c2)
            p.fillPath(area, g)
            line = QPainterPath(pts[0])
            for pt in pts[1:]:
                line.lineTo(pt)
            p.setPen(QPen(color, 2))
            p.drawPath(line)


class Bar(QWidget):
    def __init__(self, color="#7F8CFF", height=8):
        super().__init__()
        self.value = 0.0
        self.color = QColor(color)
        self.setFixedHeight(height)

    def set(self, pct):
        self.value = max(0.0, min(100.0, float(pct or 0)))
        c = "#7F8CFF" if self.value < 75 else ("#FFB547" if self.value < 90 else "#FF5C7A")
        self.color = QColor(c)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect())
        rad = r.height() / 2
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 25))
        p.drawRoundedRect(r, rad, rad)
        if self.value > 0:
            p.setBrush(self.color)
            p.drawRoundedRect(QRectF(r.left(), r.top(), max(r.height(), r.width() * self.value / 100), r.height()),
                              rad, rad)


def _card(title):
    f = QFrame(objectName="card")
    lay = QVBoxLayout(f)
    lay.setContentsMargins(14, 12, 14, 12)
    lay.setSpacing(6)
    head = QHBoxLayout()
    t = QLabel(title, objectName="title")
    big = QLabel("—")
    big.setStyleSheet("font-size: 16pt; font-weight: 600; background: transparent;")
    head.addWidget(t)
    head.addStretch(1)
    head.addWidget(big)
    lay.addLayout(head)
    return f, lay, big


def _hint(text=""):
    l = QLabel(text, objectName="hint")
    l.setWordWrap(True)
    return l


class SysMonTab(QScrollArea):
    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        host = QWidget()
        grid = QGridLayout(host)
        grid.setContentsMargins(14, 14, 14, 14)
        grid.setSpacing(12)

        # CPU
        c, lay, self.cpu_big = _card(T("Процессор", "CPU"))
        self.cpu_name = _hint()
        self.cpu_spark = Spark(fixed_max=100)
        self.cpu_info = _hint()
        self.cores_host = QWidget()
        self.cores_grid = QGridLayout(self.cores_host)
        self.cores_grid.setContentsMargins(0, 0, 0, 0)
        self.cores_grid.setSpacing(3)
        self.core_bars = []
        for w in (self.cpu_name, self.cpu_spark, self.cpu_info, self.cores_host):
            lay.addWidget(w)
        grid.addWidget(c, 0, 0)

        # GPU
        c, lay, self.gpu_big = _card(T("Видеокарта", "GPU"))
        self.gpu_name = _hint()
        self.gpu_spark = Spark(("#3DD6F5",), fixed_max=100)
        self.vram_lbl = _hint()
        self.vram_bar = Bar()
        self.gpu_info = _hint()
        for w in (self.gpu_name, self.gpu_spark, self.vram_lbl, self.vram_bar, self.gpu_info):
            lay.addWidget(w)
        grid.addWidget(c, 0, 1)

        # RAM
        c, lay, self.ram_big = _card(T("Оперативная память", "Memory"))
        self.ram_spark = Spark(("#B57CFF",), fixed_max=100)
        self.ram_lbl = _hint()
        self.ram_bar = Bar()
        self.swap_lbl = _hint()
        for w in (self.ram_spark, self.ram_lbl, self.ram_bar, self.swap_lbl):
            lay.addWidget(w)
        grid.addWidget(c, 1, 0)

        # Сеть
        c, lay, self.net_big = _card(T("Сеть (трафик)", "Network (traffic)"))
        self.net_spark = Spark(("#4DE08F", "#FF9F5C"))
        self.net_lbl = _hint()
        self.net_total = _hint()
        for w in (self.net_spark, self.net_lbl, self.net_total):
            lay.addWidget(w)
        grid.addWidget(c, 1, 1)

        # Диски
        c, lay, self.disk_big = _card(T("Диски (SSD / HDD)", "Drives (SSD / HDD)"))
        self.disk_spark = Spark(("#FFD166", "#7F8CFF"))
        self.disk_io = _hint()
        self.disks_box = QVBoxLayout()
        self.disks_box.setSpacing(4)
        self.disk_rows = {}
        lay.addWidget(self.disk_spark)
        lay.addWidget(self.disk_io)
        lay.addLayout(self.disks_box)
        grid.addWidget(c, 2, 0)

        # Процессы
        c, lay, self.uptime_big = _card(T("Процессы", "Processes"))
        self.uptime_big.setStyleSheet("font-size: 9pt; color: #8e8ea6; background: transparent;")
        self.proc_lbl = QLabel()
        self.proc_lbl.setTextFormat(Qt.RichText)
        self.proc_lbl.setStyleSheet("background: transparent; font-family: 'Segoe UI'; font-size: 9.5pt;")
        lay.addWidget(self.proc_lbl)
        lay.addStretch(1)
        grid.addWidget(c, 2, 1)

        self.err = _hint()
        grid.addWidget(self.err, 3, 0, 1, 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        grid.setRowStretch(4, 1)
        self.setWidget(host)

    def update_data(self, d):
        if d.get("error") == "psutil":
            self.err.setText(T("Нужен пакет psutil — запусти install.bat ещё раз.",
                               "The psutil package is missing — run install.bat again."))
            return
        self.err.setText("")
        if "cpu" not in d:
            return
        # CPU
        self.cpu_big.setText(f"{d['cpu']:.0f}%")
        self.cpu_name.setText(d.get("cpu_name", ""))
        self.cpu_spark.push(d["cpu"])
        freq = f"{d['freq'] / 1000:.2f} GHz" if d.get("freq") else "—"
        self.cpu_info.setText(T("Частота: ", "Clock: ") + freq + "   ·   " + T("Потоков: ", "Threads: ")
                              + str(d.get("threads", "—")))
        cores = d.get("cores", [])
        if len(self.core_bars) != len(cores):
            for b in self.core_bars:
                b.deleteLater()
            self.core_bars = []
            cols = 4 if len(cores) <= 16 else 8
            for i in range(len(cores)):
                b = Bar(height=6)
                self.core_bars.append(b)
                self.cores_grid.addWidget(b, i // cols, i % cols)
        for b, v in zip(self.core_bars, cores):
            b.set(v)

        # GPU
        gpus = d.get("gpus")
        if gpus:
            g = gpus[0]
            util = g.get("util")
            self.gpu_big.setText(f"{util:.0f}%" if util is not None else "—")
            self.gpu_name.setText(g.get("name", ""))
            self.gpu_spark.push(util or 0)
            if g.get("mem_total"):
                self.vram_lbl.setText(T("Видеопамять: ", "VRAM: ") + f"{fmt_bytes(g['mem_used'])} / "
                                      f"{fmt_bytes(g['mem_total'])}")
                self.vram_bar.set(g["mem_used"] / g["mem_total"] * 100)
            parts = []
            if g.get("temp") is not None:
                parts.append(T("Темп.: ", "Temp: ") + f"{g['temp']:.0f}°C")
            if g.get("power") is not None:
                parts.append(T("Потребление: ", "Power: ") + f"{g['power']:.0f} W")
            if g.get("clock") is not None:
                parts.append(T("Частота: ", "Clock: ") + f"{g['clock']:.0f} MHz")
            if g.get("fan") is not None:
                parts.append(T("Вентилятор: ", "Fan: ") + f"{g['fan']:.0f}%")
            self.gpu_info.setText("   ·   ".join(parts))
        else:
            self.gpu_big.setText("—")
            self.gpu_name.setText(T("Данные видеокарты NVIDIA недоступны (нужен драйвер NVIDIA и пакет "
                                    "nvidia-ml-py — запусти install.bat).",
                                    "NVIDIA GPU data unavailable (needs the NVIDIA driver and nvidia-ml-py — "
                                    "run install.bat)."))

        # RAM
        ram = d["ram"]
        self.ram_big.setText(f"{ram['percent']:.0f}%")
        self.ram_spark.push(ram["percent"])
        self.ram_lbl.setText(T("Занято: ", "Used: ") + f"{fmt_bytes(ram['used'])} / {fmt_bytes(ram['total'])}")
        self.ram_bar.set(ram["percent"])
        sw = d.get("swap", {})
        if sw.get("total"):
            self.swap_lbl.setText(T("Файл подкачки: ", "Page file: ") + f"{fmt_bytes(sw['used'])} / "
                                  f"{fmt_bytes(sw['total'])}")

        # Сеть
        n = d["net"]
        self.net_big.setText(fmt_bytes(n["down"], True))
        self.net_spark.push(n["down"], n["up"])
        self.net_lbl.setText("<span style='color:#4DE08F'>↓ " + T("Загрузка", "Download") + f": "
                             f"{fmt_bytes(n['down'], True)}</span> &nbsp;&nbsp; <span style='color:#FF9F5C'>↑ "
                             + T("Отдача", "Upload") + f": {fmt_bytes(n['up'], True)}</span>")
        self.net_total.setText(T("С момента включения: ", "Since boot: ") + f"↓ {fmt_bytes(n['total_down'])}   "
                               f"↑ {fmt_bytes(n['total_up'])}")

        # Диски
        io = d.get("disk_io") or {"read": 0, "write": 0}
        self.disk_big.setText(fmt_bytes(io["read"] + io["write"], True))
        self.disk_spark.push(io["read"], io["write"])
        self.disk_io.setText("<span style='color:#FFD166'>" + T("Чтение", "Read") + f": {fmt_bytes(io['read'], True)}"
                             "</span> &nbsp;&nbsp; <span style='color:#7F8CFF'>" + T("Запись", "Write")
                             + f": {fmt_bytes(io['write'], True)}</span>")
        for disk in d.get("disks", []):
            row = self.disk_rows.get(disk["name"])
            if row is None:
                lbl = _hint()
                bar = Bar()
                self.disks_box.addWidget(lbl)
                self.disks_box.addWidget(bar)
                row = self.disk_rows[disk["name"]] = (lbl, bar)
            free = disk["total"] - disk["used"]
            row[0].setText(f"{disk['name']}  ({disk['fs']})   " + T("свободно ", "free ") + f"{fmt_bytes(free)} "
                           + T("из ", "of ") + fmt_bytes(disk["total"]))
            row[1].set(disk["percent"])

        # Процессы
        self.uptime_big.setText(T("Работает: ", "Uptime: ") + fmt_uptime(d.get("uptime", 0)))
        rows = "".join(f"<tr><td style='padding-right:14px'>{name[:28]}</td>"
                       f"<td align='right' style='padding-right:14px;color:#9aa4ff'>{cpu:.1f}%</td>"
                       f"<td align='right' style='color:#c9b5ff'>{fmt_bytes(mem)}</td></tr>"
                       for cpu, mem, name in d.get("procs", []))
        head = (f"<tr style='color:#8e8ea6'><td>{T('Программа', 'App')}</td><td align='right'>CPU</td>"
                f"<td align='right'>RAM</td></tr>")
        self.proc_lbl.setText(f"<table width='100%'>{head}{rows}</table>")
