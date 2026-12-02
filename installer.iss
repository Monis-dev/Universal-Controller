[Setup]
AppName=Universal Controller
AppVersion=0.1.0-alpha
AppPublisher=Mohammad Monis Ahmed
AppPublisherURL=https://github.com/Monis-dev/Universal-Controller
DefaultDirName={autopf}\Universal Controller
DefaultGroupName=Universal Controller
OutputDir=dist_installer
OutputBaseFilename=UniversalController-Setup-v0.1.0-alpha
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=lowest

[Files]
Source: "dist\UniversalController\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Universal Controller"; Filename: "{app}\UniversalController.exe"
Name: "{autodesktop}\Universal Controller"; Filename: "{app}\UniversalController.exe"

[Run]
Filename: "{app}\UniversalController.exe"; Description: "Launch Universal Controller"; Flags: nowait postinstall skipifsilent
