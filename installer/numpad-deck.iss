; Inno Setup script. Built by build.ps1 after PyInstaller.
#define AppVersion "0.0.1"

[Setup]
AppId={{66585D36-144E-49D6-A892-44A8412CCB6F}
AppName=Numpad Deck
AppVersion={#AppVersion}
AppPublisher=Numpad Deck contributors
DefaultDirName={autopf}\Numpad Deck
DefaultGroupName=Numpad Deck
OutputBaseFilename=NumpadDeck-Setup-{#AppVersion}
SetupIconFile=..\numpad_deck\web\numpad.ico
UninstallDisplayIcon={app}\NumpadDeck.exe
LicenseFile=..\LICENSE
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
ArchitecturesAllowed=x64compatible
PrivilegesRequired=admin
WizardStyle=modern

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"

[CustomMessages]
en.Autostart=Start Numpad Deck with Windows
de.Autostart=Numpad Deck mit Windows starten
en.DriverNote=Installing the Interception keyboard driver (needs a restart)...
de.DriverNote=Installiere den Interception-Tastaturtreiber (Neustart nötig)...

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "autostart"; Description: "{cm:Autostart}"

[Files]
Source: "..\dist\NumpadDeck\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\build\vendor\install-interception.exe"; DestDir: "{app}\driver"; Flags: ignoreversion
Source: "..\build\vendor\Interception-LICENSE.txt"; DestDir: "{app}\driver"; Flags: ignoreversion
Source: "..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Numpad Deck"; Filename: "{app}\NumpadDeck.exe"
Name: "{group}\{cm:UninstallProgram,Numpad Deck}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Numpad Deck"; Filename: "{app}\NumpadDeck.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\driver\install-interception.exe"; Parameters: "/install"; StatusMsg: "{cm:DriverNote}"; \
  Flags: runhidden waituntilterminated; Check: DriverMissing
; The app writes its own autostart entry; run it as the signed-in user so it lands in their registry.
Filename: "{app}\NumpadDeck.exe"; Parameters: "--autostart"; Flags: runasoriginaluser waituntilterminated; Tasks: autostart
Filename: "{app}\NumpadDeck.exe"; Description: "{cm:LaunchProgram,Numpad Deck}"; Flags: nowait postinstall skipifsilent runasoriginaluser; Check: not DriverWasInstalled

[UninstallRun]
Filename: "{app}\NumpadDeck.exe"; Parameters: "--no-autostart"; Flags: runhidden waituntilterminated; RunOnceId: "RemoveAutostart"

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
var
  DriverInstalledNow: Boolean;

function DriverMissing: Boolean;
begin
  Result := not FileExists(ExpandConstant('{sys}\drivers\keyboard.sys'));
  if Result then DriverInstalledNow := True;
end;

function DriverWasInstalled: Boolean;
begin
  Result := DriverInstalledNow;
end;

function NeedRestart: Boolean;
begin
  Result := DriverInstalledNow;
end;
