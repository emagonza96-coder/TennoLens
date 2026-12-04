; Script de Inno Setup para generar TennoLens-Setup-Beta.exe
[Setup]
AppId={{A7C4E912-8B31-4D5A-9E20-6F1A4B8C3D90}
AppName=TennoLens (Beta)
AppVersion=0.4.2-beta
AppPublisher=emagonza96-coder
AppPublisherURL=https://github.com/emagonza96-coder/TennoLens
AppSupportURL=https://github.com/emagonza96-coder/TennoLens/issues
AppUpdatesURL=https://github.com/emagonza96-coder/TennoLens/releases
VersionInfoCompany=emagonza96-coder
VersionInfoProductName=TennoLens
VersionInfoVersion=0.4.2.0
DefaultDirName={autopf}\TennoLens
DefaultGroupName=TennoLens
OutputDir=..\dist
OutputBaseFilename=TennoLens-Setup-Beta
SetupIconFile=..\assets\relicscanner.ico
Uninstallable=yes
UninstallDisplayName=TennoLens (Beta)
UninstallDisplayIcon={app}\TennoLens.exe
CloseApplications=force
CloseApplicationsFilter=*.exe
RestartApplications=yes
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
Source: "..\dist\TennoLens\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\TennoLens"; Filename: "{app}\TennoLens.exe"
Name: "{group}\Desinstalar TennoLens"; Filename: "{uninstallexe}"
Name: "{autodesktop}\TennoLens"; Filename: "{app}\TennoLens.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\TennoLens.exe"; Description: "Abrir TennoLens"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\cache"
Type: filesandordirs; Name: "{app}\captures"
Type: files; Name: "{app}\config.json"
Type: files; Name: "{app}\*.log"
