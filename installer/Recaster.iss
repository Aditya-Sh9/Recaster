; Recaster per-user installer (Inno Setup 6). Built by build.bat -> tools\release.py:
;   ISCC.exe /DAppVersion=1.1.2 /DSourceDir=<repo>\dist\Recaster /O<repo>\dist\release installer\Recaster.iss
;
; Security / footprint:
;   * PrivilegesRequired=lowest: never asks for admin, installs to %LOCALAPPDATA%\Programs\Recaster.
;   * Registry: HKCU only (the Run value when the task is ticked; the per-user uninstall entry Inno writes).
;   * No PATH changes, no services, no scheduled tasks, nothing downloaded.
;   * Upgrade / uninstall first asks a running Recaster to quit (it cancels its jobs and removes partial
;     outputs), then Restart Manager closes anything still holding files in {app}.

#ifndef AppVersion
  #define AppVersion "1.1.2"
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\Recaster"
#endif
#define AppName "Recaster"
#define AppExe "Recaster.exe"
#define AppURL "https://github.com/Aditya-Sh9/Recaster"

[Setup]
AppId={{6F3B2A41-9C1E-4D7B-A2E5-3B8C1F0D7E92}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Recaster contributors
AppCopyright=Copyright (c) 2026 Recaster contributors (MIT)
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}/issues
AppUpdatesURL={#AppURL}/releases
VersionInfoVersion={#AppVersion}
VersionInfoCompany=Recaster contributors
VersionInfoDescription=Recaster Setup
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=
DefaultDirName={localappdata}\Programs\{#AppName}
DisableProgramGroupPage=yes
DisableDirPage=yes
DisableReadyPage=yes
DisableWelcomePage=no
UsePreviousAppDir=yes
UsePreviousTasks=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
WizardStyle=modern
SetupIconFile=..\assets\Recaster.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
LZMANumBlockThreads=2
OutputBaseFilename=Recaster-Setup
CloseApplications=yes
RestartApplications=no
ChangesAssociations=no
ChangesEnvironment=no
LicenseFile=..\LICENSE
SetupLogging=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Messages]
WelcomeLabel2=This will install [name/ver] for your Windows user only (no administrator rights needed).%n%nHold Shift over a file in File Explorer to convert it. Everything runs on this PC: 100% offline conversions, no account.
FinishedLabel=Recaster is installed. It runs in the system tray (bottom-right, next to the clock; click the ^ arrow if you don't see it).

[Tasks]
Name: "autostart"; Description: "Start Recaster automatically when I sign in to Windows (recommended, so the Shift popup always works)"; GroupDescription: "Options:"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "installed.txt"; DestDir: "{app}"; Flags: ignoreversion

[InstallDelete]
; files from older versions that are no longer shipped
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; Comment: "Hold Shift over a file in Explorer to convert it"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#AppName}"; ValueData: """{app}\{#AppExe}"""; Tasks: autostart

[Run]
Filename: "{app}\{#AppExe}"; Parameters: "--welcome"; Description: "Start Recaster and show the welcome guide"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\{#AppExe}"; Parameters: "--quit"; Flags: waituntilterminated skipifdoesntexist; RunOnceId: "QuitApp"
Filename: "{app}\{#AppExe}"; Parameters: "--cleanup"; Flags: waituntilterminated skipifdoesntexist; RunOnceId: "Cleanup"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
Type: files; Name: "{app}\installed.txt"
Type: dirifempty; Name: "{app}"

[Code]
const
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  SfaKey = 'Software\Classes\SystemFileAssociations';

function IsOurs(const S: String): Boolean;
begin
  Result := Pos(Lowercase(ExpandConstant('{app}\{#AppExe}')), Lowercase(S)) > 0;
end;

{ Ask a running Recaster (any copy, same user) to quit cleanly before files are replaced. }
procedure QuitRunningApp();
var
  RC: Integer;
  Exe: String;
begin
  Exe := ExpandConstant('{app}\{#AppExe}');
  if FileExists(Exe) then
    Exec(Exe, '--quit', '', SW_HIDE, ewWaitUntilTerminated, RC);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  QuitRunningApp();
  Result := '';
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  V: String;
begin
  if CurStep = ssPostInstall then
  begin
    { Task unticked on this run: remove a Run value that points at this install (leave other copies alone). }
    if (not WizardIsTaskSelected('autostart')) and RegQueryStringValue(HKCU, RunKey, '{#AppName}', V) and IsOurs(V) then
      RegDeleteValue(HKCU, RunKey, '{#AppName}');
  end;
end;

{ Fallback cleanup in case the app could not run --cleanup: right-click verbs + Run value that point here. }
procedure RemoveLeftoverRegistry();
var
  Exts: TArrayOfString;
  I: Integer;
  K, Icon, V: String;
begin
  if RegGetSubkeyNames(HKCU, SfaKey, Exts) then
    for I := 0 to GetArrayLength(Exts) - 1 do
    begin
      K := SfaKey + '\' + Exts[I] + '\shell\{#AppName}';
      if RegQueryStringValue(HKCU, K, 'Icon', Icon) and IsOurs(Icon) then
        RegDeleteKeyIncludingSubkeys(HKCU, K);
    end;
  if RegQueryStringValue(HKCU, RunKey, '{#AppName}', V) and IsOurs(V) then
    RegDeleteValue(HKCU, RunKey, '{#AppName}');
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Data: String;
begin
  if CurUninstallStep = usUninstall then
    RemoveLeftoverRegistry();
  if CurUninstallStep = usPostUninstall then
  begin
    Data := ExpandConstant('{localappdata}\{#AppName}');
    if DirExists(Data) then
      if SuppressibleMsgBox('Also delete your Recaster settings and log?' + #13#10 + #13#10 + Data + #13#10 + #13#10 +
                            'Choose No to keep them for a future install.', mbConfirmation, MB_YESNO, IDNO) = IDYES then
        DelTree(Data, True, True, True);
  end;
end;
