
@echo off
setlocal
cd /d "%~dp0"

echo Installerer biblioteker...

if not exist "requirements.txt" (
    echo FEIL: requirements.txt mangler!
    goto error
)

python -m pip install -r requirements.txt
if errorlevel 1 goto error

python -m pip install pyinstaller
if errorlevel 1 goto error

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

echo Leter etter Inno Setup...

set "ISCC="

for /f "delims=" %%I in ('where ISCC.exe 2^>nul') do (
    if not defined ISCC set "ISCC=%%I"
)

for %%D in ("%ProgramFiles%" "%ProgramFiles(x86)%" "%LOCALAPPDATA%\Programs") do (
    for %%V in (7 6) do (
        if not defined ISCC if exist "%%~D\Inno Setup %%V\ISCC.exe" (
            set "ISCC=%%~D\Inno Setup %%V\ISCC.exe"
        )
    )
)

if not defined ISCC (
    echo FEIL: Fant ikke Inno Setup!
    goto error
)

echo Bruker "%ISCC%"
echo Bygger installasjonsprogrammet...

"%ISCC%" installer.iss

if errorlevel 1 goto error

echo.
echo Byggeprosessen er fullfort!

if /I not "%GITHUB_ACTIONS%"=="true" (
    if exist "%~dp0installer" explorer "%~dp0installer"
    pause
)

exit /b 0

:error
echo.
echo FEIL: Byggeprosessen mislyktes!

if /I not "%GITHUB_ACTIONS%"=="true" pause

exit /b 1
