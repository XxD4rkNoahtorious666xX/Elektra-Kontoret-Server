@echo off
cd /d "%~dp0"

echo Bygger Kontoret Server...

python -m PyInstaller ^
    --clean ^
    --noconfirm ^
    --onefile ^
    --windowed ^
    --name "Kontoret Server" ^
    --icon "ELC_server.ico" ^
    --version-file "version.txt" ^
    --add-data "ELC_server.ico;." ^
    --add-data "Funksjoner_manual.txt;." ^
    --add-data "QLC_Dokumentasjon.pdf;." ^
    --add-data "config_default.py;." ^
    Server.py

if errorlevel 1 goto error

echo Bygger Kontoret Client...

python -m PyInstaller ^
    --clean ^
    --noconfirm ^
    --onefile ^
    --windowed ^
    --name "Kontoret Client" ^
    --icon "ELC_client.ico" ^
    --version-file "version_client.txt" ^
    --add-data "ELC_client.ico;." ^
    --add-data "Funksjoner_manual.txt;." ^
    Client.py

if errorlevel 1 goto error

echo Bygger installasjonsprogrammet...

"C:\Program Files\Inno Setup 7\ISCC.exe" installer.iss

if errorlevel 1 goto error

echo.
echo Byggeprosessen er fullfort!

explorer "%~dp0installer"

pause
exit /b 0

:error
echo.
echo FEIL: Byggeprosessen mislyktes!
pause
exit /b 1