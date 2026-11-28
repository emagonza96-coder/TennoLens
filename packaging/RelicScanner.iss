; Script de Inno Setup para generar RelicScanner-Setup-Beta.exe
[Setup]
AppName=RelicScanner (Beta)
AppVersion=0.1.0-beta
AppPublisher=RelicScanner
DefaultDirName={autopf}\RelicScanner
DefaultGroupName=RelicScanner
OutputDir=..\dist
OutputBaseFilename=RelicScanner-Setup-Beta
SetupIconFile=..\assets\relicscanner.ico
UninstallDisplayIcon={app}\RelicScanner.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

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
