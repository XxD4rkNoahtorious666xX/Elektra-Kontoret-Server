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

echo Kontrollerer E-Link-biblioteket...

rem ELINK_WHEEL kan settes til en lokal wheel-fil for bygg uten kildekompilering.
rem I CI brukes den faste revisjonen fra ELink-library.
if defined ELINK_WHEEL (
    python -m pip install "%ELINK_WHEEL%"
    if errorlevel 1 goto error
) else (
    if /I "%GITHUB_ACTIONS%"=="true" (
        python -m pip install "elektra-elink @ git+https://github.com/XxD4rkNoahtorious666xX/ELink-library.git@df182e4"
        if errorlevel 1 goto error
    ) else (
        python -c "from elink import ELink, _native" >nul 2>&1
        if errorlevel 1 (
            python -m pip install "elektra-elink @ git+https://github.com/XxD4rkNoahtorious666xX/ELink-library.git@df182e4"
            if errorlevel 1 goto error
        )
    )
)

python -c "from elink import ELink, _native; print('E-Link native OK:', _native.__file__)"
if errorlevel 1 (
    echo FEIL: E-Link kunne ikke lastes. Kontroller Python-miljo og eventuell lokal elink.py.
    goto error
)

echo Bygger Elektra Control Server...

python -m PyInstaller ^
    --clean ^
    --noconfirm ^
    --onefile ^
    --windowed ^
    --name "Elektra Control Server" ^
    --icon "ELC_server.ico" ^
    --version-file "version.txt" ^
    --add-data "ELC_server.ico;." ^
    --add-data "palett.json;." ^
    --add-data "Funksjoner_manual.txt;." ^
    --add-data "QLC_Dokumentasjon.pdf;." ^
    --collect-all elink ^
    --hidden-import elink._native ^
    Server.py

if errorlevel 1 goto error

echo Bygger Elektra Control Client...

python -m PyInstaller ^
    --clean ^
    --noconfirm ^
    --onefile ^
    --windowed ^
    --name "Elektra Control Client" ^
    --icon "ELC_client.ico" ^
    --version-file "version_client.txt" ^
    --add-data "ELC_client.ico;." ^
    --add-data "palett.json;." ^
    --add-data "Funksjoner_manual.txt;." ^
    --collect-all elink ^
    --hidden-import elink._native ^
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
    if exist "%~dp0Output" (
        explorer "%~dp0Output"
    ) else if exist "%~dp0installer" (
        explorer "%~dp0installer"
    )
    pause
)

exit /b 0

:error
echo.
echo FEIL: Byggeprosessen mislyktes!

if /I not "%GITHUB_ACTIONS%"=="true" pause

exit /b 1
