# Infinity Windows Visual

**by W1CKIX**

A customization app for Windows 10/11. The interface is available in English and Russian (switch it on the **General** tab).

*Русская версия: [README.ru.md](README.ru.md)*

| Feature | What it does |
|---|---|
| **Wallpapers / live wallpapers** | Pick a monitor (or "All monitors") on the monitor map and set an image, GIF or video. Each monitor can have its own wallpaper. |
| **Infinity taskbar** | Pinned and open apps, a logo button that opens the Infinity menu, keyboard layout, sound/Wi-Fi/Bluetooth, clock. Background: blur, a color, or an image/GIF. The taskbar can float or span the full width. You can also change the menu button icon and the hover color. |
| **Infinity menu** | Your own window instead of Start: search, pinned apps, all apps, power options. Optionally opens with the **Win** key. Win+E, Win+D and other shortcuts keep working. The real Start menu is still available from a button in the menu or with Ctrl+Esc. |
| **Hotkeys** | Ctrl/Alt/Shift/Win + any key. Actions: open an app, file, folder or website, the Infinity menu, the top panel, notes, music controls, the Infinity taskbar, pause live wallpapers. |
| **Linux-style settings** | The settings window looks like GNOME Settings: a sidebar with Infinity and System sections, centered cards, toggle switches. System pages include Network & Bluetooth (Wi-Fi/Bluetooth switches), Sound (volume), Appearance, Optimization, System monitor and About. |
| **Quick settings** | Your own panel instead of the Windows one: now playing, Wi-Fi, Bluetooth, dark mode, notes, wallpaper pause, eco mode, a volume slider. Opens from the speaker button on the Infinity taskbar (or Win+A, optional). |
| **Animations** | Infinity windows and menus open and close smoothly (fast / normal / smooth). Experimental: custom minimize, restore and open animations for any app's windows. |
| **Close animations** | When a window closes it explodes, evaporates, gets sucked into a tornado or crumbles into Matrix code (or a random one each time). |
| **Desktop right-click** | An "Infinity" submenu in the normal Windows right-click menu: Infinity Settings, menu, Infinity Explorer, quick settings, change wallpaper. On Windows 11 it's under "Show more options", or turn on the classic menu to see it right away. |
| **Infinity Explorer** | Your own file explorer: sidebar with folders, drives and pinned folders, breadcrumb path, search, newest files first, thumbnail grid or details view, browse and extract .zip archives, copy/cut/paste, Recycle Bin, rename, properties, open in terminal. Optionally opens with Win+E. |
| **Task Manager** | Ctrl+Shift+Esc opens the Infinity Task Manager: apps and background processes with search, sorting and CPU/memory highlighting, end task or process tree, priority, file location, properties; live performance graphs; startup apps. The Windows Task Manager stays available via Ctrl+Alt+Del or a button. |
| **Custom cursor** | Any picture or GIF as your mouse cursor (GIFs become real animated Windows cursors) for the pointer, hand, busy and text cursors, with size and click point. Works in every app, even when Infinity is closed. |
| **W1X Store** | An app store for W1CKIX's apps from GitHub: home with a featured banner, app cards with Social preview images, app pages with the README description, versions and details, "Download latest" and "Other versions" buttons, and a downloads list with progress. |
| **Optimization** | Clean temporary files, empty the Recycle Bin, choose a power plan (and add Ultimate Performance), Game Mode, Windows animations, Infinity eco mode, and turn startup apps on or off. |
| **Terminal background** | An image or GIF behind Windows Terminal. |
| **Settings / theme** | Dark or light mode, accent color, transparency, selection color. |
| **Top panel** | Hover the strip at the top of the screen: now playing, Bluetooth, pinned items and notes. |
| **Notes** | Sticky notes that stay on top of all windows. |
| **System monitor** | Live graphs for CPU (total and per core), NVIDIA GPU (load, VRAM, temperature, power), RAM, network (download/upload speed, total traffic) and drives (free space, read/write speed). Also shows the heaviest running apps. |
| **Updates** | Infinity checks for new versions in the github.com/naga7756441-afk/Infinity-Windows-VIsual repository. |

Default hotkeys: **Ctrl+Alt+Space** opens the Infinity menu, **Ctrl+Alt+N** creates a new note, **Ctrl+Alt+P** opens the top panel.

## Getting started

1. Install Python 3.10+ from [python.org](https://www.python.org/downloads/). During setup, tick **Add Python to PATH**.
2. Run `install.bat`, then `start.bat`. Run `install.bat` again after every update, because new versions may need new libraries.
3. To build an .exe, run `build.bat` (the file appears at `dist\Infinity Windows Visual.exe`).

The app lives in the system tray (∞ icon). Settings are stored in `%APPDATA%\Infinity\` and are migrated automatically from the old WinVisual folder.

## Troubleshooting

* **The Windows taskbar disappeared:** open the ∞ tray menu and choose "Restore normal taskbar", or restart Explorer.
* **A hotkey doesn't work:** that combination is already taken (the app tells you which one). Pick another.
* **Music or Bluetooth shows "unavailable":** run `install.bat` again.
* **System monitor is empty:** run `install.bat` again (it needs `psutil` and `nvidia-ml-py`).

## Publishing an update on GitHub

1. Change the version number in `core/version.py` and `version.txt` (for example, `1.3.1`).
2. Upload the project files to the repository.
3. Ideally, also create a **Release** tagged `v1.3.1` and attach the built `.exe`. The "Download update" button will then link straight to the file.

If there are no releases, the app compares its version with the `version.txt` file on the `main` branch.
