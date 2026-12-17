"""Диспетчер задач Infinity (Ctrl+Shift+Esc): процессы, производительность, автозагрузка."""
import os
import subprocess
import time

from PySide6.QtCore import QFileInfo, QSortFilterProxyModel, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QFileIconProvider, QFrame, QHBoxLayout,
                               QHeaderView, QInputDialog, QLabel, QLineEdit, QMainWindow, QMessageBox,
                               QPushButton, QScrollArea, QTreeView, QVBoxLayout, QWidget)

from core import optimize, win32
from core.i18n import T
from . import anim
from .icons import icon
from .popup import infinity_menu
from .sidetabs import SideTabs
from .style import logo_pixmap, make_app_icon
from .sysmon_tab import SysMonTab, fmt_bytes

try:
    import psutil
except ImportError:
    psutil = None

CRITICAL = {"system", "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe", "lsass.exe",
            "svchost.exe", "dwm.exe", "fontdrvhost.exe", "registry", "memory compression", "sihost.exe",
            "explorer.exe", "ctfmon.exe"}

PRIORITIES = []
if psutil and hasattr(psutil, "IDLE_PRIORITY_CLASS"):
    PRIORITIES = [("Реальное время", "Realtime", psutil.REALTIME_PRIORITY_CLASS),
                  ("Высокий", "High", psutil.HIGH_PRIORITY_CLASS),
                  ("Выше среднего", "Above normal", psutil.ABOVE_NORMAL_PRIORITY_CLASS),
                  ("Обычный", "Normal", psutil.NORMAL_PRIORITY_CLASS),
                  ("Ниже среднего", "Below normal", psutil.BELOW_NORMAL_PRIORITY_CLASS),
                  ("Низкий", "Low", psutil.IDLE_PRIORITY_CLASS)]

COLS = 6   # Имя, PID, ЦП, Память, Потоки, Состояние


class ProcWorker(QThread):
    updated = Signal(list, dict)

    def __init__(self):
        super().__init__()
        self.active = False
        self._running = True

    def stop(self):
        self._running = False
        self.wait(3000)

    def run(self):
        if psutil is None:
            return
        cache = {}
        ncpu = psutil.cpu_count() or 1
        psutil.cpu_percent(None)
        while self._running:
            if not self.active:
                time.sleep(0.5)
                continue
            try:
                titles = {}
                for h, title, _exe in win32.list_app_windows(exclude_pids=()):
                    titles.setdefault(win32.window_pid(h), title)
                rows, alive = [], set()
                for p in psutil.process_iter(["pid", "name", "exe", "status", "num_threads"]):
                    pid = p.info["pid"]
                    if pid == 0:
                        continue
                    alive.add(pid)
                    if pid not in cache:
                        cache[pid] = p
                        try:
                            p.cpu_percent(None)
                        except psutil.Error:
                            pass
                    try:
                        cpu = cache[pid].cpu_percent(None) / ncpu
                        mem = p.memory_info().rss
                    except psutil.Error:
                        cpu, mem = 0.0, 0
                    rows.append({"pid": pid, "name": p.info["name"] or "?", "exe": p.info["exe"] or "",
                                 "status": p.info["status"] or "", "threads": p.info["num_threads"] or 0,
                                 "cpu": cpu, "mem": mem, "title": titles.get(pid, ""),
                                 "app": pid in titles})
                for pid in list(cache):
                    if pid not in alive:
                        cache.pop(pid, None)
                vm = psutil.virtual_memory()
                totals = {"cpu": psutil.cpu_percent(None), "ram": vm.percent, "ram_used": vm.used,
                          "ram_total": vm.total, "count": len(rows), "apps": sum(1 for r in rows if r["app"])}
                self.updated.emit(rows, totals)
            except Exception:
                pass
            for _ in range(15):
                if not self._running:
                    return
                time.sleep(0.1)


class NumItem(QStandardItem):
    """Ячейка, которая сортируется по числу, а показывает текст."""

    def __lt__(self, other):
        a, b = self.data(Qt.UserRole), other.data(Qt.UserRole)
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return a < b
        return super().__lt__(other)


