@echo off
cd /d "%~dp0"
rem Infinity in safe mode: no live wallpaper, no window animations, no Infinity taskbar
start "" pyw main.py --safe
