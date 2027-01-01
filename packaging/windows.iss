[Setup]
AppId={{6B0C7E2A-5D0B-4E0B-9C3E-7A1F2D9B4C51}
AppName=PrivateFlow
AppVersion={#AppVersion}
AppPublisher=xilya0x
DefaultDirName={autopf}\PrivateFlow
PrivilegesRequired=lowest
OutputDir=..\out
OutputBaseFilename=PrivateFlow-{#AppVersion}-windows-{#Arch}-setup
Compression=lzma2
SolidCompression=yes
#if Arch == "arm64"
ArchitecturesAllowed=arm64
ArchitecturesInstallIn64BitMode=arm64
#else
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
#endif
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\PrivateFlow.exe

[Files]
Source: "..\dist\PrivateFlow\*"; DestDir: "{app}"; Flags: recursesubdirs

[Icons]
Name: "{autoprograms}\PrivateFlow"; Filename: "{app}\PrivateFlow.exe"
Name: "{autodesktop}\PrivateFlow"; Filename: "{app}\PrivateFlow.exe"

[Run]
Filename: "{app}\PrivateFlow.exe"; Description: "Open PrivateFlow"; Flags: nowait postinstall skipifsilent
