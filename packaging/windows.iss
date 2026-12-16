; Compiled with Inno Setup 6.3+ on the matching Windows runner.
[Setup]
AppId=io.dockshelf.Dockshelf
AppName=DockShelf
AppVersion={#Version}
VersionInfoVersion={#Version}.0
DefaultDirName={localappdata}\Programs\DockShelf
DefaultGroupName=DockShelf
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
ArchitecturesAllowed={#Arch}
ArchitecturesInstallIn64BitMode={#Arch}
OutputDir={#Output}
OutputBaseFilename={#Installer}
UninstallDisplayIcon={app}\DockShelf.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#AppFiles}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\DockShelf"; Filename: "{app}\DockShelf.exe"
Name: "{userdesktop}\DockShelf"; Filename: "{app}\DockShelf.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\DockShelf.exe"; Description: "Start DockShelf"; Flags: nowait postinstall skipifsilent
