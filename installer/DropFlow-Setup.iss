; Per-user installer for DropFlow 4. Build it with build.ps1.
#define AppName "DropFlow"
#define AppVersion "4.0.1"
#define AppExe "DropFlow.exe"
; build.ps1 passes a short temporary folder here.
#ifndef AppSource
  #define AppSource "..\dist\DropFlow"
#endif

[Setup]
; Same AppId as 3.x so this version replaces it instead of installing twice.
AppId={{A8F3D61B-4D2A-4E7E-9A87-2E4F8C1B6D33}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Eyad Jamal
AppPublisherURL=https://github.com/eyadjamal/dropflow
DefaultDirName={localappdata}\DropFlow
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
MinVersion=10.0.17763
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE
SetupIconFile=..\dropflow.ico
UninstallDisplayIcon={app}\{#AppExe}
OutputDir=..\release
OutputBaseFilename=DropFlow-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=force

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "arabic"; MessagesFile: "compiler:Languages\Arabic.isl"

[CustomMessages]
english.SendTo=Add "Send to DropFlow" to the right-click menu
arabic.SendTo=إضافة «إرسال إلى DropFlow» إلى قائمة الزر الأيمن

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"
Name: "sendto"; Description: "{cm:SendTo}"

[InstallDelete]
; Old program files must not mix with the new libraries. User settings live elsewhere.
Type: filesandordirs; Name: "{app}\_internal"
Type: files; Name: "{app}\README.txt"

[Files]
Source: "{#AppSource}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\DropFlow"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
Name: "{autodesktop}\DropFlow"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Tasks: desktopicon

[Registry]
; 3.x wrote a second entry to the list of installed apps; remove it.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Uninstall\DropFlow"; ValueType: none; Flags: deletekey
Root: HKCU; Subkey: "Software\Classes\*\shell\DropFlow"; ValueType: string; ValueName: ""; ValueData: "Send to DropFlow"; Flags: uninsdeletekey; Tasks: sendto
Root: HKCU; Subkey: "Software\Classes\*\shell\DropFlow"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppExe},0"; Tasks: sendto
Root: HKCU; Subkey: "Software\Classes\*\shell\DropFlow"; ValueType: string; ValueName: "MultiSelectModel"; ValueData: "Player"; Tasks: sendto
Root: HKCU; Subkey: "Software\Classes\*\shell\DropFlow\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" --send ""%1"""; Tasks: sendto
Root: HKCU; Subkey: "Software\Classes\Directory\shell\DropFlow"; ValueType: string; ValueName: ""; ValueData: "Send to DropFlow"; Flags: uninsdeletekey; Tasks: sendto
Root: HKCU; Subkey: "Software\Classes\Directory\shell\DropFlow"; ValueType: string; ValueName: "Icon"; ValueData: "{app}\{#AppExe},0"; Tasks: sendto
Root: HKCU; Subkey: "Software\Classes\Directory\shell\DropFlow\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" --send ""%1"""; Tasks: sendto

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,DropFlow}"; Flags: nowait postinstall skipifsilent
; An update started from inside DropFlow opens the new version again.
Filename: "{app}\{#AppExe}"; Flags: nowait; Check: StartedByUpdate

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/IM {#AppExe} /F"; Flags: runhidden; RunOnceId: "CloseDropFlow"

[Code]
function StartedByUpdate: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:RELAUNCH|0}') = '1');
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  { A copy hidden in the tray would keep its files locked. }
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/IM {#AppExe} /F', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Sleep(500);
  Result := '';
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if Step = usUninstall then
  begin
    RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'DropFlow');
    RegDeleteKeyIncludingSubkeys(HKCU, 'Software\Classes\*\shell\DropFlow');
    RegDeleteKeyIncludingSubkeys(HKCU, 'Software\Classes\Directory\shell\DropFlow');
  end;
end;
