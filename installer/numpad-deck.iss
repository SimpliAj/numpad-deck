; Inno Setup script. Built by build.ps1 after PyInstaller.
#define AppVersion "0.0.2"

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
  Flags: runhidden waituntilterminated; Check: DriverMissing; AfterInstall: DropMouseFilter
; Moves the driver from all keyboards to the deck device only (also when updating from 0.0.1).
Filename: "{app}\NumpadDeck.exe"; Parameters: "--setup-filter"; Flags: runhidden waituntilterminated
; The app writes its own autostart entry; run it as the signed-in user so it lands in their registry.
Filename: "{app}\NumpadDeck.exe"; Parameters: "--autostart"; Flags: runasoriginaluser waituntilterminated; Tasks: autostart
Filename: "{app}\NumpadDeck.exe"; Description: "{cm:LaunchProgram,Numpad Deck}"; Flags: nowait postinstall skipifsilent runasoriginaluser; Check: not DriverWasInstalled
; Updates from inside the app run silently; start the app again afterwards.
Filename: "{app}\NumpadDeck.exe"; Flags: nowait runasoriginaluser; Check: WizardSilent and not DriverWasInstalled

[UninstallRun]
Filename: "{app}\NumpadDeck.exe"; Parameters: "--unbind"; Flags: runhidden waituntilterminated; RunOnceId: "RemoveFilter"
Filename: "{app}\NumpadDeck.exe"; Parameters: "--no-autostart"; Flags: runhidden waituntilterminated; RunOnceId: "RemoveAutostart"

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
const
  KeyboardClass = 'SYSTEM\CurrentControlSet\Control\Class\{4d36e96b-e325-11ce-bfc1-08002be10318}';
  MouseClass = 'SYSTEM\CurrentControlSet\Control\Class\{4d36e96f-e325-11ce-bfc1-08002be10318}';
  MouseService = 'SYSTEM\CurrentControlSet\Services\mouse';

var
  DriverInstalledNow, MouseFilterRemoved, KeyboardClassFiltered: Boolean;

{ install-interception also adds a mouse filter. The app only needs the keyboard one,
  and the mouse filter makes mice stop working after reconnects until a restart. }
procedure DropMouseFilter;
var
  Filters, Item, Kept: String;
  P: Integer;
  Found: Boolean;
begin
  if not RegQueryMultiStringValue(HKLM, MouseClass, 'UpperFilters', Filters) then Exit;
  Kept := '';
  Found := False;
  Filters := Filters + #0;
  while Filters <> '' do
  begin
    P := Pos(#0, Filters);
    Item := Copy(Filters, 1, P - 1);
    Delete(Filters, 1, P);
    if CompareText(Item, 'mouse') = 0 then
      Found := True
    else if Item <> '' then
    begin
      if Kept <> '' then Kept := Kept + #0;
      Kept := Kept + Item;
    end;
  end;
  if Found then
  begin
    RegWriteMultiStringValue(HKLM, MouseClass, 'UpperFilters', Kept);
    MouseFilterRemoved := True;
  end;
  if RegKeyExists(HKLM, MouseService) then
    RegWriteDWordValue(HKLM, MouseService, 'Start', 4);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Filters: String;
begin
  { Up to 0.0.1 the driver filtered every keyboard; it stays loaded for them until a restart. }
  if (CurStep = ssInstall) and RegQueryMultiStringValue(HKLM, KeyboardClass, 'UpperFilters', Filters) then
    KeyboardClassFiltered := Pos(#0 + 'keyboard' + #0, #0 + Lowercase(Filters) + #0) > 0;
  if CurStep = ssPostInstall then DropMouseFilter;
end;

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
  Result := DriverInstalledNow or MouseFilterRemoved or KeyboardClassFiltered;
end;
