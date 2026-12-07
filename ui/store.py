"""W1X Store — магазин приложений W1CKIX (данные с GitHub, но в стиле магазина, а не страницы GitHub)."""
import os
import re
import subprocess

from PySide6.QtCore import QRectF, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QLinearGradient, QPainter, QPainterPath, QPen,
                           QPixmap)
from PySide6.QtWidgets import (QButtonGroup, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMainWindow, QMessageBox, QProgressBar, QPushButton, QScrollArea,
                               QSizePolicy, QStackedWidget, QTextBrowser, QToolButton, QVBoxLayout, QWidget)

from core import store_api, win32
from core.i18n import T
from . import anim
from .icons import icon
from .popup import infinity_menu
from .style import make_app_icon
from .sysmon_tab import fmt_bytes

C1, C2 = QColor("#5FF8FF"), QColor("#8C7BFF")

QSS = """
QWidget#store { background: #141419; }
QLabel { background: transparent; }
QFrame#card { background: #1e1e26; border: 1px solid #2b2b36; border-radius: 16px; }
QFrame#card:hover { border: 1px solid #7F8CFF; background: #22222c; }
QFrame#panel { background: #1e1e26; border: 1px solid #2b2b36; border-radius: 16px; }
QLabel#appName { font-size: 12.5pt; font-weight: 600; }
QLabel#desc { color: #a9a9bd; font-size: 9.5pt; }
QLabel#chip { background: #2a2a36; border-radius: 9px; padding: 3px 9px; color: #c9c9da; font-size: 8.5pt; }
QLabel#section { font-size: 15pt; font-weight: 700; }
QLabel#bigTitle { font-size: 26pt; font-weight: 700; color: white; }
QLabel#author { color: #9aa4ff; font-size: 10.5pt; font-weight: 600; }
QPushButton#get { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #5FF8FF, stop:1 #8C7BFF); color: #0d0d14;
                  border: none; border-radius: 18px; padding: 10px 26px; font-weight: 700; font-size: 10.5pt; }
QPushButton#get:hover { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #8ffbff, stop:1 #a99cff); }
QPushButton#getSmall { background: #2c2c3a; color: #e6e6f5; border: none; border-radius: 13px; padding: 5px 16px;
                       font-weight: 600; }
QPushButton#getSmall:hover { background: #7F8CFF; color: #0d0d14; }
QPushButton#ghost { background: #2a2a36; border: 1px solid #3a3a48; border-radius: 18px; padding: 10px 18px; }
QPushButton#ghost:hover { border-color: #7F8CFF; }
QPushButton#seg { background: transparent; border: none; border-bottom: 2px solid transparent; padding: 8px 14px;
                  color: #a9a9bd; font-size: 10.5pt; border-radius: 0; }
QPushButton#seg:checked { color: white; border-bottom: 2px solid #8C7BFF; }
QListWidget#nav { background: #18181f; border: none; border-right: 1px solid #262630; padding: 10px 8px; outline: none; }
QListWidget#nav::item { padding: 10px 12px; border-radius: 10px; margin: 2px 0; color: #cfcfe0; }
QListWidget#nav::item:hover { background: rgba(255,255,255,0.05); }
QListWidget#nav::item:selected { background: rgba(140,123,255,0.25); color: white; }
QTextBrowser { background: transparent; border: none; color: #dcdcea; font-size: 10.5pt; }
QProgressBar { background: #2a2a36; border: none; border-radius: 4px; height: 8px; text-align: center; color: transparent; }
QProgressBar::chunk { background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #5FF8FF, stop:1 #8C7BFF); border-radius: 4px; }
"""


# ================================================================ фоновые задачи
class Task(QThread):
    done = Signal(object)

    def __init__(self, fn, *args):
        super().__init__()
        self.fn, self.args = fn, args

    def run(self):
        try:
            self.done.emit(self.fn(*self.args))
        except Exception as ex:
            self.done.emit(ex)


_tasks = []


def run_task(fn, cb, *args):
    t = Task(fn, *args)
    _tasks.append(t)

    def finished(res):
        if t in _tasks:
            _tasks.remove(t)
        cb(res)
    t.done.connect(finished)
    t.start()


