#define AppName "Scan Studio"
#define AppVersion "0.1.0"
#define AppPublisher "Ivan Vorontsov"
#define AppExeName "Scan Studio.exe"

[Setup]
AppId={{A4F55B22-9C92-4E35-9B8A-5D610FF0E4C2}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL=https://github.com/ivanivorontsov-sudo/scan
AppSupportURL=https://github.com/ivanivorontsov-sudo/scan/issues
DefaultDirName={autopf}\Scan Studio
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=..\output
OutputBaseFilename=ScanStudio-Setup-{#AppVersion}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\resources\scanstudio.ico
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
PrivilegesRequired=admin
UninstallDisplayName={#AppName}
LicenseFile=..\LICENSE
Uninstallable=yes

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Создать ярлык на рабочем столе"; GroupDescription: "Дополнительные задачи:"; Flags: unchecked

[Files]
Source: "..\dist\Scan Studio\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\vendor\tesseract\*"; DestDir: "{app}\tesseract"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\vendor\ghostscript\*"; DestDir: "{app}\ghostscript"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\vendor\paddlex_cache\*"; DestDir: "{app}\paddlex_cache"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\LICENSE"; DestDir: "{app}\licenses"; Flags: ignoreversion
Source: "..\resources\scanstudio.svg"; DestDir: "{app}\resources"; Flags: ignoreversion
Source: "..\THIRD_PARTY_NOTICES.txt"; DestDir: "{app}\licenses"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "Запустить Scan Studio"; Flags: postinstall nowait skipifsilent
