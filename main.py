"""Infinity Windows Visual — оформление Windows: живые обои на каждый монитор, своя панель задач,
меню Infinity (вместо «Пуска»), горячие клавиши, фон терминала, тема, верхняя панель и заметки."""
import os
import sys

if os.name != "nt":
    print("Infinity Windows Visual работает только на Windows / Windows only.")
    sys.exit(1)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Собранный .exe (PyInstaller): убираем служебные переменные, иначе программы, запущенные из Infinity
# (магазин, меню, панель, перезапуск), ищут свой python*.dll во временной папке Infinity и не запускаются.
if getattr(sys, "frozen", False):
    for _k in list(os.environ):
        if _k.startswith("_PYI_") or _k in ("_MEIPASS2", "_MEIPASS"):
            os.environ.pop(_k, None)
    os.environ["PYINSTALLER_RESET_ENVIRONMENT"] = "1"

from PySide6.QtCore import QLockFile, QProcess, QTimer  # noqa: E402
from PySide6.QtNetwork import QLocalServer, QLocalSocket  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon  # noqa: E402

from core.config import APP_DIR, APP_NAME, Config  # noqa: E402
from core.i18n import T, set_lang  # noqa: E402
from core.sysinfo import SysInfoWorker  # noqa: E402


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setQuitOnLastWindowClosed(False)

    cfg = Config()
    set_lang(cfg["language"])
    from core import log as errlog
    errlog.install()
    from core.version import VERSION as _V
    errlog.log(f"===== Infinity {_V} start, args={sys.argv[1:]}")

    from ui.style import build_qss, make_app_icon
    from core import win32
    app.setStyleSheet(build_qss())
    app.setWindowIcon(make_app_icon())

    # --open X: открыть раздел. Если Infinity уже запущена — передаём ей команду и выходим.
    target = ""
    if "--open" in sys.argv:
        i = sys.argv.index("--open")
        target = sys.argv[i + 1] if i + 1 < len(sys.argv) else "settings"
    server_name = "InfinityWindowsVisual-" + os.environ.get("USERNAME", "user")
    if "--restart" not in sys.argv:
        sock = QLocalSocket()
        sock.connectToServer(server_name)
        if sock.waitForConnected(400):
            sock.write((target or "show").encode("utf-8"))
            sock.waitForBytesWritten(1000)
            sock.disconnectFromServer()
            return 0

    os.makedirs(APP_DIR, exist_ok=True)
    lock = QLockFile(os.path.join(APP_DIR, "infinity.lock"))
    wait = 8000 if "--restart" in sys.argv else 100
    if not lock.tryLock(wait):
        QMessageBox.information(None, "Infinity", T("Infinity уже запущен — ищи значок ∞ в трее.",
                                                    "Infinity is already running — look for the ∞ tray icon."))
        return 0

    state = {}

    def start_everything():
        from ui.dock import Dock
        from ui.hotkeys import HotkeyManager
        from ui.notes import NotesManager
        from ui.settings_window import SettingsWindow
        from ui.start_menu import StartMenu
        from ui.taskbar import TaskbarController
        from ui.toppanel import TopPanel
        from ui.wallpaper import WallpaperController
        from ui.quick_settings import QuickSettings
        from ui.explorer import ExplorerManager
        from ui.desktop_menu import DesktopMenu
        from ui.toppanel import PinTile
        from ui import anim
        from core.sysanim import WindowAnimator
        a = cfg["animations"]
        anim.configure(a["infinity"], a["speed"])

        worker = SysInfoWorker()
        worker.start()
        notes = NotesManager(cfg)
        panel = TopPanel(cfg, worker)
        panel.set_enabled(cfg["panel"]["enabled"])
        wall = WallpaperController(cfg)
        wall.reload()
        taskbar = TaskbarController(cfg)
        taskbar.apply_saved()
        dock = Dock(cfg)
        if cfg["dock"]["enabled"]:
            dock.set_enabled(True)
        menu = StartMenu(cfg)
        hotkeys = HotkeyManager(cfg)
        failed = hotkeys.apply()
        explorer = ExplorerManager(cfg)
        quick = QuickSettings(cfg, worker)
        desk = DesktopMenu(cfg)
        animator = WindowAnimator(cfg)
        try:
            animator.apply()
        except Exception:
            pass

        tm_holder = {}

        def open_taskmgr():
            try:
                if "tm" not in tm_holder:
                    from ui.taskmgr import TaskManager
                    tm_holder["tm"] = TaskManager(cfg)
                    state["tm"] = tm_holder["tm"]
                tm_holder["tm"].open()
            except Exception:
                # если наш диспетчер не открылся — открываем обычный, чтобы Ctrl+Shift+Esc никогда не «пропадал»
                import traceback
                errlog.log("task manager: " + traceback.format_exc())
                os.startfile("taskmgr.exe")

        store_holder = {}

        def open_store():
            try:
                if "store" not in store_holder:
                    from ui.store import StoreWindow
                    store_holder["store"] = StoreWindow(cfg)
                store_holder["store"].open()
            except Exception:
                import traceback
                errlog.log("store: " + traceback.format_exc())

        def precreate_taskmgr():
            # окно диспетчера создаём заранее, в фоне — тогда Ctrl+Shift+Esc открывает его мгновенно
            if "tm" not in tm_holder:
                try:
                    from ui.taskmgr import TaskManager
                    tm_holder["tm"] = TaskManager(cfg)
                    state["tm"] = tm_holder["tm"]
                except Exception:
                    pass
        QTimer.singleShot(12000, precreate_taskmgr)

        def restore_appearance():
            ap = cfg["appearance"]
            if not ap:
                return
            try:
                th = win32.get_theme()
                changed = (th["accent"].upper() != ap["accent"].upper() or th["apps_light"] != ap["apps_light"]
                           or th["system_light"] != ap["system_light"] or th["transparency"] != ap["transparency"]
                           or th["accent_taskbar"] != ap["accent_taskbar"]
                           or win32.get_selection_color().upper() != ap["selection"].upper())
                if changed:
                    wall.suspend_for_system_change(2000)
                    win32.set_accent(ap["accent"])
                    win32.set_theme(ap["apps_light"], ap["system_light"], ap["transparency"], ap["accent_taskbar"])
                    win32.set_selection_color(ap["selection"])
                    errlog.log("appearance restored after Windows reset it")
            except Exception:
                import traceback
                errlog.log("appearance: " + traceback.format_exc())
        QTimer.singleShot(4000, restore_appearance)

        def open_folder(path=""):
            if path and not os.path.isdir(path):
                os.startfile(path)
            elif cfg["explorer"].get("folders_in_infinity", True) or not path:
                explorer.open(path or None)
            else:
                os.startfile(path)
        PinTile.folder_opener = open_folder

        # версия 1.8.0 могла увести окна «в пространство» — один раз возвращаем их на экран
        try:
            off = cfg["canvas"].get("offset", [0, 0])
            if off and off != [0, 0]:
                moves = []
                for h, _t, _e in win32.list_app_windows(exclude_pids={os.getpid()}):
                    if win32.is_minimized(h) or win32.is_maximized(h):
                        continue
                    r = win32.window_outer_rect(h)
                    if r:
                        moves.append((h, r[0] + off[0], r[1] + off[1]))
                win32.move_windows(moves)
                cfg.data["canvas"]["offset"] = [0, 0]
                cfg.save()
        except Exception:
            pass

        win = SettingsWindow(cfg, panel, notes, wall, taskbar, dock, hotkeys, menu,
                             worker=worker, explorer=explorer, animator=animator)
        from ui.close_fx import CloseFx
        closefx = CloseFx(cfg)
        closefx.apply()
        win.closefx = closefx
        state.update(worker=worker, notes=notes, wall=wall, taskbar=taskbar, dock=dock, hotkeys=hotkeys,
                     animator=animator, closefx=closefx)

        def show_settings(tab=None):
            if tab is not None and tab is not False:
                win.show_tab(tab)
            win.open_animated()
            win.raise_()
            win.activateWindow()
            win32.activate_window(int(win.winId()))

        def restart():
            args = [a for a in sys.argv[1:] if a not in ("--hidden", "--restart")] + ["--restart"]
            if getattr(sys, "frozen", False):
                QProcess.startDetached(sys.executable, args)
            else:
                QProcess.startDetached(sys.executable, [os.path.abspath(sys.argv[0])] + args)
            app.quit()

        def toggle_panel():
            panel.btn_pin.setChecked(False)
            panel.collapse() if panel.expanded else panel.expand()

        def toggle_dock():
            on = not cfg["dock"]["enabled"]
            cfg.data["dock"]["enabled"] = on
            cfg.save()
            dock.set_enabled(on)

        wall_paused = {"on": False}

        def toggle_wall_pause():
            wall_paused["on"] = not wall_paused["on"]
            for w in wall.windows.values():
                w.set_paused(wall_paused["on"])

        def run_hotkey(hk):
            a = hk.get("action")
            if a == "open" and hk.get("arg"):
                try:
                    os.startfile(hk["arg"])
                except OSError as ex:
                    tray.showMessage("Infinity", str(ex))
            elif a == "menu":
                menu.toggle()
            elif a == "top_panel":
                toggle_panel()
            elif a == "new_note":
                notes.new_note()
            elif a == "toggle_notes":
                notes.toggle()
            elif a == "media_toggle":
                worker.media_command("toggle")
            elif a == "media_next":
                worker.media_command("next")
            elif a == "media_prev":
                worker.media_command("prev")
            elif a == "toggle_dock":
                toggle_dock()
            elif a == "wallpaper_pause":
                toggle_wall_pause()
            elif a == "settings":
                show_settings()
            elif a == "explorer":
                explorer.open()
            elif a == "quick":
                quick.toggle()
            elif a == "taskmgr":
                open_taskmgr()
            elif a == "store":
                open_store()

        def safe_mode(notify=True):
            """Аварийно выключить всё рискованное: живые обои, анимации окон, свою панель задач."""
            try:
                wall.stop()
                cfg.data["wallpaper"]["targets"] = {k: v for k, v in cfg["wallpaper"]["targets"].items()
                                                    if k == "ALL" and v.lower().endswith(
                                                        (".png", ".jpg", ".jpeg", ".bmp", ".webp"))}
                cfg.data["animations"].update(system_minimize=False, system_open=False)
                cfg.data["close_fx"]["enabled"] = False
                closefx.apply()
                cfg.data["dock"]["enabled"] = False
                cfg.save()
                animator.shutdown()
                dock.set_enabled(False)
                taskbar.set("normal", cfg["taskbar"]["color"])
                win32.set_taskbar_visible(True)
                animator.restore_hidden()
            except Exception:
                import traceback
                errlog.log("safe mode: " + traceback.format_exc())
            if notify:
                tray.showMessage("Infinity", T("Безопасный режим: живые обои, анимации окон и своя панель задач "
                                               "выключены.", "Safe mode: live wallpaper, window animations and the "
                                                             "Infinity taskbar are off."))

        hotkeys.panic.connect(safe_mode)            # Ctrl+Alt+Shift+S
        hotkeys.task_manager.connect(open_taskmgr)  # Ctrl+Shift+Esc
        dock.task_manager.connect(open_taskmgr)
        menu.open_store.connect(open_store)

        if "--safe" in sys.argv:
            QTimer.singleShot(0, lambda: safe_mode(False))

        hotkeys.triggered.connect(run_hotkey)
        hotkeys.win_pressed.connect(menu.toggle)
        panel.open_settings.connect(show_settings)
        panel.new_note.connect(notes.new_note)
        panel.toggle_notes.connect(notes.toggle)
        dock.open_settings.connect(lambda: show_settings("taskbar"))
        dock.start_clicked.connect(menu.toggle)
        dock.quick_clicked.connect(quick.toggle)
        menu.open_settings.connect(lambda: show_settings())
        menu.open_explorer.connect(open_folder)
        quick.open_settings.connect(show_settings)
        quick.toggle_notes.connect(notes.toggle)
        quick.pause_wallpaper.connect(toggle_wall_pause)
        quick.theme_changing.connect(lambda: wall.suspend_for_system_change(1800))
        hotkeys.win_combo.connect(lambda k: explorer.open() if k == "explorer" else
                                  quick.toggle() if k == "quick" else show_settings())
        hotkeys.desktop_right_click.connect(desk.handle_click)
        desk.open_settings.connect(show_settings)
        desk.open_menu.connect(menu.open)
        desk.open_quick.connect(quick.open)
        desk.open_explorer.connect(open_folder)
        menu.pin_to_dock.connect(lambda p: dock.pin([p]))
        win.restart_requested.connect(restart)

        tray = QSystemTrayIcon(make_app_icon(), app)
        tray.setToolTip(APP_NAME)
        tmenu = QMenu()
        tmenu.addAction(T("Настройки", "Settings"), show_settings)
        tmenu.addAction(T("Меню Infinity", "Infinity menu"), menu.open)
        tmenu.addAction("Infinity Explorer", lambda: explorer.open())
        tmenu.addAction(T("Диспетчер задач", "Task Manager"), open_taskmgr)
        tmenu.addAction("W1X Store", open_store)
        tmenu.addAction(T("Быстрые настройки", "Quick settings"), quick.open)
        tmenu.addAction(T("Новая заметка", "New note"), notes.new_note)
        tmenu.addAction(T("Показать / скрыть заметки", "Show / hide notes"), notes.toggle)
        tmenu.addSeparator()
        tmenu.addAction(T("Остановить живые обои", "Stop live wallpapers"), lambda: wall.stop())
        tmenu.addAction(T("Безопасный режим (Ctrl+Alt+Shift+S)", "Safe mode (Ctrl+Alt+Shift+S)"), safe_mode)
        tmenu.addAction(T("Вернуть пропавшие окна", "Restore vanished windows"),
                        lambda: tray.showMessage("Infinity", T("Возвращено окон: ", "Windows restored: ")
                                                 + str(animator.restore_hidden())))
        tmenu.addAction(T("Вернуть обычную панель задач", "Restore normal taskbar"),
                        lambda: (dock.set_enabled(False), taskbar.set("normal", cfg["taskbar"]["color"]),
                                 cfg.data["dock"].__setitem__("enabled", False), cfg.save()))
        tmenu.addSeparator()
        tmenu.addAction(T("Выход", "Quit"), app.quit)
        tray.setContextMenu(tmenu)
        tray.activated.connect(lambda r: show_settings() if r == QSystemTrayIcon.ActivationReason.Trigger else None)
        tray.show()
        state.update(tray=tray, tmenu=tmenu, win=win, menu=menu, panel=panel)

        def notify_update(info):
            if info.get("newer"):
                tray.showMessage("Infinity", T("Доступна новая версия ", "New version available: ") + info["version"]
                                 + T(" — нажми, чтобы открыть", " — click to open"))

        tray.messageClicked.connect(lambda: show_settings("general"))
        if cfg["check_updates"]:
            def start_check():
                win.check_updates()
                win._checker.done.connect(notify_update)
            QTimer.singleShot(5000, start_check)

        if failed:
            tray.showMessage("Infinity", T("Заняты сочетания: ", "Hotkeys already in use: ") + ", ".join(failed))
        def handle_command(cmd):
            cmd = (cmd or "show").strip()
            if cmd in ("show", "settings"):
                show_settings()
            elif cmd.startswith("settings:"):
                show_settings(cmd.split(":", 1)[1])
            elif cmd == "menu":
                menu.open()
            elif cmd == "explorer":
                explorer.open()
            elif cmd == "quick":
                quick.open()
            elif cmd == "taskmgr":
                open_taskmgr()
            elif cmd == "store":
                open_store()

        server = QLocalServer(app)
        QLocalServer.removeServer(server_name)
        server.listen(server_name)

        def on_conn():
            c = server.nextPendingConnection()
            if c is None:
                return
            def read():
                handle_command(bytes(c.readAll()).decode("utf-8", "ignore"))
                c.disconnectFromServer()
            if c.bytesAvailable():
                read()
            else:
                c.readyRead.connect(read)
        server.newConnection.connect(on_conn)
        state["server"] = server

        from core.desktop_entry import apply_desktop_entry
        apply_desktop_entry(cfg)
        # автозапуск: запись в реестре всегда соответствует галочке в настройках (и пути к текущей папке)
        try:
            win32.set_autostart(bool(cfg["autostart"]))
        except OSError:
            pass

        from core.version import VERSION

        def diag(tag):
            try:
                errlog.log(f"--- diagnostics ({tag}), version {VERSION}, wallpaper targets: "
                           f"{cfg['wallpaper']['targets']}, dock: {cfg['dock']['enabled']}, "
                           f"anims: {cfg['animations']}")
                for line in win32.dump_own_windows():
                    errlog.log("   " + line)
            except Exception:
                import traceback
                errlog.log("diag failed: " + traceback.format_exc())
        QTimer.singleShot(8000, lambda: diag("8s after start"))
        hotkeys.panic.connect(lambda: QTimer.singleShot(1500, lambda: diag("after safe mode")))

        if target:
            QTimer.singleShot(300, lambda: handle_command(target))
        elif "--hidden" not in sys.argv:
            show_settings()

    def cleanup():
        if "notes" in state:
            state["notes"].save()
            state["hotkeys"].stop()
            state["animator"].shutdown()
            state["closefx"].shutdown()
            state["wall"].stop()
            state["taskbar"].restore()
            state["dock"].set_enabled(False)
            state["worker"].stop()
            state["win"].sysmon.stop()
            if "tm" in state:
                state["tm"].shutdown()
        lock.unlock()

    app.aboutToQuit.connect(cleanup)

    if cfg["splash"] and "--hidden" not in sys.argv and "--restart" not in sys.argv and not target:
        from ui.splash import Splash
        splash = Splash()
        state["splash"] = splash
        splash.run(start_everything)
    else:
        QTimer.singleShot(0, start_everything)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
