"""Просмотр и распаковка .zip в Infinity Explorer."""
import datetime
import os
import shutil
import tempfile
import zipfile

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QHeaderView, QLabel, QMessageBox, QProgressDialog,
                               QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from core.i18n import T
from .icons import icon
from .sysmon_tab import fmt_bytes


def entry_name(info):
    """Правильное имя файла в архиве (архивы из Проводника Windows хранят русские имена в cp866)."""
    name = info.filename
    if not info.flag_bits & 0x800:
        try:
            raw = name.encode("cp437")
            try:
                name = raw.decode("utf-8")
            except UnicodeDecodeError:
                name = raw.decode("cp866")
        except UnicodeError:
            pass
    return name.replace("\\", "/")


def safe_target(dest, name):
    """Защита от архивов, которые пытаются записать файлы за пределы папки (../)."""
    target = os.path.normpath(os.path.join(dest, name))
    if not os.path.abspath(target).startswith(os.path.abspath(dest) + os.sep) and \
            os.path.abspath(target) != os.path.abspath(dest):
        return None
    return target


class ExtractTask(QThread):
    progress = Signal(int, int)
    done = Signal(str)
    failed = Signal(str)

    def __init__(self, zip_path, dest, only=None):
        super().__init__()
        self.zip_path, self.dest, self.only = zip_path, dest, only
        self.cancel = False

    def run(self):
        try:
            with zipfile.ZipFile(self.zip_path) as zf:
                infos = [i for i in zf.infolist() if self.only is None or entry_name(i) in self.only
                         or any(entry_name(i).startswith(o.rstrip("/") + "/") for o in self.only)]
                total = sum(i.file_size for i in infos) or 1
                done = 0
                for info in infos:
                    if self.cancel:
                        self.failed.emit(T("Отменено", "Cancelled"))
                        return
                    name = entry_name(info)
                    target = safe_target(self.dest, name)
                    if not target:
                        continue
                    if name.endswith("/"):
                        os.makedirs(target, exist_ok=True)
                        continue
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    with zf.open(info) as src, open(target, "wb") as out:
                        while True:
                            chunk = src.read(1024 * 512)
                            if not chunk:
                                break
                            out.write(chunk)
                            done += len(chunk)
                            self.progress.emit(done, total)
                    try:
                        t = datetime.datetime(*info.date_time).timestamp()
                        os.utime(target, (t, t))
                    except (ValueError, OSError):
                        pass
            self.done.emit(self.dest)
        except zipfile.BadZipFile:
            self.failed.emit(T("Это не zip-архив или он повреждён.", "Not a zip archive or it's damaged."))
        except Exception as ex:
            self.failed.emit(str(ex))


def extract(parent, zip_path, dest, only=None, on_done=None):
    """Распаковка с окном прогресса."""
    os.makedirs(dest, exist_ok=True)
    dlg = QProgressDialog(T("Распаковка…", "Extracting…"), T("Отмена", "Cancel"), 0, 1000, parent)
    dlg.setWindowTitle(os.path.basename(zip_path))
    dlg.setWindowModality(Qt.WindowModal)
    dlg.setMinimumDuration(300)
    task = ExtractTask(zip_path, dest, only)
    parent.__dict__.setdefault("_zip_tasks", []).append(task)
    task.progress.connect(lambda d, t: dlg.setValue(int(d / t * 1000)))
    dlg.canceled.connect(lambda: setattr(task, "cancel", True))

    def finished(path):
        dlg.close()
        if on_done:
            on_done(path)

    def failed(msg):
        dlg.close()
        QMessageBox.warning(parent, "Infinity Explorer", msg)
    task.done.connect(finished)
    task.failed.connect(failed)
    task.start()
    return task


def unique_folder(base):
    path, n = base, 2
    while os.path.exists(path):
        path = f"{base} ({n})"
        n += 1
    return path


