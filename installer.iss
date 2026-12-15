#define MyAppName "Elektra Kontoret System"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "Elektra"

[Setup]
AppId=Elektra.KontoretSystem
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}

DefaultDirName={localappdata}\Programs\Elektra\Kontoret System
DefaultGroupName={#MyAppName}

OutputDir=installer
OutputBaseFilename=Elektra_Kontoret_System_Setup

SetupIconFile=ELC_server.ico
UninstallDisplayIcon={app}\ELC_server.ico

VersionInfoVersion=1.0.0.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription=Elektra Kontoret System Installer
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
Name: "server"; Description: "Kontoret Server"; Types: full server
Name: "client"; Description: "Kontoret Client"; Types: full client

[Tasks]
Name: "desktopicon"; Description: "Opprett snarveier på skrivebordet"

[Files]
; Programmer
Source: "dist\Kontoret Server.exe"; DestDir: "{app}\Server"; Flags: ignoreversion; Components: server
Source: "dist\Kontoret Client.exe"; DestDir: "{app}\Client"; Flags: ignoreversion; Components: client

; Ikoner
Source: "ELC_server.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "ELC_Client.ico"; DestDir: "{app}"; Flags: ignoreversion; Components: client

; Konfigurasjon
Source: "config.py"; DestDir: "{app}\Server"; Flags: onlyifdoesntexist uninsneveruninstall; Components: server

; Sanger
Source: "sanger_kontoret\*"; DestDir: "{localappdata}\Elektra\Kontoret System\Server\sanger_kontoret"; Flags: ignoreversion recursesubdirs createallsubdirs onlyifdoesntexist uninsneveruninstall skipifsourcedoesntexist; Components: server

[Icons]
; Startmeny
Name: "{group}\Kontoret Server"; Filename: "{app}\Server\Kontoret Server.exe"; WorkingDir: "{app}\Server"; IconFilename: "{app}\ELC_server.ico"; Components: server
Name: "{group}\Kontoret Client"; Filename: "{app}\Client\Kontoret Client.exe"; WorkingDir: "{app}\Client"; IconFilename: "{app}\ELC_Client.ico"; Components: client

; Skrivebord
Name: "{autodesktop}\Kontoret Server"; Filename: "{app}\Server\Kontoret Server.exe"; WorkingDir: "{app}\Server"; IconFilename: "{app}\ELC_server.ico"; Components: server; Tasks: desktopicon
Name: "{autodesktop}\Kontoret Client"; Filename: "{app}\Client\Kontoret Client.exe"; WorkingDir: "{app}\Client"; IconFilename: "{app}\ELC_Client.ico"; Components: client; Tasks: desktopicon

[Run]
Filename: "{app}\Server\Kontoret Server.exe"; Description: "Start Kontoret Server"; Flags: nowait postinstall skipifsilent unchecked; Components: server
Filename: "{app}\Client\Kontoret Client.exe"; Description: "Start Kontoret Client"; Flags: nowait postinstall skipifsilent unchecked; Components: client