@echo off
chcp 65001 >nul
cd /d "%~dp0"
py -m pip install pyinstaller
py -m PyInstaller --noconfirm --onefile --windowed --name "Infinity Windows Visual" --icon assets\icon.ico --add-data "assets;assets" --collect-submodules winrt --hidden-import pycaw.pycaw --collect-submodules comtypes --hidden-import psutil --hidden-import pynvml --collect-submodules core --collect-submodules ui main.py
echo.
echo Готово: dist\Infinity Windows Visual.exe
pause
