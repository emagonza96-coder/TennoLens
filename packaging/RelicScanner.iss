; Script de Inno Setup para generar RelicScanner-Setup-Beta.exe
[Setup]
AppId={{9F3B2E1A-4C7D-4A8E-B512-3D6E8F9A1C2B}
AppName=RelicScanner (Beta)
AppVersion=0.3.0-beta
AppPublisher=RelicScanner
DefaultDirName={autopf}\RelicScanner
DefaultGroupName=RelicScanner
OutputDir=..\dist
OutputBaseFilename=RelicScanner-Setup-Beta
SetupIconFile=..\assets\relicscanner.ico
Uninstallable=yes
UninstallDisplayName=RelicScanner (Beta)
UninstallDisplayIcon={app}\RelicScanner.exe
CloseApplications=yes
CloseApplicationsFilter=*.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear acceso directo en el Escritorio"; GroupDescription: "Iconos adicionales:"

[Files]
Source: "..\dist\RelicScanner\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\RelicScanner"; Filename: "{app}\RelicScanner.exe"
Name: "{group}\Desinstalar RelicScanner"; Filename: "{uninstallexe}"
Name: "{autodesktop}\RelicScanner"; Filename: "{app}\RelicScanner.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\RelicScanner.exe"; Description: "Abrir RelicScanner"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\cache"
Type: filesandordirs; Name: "{app}\captures"
Type: files; Name: "{app}\config.json"
Type: files; Name: "{app}\*.log"
