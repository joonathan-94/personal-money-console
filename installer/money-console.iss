; Installer for Windows, compiled by scripts/build_windows.py.
; Never change AppId: Windows uses it to recognize the versions already installed.
#ifndef AppVersion
  #error Define AppVersion, for example: ISCC /DAppVersion=0.3.0
#endif
#define AppName "Personal Money Console"
#define AppUrl "https://github.com/joonathan-94/personal-money-console"

[Setup]
AppId={{93450585-5B39-4B72-B657-360D770E3A7A}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Jonathan Castro
AppPublisherURL={#AppUrl}
AppSupportURL={#AppUrl}
VersionInfoVersion={#AppVersion}
; Only for the current Windows user, so no administrator permission is needed.
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#AppName}
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
CloseApplications=yes
RestartApplications=no
SetupIconFile=..\src\money_console\presentation\assets\icon.ico
UninstallDisplayIcon={app}\{#AppName}.exe
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
OutputDir=..\dist
OutputBaseFilename=money-console-{#AppVersion}-setup

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear un acceso directo en el escritorio"

[InstallDelete]
; Libraries of the previous version that the new one may not have.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\{#AppName}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppName}.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppName}.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppName}.exe"; WorkingDir: "{app}"; Description: "Abrir {#AppName}"; Flags: postinstall nowait skipifsilent

[Code]
const
  DownloadUrl = 'https://www.postgresql.org/download/windows/';

function HasPostgreSQL: Boolean;
var
  Names: TArrayOfString;
begin
  Result := RegGetSubkeyNames(HKLM64, 'SOFTWARE\PostgreSQL\Installations', Names)
    and (GetArrayLength(Names) > 0);
end;

procedure OpenDownload(Sender: TObject);
var
  Code: Integer;
begin
  ShellExec('open', DownloadUrl, '', '', SW_SHOWNORMAL, ewNoWait, Code);
end;

procedure InitializeWizard;
var
  Page: TWizardPage;
  Text: TNewStaticText;
  Button: TNewButton;
begin
  if HasPostgreSQL then
    exit;
  Page := CreateCustomPage(wpWelcome, 'Falta PostgreSQL',
    'Es el programa que guarda tus datos en este equipo.');
  Text := TNewStaticText.Create(Page);
  Text.Parent := Page.Surface;
  Text.AutoSize := False;
  Text.WordWrap := True;
  Text.SetBounds(0, 0, Page.SurfaceWidth, ScaleY(120));
  Text.Caption := 'No se encontró PostgreSQL en este equipo. Es gratuito y necesario para usar '
    + '{#AppName}.' + #13#10#13#10
    + '1. Descárgalo e instálalo con las opciones que trae marcadas.' + #13#10
    + '2. Anota la contraseña que elijas: la aplicación te la pedirá una vez para crear tu '
    + 'base de datos.' + #13#10#13#10
    + 'Puedes continuar ahora e instalarlo después. Si ya lo tienes en otra ubicación, ignora este aviso.';
  Button := TNewButton.Create(Page);
  Button.Parent := Page.Surface;
  Button.Caption := 'Descargar PostgreSQL';
  Button.SetBounds(0, ScaleY(130), ScaleX(170), ScaleY(28));
  Button.OnClick := @OpenDownload;
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if (Step = usPostUninstall) and not UninstallSilent then
    MsgBox('Tus datos no se borraron.' + #13#10#13#10
      + 'Tus finanzas siguen en PostgreSQL. La configuración y los respaldos automáticos '
      + 'están en:' + #13#10 + ExpandConstant('{localappdata}\money_console'),
      mbInformation, MB_OK);
end;