class DownloadTask(QThread):
    progress = Signal(int, int)
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, url, name):
        super().__init__()
        self.url, self.name = url, name
        self.cancel = False

    def run(self):
        try:
            path = store_api.download(self.url, self.name, lambda g, t: self.progress.emit(g, t),
                                      lambda: self.cancel)
            self.finished_ok.emit(path)
        except InterruptedError:
            self.failed.emit(T("Отменено", "Cancelled"))
        except Exception as ex:
            self.failed.emit(str(ex))


# ================================================================ элементы
class Banner(QWidget):
    """Картинка «cover» со скруглением и (опционально) тёмным градиентом снизу для текста."""

    def __init__(self, height, radius=16, overlay=False):
        super().__init__()
        self.pm = None
        self.radius = radius
        self.overlay = overlay
        self.setFixedHeight(height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_path(self, path):
        self.pm = QPixmap(path) if path else None
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(r, self.radius, self.radius)
        p.setClipPath(path)
        if self.pm and not self.pm.isNull():
            s = self.pm.size().scaled(self.size(), Qt.KeepAspectRatioByExpanding)
            p.drawPixmap(int((self.width() - s.width()) / 2), int((self.height() - s.height()) / 2),
                         self.pm.scaled(s, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
        else:
            g = QLinearGradient(0, 0, self.width(), self.height())
            g.setColorAt(0, QColor(95, 248, 255, 70))
            g.setColorAt(1, QColor(140, 123, 255, 90))
            p.fillRect(r, g)
            p.setPen(QColor(255, 255, 255, 120))
            p.setFont(QFont("Segoe UI", 28, QFont.Bold))
            p.drawText(r, Qt.AlignCenter, "W1X")
        if self.overlay:
            g = QLinearGradient(0, 0, 0, self.height())
            g.setColorAt(0.35, QColor(0, 0, 0, 0))
            g.setColorAt(1.0, QColor(10, 10, 16, 235))
            p.fillRect(r, g)


class GradientTitle(QWidget):
    def __init__(self, text, size=17):
        super().__init__()
        self.text = text
        self.font_ = QFont("Segoe UI", size, QFont.Bold)
        from PySide6.QtGui import QFontMetrics
        fm = QFontMetrics(self.font_)
        self.setFixedSize(fm.horizontalAdvance(text) + 6, fm.height() + 6)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        g = QLinearGradient(0, 0, self.width(), 0)
        g.setColorAt(0, C1)
        g.setColorAt(1, C2)
        p.setPen(QPen(g, 1))
        p.setFont(self.font_)
        p.drawText(self.rect(), Qt.AlignVCenter | Qt.AlignLeft, self.text)


def chip(text):
    return QLabel(text, objectName="chip")


def nice_date(iso):
    if not iso:
        return ""
    y, m, d = iso[:10].split("-")
    return f"{d}.{m}.{y}"


class AppCard(QFrame):
    clicked = Signal(dict)
    get = Signal(dict)

    def __init__(self, app):
        super().__init__(objectName="card")
        self.app = app
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedWidth(300)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 10, 10, 12)
        lay.setSpacing(6)
        self.banner = Banner(150, 12)
        lay.addWidget(self.banner)
        name = QLabel(app["title"], objectName="appName")
        lay.addWidget(name)
        desc = QLabel(app["description"] or T("Приложение от W1CKIX", "An app by W1CKIX"), objectName="desc")
        desc.setWordWrap(True)
        desc.setFixedHeight(38)
        lay.addWidget(desc)
        foot = QHBoxLayout()
        if app["language"]:
            foot.addWidget(chip(app["language"]))
        foot.addWidget(chip(f"★ {app['stars']}"))
        foot.addStretch(1)
        b = QPushButton(T("Скачать", "Get"), objectName="getSmall")
        b.setCursor(Qt.PointingHandCursor)
        b.clicked.connect(lambda: self.get.emit(self.app))
        foot.addWidget(b)
        lay.addLayout(foot)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.clicked.emit(self.app)


# ================================================================ страницы
def scroll(widget):
    sc = QScrollArea()
    sc.setWidgetResizable(True)
    sc.setWidget(widget)
    sc.setStyleSheet("QScrollArea { background: transparent; border: none; }")
    widget.setObjectName("store")
    return sc


class HomePage(QWidget):
    open_app = Signal(dict)
    get_app = Signal(dict)

    def __init__(self):
        super().__init__()
        self.setObjectName("store")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 22, 28, 28)
        lay.setSpacing(18)
        # большой баннер (самое свежее приложение)
        self.hero = Banner(280, 20, overlay=True)
        self.hero.setCursor(Qt.PointingHandCursor)
        hl = QVBoxLayout(self.hero)
        hl.setContentsMargins(28, 22, 28, 24)
        hl.addStretch(1)
        self.hero_tag = QLabel(T("НОВОЕ ОБНОВЛЕНИЕ", "LATEST UPDATE"))
        self.hero_tag.setStyleSheet("color: #8ffbff; font-weight: 700; font-size: 8.5pt; letter-spacing: 1px;")
        self.hero_title = QLabel("", objectName="bigTitle")
        self.hero_desc = QLabel("")
        self.hero_desc.setStyleSheet("color: #d8d8e8; font-size: 10.5pt;")
        self.hero_desc.setWordWrap(True)
        row = QHBoxLayout()
        self.hero_btn = QPushButton(T("Открыть", "View"), objectName="get")
        self.hero_btn.setCursor(Qt.PointingHandCursor)
        row.addWidget(self.hero_btn)
        row.addStretch(1)
        for w in (self.hero_tag, self.hero_title, self.hero_desc):
            hl.addWidget(w)
        hl.addLayout(row)
        lay.addWidget(self.hero)

        self.section = QLabel(T("Приложения", "Apps"), objectName="section")
        lay.addWidget(self.section)
        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(16)
        self.grid.setVerticalSpacing(16)
        self.grid.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        lay.addWidget(self.grid_host)
        self.status = QLabel("", objectName="desc")
        lay.addWidget(self.status)
        lay.addStretch(1)
        self.cards = []
        self.apps = []
        self._hero_app = None
        self.hero_btn.clicked.connect(lambda: self._hero_app and self.open_app.emit(self._hero_app))

    def set_apps(self, apps, images):
        self.apps = apps
        if apps:
            a = apps[0]
            self._hero_app = a
            self.hero_title.setText(a["title"])
            self.hero_desc.setText(a["description"] or T("Приложение от W1CKIX", "An app by W1CKIX"))
            self.hero.set_path(images.get(a["name"]))
        self.filter("")

    def set_image(self, name, path):
        if self._hero_app and self._hero_app["name"] == name:
            self.hero.set_path(path)
        for c in self.cards:
            if c.app["name"] == name:
                c.banner.set_path(path)

    def filter(self, text, images=None):
        text = text.strip().lower()
        for c in self.cards:
            c.deleteLater()
        self.cards = []
        shown = [a for a in self.apps if not text or text in a["title"].lower() or text in a["description"].lower()]
        cols = max(1, (self.width() - 56 + 16) // 316)
        for i, a in enumerate(shown):
            card = AppCard(a)
            card.clicked.connect(self.open_app)
            card.get.connect(self.get_app)
            if images and images.get(a["name"]):
                card.banner.set_path(images[a["name"]])
            self.grid.addWidget(card, i // cols, i % cols)
            self.cards.append(card)
        self.hero.setVisible(not text)
        self.section.setText((T("Результаты поиска", "Search results") if text else T("Приложения", "Apps"))
                             + f"  ·  {len(shown)}")


class DetailPage(QWidget):
    back = Signal()
    download = Signal(str, str)      # url, имя файла

    def __init__(self):
        super().__init__()
        self.setObjectName("store")
        self.app = None
        self.rel = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(28, 16, 28, 28)
        lay.setSpacing(16)
        top = QHBoxLayout()
        b_back = QToolButton()
        b_back.setIcon(icon("", "#ECECF4", 16))
        b_back.setText("  " + T("Назад", "Back"))
        b_back.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        b_back.setStyleSheet("QToolButton { background: transparent; border: none; padding: 6px 10px; border-radius: 8px; }"
                             " QToolButton:hover { background: rgba(255,255,255,0.08); }")
        b_back.clicked.connect(self.back)
        top.addWidget(b_back)
        top.addStretch(1)
        lay.addLayout(top)

        self.banner = Banner(300, 20, overlay=True)
        bl = QVBoxLayout(self.banner)
        bl.setContentsMargins(30, 20, 30, 24)
        bl.addStretch(1)
        self.title = QLabel("", objectName="bigTitle")
        self.author = QLabel(f"by {store_api.AUTHOR}", objectName="author")
        bl.addWidget(self.title)
        bl.addWidget(self.author)
        lay.addWidget(self.banner)

        info = QFrame(objectName="panel")
        il = QHBoxLayout(info)
        il.setContentsMargins(20, 16, 20, 16)
        self.chips = QHBoxLayout()
        self.chips.setSpacing(6)
        il.addLayout(self.chips)
        il.addStretch(1)
        self.b_get = QPushButton(T("Скачать", "Download"), objectName="get")
        self.b_get.setCursor(Qt.PointingHandCursor)
        self.b_get.clicked.connect(self._download_latest)
        self.b_versions = QPushButton(T("Другие версии  ▾", "Other versions  ▾"), objectName="ghost")
        self.b_versions.setCursor(Qt.PointingHandCursor)
        self.b_versions.clicked.connect(self._versions_menu)
        il.addWidget(self.b_versions)
        il.addWidget(self.b_get)
        lay.addWidget(info)
        self.latest_lbl = QLabel("", objectName="desc")
        lay.addWidget(self.latest_lbl)

        seg = QHBoxLayout()
        seg.setSpacing(4)
        self.segs = QButtonGroup(self)
        self.pages = QStackedWidget()
        for i, (ru, en) in enumerate((("Описание", "Overview"), ("Версии", "Versions"), ("Сведения", "Details"))):
            b = QPushButton(T(ru, en), objectName="seg")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            self.segs.addButton(b, i)
            seg.addWidget(b)
        seg.addStretch(1)
        self.segs.idClicked.connect(self.pages.setCurrentIndex)
        self.segs.button(0).setChecked(True)
        lay.addLayout(seg)

        desc_panel = QFrame(objectName="panel")
        dl = QVBoxLayout(desc_panel)
        dl.setContentsMargins(24, 18, 24, 18)
        self.readme = QTextBrowser()
        self.readme.setOpenExternalLinks(True)
        self.readme.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.readme.document().documentLayout().documentSizeChanged.connect(
            lambda s: self.readme.setFixedHeight(int(s.height()) + 10))
        dl.addWidget(self.readme)
        self.pages.addWidget(desc_panel)

        self.vers_host = QWidget()
        self.vers = QVBoxLayout(self.vers_host)
        self.vers.setContentsMargins(0, 0, 0, 0)
        self.vers.setSpacing(10)
        self.pages.addWidget(self.vers_host)

        det = QFrame(objectName="panel")
        self.det = QVBoxLayout(det)
        self.det.setContentsMargins(24, 18, 24, 18)
        self.det.setSpacing(8)
        self.pages.addWidget(det)
        lay.addWidget(self.pages)
        lay.addStretch(1)

    def _clear(self, layout):
        while layout.count():
            it = layout.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
            elif it.layout():
                self._clear(it.layout())

    def show_app(self, app, image):
        self.app = app
        self.rel = []
        self.title.setText(app["title"])
        self.banner.set_path(image)
        self._clear(self.chips)
        for t in ([app["language"]] if app["language"] else []) + [f"★ {app['stars']}",
                                                                   T("Обновлено ", "Updated ") + nice_date(app["updated"])]:
            self.chips.addWidget(chip(t))
        self.latest_lbl.setText(T("Загружаю версии…", "Loading versions…"))
        self.readme.setMarkdown(T("*Загружаю описание…*", "*Loading description…*"))
        self.segs.button(0).setChecked(True)
        self.pages.setCurrentIndex(0)
        self._fill_details()
        self._clear(self.vers)
        name = app["name"]
        run_task(store_api.readme, lambda r: self._set_readme(name, r), name)
        run_task(store_api.releases, lambda r: self._set_releases(name, r), name)

    def _set_readme(self, name, text):
        if not self.app or self.app["name"] != name:
            return
        if isinstance(text, Exception) or not text:
            self.readme.setMarkdown(self.app["description"] or T("Описания пока нет.", "No description yet."))
            return
        branch = self.app["branch"]
        base = f"https://github.com/{store_api.OWNER}/{name}/blob/{branch}/"
        text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)                  # картинки GitHub тут не нужны
        text = re.sub(r"<img[^>]*>", "", text, flags=re.I)
        text = re.sub(r"\]\((?!https?://|#|mailto:)([^)]+)\)", lambda m: "](" + base + m.group(1) + ")", text)
        self.readme.setMarkdown(text)

    def _set_releases(self, name, rel):
        if not self.app or self.app["name"] != name:
            return
        if isinstance(rel, Exception):
            self.rel = []
            msg = T("GitHub временно ограничил запросы — попробуй позже.", "GitHub rate limit — try again later.") \
                if isinstance(rel, store_api.RateLimited) else T("Нет соединения с GitHub.", "Can't reach GitHub.")
            self.latest_lbl.setText(msg)
        else:
            self.rel = rel
        if self.rel:
            r = self.rel[0]
            a = store_api.best_asset(r)
            self.latest_lbl.setText(T("Последняя версия: ", "Latest version: ") + f"{r['name']}  ·  {nice_date(r['date'])}"
                                    + (f"  ·  {a['name']} ({fmt_bytes(a['size'])})" if a else ""))
            self.b_get.setText(T("Скачать ", "Download ") + r["tag"])
        elif not isinstance(rel, Exception):
            self.latest_lbl.setText(T("Релизов пока нет — скачается последняя версия исходников (zip).",
                                      "No releases yet — the latest source code (zip) will be downloaded."))
            self.b_get.setText(T("Скачать", "Download"))
        self._fill_versions()

    def _fill_versions(self):
        self._clear(self.vers)
        if not self.rel:
            lbl = QLabel(T("У этого приложения пока нет выпущенных версий.", "This app has no releases yet."),
                         objectName="desc")
            self.vers.addWidget(lbl)
            return
        for i, r in enumerate(self.rel):
            card = QFrame(objectName="panel")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(20, 14, 20, 14)
            head = QHBoxLayout()
            t = QLabel(r["name"] or r["tag"], objectName="appName")
            head.addWidget(t)
            if i == 0:
                head.addWidget(chip(T("последняя", "latest")))
            if r["prerelease"]:
                head.addWidget(chip(T("тестовая", "pre-release")))
            head.addStretch(1)
            head.addWidget(QLabel(nice_date(r["date"]), objectName="desc"))
            cl.addLayout(head)
            if r["notes"]:
                notes = QTextBrowser()
                notes.setOpenExternalLinks(True)
                notes.setMarkdown(r["notes"][:3000])
                notes.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
                notes.document().documentLayout().documentSizeChanged.connect(
                    lambda s, n=notes: n.setFixedHeight(min(int(s.height()) + 8, 260)))
                cl.addWidget(notes)
            files = QHBoxLayout()
            assets = r["assets"] or []
            for a in assets[:6]:
                b = QPushButton(f"{a['name']}  ·  {fmt_bytes(a['size'])}", objectName="getSmall")
                b.setCursor(Qt.PointingHandCursor)
                b.clicked.connect(lambda _=False, a=a: self.download.emit(a["url"], a["name"]))
                files.addWidget(b)
            if not assets:
                z = store_api.source_zip(self.app["name"], r["tag"])
                b = QPushButton(T("Исходники (zip)", "Source (zip)"), objectName="getSmall")
                b.clicked.connect(lambda _=False, tag=r["tag"]: self.download.emit(
                    f"https://github.com/{store_api.OWNER}/{self.app['name']}/archive/refs/tags/{tag}.zip",
                    f"{self.app['name']}-{tag}.zip"))
                files.addWidget(b)
            files.addStretch(1)
            cl.addLayout(files)
            self.vers.addWidget(card)

    def _fill_details(self):
        self._clear(self.det)
        a = self.app
        rows = [(T("Разработчик", "Developer"), store_api.AUTHOR),
                (T("Язык", "Language"), a["language"] or "—"),
                (T("Лицензия", "License"), a["license"] or "—"),
                (T("Размер исходников", "Source size"), fmt_bytes(a["size_kb"] * 1024)),
                (T("Обновлено", "Updated"), nice_date(a["updated"])),
                (T("Теги", "Tags"), ", ".join(a["topics"]) or "—")]
        for k, v in rows:
            h = QHBoxLayout()
            h.addWidget(QLabel(k, objectName="desc"))
            h.addStretch(1)
            h.addWidget(QLabel(str(v)))
            self.det.addLayout(h)
        link = QPushButton(T("Исходный код на GitHub", "Source code on GitHub"), objectName="ghost")
        link.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(a["url"])))
        self.det.addWidget(link, 0, Qt.AlignLeft)

    def latest_download(self):
        if self.rel:
            a = store_api.best_asset(self.rel[0])
            if a:
                return a["url"], a["name"]
            tag = self.rel[0]["tag"]
            return (f"https://github.com/{store_api.OWNER}/{self.app['name']}/archive/refs/tags/{tag}.zip",
                    f"{self.app['name']}-{tag}.zip")
        z = store_api.source_zip(self.app["name"], self.app["branch"])
        return z["url"], z["name"]

    def _download_latest(self):
        if self.app:
            url, name = self.latest_download()
            self.download.emit(url, name)

    def _versions_menu(self):
        m = infinity_menu(self)
        if not self.rel:
            a = m.addAction(T("Выпущенных версий пока нет", "No releases yet"))
            a.setEnabled(False)
        for r in self.rel:
            assets = r["assets"] or []
            label = f"{r['name'] or r['tag']}   ·   {nice_date(r['date'])}"
            if len(assets) > 1:
                sm = infinity_menu(m)
                sm.setTitle(label)
                for a in assets:
                    sm.addAction(f"{a['name']}  ({fmt_bytes(a['size'])})",
                                 lambda a=a: self.download.emit(a["url"], a["name"]))
                m.addMenu(sm)
            else:
                url, name = ((assets[0]["url"], assets[0]["name"]) if assets else
                             (f"https://github.com/{store_api.OWNER}/{self.app['name']}/archive/refs/tags/{r['tag']}.zip",
                              f"{self.app['name']}-{r['tag']}.zip"))
                m.addAction(label, lambda u=url, n=name: self.download.emit(u, n))
        m.addSeparator()
        z = store_api.source_zip(self.app["name"], self.app["branch"])
        m.addAction(T("Самая свежая версия исходников (zip)", "Newest source code (zip)"),
                    lambda: self.download.emit(z["url"], z["name"]))
        m.exec(self.b_versions.mapToGlobal(self.b_versions.rect().bottomLeft()))


