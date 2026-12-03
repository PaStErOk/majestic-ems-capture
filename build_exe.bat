@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -m pip install -r requirements.txt pyinstaller || goto :end
python build.py || goto :end
start "" /wait dist\MajesticCapture.exe --selftest
echo.
type dist\selftest.log
:end
echo.
pause