def heat(value, maximum):
    k = max(0.0, min(1.0, value / maximum)) if maximum else 0
    if k < 0.02:
        return QColor(0, 0, 0, 0)
    return QColor(127, 140, 255, int(25 + 120 * k)) if k < 0.6 else QColor(255, 140, 90, int(60 + 120 * k))


class TaskManager(QMainWindow):
    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.setWindowTitle(T("Диспетчер задач Infinity", "Infinity Task Manager"))
        self.setWindowIcon(make_app_icon())
        self.resize(1080, 700)
        self.icons = QFileIconProvider()
        self._icon_cache = {}
        self._rows = {}          # pid -> [items]

        head = QLabel()
        head.setPixmap(logo_pixmap(height=26))
        head.setStyleSheet("background: transparent; padding: 14px 16px 6px 18px;")
        self.tabs = SideTabs(head)
        g = "#d6d6e0"
        self.tabs.addTab(self._procs_page(), icon("apps", g, 18), T("Процессы", "Processes"), "procs")
        from core.sysmon import SysMonWorker
        self.sysmon = SysMonWorker()
        self.sysmon.start()
        self.perf = SysMonTab()
        self.sysmon.updated.connect(self.perf.update_data)
        self.tabs.addTab(self.perf, icon("chart", g, 18), T("Производительность", "Performance"), "perf")
        self.tabs.addTab(self._startup_page(), icon("", g, 18), T("Автозагрузка", "Startup apps"), "startup")
        self.tabs.currentChanged.connect(lambda _i: self._activity())
        self.setCentralWidget(self.tabs)

        self.worker = ProcWorker()
        self.worker.updated.connect(self._on_data)
        self.worker.start()

    # ------------------------------------------------------------ показ
    def open(self):
        if self.isMinimized():
            self.showNormal()
        if not self.isVisible():
            anim.fade_in_window(self)
        win32.set_dark_titlebar(int(self.winId()), True)
        self.raise_()
        self.activateWindow()
        win32.activate_window(int(self.winId()))
        self.search.setFocus()

    def showEvent(self, e):
        super().showEvent(e)
        self._activity()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.worker.active = False
        self.sysmon.active = False

    def closeEvent(self, e):
        e.ignore()
        self.hide()

    def _activity(self):
        vis = self.isVisible()
        cur = self.tabs.currentWidget()
        self.worker.active = vis and cur is self.procs_page
        self.sysmon.active = vis and cur is self.perf

    def shutdown(self):
        self.worker.stop()
        self.sysmon.stop()

    # ------------------------------------------------------------ процессы
    def _procs_page(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(10)
        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText(T("Поиск процесса (имя или PID)…", "Search process (name or PID)…"))
        self.search.textChanged.connect(self._filter)
        top.addWidget(self.search, 1)
        self.chip_cpu = QLabel("CPU —")
        self.chip_ram = QLabel("RAM —")
        self.chip_cnt = QLabel("")
        for c in (self.chip_cpu, self.chip_ram, self.chip_cnt):
            c.setStyleSheet("background: #2c2c34; border: 1px solid #383842; border-radius: 10px; padding: 5px 12px;")
            top.addWidget(c)
        lay.addLayout(top)

        self.model = QStandardItemModel(0, COLS)
        self.model.setHorizontalHeaderLabels([T("Имя", "Name"), "PID", T("ЦП", "CPU"), T("Память", "Memory"),
                                              T("Потоки", "Threads"), T("Состояние", "Status")])
        self.g_apps = QStandardItem(T("Приложения", "Apps"))
        self.g_bg = QStandardItem(T("Фоновые процессы", "Background processes"))
        for gi in (self.g_apps, self.g_bg):
            gi.setEditable(False)
            f = gi.font()
            f.setBold(True)
            gi.setFont(f)
            gi.setData(-1, Qt.UserRole)
            self.model.appendRow([gi] + [NumItem("") for _ in range(COLS - 1)])

        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setRecursiveFilteringEnabled(True)
        self.proxy.setFilterCaseSensitivity(Qt.CaseInsensitive)
        self.proxy.setFilterKeyColumn(-1)
        self.proxy.setSortRole(Qt.UserRole)
        # сортируем один раз после обновления, а не после каждой изменённой ячейки (это и тормозило)
        self.proxy.setDynamicSortFilter(False)

        self.view = QTreeView()
        self.view.setModel(self.proxy)
        self.view.setSortingEnabled(True)
        self.view.sortByColumn(3, Qt.DescendingOrder)
        self.view.header().sortIndicatorChanged.connect(lambda c, o: self.proxy.sort(c, o))
        self.view.setUniformRowHeights(True)
        self.view.setIconSize(QSize(18, 18))
        self.view.setSelectionMode(QAbstractItemView.SingleSelection)
        self.view.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.view.setContextMenuPolicy(Qt.CustomContextMenu)
        self.view.customContextMenuRequested.connect(self._menu)
        self.view.setAlternatingRowColors(False)
        hdr = self.view.header()
        hdr.setSectionResizeMode(0, QHeaderView.Stretch)
        for c, wdt in ((1, 80), (2, 80), (3, 110), (4, 80), (5, 110)):
            hdr.setSectionResizeMode(c, QHeaderView.Interactive)
            self.view.setColumnWidth(c, wdt)
        self.view.expandAll()
        lay.addWidget(self.view, 1)

        bottom = QHBoxLayout()
        b_run = QPushButton(T("Запустить задачу", "Run new task"))
        b_run.setIcon(icon("add", "#ECECF4", 16))
        b_run.clicked.connect(self._run_task)
        b_win = QPushButton(T("Диспетчер Windows", "Windows Task Manager"))
        b_win.clicked.connect(lambda: os.startfile("taskmgr.exe"))
        self.b_end = QPushButton(T("Снять задачу", "End task"))
        self.b_end.setObjectName("primary")
        self.b_end.setIcon(icon("close", "#0f0f16", 14))
        self.b_end.clicked.connect(lambda: self._end(self._selected()))
        bottom.addWidget(b_run)
        bottom.addWidget(b_win)
        bottom.addStretch(1)
        bottom.addWidget(self.b_end)
        lay.addLayout(bottom)
        self.procs_page = w
        if psutil is None:
            lay.insertWidget(1, QLabel(T("Нужен пакет psutil — запусти install.bat.", "psutil is needed — run install.bat."),
                                       objectName="hint"))
        return w

    def _icon(self, exe):
        if exe not in self._icon_cache:
            self._icon_cache[exe] = self.icons.icon(QFileInfo(exe)) if exe and os.path.exists(exe) else \
                icon("apps", "#9a9aae", 18)
        return self._icon_cache[exe]

    def _make_row(self, r):
        name = NumItem(r["title"] if r["app"] and r["title"] else r["name"])
        name.setIcon(self._icon(r["exe"]))
        name.setToolTip(f"{r['name']}\n{r['exe']}")
        items = [name] + [NumItem() for _ in range(COLS - 1)]
        for it in items:
            it.setEditable(False)
        return items

    @staticmethod
    def _put(item, text, sort_value):
        if item.text() != text:
            item.setText(text)
        if item.data(Qt.UserRole) != sort_value:
            item.setData(sort_value, Qt.UserRole)

    def _set_row(self, items, r):
        name = r["title"] if r["app"] and r["title"] else r["name"]
        self._put(items[0], name, name.lower())
        if items[0].data(Qt.UserRole + 1) != r["pid"]:
            items[0].setData(r["pid"], Qt.UserRole + 1)
        self._put(items[1], str(r["pid"]), r["pid"])
        cpu_t = f"{r['cpu']:.1f} %"
        if items[2].text() != cpu_t:
            self._put(items[2], cpu_t, r["cpu"])
            items[2].setBackground(heat(r["cpu"], 50))
        mem_t = fmt_bytes(r["mem"])
        if items[3].text() != mem_t:
            self._put(items[3], mem_t, r["mem"])
            items[3].setBackground(heat(r["mem"], 2 * 1024 ** 3))
        self._put(items[4], str(r["threads"]), r["threads"])
        st = {"running": T("Работает", "Running"), "sleeping": T("Ожидание", "Waiting"),
              "stopped": T("Приостановлен", "Suspended")}.get(r["status"], r["status"])
        self._put(items[5], st, st)

    def _on_data(self, rows, totals):
        self.chip_cpu.setText(f"CPU {totals['cpu']:.0f}%")
        self.chip_ram.setText(f"RAM {totals['ram']:.0f}%  ({fmt_bytes(totals['ram_used'])})")
        self.chip_cnt.setText(T("Процессов: ", "Processes: ") + str(totals["count"]))
        sel = self._selected()
        self.view.setUpdatesEnabled(False)
        seen = set()
        for r in rows:
            pid = r["pid"]
            seen.add(pid)
            group = self.g_apps if r["app"] else self.g_bg
            entry = self._rows.get(pid)
            if entry and entry[1] is not group:
                group_old = entry[1]
                group_old.removeRow(entry[0][0].row())
                entry = None
            if entry is None:
                items = self._make_row(r)
                group.appendRow(items)
                entry = (items, group)
                self._rows[pid] = entry
            self._set_row(entry[0], r)
        for pid in [p for p in self._rows if p not in seen]:
            items, group = self._rows.pop(pid)
            group.removeRow(items[0].row())
        self.g_apps.setText(T("Приложения", "Apps") + f" ({self.g_apps.rowCount()})")
        self.g_bg.setText(T("Фоновые процессы", "Background processes") + f" ({self.g_bg.rowCount()})")
        hdr = self.view.header()
        self.proxy.sort(hdr.sortIndicatorSection(), hdr.sortIndicatorOrder())
        self.view.setUpdatesEnabled(True)
        if not self._expanded_once:
            self.view.expandAll()
            self._expanded_once = True
        if sel:
            self._select_pid(sel["pid"])

    _expanded_once = False

    def _filter(self, text):
        self.proxy.setFilterFixedString(text.strip())
        self.view.expandAll()

    def _selected(self):
        idx = self.view.currentIndex()
        if not idx.isValid():
            return None
        src = self.proxy.mapToSource(idx.siblingAtColumn(0))
        it = self.model.itemFromIndex(src)
        pid = it.data(Qt.UserRole + 1) if it else None
        if pid is None:
            return None
        for r_items, _g in [self._rows.get(pid, (None, None))]:
            if r_items:
                return {"pid": pid, "name": r_items[0].toolTip().split("\n")[0],
                        "exe": r_items[0].toolTip().split("\n")[1] if "\n" in r_items[0].toolTip() else ""}
        return None

    def _select_pid(self, pid):
        entry = self._rows.get(pid)
        if entry:
            idx = self.proxy.mapFromSource(entry[0][0].index())
            if idx.isValid():
                self.view.setCurrentIndex(idx)

    # ------------------------------------------------------------ действия
    def _end(self, proc, tree=False):
        if not proc or psutil is None:
            return
        name = proc["name"]
        if name.lower() in CRITICAL:
            r = QMessageBox.warning(self, T("Диспетчер задач", "Task Manager"),
                                    T(f"«{name}» — системный процесс. Если его завершить, Windows может зависнуть "
                                      f"или перезагрузиться. Всё равно завершить?",
                                      f"“{name}” is a system process. Ending it may freeze or restart Windows. "
                                      f"End it anyway?"), QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if r != QMessageBox.Yes:
                return
        try:
            p = psutil.Process(proc["pid"])
            targets = (p.children(recursive=True) if tree else []) + [p]
            for t in targets:
                try:
                    t.terminate()
                except psutil.Error:
                    pass
            _gone, alive = psutil.wait_procs(targets, timeout=2)
            for t in alive:
                try:
                    t.kill()
                except psutil.Error:
                    pass
        except psutil.AccessDenied:
            QMessageBox.warning(self, T("Диспетчер задач", "Task Manager"),
                                T("Нет доступа. Этот процесс может завершить только администратор.",
                                  "Access denied. Only an administrator can end this process."))
        except psutil.NoSuchProcess:
            pass

    def _set_priority(self, proc, cls):
        try:
            psutil.Process(proc["pid"]).nice(cls)
        except psutil.Error as ex:
            QMessageBox.warning(self, T("Диспетчер задач", "Task Manager"), str(ex) or T("Нет доступа.", "Access denied."))

    def _menu(self, pos):
        idx = self.view.indexAt(pos)
        if idx.isValid():
            self.view.setCurrentIndex(idx)
        proc = self._selected()
        if not proc:
            return
        m = infinity_menu(self, self.cfg["dock"].get("hover_color", "#5A7F8CFF"))
        m.addAction(icon("close"), T("Снять задачу", "End task"), lambda: self._end(proc))
        m.addAction(icon("delete"), T("Завершить дерево процессов", "End process tree"), lambda: self._end(proc, True))
        if PRIORITIES:
            pm = infinity_menu(m)
            pm.setTitle(T("Приоритет", "Priority"))
            try:
                cur = psutil.Process(proc["pid"]).nice()
            except psutil.Error:
                cur = None
            for ru, en, cls in PRIORITIES:
                a = pm.addAction(T(ru, en), lambda c=cls: self._set_priority(proc, c))
                a.setCheckable(True)
                a.setChecked(cur == cls)
            m.addMenu(pm)
        m.addSeparator()
        if proc["exe"]:
            m.addAction(icon("folder"), T("Открыть расположение файла", "Open file location"),
                        lambda: subprocess.Popen(["explorer", "/select,", os.path.normpath(proc["exe"])]))
            from .explorer import show_properties
            m.addAction(icon(""), T("Свойства", "Properties"), lambda: show_properties(proc["exe"]))
        m.addAction(icon("search"), T("Поиск в интернете", "Search online"),
                    lambda: QDesktopServices.openUrl(QUrl("https://www.google.com/search?q=" + proc["name"])))
        m.addAction(icon(""), T("Копировать имя", "Copy name"),
                    lambda: QApplication.clipboard().setText(proc["name"]))
        m.exec(self.view.viewport().mapToGlobal(pos))

    def _run_task(self):
        cmd, ok = QInputDialog.getText(self, T("Запустить задачу", "Run new task"),
                                       T("Программа, папка, документ или сайт:", "Program, folder, document or website:"))
        cmd = cmd.strip().strip('"')
        if not ok or not cmd:
            return
        try:
            os.startfile(cmd)
        except OSError:
            try:
                subprocess.Popen(cmd, shell=True)
            except OSError as ex:
                QMessageBox.warning(self, T("Запустить задачу", "Run new task"), str(ex))

    # ------------------------------------------------------------ автозагрузка
    def _startup_page(self):
        from .settings_window import card, page
        c, lay = card(T("Автозагрузка", "Startup apps"),
                      T("Программы, которые запускаются вместе с Windows.", "Apps that start with Windows."))
        self.st_box = QVBoxLayout()
        lay.addLayout(self.st_box)
        b = QPushButton(T("Обновить", "Refresh"))
        b.clicked.connect(self._fill_startup)
        lay.addWidget(b, 0, Qt.AlignLeft)
        self._fill_startup()
        return page(c)

    def _fill_startup(self):
        while self.st_box.count():
            it = self.st_box.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        for item in optimize.startup_items():
            sw = QCheckBox(item["name"] + ("" if item["editable"] else T("  (для всех пользователей)", "  (all users)")))
            sw.setChecked(item["enabled"])
            sw.setToolTip(item["cmd"])
            sw.setEnabled(item["editable"])
            sw.toggled.connect(lambda on, it=item: optimize.set_startup_enabled(it, on))
            self.st_box.addWidget(sw)
