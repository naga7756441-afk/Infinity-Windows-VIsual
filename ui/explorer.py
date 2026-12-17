"""Infinity Explorer — свой проводник: боковая панель, путь, поиск, плитки/таблица,
миниатюры картинок, копирование/вставка, корзина, переименование, свойства."""
import ctypes
import os
import subprocess
import threading
from ctypes import wintypes as wt

from PySide6.QtCore import (QDir, QFileInfo, QModelIndex, QObject, QRect, QRunnable, QSize, Qt, QThreadPool,
                            QTimer, Signal)
from PySide6.QtGui import QColor, QImage, QImageReader, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFileIconProvider, QFileSystemModel, QFrame,
                               QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListView,
                               QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QSplitter, QStackedWidget,
                               QStyle, QStyledItemDelegate, QToolButton, QTreeView, QVBoxLayout, QWidget)

from core import win32
from core.i18n import T
from . import anim
from .icons import icon, set_icon
from .popup import infinity_menu
from .style import make_app_icon

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp", ".ico"}

TOOL_QSS = ("QToolButton { background: transparent; border: none; border-radius: 8px; padding: 6px; }"
            " QToolButton:hover { background: rgba(255,255,255,0.10); }"
            " QToolButton:checked { background: rgba(127,140,255,0.30); }"
            " QToolButton:disabled { color: #555; }")
CRUMB_QSS = ("QToolButton { background: transparent; border: none; border-radius: 6px; padding: 4px 8px;"
             " font-size: 10pt; } QToolButton:hover { background: rgba(255,255,255,0.10); }")


# ================================================================ операции с файлами (как в Windows)
class SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [("hwnd", wt.HWND), ("wFunc", wt.UINT), ("pFrom", wt.LPCWSTR), ("pTo", wt.LPCWSTR),
                ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wt.BOOL),
                ("hNameMappings", wt.LPVOID), ("lpszProgressTitle", wt.LPCWSTR)]


class SHELLEXECUTEINFOW(ctypes.Structure):
    _fields_ = [("cbSize", wt.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wt.HWND), ("lpVerb", wt.LPCWSTR),
                ("lpFile", wt.LPCWSTR), ("lpParameters", wt.LPCWSTR), ("lpDirectory", wt.LPCWSTR),
                ("nShow", ctypes.c_int), ("hInstApp", wt.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                ("lpClass", wt.LPCWSTR), ("hkeyClass", wt.HKEY), ("dwHotKey", wt.DWORD),
                ("hIconOrMonitor", wt.HANDLE), ("hProcess", wt.HANDLE)]


_shell32 = ctypes.WinDLL("shell32")
_shell32.SHFileOperationW.argtypes = [ctypes.POINTER(SHFILEOPSTRUCTW)]
_shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(SHELLEXECUTEINFOW)]
_ole32 = ctypes.WinDLL("ole32")


def _file_op(func, sources, dest=None, flags=0x40, on_done=None):
    """FO_MOVE=1, FO_COPY=2, FO_DELETE=3. Показывает обычный прогресс Windows. В отдельном потоке."""
    def work():
        _ole32.CoInitialize(None)
        try:
            op = SHFILEOPSTRUCTW()
            op.wFunc = func
            op.pFrom = "\0".join(os.path.normpath(s) for s in sources) + "\0"
            op.pTo = (os.path.normpath(dest) + "\0") if dest else None
            op.fFlags = flags
            _shell32.SHFileOperationW(ctypes.byref(op))
        finally:
            _ole32.CoUninitialize()
            if on_done:
                on_done()
    threading.Thread(target=work, daemon=True).start()


def show_properties(path):
    sei = SHELLEXECUTEINFOW()
    sei.cbSize = ctypes.sizeof(SHELLEXECUTEINFOW)
    sei.fMask = 0x0000000C                    # SEE_MASK_INVOKEIDLIST
    sei.lpVerb = "properties"
    sei.lpFile = os.path.normpath(path)
    sei.nShow = 1
    _shell32.ShellExecuteExW(ctypes.byref(sei))


