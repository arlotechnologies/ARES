; ARES installer (Inno Setup 6). Built by installer/build.py; do not compile by hand.
; A small setup file: it installs ARES for the current user (no administrator rights),
; then downloads Python and the speech parts once, during installation.

#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif
#ifndef Stage
  #error Stage is not defined. Run installer/build.py.
#endif

[Setup]
AppId={{168B3777-8403-43C0-8669-0611A71D50C4}
AppName=ARES
AppVersion={#AppVersion}
AppVerName=ARES {#AppVersion}
AppPublisher=ARES contributors
DefaultDirName={localappdata}\Programs\ARES
DisableDirPage=auto
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=ARES-Setup-{#AppVersion}
SetupIconFile=ares.ico
UninstallDisplayIcon={app}\ares.ico
UninstallDisplayName=ARES
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=no
SetupLogging=yes
; Inno's RedirectionGuard blocks folder links (junctions) for every program Setup starts, and uv's
; Python and ARES's own runtime rely on them. The guard protects installers that run as administrator;
; this one runs with the user's own rights only, so there is nothing for it to protect.
RedirectionGuard=no

[Messages]
FinishedLabel=ARES is installed. When it opens, it will check this laptop and help you pick its intelligence and voice. That part downloads 1 to 4 GB once, so it takes a few minutes on most connections.

[Tasks]
Name: "startmenu"; Description: "Add ARES to the Start menu"
Name: "desktopicon"; Description: "Create a desktop shortcut"
Name: "startup"; Description: "Start ARES when I sign in, so it is always listening for ""ARES"""

[Files]
; GTCRN model from the sherpa-onnx speech-enhancement-models release.
Source: "gtcrn_simple.onnx"; DestDir: "{localappdata}\ARES\voices"; Flags: ignoreversion
Source: "{#Stage}\app\*"; DestDir: "{app}\app"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#Stage}\tools\uv.exe"; DestDir: "{app}\tools"; Flags: ignoreversion
Source: "requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "ares.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\ARES"; Filename: "{app}\runtime\Scripts\pythonw.exe"; Parameters: "-m ares.desktop"; WorkingDir: "{app}\app"; IconFilename: "{app}\ares.ico"; Comment: "Voice assistant for this laptop"; Tasks: startmenu
Name: "{autodesktop}\ARES"; Filename: "{app}\runtime\Scripts\pythonw.exe"; Parameters: "-m ares.desktop"; WorkingDir: "{app}\app"; IconFilename: "{app}\ares.ico"; Tasks: desktopicon
Name: "{userstartup}\ARES"; Filename: "{app}\runtime\Scripts\pythonw.exe"; Parameters: "-m ares.desktop --background"; WorkingDir: "{app}\app"; IconFilename: "{app}\ares.ico"; Tasks: startup

[Run]
Filename: "{app}\runtime\Scripts\pythonw.exe"; Parameters: "-m ares.desktop"; WorkingDir: "{app}\app"; Description: "Open ARES now"; Flags: postinstall nowait skipifsilent; Check: RuntimeReady

[UninstallRun]
Filename: "{app}\runtime\Scripts\python.exe"; Parameters: "-m ares.desktop --quit"; WorkingDir: "{app}\app"; Flags: runhidden; RunOnceId: "QuitAres"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\app"
Type: files; Name: "{app}\install.log"

[Code]
var
  RuntimeOk: Boolean;

function RuntimeReady: Boolean;
begin
  Result := RuntimeOk;
end;

{ Runs a command with its output in install.log. Returns True when it exits with code 0. }
function RunLogged(const Exe, Args, Status: String): Boolean;
var
  Code: Integer;
  Line: String;
begin
  WizardForm.StatusLabel.Caption := Status;
  WizardForm.ProgressGauge.Style := npbstMarquee;
  Line := '/C ""' + Exe + '" ' + Args + ' >> "' + ExpandConstant('{app}\install.log') + '" 2>&1"';
  Result := Exec(ExpandConstant('{cmd}'), Line, ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0);
  Log(Format('%s -> %d', [Args, Code]));
end;

{ A running ARES keeps its files open, so stop it before files are replaced. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
  Py: String;
begin
  Result := '';
  Py := ExpandConstant('{app}\runtime\Scripts\python.exe');
  if FileExists(Py) then
    Exec(Py, '-m ares.desktop --quit', ExpandConstant('{app}\app'), SW_HIDE, ewWaitUntilTerminated, Code);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Uv, Py: String;
begin
  if CurStep <> ssPostInstall then exit;
  Uv := ExpandConstant('{app}\tools\uv.exe');
  Py := ExpandConstant('{app}\runtime\Scripts\python.exe');
  RuntimeOk :=
    RunLogged(Uv, 'venv --python 3.12 --managed-python --allow-existing "' + ExpandConstant('{app}\runtime') + '"',
              'Setting up Python for ARES (one time, about 30 MB)...') and
    RunLogged(Uv, 'pip install --python "' + Py + '" -r "' + ExpandConstant('{app}\requirements.txt') + '"',
              'Downloading the listening and speaking parts (about 250 MB)...');
  WizardForm.ProgressGauge.Style := npbstNormal;
  if not RuntimeOk then
    SuppressibleMsgBox('ARES was copied, but its Python parts could not be downloaded. Check your internet ' +
      'connection and run this installer again. Details are in ' + ExpandConstant('{app}\install.log') + '.',
      mbError, MB_OK, IDOK);
end;
