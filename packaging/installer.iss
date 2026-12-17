; Inno Setup script for the QuantAnalyst Windows installer.
;   iscc /DAppVersion=0.1.0 packaging\installer.iss
; Installs for the current user only (no admin rights needed) into
; %LOCALAPPDATA%\Programs\QuantAnalyst.

#define AppName "QuantAnalyst"
#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{B6E1A3D4-2C7F-4E19-8A5B-5D3F0C9E7A21}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Rana Redoan
AppPublisherURL=https://github.com/RanaRedoan
AppSupportURL=https://github.com/RanaRedoan/QuantAnalyst
AppUpdatesURL=https://github.com/RanaRedoan/QuantAnalyst/releases/latest
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
OutputDir=..\Output
OutputBaseFilename=QuantAnalyst-Setup-{#AppVersion}
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\QuantAnalyst.exe
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
ChangesAssociations=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\QuantAnalyst\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Registry]
; double-clicking a .qap project opens it in QuantAnalyst (per user, no admin rights needed)
Root: HKCU; Subkey: "Software\Classes\.qap"; ValueType: string; ValueName: ""; ValueData: "QuantAnalyst.Project"; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\Classes\QuantAnalyst.Project"; ValueType: string; ValueName: ""; ValueData: "QuantAnalyst project"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\QuantAnalyst.Project\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\QuantAnalyst.exe,0"
Root: HKCU; Subkey: "Software\Classes\QuantAnalyst.Project\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\QuantAnalyst.exe"" ""%1"""

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\QuantAnalyst.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\QuantAnalyst.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\QuantAnalyst.exe"; Description: "Open {#AppName} now"; Flags: nowait postinstall skipifsilent
; an update started from inside the app runs silently: open the new version when it is done
Filename: "{app}\QuantAnalyst.exe"; Flags: nowait; Check: WizardSilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