class DownloadRow(QFrame):
    def __init__(self, name):
        super().__init__(objectName="panel")
        self.path = None
        self.task = None
        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 12, 18, 12)
        col = QVBoxLayout()
        self.name = QLabel(name, objectName="appName")
        self.bar = QProgressBar()
        self.bar.setFixedHeight(8)
        self.status = QLabel(T("Подготовка…", "Starting…"), objectName="desc")
        col.addWidget(self.name)
        col.addWidget(self.bar)
        col.addWidget(self.status)
        lay.addLayout(col, 1)
        self.b_open = QPushButton(T("Открыть", "Open"), objectName="getSmall")
        self.b_folder = QPushButton(T("Папка", "Folder"), objectName="getSmall")
        self.b_cancel = QPushButton(T("Отмена", "Cancel"), objectName="getSmall")
        self.b_open.clicked.connect(lambda: self.path and os.startfile(self.path))
        self.b_folder.clicked.connect(lambda: self.path and subprocess.Popen(
            ["explorer", "/select,", os.path.normpath(self.path)]))
        self.b_cancel.clicked.connect(self._cancel)
        for b in (self.b_open, self.b_folder):
            b.hide()
            lay.addWidget(b)
        lay.addWidget(self.b_cancel)

    def _cancel(self):
        if self.task:
            self.task.cancel = True

    def on_progress(self, got, total):
        if total:
            self.bar.setRange(0, 1000)
            self.bar.setValue(int(got / total * 1000))
            self.status.setText(f"{fmt_bytes(got)} / {fmt_bytes(total)}")
        else:
            self.bar.setRange(0, 0)
            self.status.setText(fmt_bytes(got))

    def on_done(self, path):
        self.path = path
        self.bar.setRange(0, 1)
        self.bar.setValue(1)
        self.status.setText(T("Готово: ", "Done: ") + path)
        self.b_cancel.hide()
        self.b_open.show()
        self.b_folder.show()

    def on_fail(self, msg):
        self.bar.setRange(0, 1)
        self.bar.setValue(0)
        self.status.setText(T("Ошибка: ", "Error: ") + msg)
        self.b_cancel.hide()


