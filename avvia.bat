@echo off
rem Doppio clic per aprire Sinapsi su Windows
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 sinapsi.py %*
) else (
  where python >nul 2>nul
  if errorlevel 1 (
    echo Python non e' installato. Scaricalo da https://www.python.org/downloads/
    echo Durante l'installazione spunta "Add python.exe to PATH", poi riapri questo file.
    pause
    exit /b 1
  )
  python sinapsi.py %*
)
if errorlevel 1 pause
