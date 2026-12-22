; FileFlow installer (Inno Setup 6). This is a template: build_installer.py fills in the
; placeholder values and writes build\installer\FileFlow.generated.iss (Windows line endings),
; so the Inno Setup preprocessor has nothing to evaluate.
; Installs for the current user (no admin prompt) into %LOCALAPPDATA%\Programs\FileFlow.

[Setup]
AppId={{6C1F8E0B-4A55-4E57-9C3B-2F0F1F10F2A0}
AppName=FileFlow
AppVersion=@@APPVERSION@@
AppVerName=FileFlow @@APPVERSION@@
AppPublisher=FileFlow
DefaultDirName={localappdata}\Programs\FileFlow
DefaultGroupName=FileFlow
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=@@OUTPUTDIR@@
OutputBaseFilename=FileFlow-Setup-@@APPVERSION@@
SetupIconFile=@@ICONFILE@@
UninstallDisplayIcon={app}\FileFlow.exe
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
WizardStyle=modern
DiskSpanning=no
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "@@SOURCEDIR@@\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "@@WEBVIEW2SETUP@@"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: NeedsWebView2

[Icons]
Name: "{autoprograms}\FileFlow"; Filename: "{app}\FileFlow.exe"
Name: "{autodesktop}\FileFlow"; Filename: "{app}\FileFlow.exe"; Tasks: desktopicon

[Run]
Filename: "{tmp}\MicrosoftEdgeWebview2Setup.exe"; Parameters: "/silent /install"; StatusMsg: "Installing Microsoft Edge WebView2 (needed to show FileFlow)..."; Check: NeedsWebView2; Flags: waituntilterminated
Filename: "{app}\FileFlow.exe"; Description: "{cm:LaunchProgram,FileFlow}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Python bytecode the semantic component writes while running.
Type: filesandordirs; Name: "{app}\components\semantic\__pycache__"

[Code]
const
  WebView2Key = 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  WebView2KeyUser = 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function HasVersion(Root: Integer; Key: String): Boolean;
var
  Version: String;
begin
  Result := RegQueryStringValue(Root, Key, 'pv', Version) and (Version <> '') and (Version <> '0.0.0.0');
end;

function NeedsWebView2(): Boolean;
begin
  Result := not (HasVersion(HKLM, WebView2Key) or HasVersion(HKCU, WebView2KeyUser)
    or HasVersion(HKLM, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}'));
end;