def known_folders():
    home = os.path.expanduser("~")
    names = {"Desktop": T("Рабочий стол", "Desktop"), "Downloads": T("Загрузки", "Downloads"),
             "Documents": T("Документы", "Documents"), "Pictures": T("Изображения", "Pictures"),
             "Music": T("Музыка", "Music"), "Videos": T("Видео", "Videos")}
    paths = {}
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            reg = {"Desktop": "Desktop", "Documents": "Personal", "Pictures": "My Pictures",
                   "Music": "My Music", "Videos": "My Video",
                   "Downloads": "{374DE290-123F-4565-9164-39C4925E467B}"}
            for key, val in reg.items():
                try:
                    paths[key] = os.path.expandvars(winreg.QueryValueEx(k, val)[0])
                except OSError:
                    pass
    except OSError:
        pass
    out = [(T("Домашняя папка", "Home"), home, "")]
    glyphs = {"Desktop": "", "Downloads": "", "Documents": "", "Pictures": "",
              "Music": "", "Videos": ""}
    for key in ("Desktop", "Downloads", "Documents", "Pictures", "Music", "Videos"):
        p = paths.get(key, os.path.join(home, key))
        if os.path.isdir(p):
            out.append((names[key], p, glyphs[key]))
    return out


# ================================================================ миниатюры
class _ThumbJob(QRunnable):
    def __init__(self, path, size, sink):
        super().__init__()
        self.path, self.size, self.sink = path, size, sink

    def run(self):
        r = QImageReader(self.path)
        r.setAutoTransform(True)
        s = r.size()
        if s.isValid():
            s.scale(self.size, self.size, Qt.KeepAspectRatio)
            r.setScaledSize(s)
        img = r.read()
        self.sink.ready.emit(self.path, img)


class ThumbCache(QObject):
    ready = Signal(str, QImage)
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.cache = {}
        self.pending = set()
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(3)
        self.ready.connect(self._store)

    def get(self, path, size):
        if path in self.cache:
            return self.cache[path]
        if path not in self.pending and len(self.cache) < 3000:
            self.pending.add(path)
            self.pool.start(_ThumbJob(path, size, self))
        return None

    def _store(self, path, img):
        self.pending.discard(path)
        self.cache[path] = QPixmap.fromImage(img) if not img.isNull() else QPixmap()
        self.changed.emit()


