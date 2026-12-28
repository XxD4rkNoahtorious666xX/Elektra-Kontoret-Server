#define MyAppName "Elektra Control Server"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "Elektra"

[Setup]
AppId=Elektra.KontoretSystem
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}

DefaultDirName={localappdata}\Programs\Elektra\Kontoret System
DefaultGroupName={#MyAppName}

OutputDir=Output
OutputBaseFilename=Elektra_Kontoret_System_Setup

SetupIconFile=ELC_server.ico
UninstallDisplayIcon={app}\ELC_server.ico

VersionInfoVersion=1.0.0.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription=Elektra Control Server Installer
VersionInfoProductName={#MyAppName}

Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest


[Languages]
Name: "norwegian"; MessagesFile: "compiler:Languages\Norwegian.isl"

[Types]
Name: "full"; Description: "Server og Client"
Name: "server"; Description: "Kun Server"
Name: "client"; Description: "Kun Client"
Name: "custom"; Description: "Tilpasset installasjon"; Flags: iscustom

[Components]
Name: "server"; Description: "Elektra Control Server"; Types: full server
Name: "client"; Description: "Elektra Control Client"; Types: full client

[Tasks]
Name: "desktopicon"; Description: "Opprett snarveier på skrivebordet"

[Files]
; Programmer
Source: "dist\Elektra Control Server.exe"; DestDir: "{app}\Server"; Flags: ignoreversion; Components: server
Source: "dist\Elektra Control Client.exe"; DestDir: "{app}\Client"; Flags: ignoreversion; Components: client

; Felles palett beholdes ved oppdatering
Source: "palett.json"; DestDir: "{app}"; Flags: onlyifdoesntexist uninsneveruninstall

; Ikoner
Source: "ELC_server.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "ELC_client.ico"; DestDir: "{app}"; Flags: ignoreversion; Components: client

; Konfigurasjon lagres i LocalAppData av appen; gammel config.py beholdes for migrering.

; Sanger
Source: "sanger_kontoret\*"; DestDir: "{localappdata}\Elektra\Kontoret System\Server\sanger_kontoret"; Flags: ignoreversion recursesubdirs createallsubdirs onlyifdoesntexist uninsneveruninstall skipifsourcedoesntexist; Components: server

[Icons]
; Startmeny
Name: "{group}\Elektra Control Server"; Filename: "{app}\Server\Elektra Control Server.exe"; WorkingDir: "{app}\Server"; IconFilename: "{app}\ELC_server.ico"; Components: server
Name: "{group}\Elektra Control Client"; Filename: "{app}\Client\Elektra Control Client.exe"; WorkingDir: "{app}\Client"; IconFilename: "{app}\ELC_client.ico"; Components: client

; Skrivebord
Name: "{autodesktop}\Elektra Control Server"; Filename: "{app}\Server\Elektra Control Server.exe"; WorkingDir: "{app}\Server"; IconFilename: "{app}\ELC_server.ico"; Components: server; Tasks: desktopicon
Name: "{autodesktop}\Elektra Control Client"; Filename: "{app}\Client\Elektra Control Client.exe"; WorkingDir: "{app}\Client"; IconFilename: "{app}\ELC_client.ico"; Components: client; Tasks: desktopicon

[Run]
Filename: "{app}\Server\Elektra Control Server.exe"; Description: "Start Elektra Control Server"; Flags: nowait postinstall skipifsilent unchecked; Components: server
Filename: "{app}\Client\Elektra Control Client.exe"; Description: "Start Elektra Control Client"; Flags: nowait postinstall skipifsilent unchecked; Components: client