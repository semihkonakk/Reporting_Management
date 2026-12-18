@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist .venv (
  py -3 -m venv .venv 2>nul || python -m venv .venv
)
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt pyinstaller
.venv\Scripts\pyinstaller --noconfirm --windowed --name RaporYonetimi --icon assets\app.ico --add-data "assets;assets" --add-data "ornek_betikler;ornek_betikler" --add-data "betik_kutuphanesi;betik_kutuphanesi" --add-data "raporlar;raporlar" main.py
echo.
echo Hazir: dist\RaporYonetimi\RaporYonetimi.exe
pause
