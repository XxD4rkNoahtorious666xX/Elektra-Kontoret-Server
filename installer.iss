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

[UninstallDelete]
Type: files; Name: "{app}\.ecs-firewall-managed"

[Code]
{ Opprett regler med separat UAC. Behold per-user installasjon. }

function ServerExePath: String;
begin
  Result := ExpandConstant('{app}\Server\Elektra Control Server.exe');
end;

{ Encode path as char codes: no user-controlled path is parsed as PowerShell code. }
function PSPathExpression(const Value: String): String;
var
  I: Integer;
begin
  Result := '(-join ([char[]]@(';
  for I := 1 to Length(Value) do
  begin
    if I > 1 then
      Result := Result + ',';
    Result := Result + IntToStr(Ord(Value[I]));
  end;
  Result := Result + ')))';
end;

function FirewallCommand(const InstallRules: Boolean): String;
var
  Prefix: String;
begin
  Prefix := 'Elektra.ECS.Installer.' +
    GetSHA256OfUnicodeString(Lowercase(ServerExePath));
  Result :=
    '$ErrorActionPreference=''Stop''; try {' +
    'Import-Module ($PSHOME+''\Modules\NetSecurity\NetSecurity.psd1''); ' +
    '$p=' + PSPathExpression(ServerExePath) + '; ' +
    '$prefix=''' + Prefix + '''; ' +
    '$names=@(($prefix+''.TCP12000''), ($prefix+''.TCP15000''), ($prefix+''.UDP25001'')); ' +
    '$existing=@(Get-NetFirewallRule -PolicyStore PersistentStore | ' +
    'Where-Object { $names -contains $_.Name }); ' +
    'foreach ($rule in $existing) { Remove-NetFirewallRule -InputObject $rule }; ';

  if InstallRules then
    Result := Result +
      '$common=@{Direction=''Inbound''; Action=''Allow''; Profile=''Private'';' +
      'RemoteAddress=''LocalSubnet''; Program=$p; Enabled=''True'';' +
      'PolicyStore=''PersistentStore''; Group=''Elektra ECS Installer''}; ' +
      'New-NetFirewallRule @common -Name $names[0] -DisplayName ''Elektra ECS - TCP 12000'' -Protocol TCP -LocalPort 12000 | Out-Null; ' +
      'New-NetFirewallRule @common -Name $names[1] -DisplayName ''Elektra ECS - E-Link TCP 15000'' -Protocol TCP -LocalPort 15000 | Out-Null; ' +
      'New-NetFirewallRule @common -Name $names[2] -DisplayName ''Elektra ECS - E-Link UDP 25001'' -Protocol UDP -LocalPort 25001 | Out-Null; ';

  Result := Result + 'exit 0 } catch { Write-Error $_ -ErrorAction Continue; exit 1 }';
end;

function ConfigureFirewall(const InstallRules: Boolean): Boolean;
var
  PSExe, Params: String;
  ResultCode: Integer;
begin
  if IsWin64 then
    PSExe := ExpandConstant('{sysnative}\WindowsPowerShell\v1.0\powershell.exe')
  else
    PSExe := ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe');

  Params := '-NoLogo -NoProfile -NonInteractive -WindowStyle Hidden -Command "' +
    FirewallCommand(InstallRules) + '"';

  Result := False;
  if not ShellExec('runas', PSExe, Params, ExpandConstant('{win}'),
    SW_HIDE, ewWaitUntilTerminated, ResultCode) then
  begin
    Log('ECS firewall: elevation/launch failed: ' + IntToStr(ResultCode));
    Exit;
  end;

  Result := ResultCode = 0;
  Log('ECS firewall: exit code ' + IntToStr(ResultCode));
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    if WizardIsComponentSelected('server') then
    begin
      { Also remember the server install if its EXE is deleted manually later. }
      if not SaveStringToFile(ExpandConstant('{app}\.ecs-firewall-managed'), '1', False) then
        Log('ECS firewall: could not write cleanup marker');
      if not ConfigureFirewall(True) then
        SuppressibleMsgBox(
          'Elektra Control Server ble installert, men brannmurreglene kunne ikke opprettes.' + #13#10 +
          'Godkjenn administratorforespørselen ved ny installasjon, eller opprett reglene manuelt.',
          mbInformation, MB_OK, IDOK);
    end;
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
  begin
    if FileExists(ExpandConstant('{app}\.ecs-firewall-managed')) or
       FileExists(ServerExePath) then
    begin
      if not ConfigureFirewall(False) then
        SuppressibleMsgBox(
          'Brannmurreglene kunne ikke fjernes automatisk. Avinstalleringen fortsetter.' + #13#10 +
          'Fjern eventuelt reglene for denne installasjonen manuelt i Windows-brannmuren.',
          mbInformation, MB_OK, IDOK);
    end;
  end;
end;
