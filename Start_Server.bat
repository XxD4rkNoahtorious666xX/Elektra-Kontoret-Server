@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
if not exist "Server.py" (
    echo FEIL: Legg Start_Server.bat i samme mappe som Server.py.
    goto failed
)

if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" "Server.py"
    goto result
)
python -c "import sys; sys.exit(sys.version_info.major != 3)" >nul 2>&1
if not errorlevel 1 (
    python "Server.py"
    goto result
)
py -3 "Server.py"
:result
if errorlevel 1 goto failed
popd
exit /b 0

:failed
echo.
echo Kunne ikke starte serveren, eller programmet avsluttet med feil.
echo Se meldingen over. Kontroller Python og bibliotekene i prosjektmiljoet.
popd
pause
exit /b 1