# ================================================================ окно магазина
class StoreWindow(QMainWindow):
    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.setWindowTitle("W1X Store")
        self.setWindowIcon(make_app_icon())
        self.resize(1180, 780)
        self.setStyleSheet(QSS)
        self.apps = []
        self.images = {}
        self.downloads = []

        root = QWidget(objectName="store")
        rl = QHBoxLayout(root)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(0)

        side = QWidget()
        side.setFixedWidth(230)
        side.setStyleSheet("background: #18181f;")
        sl = QVBoxLayout(side)
        sl.setContentsMargins(0, 18, 0, 10)
        logo_row = QHBoxLayout()
        logo_row.setContentsMargins(20, 0, 10, 8)
        logo_row.addWidget(GradientTitle("W1X Store", 17))
        logo_row.addStretch(1)
        sl.addLayout(logo_row)
        by = QLabel("by W1CKIX")
        by.setStyleSheet("color: #8e8ea6; font-size: 8.5pt; padding-left: 22px;")
        sl.addWidget(by)
        self.nav = QListWidget(objectName="nav")
        self.nav.setIconSize(QSize(18, 18))
        for g, ru, en in (("", "Главная", "Home"), ("", "Загрузки", "Downloads")):
            self.nav.addItem(QListWidgetItem(icon(g, "#cfcfe0", 18), "  " + T(ru, en)))
        sl.addWidget(self.nav, 1)
        rl.addWidget(side)

        right = QWidget(objectName="store")
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(0)
        bar = QWidget()
        bar.setStyleSheet("background: #141419; border-bottom: 1px solid #262630;")
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(28, 12, 20, 12)
        self.search = QLineEdit()
        self.search.setPlaceholderText(T("Поиск приложений", "Search apps"))
        self.search.setFixedWidth(380)
        self.search.setStyleSheet("QLineEdit { background: #1e1e26; border: 1px solid #2b2b36; border-radius: 17px;"
                                  " padding: 8px 16px; } QLineEdit:focus { border-color: #8C7BFF; }")
        self.search.textChanged.connect(self._search)
        bl.addWidget(self.search)
        bl.addStretch(1)
        ref = QToolButton()
        ref.setIcon(icon("refresh", "#cfcfe0", 16))
        ref.setToolTip(T("Обновить", "Refresh"))
        ref.setStyleSheet("QToolButton { background: transparent; border: none; padding: 8px; border-radius: 8px; }"
                          " QToolButton:hover { background: rgba(255,255,255,0.08); }")
        ref.clicked.connect(lambda: self.load(force=True))
        bl.addWidget(ref)
        rv.addWidget(bar)

        self.stack = QStackedWidget()
        self.home = HomePage()
        self.home.open_app.connect(self.open_app)
        self.home.get_app.connect(self.quick_get)
        self.detail = DetailPage()
        self.detail.back.connect(lambda: self.stack.setCurrentIndex(0))
        self.detail.download.connect(self.start_download)
        dl_page = QWidget(objectName="store")
        dlv = QVBoxLayout(dl_page)
        dlv.setContentsMargins(28, 22, 28, 28)
        dlv.setSpacing(12)
        dlv.addWidget(QLabel(T("Загрузки", "Downloads"), objectName="section"))
        hint = QLabel(T("Файлы сохраняются в «Загрузки\\W1X Store».", "Files are saved to “Downloads\\W1X Store”."),
                      objectName="desc")
        dlv.addWidget(hint)
        self.dl_box = QVBoxLayout()
        self.dl_box.setSpacing(10)
        dlv.addLayout(self.dl_box)
        self.dl_empty = QLabel(T("Пока ничего не скачано.", "Nothing downloaded yet."), objectName="desc")
        dlv.addWidget(self.dl_empty)
        dlv.addStretch(1)
        for w in (self.home, self.detail, dl_page):
            self.stack.addWidget(scroll(w))
        rv.addWidget(self.stack, 1)
        rl.addWidget(right, 1)
        self.setCentralWidget(root)
        self.nav.currentRowChanged.connect(lambda r: self.stack.setCurrentIndex(0 if r == 0 else 2))
        self.nav.setCurrentRow(0)
        self._loaded = False

    # ------------------------------------------------------------ показ / данные
    def open(self):
        if self.isMinimized():
            self.showNormal()
        if not self.isVisible():
            anim.fade_in_window(self)
        win32.set_dark_titlebar(int(self.winId()), True)
        self.raise_()
        self.activateWindow()
        if not self._loaded:
            self.load()

    def closeEvent(self, e):
        e.ignore()
        self.hide()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.apps:
            QTimer.singleShot(0, lambda: self.home.filter(self.search.text(), self.images))

    def load(self, force=False):
        self._loaded = True
        self.home.status.setText(T("Загружаю приложения…", "Loading apps…"))
        run_task(store_api.list_apps, self._on_apps, force)

    def _on_apps(self, apps):
        if isinstance(apps, Exception):
            msg = T("GitHub временно ограничил запросы — попробуй через полчаса.", "GitHub rate limit — try in half an hour.") \
                if isinstance(apps, store_api.RateLimited) else \
                T("Не удалось подключиться к GitHub. Проверь интернет.", "Couldn't reach GitHub. Check your connection.")
            self.home.status.setText(msg)
            self._loaded = False
            return
        self.apps = apps
        self.home.status.setText("")
        self.home.set_apps(apps, self.images)
        for a in apps:
            run_task(store_api.social_image, lambda p, n=a["name"]: self._on_image(n, p), a["name"])

    def _on_image(self, name, path):
        if isinstance(path, Exception) or not path:
            return
        self.images[name] = path
        self.home.set_image(name, path)
        if self.detail.app and self.detail.app["name"] == name:
            self.detail.banner.set_path(path)

    def _search(self, text):
        self.stack.setCurrentIndex(0)
        self.nav.setCurrentRow(0)
        self.home.filter(text, self.images)

    def open_app(self, app):
        self.detail.show_app(app, self.images.get(app["name"]))
        self.stack.setCurrentIndex(1)
        self.stack.currentWidget().verticalScrollBar().setValue(0)

    def quick_get(self, app):
        """Кнопка «Скачать» на карточке: берём последнюю версию (или исходники, если релизов нет)."""
        def got(rel):
            if isinstance(rel, Exception) or not rel:
                z = store_api.source_zip(app["name"], app["branch"])
                self.start_download(z["url"], z["name"])
                return
            a = store_api.best_asset(rel[0])
            if a:
                self.start_download(a["url"], a["name"])
            else:
                tag = rel[0]["tag"]
                self.start_download(f"https://github.com/{store_api.OWNER}/{app['name']}/archive/refs/tags/{tag}.zip",
                                    f"{app['name']}-{tag}.zip")
        run_task(store_api.releases, got, app["name"])

    def start_download(self, url, name):
        row = DownloadRow(name)
        t = DownloadTask(url, name)
        row.task = t
        t.progress.connect(row.on_progress)
        t.finished_ok.connect(row.on_done)
        t.failed.connect(row.on_fail)
        self.dl_box.insertWidget(0, row)
        self.dl_empty.hide()
        self.downloads.append((row, t))
        t.start()
        self.nav.setCurrentRow(1)