class ZipDialog(QDialog):
    """Содержимое архива: папки и файлы, распаковка целиком или выбранного, открытие файла."""

    def __init__(self, parent, zip_path, on_extracted=None):
        super().__init__(parent)
        self.zip_path = zip_path
        self.on_extracted = on_extracted
        self.setWindowTitle(os.path.basename(zip_path) + " — Infinity Explorer")
        self.resize(760, 540)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        top = QLabel(os.path.basename(zip_path), objectName="title")
        lay.addWidget(top)
        self.info = QLabel("", objectName="hint")
        lay.addWidget(self.info)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([T("Имя", "Name"), T("Размер", "Size"), T("Сжато", "Packed"), T("Изменён", "Modified")])
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.setSelectionMode(QTreeWidget.ExtendedSelection)
        self.tree.itemDoubleClicked.connect(self._open_item)
        lay.addWidget(self.tree, 1)
        row = QHBoxLayout()
        base = os.path.splitext(os.path.basename(zip_path))[0]
        b_here = QPushButton(T("Распаковать сюда", "Extract here"))
        b_here.setIcon(icon("download", "#ECECF4", 16))
        b_folder = QPushButton(T(f"Распаковать в «{base}»", f"Extract to “{base}”"))
        b_folder.setObjectName("primary")
        b_to = QPushButton(T("Распаковать в…", "Extract to…"))
        b_sel = QPushButton(T("Извлечь выбранное…", "Extract selected…"))
        b_here.clicked.connect(lambda: self._extract(os.path.dirname(zip_path)))
        b_folder.clicked.connect(lambda: self._extract(unique_folder(os.path.join(os.path.dirname(zip_path), base))))
        b_to.clicked.connect(self._extract_to)
        b_sel.clicked.connect(self._extract_selected)
        for b in (b_here, b_to, b_sel):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(b_folder)
        lay.addLayout(row)
        self._load()

    def _load(self):
        try:
            zf = zipfile.ZipFile(self.zip_path)
        except zipfile.BadZipFile:
            self.info.setText(T("Это не zip-архив или он повреждён.", "Not a zip archive or it's damaged."))
            return
        folders = {}
        total, packed, count = 0, 0, 0
        with zf:
            for info in zf.infolist():
                name = entry_name(info)
                parts = [p for p in name.split("/") if p]
                if not parts:
                    continue
                parent = None
                path = ""
                for part in parts[:-1] if not name.endswith("/") else parts:
                    path += part + "/"
                    if path not in folders:
                        it = QTreeWidgetItem([part, "", "", ""])
                        it.setIcon(0, icon("folder", "#e8c26a", 16))
                        it.setData(0, Qt.UserRole, path)
                        (parent.addChild(it) if parent else self.tree.addTopLevelItem(it))
                        folders[path] = it
                    parent = folders[path]
                if name.endswith("/"):
                    continue
                d = datetime.datetime(*info.date_time).strftime("%d.%m.%Y %H:%M") if info.date_time[0] > 1980 else ""
                it = QTreeWidgetItem([parts[-1], fmt_bytes(info.file_size), fmt_bytes(info.compress_size), d])
                it.setIcon(0, icon("note", "#c9c9d6", 16))
                it.setData(0, Qt.UserRole, name)
                (parent.addChild(it) if parent else self.tree.addTopLevelItem(it))
                total += info.file_size
                packed += info.compress_size
                count += 1
        self.tree.sortItems(0, Qt.AscendingOrder)
        if self.tree.topLevelItemCount() <= 3:
            self.tree.expandAll()
        self.info.setText(T(f"Файлов: {count}  ·  распаковано: {fmt_bytes(total)}  ·  архив: {fmt_bytes(packed)}",
                            f"Files: {count}  ·  unpacked: {fmt_bytes(total)}  ·  archive: {fmt_bytes(packed)}"))

    def _done(self, path):
        if self.on_extracted:
            self.on_extracted(path)
        self.accept()

    def _extract(self, dest, only=None):
        extract(self, self.zip_path, dest, only, self._done)

    def _extract_to(self):
        d = QFileDialog.getExistingDirectory(self, T("Куда распаковать", "Extract to"), os.path.dirname(self.zip_path))
        if d:
            self._extract(d)

    def _selected_names(self):
        return [it.data(0, Qt.UserRole) for it in self.tree.selectedItems()]

    def _extract_selected(self):
        names = self._selected_names()
        if not names:
            QMessageBox.information(self, "Infinity Explorer", T("Сначала выдели файлы или папки.", "Select files or folders first."))
            return
        d = QFileDialog.getExistingDirectory(self, T("Куда извлечь", "Extract to"), os.path.dirname(self.zip_path))
        if d:
            self._extract(d, names)

    def _open_item(self, it, _col):
        name = it.data(0, Qt.UserRole)
        if not name or name.endswith("/"):
            return
        tmp = tempfile.mkdtemp(prefix="infinity_zip_")
        target = safe_target(tmp, name)
        if not target:
            return

        def opened(_p):
            try:
                os.startfile(target)
            except OSError as ex:
                QMessageBox.warning(self, "Infinity Explorer", str(ex))
        extract(self, self.zip_path, tmp, [name], opened)
