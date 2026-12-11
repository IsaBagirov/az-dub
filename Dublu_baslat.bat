@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo.
echo  === AZ-Dub (Canli Dublaj) ===
echo.

REM --- Python yoxla ---
where python >nul 2>nul
if errorlevel 1 (
  echo [XETA] Python tapilmadi.
  echo Python 3.10+ yukleyin: https://www.python.org/downloads/
  echo Qurasdiranda "Add Python to PATH" secin.
  echo.
  pause
  exit /b 1
)

REM --- Virtual muhit + asiliqliqlar ---
if not exist ".venv\Scripts\python.exe" (
  echo [1/3] Virtual muhit yaradilir...
  python -m venv .venv
  if errorlevel 1 (
    echo [XETA] .venv yaradilamadi.
    pause
    exit /b 1
  )
)

echo [2/3] Asiliqliqlar yoxlanilir...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul 2>nul
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
  echo [XETA] Asiliqliqlar qurasdirilmadi. Interneti yoxlayin.
  pause
  exit /b 1
)

REM --- Konfiq ---
if not exist "config.json" (
  if exist "config.example.json" (
    copy /Y "config.example.json" "config.json" >nul
    echo [INFO] config.json yaradildi. Parametrlerden API acarini daxil edin.
  )
)

echo [3/3] Proqram acilir...
start "" ".venv\Scripts\pythonw.exe" "app.py"
