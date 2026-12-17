"""Новые разделы настроек: анимации и рабочий стол, проводник, сеть и Bluetooth, звук,
оптимизация, о системе."""
import os
import platform
import socket

from PySide6.QtCore import QSize, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QFrame, QHBoxLayout, QLabel, QMessageBox, QSlider, QVBoxLayout

from core import audio, optimize, win32
from core.i18n import T
from . import anim
from .icons import set_icon


class _Job(QThread):
    done = Signal(object)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn())
        except Exception as ex:
            self.done.emit(ex)


def _run(owner, fn, cb):
    j = _Job(fn)
    owner.__dict__.setdefault("_jobs", []).append(j)
    j.done.connect(lambda r: (cb(r), owner._jobs.remove(j) if j in owner._jobs else None))
    j.start()


def _sw(text, checked, slot):
    c = QCheckBox(text)
    c.setChecked(bool(checked))
    c.toggled.connect(slot)
    return c


class PagesMixin:
    # ================================================================ анимации и рабочий стол
    def _tab_anim(self):
        from .settings_window import card, combo, page, row
        a = self.cfg["animations"]
        c, lay = card(T("Анимации Infinity", "Infinity animations"),
                      T("Плавное появление меню, быстрых настроек, панелей, окон и разделов настроек.",
                        "Smooth appearance of menus, quick settings, panels, windows and settings pages."))
        lay.addWidget(_sw(T("Включить анимации", "Enable animations"), a["infinity"],
                          lambda on: self._anim_set("infinity", on)))
        self.cmb_speed = combo((("fast", T("Быстро", "Fast")), ("normal", T("Обычно", "Normal")),
                                ("slow", T("Плавно", "Smooth"))), a["speed"])
        self.cmb_speed.currentIndexChanged.connect(lambda _i: self._anim_set("speed", self.cmb_speed.currentData()))
        lay.addLayout(row(QLabel(T("Скорость:", "Speed:")), self.cmb_speed, "stretch"))

        c2, lay2 = card(T("Анимации всех окон (эксперимент)", "All-window animations (experimental)"),
                        T("Своя анимация для окон любых программ: при сворачивании окно улетает вниз к панели "
                          "и тает, при разворачивании вылетает обратно, при открытии мягко появляется. "
                          "Стандартная анимация Windows на это время выключается. В некоторых программах "
                          "(игры, часть приложений на Chrome/Electron) окно может на миг мигнуть — тогда "
                          "выключи «скрывать окно во время анимации».",
                          "Custom animations for any app's windows: minimizing flies the window down to the "
                          "taskbar and fades it, restoring flies it back, opening fades it in. The standard "
                          "Windows animation is turned off meanwhile. Some apps (games, some Chrome/Electron "
                          "apps) may flicker briefly — then turn off “hide window during animation”."))
        lay2.addWidget(_sw(T("Сворачивание и разворачивание", "Minimize and restore"), a["system_minimize"],
                           lambda on: self._anim_set("system_minimize", on)))
        lay2.addWidget(_sw(T("Открытие новых окон", "Opening new windows"), a["system_open"],
                           lambda on: self._anim_set("system_open", on)))
        lay2.addWidget(_sw(T("Скрывать окно во время анимации (плавнее)", "Hide window during animation (smoother)"),
                           a["hide_during"], lambda on: self._anim_set("hide_during", on)))
        cfx, layfx = card(T("Анимация закрытия окон", "Window close animation"),
                          T("Когда закрываешь окно, оно не просто исчезает: взрывается, испаряется, затягивается "
                            "в торнадо или рассыпается «матрицей». Infinity раз в секунду запоминает, как выглядит "
                            "активное окно, — поэтому окно, закрытое в первую секунду после открытия, исчезнет без "
                            "эффекта.",
                            "When you close a window it doesn't just vanish: it explodes, evaporates, gets sucked "
                            "into a tornado or crumbles into Matrix code. Infinity remembers how the active window "
                            "looks once a second — so a window closed within its first second disappears without "
                            "the effect."))
        from core.i18n import T as _T
        from .close_fx import effect_names
        fx = self.cfg["close_fx"]
        layfx.addWidget(_sw(T("Включить анимацию закрытия", "Enable close animation"), fx.get("enabled"),
                            self._fx_enable))
        self.cmb_fx = combo(effect_names(_T), fx.get("effect", "explode"))
        self.cmb_fx.currentIndexChanged.connect(self._fx_save)
        self.cmb_fx_speed = combo(((0.6, T("Медленно", "Slow")), (1.0, T("Обычно", "Normal")),
                                   (1.6, T("Быстро", "Fast"))), fx.get("speed", 1.0))
        self.cmb_fx_speed.currentIndexChanged.connect(self._fx_save)
        from .settings_window import button
        layfx.addLayout(row(QLabel(T("Эффект:", "Effect:")), self.cmb_fx, QLabel(T("Скорость:", "Speed:")),
                            self.cmb_fx_speed, button(T("Посмотреть", "Preview"), self._fx_preview, ico="play"),
                            "stretch"))

        c3, lay3 = card(T("Правый клик по рабочему столу", "Desktop right-click"),
                        T("В обычное меню Windows добавляется подменю «Infinity»: настройки Infinity, меню, "
                          "Infinity Explorer, быстрые настройки, смена обоев. В Windows 11 оно находится в "
                          "«Показать другие параметры» — или включи классическое меню, тогда «Infinity» будет "
                          "видно сразу.",
                          "An “Infinity” submenu is added to the normal Windows menu: Infinity settings, menu, "
                          "Infinity Explorer, quick settings, change wallpaper. On Windows 11 it's under "
                          "“Show more options” — or turn on the classic menu to see “Infinity” right away."))
        lay3.addWidget(_sw(T("Подменю «Infinity» в правом клике", "“Infinity” submenu in right-click"),
                           self.cfg["desktop_menu"].get("windows_entry", True), self._toggle_menu_entry))
        lay3.addWidget(_sw(T("Классическое меню правого клика (Windows 11)", "Classic right-click menu (Windows 11)"),
                           win32.get_classic_menu(), self._toggle_classic))
        hint = QLabel(T("Классическое меню включается во всей системе и применится после перезапуска проводника "
                        "(Infinity сделает это сам, обои вернутся через пару секунд).",
                        "The classic menu applies system-wide after Explorer restarts (Infinity does it for you; "
                        "wallpaper comes back in a couple of seconds)."), objectName="hint")
        hint.setWordWrap(True)
        lay3.addWidget(hint)

        c4, lay4 = card(T("Сочетания клавиш Windows", "Windows shortcuts"),
                        T("Заменить стандартные окна Windows окнами Infinity.",
                          "Replace standard Windows windows with Infinity ones."))
        wc = self.cfg["win_combos"]
        for key, ru, en in (("explorer", "Win+E открывает Infinity Explorer", "Win+E opens Infinity Explorer"),
                            ("quick", "Win+A открывает быстрые настройки Infinity", "Win+A opens Infinity quick settings"),
                            ("settings", "Win+I открывает настройки Infinity", "Win+I opens Infinity settings"),
                            ("taskmgr", "Ctrl+Shift+Esc открывает диспетчер задач Infinity",
                             "Ctrl+Shift+Esc opens Infinity Task Manager")):
            lay4.addWidget(_sw(T(ru, en), wc.get(key), lambda on, k=key: self._toggle_combo(k, on)))
        return page(c, c2, cfx, c3, c4)

    def _anim_set(self, key, value):
        self.cfg.data["animations"][key] = value
        self.cfg.save()
        a = self.cfg["animations"]
        anim.configure(a["infinity"], a["speed"])
        if self.animator:
            self.animator.apply()

    def _toggle_menu_entry(self, on):
        self.cfg.data["desktop_menu"]["windows_entry"] = on
        self.cfg.save()
        from core.desktop_entry import apply_desktop_entry
        apply_desktop_entry(self.cfg)

    def _toggle_classic(self, on):
        try:
            win32.set_classic_menu(on)
        except OSError as ex:
            QMessageBox.warning(self, "Infinity", str(ex))
            return
        self.wall.suspend_for_system_change(4000)
        win32.restart_explorer()

    def _toggle_combo(self, key, on):
        self.cfg.data["win_combos"][key] = on
        self.cfg.save()
        self.hotkeys.apply()

    # ================================================================ проводник
    def _tab_explorer(self):
        from .settings_window import button, card, page, row
        c, lay = card("Infinity Explorer",
                      T("Свой проводник в стиле Infinity: боковая панель с папками и дисками, путь-«хлебные "
                        "крошки», поиск, плитки с миниатюрами или таблица, копирование/вставка, корзина, "
                        "переименование (F2), свойства, закреплённые папки, открытие в терминале.",
                        "Your own Infinity-style file explorer: sidebar with folders and drives, breadcrumb path, "
                        "search, thumbnail grid or details, copy/paste, Recycle Bin, rename (F2), properties, "
                        "pinned folders, open in terminal."))
        lay.addLayout(row(button(T("Открыть Infinity Explorer", "Open Infinity Explorer"),
                                 lambda: self.explorer and self.explorer.open(), True, ico="explorer"), "stretch"))
        lay.addWidget(_sw(T("Открывать папки из Infinity (панель, меню, рабочий стол) в Infinity Explorer",
                            "Open folders from Infinity (panel, menu, desktop) in Infinity Explorer"),
                          self.cfg["explorer"]["folders_in_infinity"],
                          lambda on: (self.cfg.data["explorer"].__setitem__("folders_in_infinity", on),
                                      self.cfg.save())))
        lay.addWidget(_sw(T("Win+E открывает Infinity Explorer", "Win+E opens Infinity Explorer"),
                          self.cfg["win_combos"].get("explorer"), lambda on: self._toggle_combo("explorer", on)))
        keys = QLabel(T("Клавиши: Ctrl+C / Ctrl+X / Ctrl+V, Del — в корзину, Shift+Del — навсегда, F2 — "
                        "переименовать, Alt+← / Alt+→ / Alt+↑, Ctrl+L — путь, Ctrl+F — поиск, Ctrl+N — новое окно, "
                        "Ctrl+Shift+N — новая папка.",
                        "Keys: Ctrl+C / Ctrl+X / Ctrl+V, Del — to Recycle Bin, Shift+Del — permanently, F2 — rename, "
                        "Alt+Left / Alt+Right / Alt+Up, Ctrl+L — path, Ctrl+F — search, Ctrl+N — new window, "
                        "Ctrl+Shift+N — new folder."), objectName="hint")
        keys.setWordWrap(True)
        lay.addWidget(keys)
        return page(c)

    # ================================================================ сеть и Bluetooth
    def _tab_network(self):
        from .settings_window import button, card, page, row
        c, lay = card(T("Подключение", "Connection"))
        self.net_conn = QLabel("…")
        self.net_conn.setStyleSheet("font-size: 12pt; font-weight: 600; background: transparent;")
        lay.addWidget(self.net_conn)
        self.net_wifi = _sw("Wi-Fi", False, lambda _on: self.worker and self.worker.media_command("radio:WiFi"))
        self.net_ssid = QLabel("—", objectName="hint")
        self.net_inet = QLabel("—", objectName="hint")
        lay.addWidget(self.net_wifi)
        lay.addWidget(self.net_ssid)
        lay.addWidget(self.net_inet)
        lay.addLayout(row(button(T("Параметры сети Windows", "Windows network settings"),
                                 lambda: os.startfile("ms-settings:network")), "stretch"))
        c2, lay2 = card("Bluetooth")
        self.net_bt = _sw("Bluetooth", False, lambda _on: self.worker and self.worker.media_command("radio:Bluetooth"))
        self.net_btlist = QLabel("—", objectName="hint")
        self.net_btlist.setWordWrap(True)
        lay2.addWidget(self.net_bt)
        lay2.addWidget(self.net_btlist)
        lay2.addLayout(row(button(T("Добавить устройство", "Add a device"),
                                  lambda: os.startfile("ms-settings:bluetooth")), "stretch"))
        if self.worker:
            self.worker.updated.connect(self._net_update)
        return page(c, c2)

    def _net_update(self, st):
        if not self.isVisible():
            return
        radios = st.get("radios") or {}
        for sw, key in ((self.net_wifi, "WiFi"), (self.net_bt, "Bluetooth")):
            sw.blockSignals(True)
            sw.setChecked(radios.get(key, False))
            sw.setEnabled(key in radios)
            sw.blockSignals(False)
        wifi = st.get("wifi")
        eth = st.get("ethernet")
        net = st.get("internet")
        parts = []
        if eth:
            speed = f"  ·  {eth['speed']} Mb/s" if eth.get("speed") else ""
            parts.append(T("Кабель (Ethernet)", "Cable (Ethernet)") + speed)
        if wifi:
            parts.append("Wi-Fi: " + wifi["ssid"] + (f"  ·  {wifi['signal']}%" if wifi.get("signal") is not None else ""))
        if not parts:
            parts.append(T("Нет подключения", "Not connected"))
        self.net_conn.setText("\n".join(parts))
        self.net_ssid.setText(T("Интернет: ", "Internet: ") + (T("есть", "available") if net else
                              T("нет", "no access") if net is not None else "…"))
        bt = st.get("bluetooth")
        self.net_btlist.setText("\n".join("• " + n for n in bt) if bt else T("Нет подключённых устройств",
                                                                              "No connected devices"))
        if not radios and not eth:
            self.net_inet.setText(T("Переключатели Wi-Fi/Bluetooth требуют пакет winrt-Windows.Devices.Radios "
                                    "(install.bat).", "Wi-Fi/Bluetooth switches need winrt-Windows.Devices.Radios "
                                                      "(install.bat)."))
        else:
            self.net_inet.setText("")

    # ================================================================ звук
    def _tab_sound(self):
        from .settings_window import button, card, page, row
        c, lay = card(T("Громкость", "Volume"))
        v = audio.get_volume()
        self.snd_slider = QSlider(Qt.Horizontal)
        self.snd_slider.setRange(0, 100)
        self.snd_slider.setValue(v or 0)
        self.snd_slider.setEnabled(v is not None)
        self.snd_lbl = QLabel(f"{v}%" if v is not None else "—")
        self.snd_slider.valueChanged.connect(lambda x: (audio.set_volume(x), self.snd_lbl.setText(f"{x}%")))
        self.snd_mute = _sw(T("Без звука", "Mute"), audio.get_mute(), audio.set_mute)
        lay.addLayout(row(self.snd_slider, self.snd_lbl))
        lay.addWidget(self.snd_mute)
        if v is None:
            lay.addWidget(QLabel(T("Нужен пакет pycaw — запусти install.bat.", "pycaw is needed — run install.bat."),
                                 objectName="hint"))
        lay.addLayout(row(button(T("Параметры звука Windows", "Windows sound settings"),
                                 lambda: os.startfile("ms-settings:sound")),
                          button(T("Микшер громкости", "Volume mixer"),
                                 lambda: os.startfile("ms-settings:apps-volume")), "stretch"))
        return page(c)

    # ================================================================ оптимизация
    def _tab_optimize(self):
        from .settings_window import button, card, page, row
        from .sysmon_tab import fmt_bytes
        c, lay = card(T("Очистка", "Cleanup"),
                      T("Удаляет временные файлы и очищает корзину. Занятые файлы пропускаются.",
                        "Removes temporary files and empties the Recycle Bin. Files in use are skipped."))
        self.opt_temp = QLabel(T("Временные файлы: считаю…", "Temporary files: calculating…"), objectName="hint")
        self.opt_bin = QLabel("", objectName="hint")
        lay.addWidget(self.opt_temp)
        lay.addWidget(self.opt_bin)
        lay.addLayout(row(button(T("Очистить временные файлы", "Clean temporary files"), self._clean_temp, True,
                                 ico="delete"),
                          button(T("Очистить корзину", "Empty Recycle Bin"), self._empty_bin), "stretch"))

        c2, lay2 = card(T("Производительность", "Performance"))
        self.opt_plans = QVBoxLayout()
        lay2.addWidget(QLabel(T("План электропитания:", "Power plan:")))
        lay2.addLayout(self.opt_plans)
        lay2.addLayout(row(button(T("Добавить «Максимальная производительность»", "Add “Ultimate Performance”"),
                                  self._add_ultimate), "stretch"))
        lay2.addWidget(_sw(T("Игровой режим Windows", "Windows Game Mode"), optimize.get_game_mode(),
                           optimize.set_game_mode))
        from core import sysanim
        lay2.addWidget(_sw(T("Анимации сворачивания окон Windows", "Windows minimize animations"),
                           sysanim.get_native_animation(), sysanim.set_native_animation))
        lay2.addWidget(_sw(T("Анимации внутри окон Windows", "Animations inside Windows windows"),
                           optimize.get_client_animations(), optimize.set_client_animations))
        lay2.addWidget(_sw(T("Экономный режим Infinity (реже обновляет панели, меньше нагрузка)",
                             "Infinity eco mode (updates panels less often, lower load)"),
                           self.cfg["perf"]["eco"],
                           lambda on: (self.cfg.data["perf"].__setitem__("eco", on), self.cfg.save())))

        c3, lay3 = card(T("Автозагрузка", "Startup apps"),
                        T("Программы, которые запускаются вместе с Windows. Меньше программ — быстрее загрузка.",
                          "Apps that start with Windows. Fewer apps — faster boot."))
        self.opt_startup = QVBoxLayout()
        lay3.addLayout(self.opt_startup)
        self._fill_startup()
        self._fill_plans()
        QTimer.singleShot(400, self._calc_sizes)
        return page(c, c2, c3)

    def _calc_sizes(self):
        from .sysmon_tab import fmt_bytes

        def work():
            return sum(optimize.folder_size(d) for d in optimize.temp_dirs()), optimize.recycle_bin_info()

        def done(r):
            if isinstance(r, Exception):
                return
            temp, (bsize, bcount) = r
            self.opt_temp.setText(T("Временные файлы: ", "Temporary files: ") + fmt_bytes(temp))
            self.opt_bin.setText(T("Корзина: ", "Recycle Bin: ") + f"{fmt_bytes(bsize)} · {bcount} "
                                 + T("объектов", "items"))
        _run(self, work, done)

    def _clean_temp(self):
        from .sysmon_tab import fmt_bytes
        self.opt_temp.setText(T("Очищаю…", "Cleaning…"))

        def done(r):
            if isinstance(r, Exception):
                self.opt_temp.setText(str(r))
                return
            QMessageBox.information(self, "Infinity", T("Освобождено: ", "Freed: ") + fmt_bytes(r[0]))
            self._calc_sizes()
        _run(self, optimize.clean_temp, done)

    def _empty_bin(self):
        if QMessageBox.question(self, "Infinity", T("Очистить корзину? Файлы удалятся навсегда.",
                                                    "Empty the Recycle Bin? Files will be deleted forever.")) \
                == QMessageBox.Yes:
            optimize.empty_recycle_bin()
            self._calc_sizes()

    def _fill_plans(self):
        from PySide6.QtWidgets import QRadioButton
        while self.opt_plans.count():
            it = self.opt_plans.takeAt(0)
            if it.widget():
                it.widget().deleteLater()

        def done(plans):
            if isinstance(plans, Exception) or not plans:
                self.opt_plans.addWidget(QLabel(T("Не удалось прочитать планы.", "Couldn't read power plans."),
                                                objectName="hint"))
                return
            for p in plans:
                rb = QRadioButton(p["name"])
                rb.setChecked(p["active"])
                rb.toggled.connect(lambda on, g=p["guid"]: on and optimize.set_power_plan(g))
                self.opt_plans.addWidget(rb)
        _run(self, optimize.power_plans, done)

    def _add_ultimate(self):
        ok = optimize.add_ultimate_plan()
        if not ok:
            QMessageBox.warning(self, "Infinity", T("Windows не разрешила добавить план (возможно, нужны права "
                                                    "администратора).", "Windows refused to add the plan (admin "
                                                                        "rights may be needed)."))
        self._fill_plans()

    def _fill_startup(self):
        while self.opt_startup.count():
            it = self.opt_startup.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        items = optimize.startup_items()
        if not items:
            self.opt_startup.addWidget(QLabel(T("Ничего не найдено.", "Nothing found."), objectName="hint"))
        for item in items:
            sw = QCheckBox(item["name"] + ("" if item["editable"] else T("  (для всех пользователей)",
                                                                           "  (all users)")))
            sw.setChecked(item["enabled"])
            sw.setToolTip(item["cmd"])
            sw.setEnabled(item["editable"])
            sw.toggled.connect(lambda on, it=item: optimize.set_startup_enabled(it, on))
            self.opt_startup.addWidget(sw)

    # ================================================================ о системе
    def _tab_about(self):
        from core.version import VERSION
        from .settings_window import card, page
        from .style import logo_pixmap
        top = QFrame(objectName="card")
        tl = QVBoxLayout(top)
        tl.setContentsMargins(20, 22, 20, 18)
        logo = QLabel()
        logo.setPixmap(logo_pixmap(height=56))
        logo.setAlignment(Qt.AlignCenter)
        tl.addWidget(logo)
        ver = QLabel(f"Infinity Windows Visual {VERSION}", objectName="hint")
        ver.setAlignment(Qt.AlignCenter)
        tl.addWidget(ver)
        by = QLabel("by W1CKIX")
        by.setAlignment(Qt.AlignCenter)
        by.setStyleSheet("background: transparent; font-size: 13pt; font-weight: 700; letter-spacing: 2px;"
                         " color: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #5FF8FF, stop:1 #8C7BFF);")
        tl.addWidget(by)
        gh = QLabel('<a href="https://github.com/naga7756441-afk" style="color:#9aa4ff;">github.com/naga7756441-afk</a>')
        gh.setAlignment(Qt.AlignCenter)
        gh.setOpenExternalLinks(True)
        gh.setStyleSheet("background: transparent;")
        tl.addWidget(gh)

        c, lay = card(T("Компьютер", "Device"))
        info = optimize.windows_info()
        try:
            import psutil
            ram = f"{psutil.virtual_memory().total / 1024 ** 3:.0f} " + T("ГБ", "GB")
        except ImportError:
            ram = "—"
        from core.sysmon import cpu_name
        rows = [
            (T("Имя компьютера", "Device name"), socket.gethostname()),
            (T("Пользователь", "User"), os.environ.get("USERNAME", "")),
            (T("Система", "OS"), f"{info.get('ProductName', platform.system())} {info.get('DisplayVersion', '')}"),
            (T("Сборка", "Build"), f"{info.get('CurrentBuild', '')}.{info.get('UBR', '')}"),
            (T("Процессор", "Processor"), cpu_name()),
            (T("Видеокарта", "Graphics"), ", ".join(optimize.gpu_names()) or "—"),
            (T("Оперативная память", "Memory"), ram),
        ]
        for k, v in rows:
            h = QHBoxLayout()
            kl = QLabel(k)
            vl = QLabel(str(v))
            vl.setStyleSheet("color: #b8b8c8; background: transparent;")
            vl.setTextInteractionFlags(Qt.TextSelectableByMouse)
            vl.setWordWrap(True)
            h.addWidget(kl)
            h.addStretch(1)
            h.addWidget(vl)
            lay.addLayout(h)
        return page(top, c)

    # ================================================================ курсор
    def _tab_cursor(self):
        from PySide6.QtGui import QMovie
        from PySide6.QtWidgets import QFileDialog, QPushButton
        from core import cursor
        from .settings_window import button, card, combo, page, row
        c, lay = card(T("Свой курсор", "Custom cursor"),
                      T("Поставь любую картинку (png, jpg, ico) или GIF вместо курсора. GIF становится настоящим "
                        "анимированным курсором Windows. Курсор работает во всех программах, даже когда Infinity "
                        "выключена. «Вернуть стандартные» восстанавливает прежние курсоры.",
                        "Use any picture (png, jpg, ico) or GIF as your cursor. A GIF becomes a real animated "
                        "Windows cursor. It works in every app, even when Infinity is closed. “Restore default” "
                        "brings back the previous cursors."))
        cc = self.cfg["cursor"]
        self.cur_pending = dict(cc.get("files", {}))
        self.cur_rows = {}
        for role, (ru, en) in cursor.ROLES.items():
            prev = QLabel()
            prev.setFixedSize(40, 40)
            prev.setAlignment(Qt.AlignCenter)
            prev.setStyleSheet("background: #1d1d22; border: 1px solid #383842; border-radius: 8px;")
            name = QLabel(T(ru, en))
            name.setMinimumWidth(170)
            fl = QLabel("", objectName="hint")
            pick = QPushButton(T("Выбрать…", "Choose…"))
            clear = QPushButton(T("Сбросить", "Reset"))
            pick.clicked.connect(lambda _=False, r=role: self._cur_pick(r))
            clear.clicked.connect(lambda _=False, r=role: self._cur_set(r, ""))
            lay.addLayout(row(prev, name, fl, "stretch", pick, clear))
            self.cur_rows[role] = (prev, fl)
            self._cur_set(role, self.cur_pending.get(role, ""))
        self.cmb_cur_size = combo(((32, T("32 — маленький", "32 — small")), (48, T("48 — средний", "48 — medium")),
                                   (64, T("64 — большой", "64 — large")), (96, "96"), (128, "128")),
                                  cc.get("size", 48))
        self.cmb_hot = combo((("topleft", T("Левый верхний угол (как стрелка)", "Top-left corner (like an arrow)")),
                              ("center", T("Центр картинки (как прицел)", "Center of the image (like a crosshair)"))),
                             cc.get("hotspot", "topleft"))
        lay.addLayout(row(QLabel(T("Размер:", "Size:")), self.cmb_cur_size, QLabel(T("Точка клика:", "Click point:")),
                          self.cmb_hot, "stretch"))
        lay.addLayout(row(button(T("Применить", "Apply"), self._cur_apply, True, ico="check"),
                          button(T("Вернуть стандартные", "Restore default"), self._cur_restore), "stretch"))
        self.cur_status = QLabel("", objectName="hint")
        lay.addWidget(self.cur_status)
        return page(c)

    def _cur_pick(self, role):
        from PySide6.QtWidgets import QFileDialog
        f, _ = QFileDialog.getOpenFileName(self, T("Картинка для курсора", "Cursor image"), "",
                                           T("Картинки и GIF", "Images and GIF") + " (*.png *.jpg *.jpeg *.bmp *.gif *.ico *.webp)")
        if f:
            self._cur_set(role, f)

    def _cur_set(self, role, path):
        from PySide6.QtGui import QMovie, QPixmap
        prev, fl = self.cur_rows[role]
        old = getattr(prev, "_movie", None)
        if old:
            old.stop()
            prev._movie = None
        prev.setMovie(None)
        prev.setPixmap(QPixmap())
        if path and os.path.isfile(path):
            self.cur_pending[role] = path
            fl.setText(os.path.basename(path))
            if path.lower().endswith(".gif"):
                mv = QMovie(path)
                mv.setScaledSize(QSize(32, 32))
                prev.setMovie(mv)
                prev._movie = mv
                mv.start()
            else:
                prev.setPixmap(QPixmap(path).scaled(32, 32, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self.cur_pending.pop(role, None)
            fl.setText(T("стандартный", "default"))

    def _cur_apply(self):
        from core import cursor
        c = self.cfg.data["cursor"]
        c["files"] = dict(self.cur_pending)
        c["size"] = self.cmb_cur_size.currentData()
        c["hotspot"] = self.cmb_hot.currentData()
        try:
            cursor.apply(self.cfg)
            self.cur_status.setText(T("Курсор применён.", "Cursor applied."))
        except Exception as ex:
            self.cur_status.setText(T("Не получилось: ", "Failed: ") + str(ex))

    def _cur_restore(self):
        from core import cursor
        try:
            cursor.restore(self.cfg)
        except Exception as ex:
            self.cur_status.setText(T("Не получилось: ", "Failed: ") + str(ex))
            return
        for role in list(self.cur_rows):
            self._cur_set(role, "")
        self.cur_status.setText(T("Стандартные курсоры возвращены.", "Default cursors restored."))

    # ---- анимация закрытия
    def _fx_enable(self, on):
        self.cfg.data["close_fx"]["enabled"] = on
        self.cfg.save()
        fx = getattr(self, "closefx", None)
        if fx:
            fx.apply()

    def _fx_save(self, _i=None):
        self.cfg.data["close_fx"]["effect"] = self.cmb_fx.currentData()
        self.cfg.data["close_fx"]["speed"] = self.cmb_fx_speed.currentData()
        self.cfg.save()

    def _fx_preview(self):
        fx = getattr(self, "closefx", None)
        if fx:
            self._fx_save()
            QTimer.singleShot(50, lambda: fx.preview(self.cmb_fx.currentData()))
