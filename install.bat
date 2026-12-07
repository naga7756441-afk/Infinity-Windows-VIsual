@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Устанавливаю библиотеки...
py -m pip install -r requirements.txt
echo.
echo Готово! Теперь запускай start.bat
pause
