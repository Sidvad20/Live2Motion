; Inno Setup script for the Windows installer.
;
; Installs the same folder that the portable ZIP contains, so the app is
; unpacked once at install time instead of on every launch like the single-file
; PyInstaller build. Installs for the current user, without administrator rights.
;
; Build: ISCC /DAppVersion=v1.5.4 /DSourceDir=<dist\Live2Motion> /DOutputDir=<release> packaging\Live2Motion.iss
#ifndef AppVersion
  #error Pass /DAppVersion=<release version>
#endif
#ifndef SourceDir
  #define SourceDir "..\dist\Live2Motion"
#endif
#ifndef OutputDir
  #define OutputDir "..\release"
#endif

[Setup]
; Never change AppId: it is how an upgrade finds the installed copy.
AppId={{5D0C9B0E-6C0B-4B57-9C3A-2B6E1F7A4D15}
AppName=Live2Motion
AppVersion={#AppVersion}
AppVerName=Live2Motion {#AppVersion}
AppPublisher=Live2Motion
AppPublisherURL=https://github.com/Sidvad20/Live2Motion
PrivilegesRequired=lowest
DefaultDirName={autopf}\Live2Motion
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=Live2Motion
UninstallDisplayIcon={app}\Live2Motion.exe
OutputDir={#OutputDir}
OutputBaseFilename=Live2Motion-Windows-x64-{#AppVersion}-Setup

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[InstallDelete]
; Library file names change between versions, so clear the old ones on upgrade.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Live2Motion"; Filename: "{app}\Live2Motion.exe"
Name: "{autodesktop}\Live2Motion"; Filename: "{app}\Live2Motion.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Live2Motion.exe"; Description: "{cm:LaunchProgram,Live2Motion}"; Flags: nowait postinstall skipifsilent