class GridDelegate(QStyledItemDelegate):
    """Плитки: большая иконка или миниатюра + имя в 2 строки."""

    def __init__(self, model, thumbs, view):
        super().__init__(view)
        self.model, self.thumbs, self.view = model, thumbs, view
        self.size = 64

    def sizeHint(self, _opt, _idx):
        return QSize(self.size + 44, self.size + 50)

    def paint(self, p, opt, idx):
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = opt.rect.adjusted(3, 3, -3, -3)
        if opt.state & QStyle.State_Selected:
            p.setBrush(QColor(127, 140, 255, 90))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(r, 10, 10)
        elif opt.state & QStyle.State_MouseOver:
            p.setBrush(QColor(255, 255, 255, 16))
            p.setPen(Qt.NoPen)
            p.drawRoundedRect(r, 10, 10)
        path = self.model.filePath(idx)
        icon_rect = QRect(r.center().x() - self.size // 2, r.top() + 6, self.size, self.size)
        pm = None
        if os.path.splitext(path)[1].lower() in IMAGE_EXT:
            pm = self.thumbs.get(path, self.size * 2)
        if pm is not None and not pm.isNull():
            s = pm.size().scaled(icon_rect.size(), Qt.KeepAspectRatio)
            target = QRect(0, 0, s.width(), s.height())
            target.moveCenter(icon_rect.center())
            p.drawPixmap(target, pm)
        else:
            ic = self.model.fileIcon(idx)
            ic.paint(p, icon_rect)
        text_rect = QRect(r.left() + 4, icon_rect.bottom() + 4, r.width() - 8, r.bottom() - icon_rect.bottom() - 4)
        p.setPen(QColor("#EDEDF2"))
        fm = opt.fontMetrics
        name = self.model.fileName(idx)
        # перенос имени максимум на 2 строки
        cut = len(name)
        for i in range(1, len(name) + 1):
            if fm.horizontalAdvance(name[:i]) > text_rect.width():
                cut = i - 1
                break
        lines = [name[:cut]]
        if cut < len(name):
            lines.append(fm.elidedText(name[cut:], Qt.ElideRight, text_rect.width()))
        for i, line in enumerate(lines[:2]):
            p.drawText(QRect(text_rect.left(), text_rect.top() + i * fm.height(), text_rect.width(), fm.height()),
                       Qt.AlignHCenter, line)
        p.restore()


# ================================================================ окно
class ExplorerWindow(QMainWindow):
    clipboard = {"paths": [], "cut": False}       # общий для всех окон проводника

    def __init__(self, cfg, path=None, open_new=None):
        super().__init__()
        self.cfg = cfg
        self.open_new = open_new
        self.setWindowTitle("Infinity Explorer")
        self.setWindowIcon(make_app_icon())
        self.resize(1100, 680)
        self.history, self.future = [], []
        self.current = ""

        self.model = QFileSystemModel(self)
        self.model.setRootPath("")
        self.model.setReadOnly(False)
        self.model.setNameFilterDisables(False)
        self._apply_hidden()
        self.thumbs = ThumbCache()

        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # --- верхняя панель
        bar = QFrame()
        bar.setStyleSheet("QFrame { background: #25252c; border-bottom: 1px solid #383842; }")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(10, 8, 10, 8)
        bl.setSpacing(4)
        self.b_back, self.b_fwd, self.b_up, self.b_ref = (QToolButton() for _ in range(4))
        for b, g, tip, fn in ((self.b_back, "", T("Назад (Alt+←)", "Back (Alt+Left)"), self.back),
                              (self.b_fwd, "", T("Вперёд (Alt+→)", "Forward (Alt+Right)"), self.forward),
                              (self.b_up, "", T("Вверх (Alt+↑)", "Up (Alt+Up)"), self.up),
                              (self.b_ref, "refresh", T("Обновить (F5)", "Refresh (F5)"), self.refresh)):
            set_icon(b, g, 15)
            b.setToolTip(tip)
            b.setStyleSheet(TOOL_QSS)
            b.clicked.connect(fn)
            bl.addWidget(b)

        self.path_stack = QStackedWidget()
        self.path_stack.setFixedHeight(34)
        crumb_host = QFrame()
        crumb_host.setStyleSheet("QFrame { background: #1d1d22; border: 1px solid #383842; border-radius: 8px; }")
        self.crumbs = QHBoxLayout(crumb_host)
        self.crumbs.setContentsMargins(4, 0, 4, 0)
        self.crumbs.setSpacing(0)
        crumb_host.mousePressEvent = lambda _e: self._edit_path()
        self.path_edit = QLineEdit()
        self.path_edit.returnPressed.connect(lambda: self.go(self.path_edit.text().strip().strip('"')))
        self.path_edit.editingFinished.connect(lambda: self.path_stack.setCurrentIndex(0))
        self.path_stack.addWidget(crumb_host)
        self.path_stack.addWidget(self.path_edit)
        bl.addWidget(self.path_stack, 1)

        self.search = QLineEdit()
        self.search.setPlaceholderText(T("Поиск в папке", "Search folder"))
        self.search.setFixedWidth(220)
        self.search.textChanged.connect(self._filter)
        bl.addWidget(self.search)

        self.b_new = QToolButton()
        set_icon(self.b_new, "", 15)
        self.b_new.setToolTip(T("Новая папка (Ctrl+Shift+N)", "New folder (Ctrl+Shift+N)"))
        self.b_new.clicked.connect(self.new_folder)
        self.b_grid = QToolButton()
        set_icon(self.b_grid, "", 15)
        self.b_grid.setCheckable(True)
        self.b_grid.setToolTip(T("Плитки", "Grid"))
        self.b_list = QToolButton()
        set_icon(self.b_list, "", 15)
        self.b_list.setCheckable(True)
        self.b_list.setToolTip(T("Таблица", "Details"))
        self.b_hidden = QToolButton()
        set_icon(self.b_hidden, "", 15)
        self.b_hidden.setCheckable(True)
        self.b_hidden.setChecked(cfg["explorer"].get("hidden", False))
        self.b_hidden.setToolTip(T("Скрытые файлы", "Hidden files"))
        self.b_hidden.toggled.connect(self._toggle_hidden)
        self.b_grid.clicked.connect(lambda: self.set_view("grid"))
        self.b_list.clicked.connect(lambda: self.set_view("list"))
        self.b_unzip = QToolButton()
        set_icon(self.b_unzip, "download", 15)
        self.b_unzip.setText(" " + T("Распаковать", "Extract"))
        self.b_unzip.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.b_unzip.setToolTip(T("Распаковать выбранный .zip в папку с тем же именем",
                                  "Extract the selected .zip into a folder with the same name"))
        self.b_unzip.clicked.connect(lambda: self._selected_zip() and self.extract_zip(self._selected_zip(), True))
        self.b_unzip.hide()
        self.b_sort = QToolButton()
        set_icon(self.b_sort, "\uE8CB", 15)
        self.b_sort.setToolTip(T("Сортировка", "Sort"))
        self.b_sort.clicked.connect(self._sort_menu)
        for b in (self.b_unzip, self.b_new, self.b_sort, self.b_grid, self.b_list, self.b_hidden):
            b.setStyleSheet(TOOL_QSS)
            bl.addWidget(b)
        root.addWidget(bar)

        # --- боковая панель + содержимое
        split = QSplitter()
        split.setHandleWidth(1)
        self.side = QListWidget(objectName="sidebar")
        self.side.setIconSize(QSize(18, 18))
        self.side.setFixedWidth(220)
        self.side.itemClicked.connect(self._side_clicked)
        self.side.setContextMenuPolicy(Qt.CustomContextMenu)
        self.side.customContextMenuRequested.connect(self._side_menu)
        split.addWidget(self.side)

        self.stack = QStackedWidget()
        self.grid = QListView()
        self.grid.setViewMode(QListView.IconMode)
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setMovement(QListView.Static)
        self.grid.setUniformItemSizes(True)
        self.grid.setSpacing(4)
        self.grid.setMouseTracking(True)
        self.grid.setWordWrap(True)
        self.delegate = GridDelegate(self.model, self.thumbs, self.grid)
        self.grid.setItemDelegate(self.delegate)
        self.thumbs.changed.connect(self.grid.viewport().update)
        self.table = QTreeView()
        self.table.setRootIsDecorated(False)
        self.table.setItemsExpandable(False)
        self.table.setSortingEnabled(True)
        self.table.setUniformRowHeights(True)
        self.table.setIconSize(QSize(18, 18))
        for v in (self.grid, self.table):
            v.setModel(self.model)
            v.setSelectionMode(QAbstractItemView.ExtendedSelection)
            v.setEditTriggers(QAbstractItemView.EditKeyPressed | QAbstractItemView.SelectedClicked)
            v.setDragDropMode(QAbstractItemView.DragDrop)
            v.setDefaultDropAction(Qt.MoveAction)
            v.doubleClicked.connect(self.activate)
            v.setContextMenuPolicy(Qt.CustomContextMenu)
            v.customContextMenuRequested.connect(self._context_menu)
        self.table.header().setSectionResizeMode(0, QHeaderView.Stretch)
        col, order = self.cfg["explorer"].get("sort", [3, 1])     # по умолчанию: свежие сверху
        self.table.sortByColumn(col, Qt.DescendingOrder if order else Qt.AscendingOrder)
        self.model.sort(col, Qt.DescendingOrder if order else Qt.AscendingOrder)
        self.table.header().sortIndicatorChanged.connect(self._save_sort)
        self.stack.addWidget(self.grid)
        self.stack.addWidget(self.table)
        split.addWidget(self.stack)
        split.setStretchFactor(1, 1)
        root.addWidget(split, 1)
        self.setCentralWidget(central)
        self.status = self.statusBar()

        for v in (self.grid, self.table):
            v.selectionModel().selectionChanged.connect(lambda *_: self._update_status())
        self.model.directoryLoaded.connect(lambda _p: self._update_status())

        self._shortcuts()
        self._build_sidebar()
        self.set_view(cfg["explorer"].get("view", "grid"))
        self.go(path or os.path.expanduser("~"), remember=False)

    # ------------------------------------------------------------ вид
    def showEvent(self, e):
        super().showEvent(e)
        win32.set_dark_titlebar(int(self.winId()), True)

    def view(self):
        return self.stack.currentWidget()

    def set_view(self, mode):
        self.stack.setCurrentIndex(0 if mode == "grid" else 1)
        self.b_grid.setChecked(mode == "grid")
        self.b_list.setChecked(mode != "grid")
        self.cfg.data["explorer"]["view"] = mode
        self.cfg.save()
        if self.current:
            self.view().setRootIndex(self.model.index(self.current))

    def _apply_hidden(self):
        f = QDir.AllEntries | QDir.NoDotAndDotDot | QDir.AllDirs
        if self.cfg["explorer"].get("hidden"):
            f |= QDir.Hidden | QDir.System
        self.model.setFilter(f)

    def _toggle_hidden(self, on):
        self.cfg.data["explorer"]["hidden"] = on
        self.cfg.save()
        self._apply_hidden()

    def _build_sidebar(self):
        self.side.clear()
        for name, path, glyph in known_folders():
            it = QListWidgetItem(icon(glyph, "#c9c9d6", 18), name)
            it.setData(Qt.UserRole, path)
            self.side.addItem(it)
        self._side_header(T("ДИСКИ", "DRIVES"))
        for d in QDir.drives():
            p = d.absoluteFilePath()
            label = p.rstrip("/\\")
            try:
                import shutil
                u = shutil.disk_usage(p)
                label += f"   {u.free / 1024 ** 3:.0f} " + T("ГБ свободно", "GB free")
            except OSError:
                pass
            it = QListWidgetItem(icon("", "#c9c9d6", 18), label)
            it.setData(Qt.UserRole, p)
            self.side.addItem(it)
        pins = [p for p in self.cfg["explorer"]["pinned"] if os.path.isdir(p)]
        if pins:
            self._side_header(T("ЗАКРЕПЛЁННЫЕ", "PINNED"))
            for p in pins:
                it = QListWidgetItem(icon("pin", "#c9c9d6", 18), os.path.basename(p.rstrip("\\/")) or p)
                it.setData(Qt.UserRole, p)
                it.setToolTip(p)
                self.side.addItem(it)
        self._side_header("")
        it = QListWidgetItem(icon("delete", "#c9c9d6", 18), T("Корзина", "Recycle Bin"))
        it.setData(Qt.UserRole, "shell:RecycleBinFolder")
        self.side.addItem(it)

    def _side_header(self, text):
        it = QListWidgetItem(text)
        it.setFlags(Qt.NoItemFlags)
        self.side.addItem(it)

    def _side_clicked(self, it):
        p = it.data(Qt.UserRole)
        if not p:
            return
        if p.startswith("shell:"):
            os.startfile(p)
        else:
            self.go(p)

    def _side_menu(self, pos):
        it = self.side.itemAt(pos)
        if not it or not it.data(Qt.UserRole) or it.data(Qt.UserRole) not in self.cfg["explorer"]["pinned"]:
            return
        m = infinity_menu(self)
        m.addAction(T("Открепить", "Unpin"), lambda: self._unpin(it.data(Qt.UserRole)))
        m.exec(self.side.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------ навигация
    def go(self, path, remember=True):
        if not path:
            return
        path = os.path.normpath(os.path.expandvars(path))
        if not os.path.isdir(path):
            if os.path.exists(path):
                os.startfile(path)
            else:
                QMessageBox.warning(self, "Infinity Explorer", T("Папка не найдена:\n", "Folder not found:\n") + path)
            return
        if remember and self.current and self.current != path:
            self.history.append(self.current)
            self.future.clear()
        self.current = path
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.model.setNameFilters([])
        idx = self.model.index(path)
        self.grid.setRootIndex(idx)
        self.table.setRootIndex(idx)
        self.setWindowTitle(f"{os.path.basename(path) or path} — Infinity Explorer")
        self._crumbs()
        self.b_back.setEnabled(bool(self.history))
        self.b_fwd.setEnabled(bool(self.future))
        self.b_up.setEnabled(os.path.dirname(path) != path)
        self.path_stack.setCurrentIndex(0)
        self._update_status()

    def back(self):
        if self.history:
            self.future.append(self.current)
            self.go(self.history.pop(), remember=False)

    def forward(self):
        if self.future:
            self.history.append(self.current)
            self.go(self.future.pop(), remember=False)

    def up(self):
        parent = os.path.dirname(self.current)
        if parent and parent != self.current:
            self.go(parent)

    def refresh(self):
        self.model.setRootPath("")
        self.go(self.current, remember=False)
        self._build_sidebar()

    def _crumbs(self):
        while self.crumbs.count():
            it = self.crumbs.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        parts = []
        p = self.current
        while True:
            parent = os.path.dirname(p)
            parts.append(p)
            if parent == p or not parent:
                break
            p = parent
        parts.reverse()
        for i, part in enumerate(parts):
            if i:
                sep = QLabel("›")
                sep.setStyleSheet("color: #77778a; background: transparent; border: none; padding: 0 2px;")
                self.crumbs.addWidget(sep)
            b = QToolButton()
            b.setText(os.path.basename(part.rstrip("\\/")) or part.rstrip("\\"))
            b.setStyleSheet(CRUMB_QSS)
            b.clicked.connect(lambda _=False, x=part: self.go(x))
            self.crumbs.addWidget(b)
        self.crumbs.addStretch(1)

    def _edit_path(self):
        self.path_edit.setText(self.current)
        self.path_stack.setCurrentIndex(1)
        self.path_edit.setFocus()
        self.path_edit.selectAll()

    def _filter(self, text):
        text = text.strip()
        self.model.setNameFilters([f"*{text}*"] if text else [])

    # ------------------------------------------------------------ выделение и действия
    def selected(self):
        rows = self.view().selectionModel().selectedRows(0) if self.view() is self.table else \
            self.view().selectionModel().selectedIndexes()
        return [self.model.filePath(i) for i in rows]

    def activate(self, idx):
        path = self.model.filePath(idx)
        if os.path.isdir(path):
            self.go(path)
        elif path.lower().endswith(".zip"):
            self.open_zip(path)
        else:
            try:
                os.startfile(path)
            except OSError as ex:
                QMessageBox.warning(self, "Infinity Explorer", str(ex))

    def open_zip(self, path):
        from .zipview import ZipDialog
        ZipDialog(self, path, on_extracted=self._after_extract).exec()

    def _after_extract(self, dest):
        if os.path.isdir(dest) and os.path.normpath(dest) != self.current:
            self.go(dest)
        else:
            self.refresh()

    def extract_zip(self, path, into_folder=True):
        from .zipview import extract, unique_folder
        base = os.path.splitext(os.path.basename(path))[0]
        dest = unique_folder(os.path.join(os.path.dirname(path), base)) if into_folder else os.path.dirname(path)
        extract(self, path, dest, None, self._after_extract)

    def _selected_zip(self):
        sel = self.selected()
        return sel[0] if len(sel) == 1 and sel[0].lower().endswith(".zip") else None

    def open_selected(self):
        for p in self.selected()[:20]:
            if os.path.isdir(p):
                self.go(p)
                return
            if p.lower().endswith(".zip"):
                self.open_zip(p)
                return
            try:
                os.startfile(p)
            except OSError:
                pass

    def copy(self, cut=False):
        sel = self.selected()
        if sel:
            ExplorerWindow.clipboard = {"paths": sel, "cut": cut}
            from PySide6.QtCore import QMimeData, QUrl
            md = QMimeData()
            md.setUrls([QUrl.fromLocalFile(p) for p in sel])
            QApplication.clipboard().setMimeData(md)

    def paste(self):
        clip = ExplorerWindow.clipboard
        paths = clip["paths"]
        if not paths:
            urls = QApplication.clipboard().mimeData().urls()
            paths = [u.toLocalFile() for u in urls if u.isLocalFile()]
        if not paths:
            return
        same_dir = all(os.path.dirname(os.path.normpath(p)) == self.current for p in paths)
        flags = 0x40 | (0x8 if same_dir else 0)          # ALLOWUNDO | RENAMEONCOLLISION
        _file_op(1 if clip["cut"] else 2, paths, self.current, flags)
        if clip["cut"]:
            ExplorerWindow.clipboard = {"paths": [], "cut": False}

    def delete(self, permanent=False):
        sel = self.selected()
        if not sel:
            return
        if permanent:
            r = QMessageBox.question(self, "Infinity Explorer",
                                     T("Удалить навсегда (без корзины)?\n", "Delete permanently (skip Recycle Bin)?\n")
                                     + "\n".join(os.path.basename(p) for p in sel[:8]))
            if r != QMessageBox.Yes:
                return
            _file_op(3, sel, flags=0x10)                 # NOCONFIRMATION, без ALLOWUNDO
        else:
            _file_op(3, sel, flags=0x40)                 # в корзину (Windows сама спросит)

    def rename(self):
        idx = self.view().currentIndex()
        if idx.isValid():
            self.view().edit(idx)

    def new_folder(self):
        from .desktop_menu import unique_name
        p = unique_name(self.current, T("Новая папка", "New folder"))
        try:
            os.makedirs(p)
        except OSError as ex:
            QMessageBox.warning(self, "Infinity Explorer", str(ex))
            return
        QTimer.singleShot(300, lambda: self._select_and_edit(p))

    def new_text(self):
        from .desktop_menu import unique_name
        p = unique_name(self.current, T("Новый текстовый документ", "New Text Document"), ".txt")
        try:
            open(p, "w", encoding="utf-8").close()
        except OSError as ex:
            QMessageBox.warning(self, "Infinity Explorer", str(ex))
            return
        QTimer.singleShot(300, lambda: self._select_and_edit(p))

    def _select_and_edit(self, path):
        idx = self.model.index(path)
        if idx.isValid():
            self.view().setCurrentIndex(idx)
            self.view().edit(idx)

    def copy_path(self):
        sel = self.selected() or [self.current]
        QApplication.clipboard().setText("\n".join(os.path.normpath(p) for p in sel))

    def terminal_here(self, path=None):
        d = path if path and os.path.isdir(path) else self.current
        try:
            subprocess.Popen(["wt.exe", "-d", d])
        except OSError:
            subprocess.Popen(["cmd.exe"], cwd=d, creationflags=0x10)

    def pin(self, path):
        lst = self.cfg.data["explorer"]["pinned"]
        if path not in lst:
            lst.append(path)
            self.cfg.save()
            self._build_sidebar()

    def _unpin(self, path):
        self.cfg.data["explorer"]["pinned"] = [p for p in self.cfg["explorer"]["pinned"] if p != path]
        self.cfg.save()
        self._build_sidebar()

    def _context_menu(self, pos):
        v = self.view()
        idx = v.indexAt(pos)
        if idx.isValid() and not v.selectionModel().isSelected(idx):
            v.setCurrentIndex(idx)
        sel = self.selected() if idx.isValid() else []
        m = infinity_menu(self, self.cfg["dock"].get("hover_color", "#5A7F8CFF"))
        if sel:
            m.addAction(icon("open"), T("Открыть", "Open"), self.open_selected)
            if len(sel) == 1 and os.path.isdir(sel[0]):
                if self.open_new:
                    m.addAction(icon(""), T("Открыть в новом окне", "Open in new window"),
                                lambda: self.open_new(sel[0]))
                m.addAction(icon("pin"), T("Закрепить слева", "Pin to sidebar"), lambda: self.pin(sel[0]))
                m.addAction(icon("terminal"), T("Открыть в Терминале", "Open in Terminal"),
                            lambda: self.terminal_here(sel[0]))
            elif len(sel) == 1 and sel[0].lower().endswith(".zip"):
                base = os.path.splitext(os.path.basename(sel[0]))[0]
                m.addAction(icon("folder"), T("Открыть архив", "Open archive"), lambda: self.open_zip(sel[0]))
                m.addAction(icon("download"), T(f"Распаковать в «{base}»", f"Extract to “{base}”"),
                            lambda: self.extract_zip(sel[0], True))
                m.addAction(icon("download"), T("Распаковать здесь", "Extract here"),
                            lambda: self.extract_zip(sel[0], False))
            if len(sel) == 1 and not os.path.isdir(sel[0]):
                m.addAction(icon("apps"), T("Открыть с помощью…", "Open with…"),
                            lambda: subprocess.Popen(["rundll32.exe", "shell32.dll,OpenAs_RunDLL",
                                                      os.path.normpath(sel[0])]))
            m.addSeparator()
            m.addAction(icon(""), T("Вырезать", "Cut") + "\tCtrl+X", lambda: self.copy(True))
            m.addAction(icon(""), T("Копировать", "Copy") + "\tCtrl+C", self.copy)
        if ExplorerWindow.clipboard["paths"] or QApplication.clipboard().mimeData().hasUrls():
            m.addAction(icon(""), T("Вставить", "Paste") + "\tCtrl+V", self.paste)
        if sel:
            m.addSeparator()
            if len(sel) == 1:
                m.addAction(icon(""), T("Переименовать", "Rename") + "\tF2", self.rename)
            m.addAction(icon("delete"), T("Удалить", "Delete") + "\tDel", self.delete)
            m.addAction(icon(""), T("Копировать путь", "Copy path"), self.copy_path)
            m.addSeparator()
            m.addAction(icon(""), T("Свойства", "Properties"), lambda: show_properties(sel[0]))
            m.addAction(icon("explorer"), T("Показать в проводнике Windows", "Show in Windows Explorer"),
                        lambda: subprocess.Popen(["explorer", "/select,", os.path.normpath(sel[0])]))
        else:
            m.addSeparator()
            new = infinity_menu(m)
            new.setTitle(T("Создать", "New"))
            new.setIcon(icon("add"))
            new.addAction(icon("folder"), T("Папку", "Folder"), self.new_folder)
            new.addAction(icon("note"), T("Текстовый документ", "Text document"), self.new_text)
            m.addMenu(new)
            m.addAction(icon("refresh"), T("Обновить", "Refresh") + "\tF5", self.refresh)
            m.addAction(icon("terminal"), T("Открыть в Терминале", "Open in Terminal"), self.terminal_here)
            m.addAction(icon("pin"), T("Закрепить эту папку", "Pin this folder"), lambda: self.pin(self.current))
            m.addAction(icon(""), T("Свойства папки", "Folder properties"),
                        lambda: show_properties(self.current))
        m.exec(v.viewport().mapToGlobal(pos))

    def _shortcuts(self):
        for seq, fn in (("Alt+Left", self.back), ("Alt+Right", self.forward), ("Alt+Up", self.up),
                        ("F5", self.refresh), ("Ctrl+L", self._edit_path),
                        ("Ctrl+F", lambda: self.search.setFocus()), ("Ctrl+Shift+N", self.new_folder),
                        ("Ctrl+N", lambda: self.open_new and self.open_new(self.current)), ("Ctrl+W", self.close)):
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.WindowShortcut)
            sc.activated.connect(fn)
        # клавиши, которые работают только в списке файлов (чтобы не мешать полям ввода)
        for v in (self.grid, self.table):
            for seq, fn in (("Return", self.open_selected), ("Enter", self.open_selected),
                            ("Backspace", self.back), ("Delete", self.delete),
                            ("Shift+Delete", lambda: self.delete(True)), ("F2", self.rename),
                            ("Ctrl+C", self.copy), ("Ctrl+X", lambda: self.copy(True)), ("Ctrl+V", self.paste),
                            ("Ctrl+A", lambda v=v: v.selectAll())):
                sc = QShortcut(QKeySequence(seq), v)
                sc.setContext(Qt.WidgetShortcut)
                sc.activated.connect(lambda v=v, fn=fn: None if v.state() == QAbstractItemView.EditingState
                                     else fn())

    def _save_sort(self, col, order):
        self.cfg.data["explorer"]["sort"] = [int(col), 1 if order == Qt.DescendingOrder else 0]
        self.cfg.save()

    def set_sort(self, col, descending):
        order = Qt.DescendingOrder if descending else Qt.AscendingOrder
        self.table.sortByColumn(col, order)
        self.model.sort(col, order)
        self._save_sort(col, order)

    def _sort_menu(self):
        m = infinity_menu(self)
        cur = self.cfg["explorer"].get("sort", [3, 1])
        for col, desc, ru, en in ((3, 1, "Сначала новые (последние изменённые)", "Newest first (recently changed)"),
                                  (3, 0, "Сначала старые", "Oldest first"),
                                  (0, 0, "По имени (А→Я)", "By name (A→Z)"),
                                  (1, 1, "Сначала большие", "Largest first"),
                                  (2, 0, "По типу", "By type")):
            a = m.addAction(T(ru, en), lambda c=col, d=desc: self.set_sort(c, d))
            a.setCheckable(True)
            a.setChecked(cur == [col, desc])
        m.exec(self.b_sort.mapToGlobal(self.b_sort.rect().bottomLeft()))

    def _update_status(self):
        try:
            self.b_unzip.setVisible(bool(self._selected_zip()))
            idx = self.model.index(self.current)
            n = self.model.rowCount(idx)
            sel = self.selected()
            text = f"{n} " + T("элементов", "items")
            if sel:
                size = sum(os.path.getsize(p) for p in sel if os.path.isfile(p))
                text += f"   ·   " + T("выбрано ", "selected ") + f"{len(sel)}"
                if size:
                    from .sysmon_tab import fmt_bytes
                    text += f" ({fmt_bytes(size)})"
            import shutil
            u = shutil.disk_usage(self.current)
            text += f"   ·   {u.free / 1024 ** 3:.1f} " + T("ГБ свободно на диске", "GB free on disk")
            self.status.showMessage(text)
        except Exception:
            pass


class ExplorerManager:
    """Держит открытые окна проводника."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.windows = []

    def open(self, path=None):
        w = ExplorerWindow(self.cfg, path, open_new=self.open)
        w.setAttribute(Qt.WA_DeleteOnClose)
        w.destroyed.connect(lambda *_: self.windows.remove(w) if w in self.windows else None)
        self.windows.append(w)
        if self.windows[:-1]:
            last = self.windows[-2]
            w.move(last.pos().x() + 30, last.pos().y() + 30)
        anim.fade_in_window(w)
        w.raise_()
        w.activateWindow()
        win32.activate_window(int(w.winId()))
        return w
