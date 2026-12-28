# Installs, opens, updates and uninstalls the application, and fails if anything is wrong.
#
#   powershell -File scripts/check_installer.ps1 -Installer dist/money-console-X.Y.Z-setup.exe `
#       -DatabaseUrl postgresql+psycopg://user:password@localhost:5432/database
#
# The database must exist with its migrations applied. The settings go to a temporary folder.
param(
    [Parameter(Mandatory)][string]$Installer,
    [Parameter(Mandatory)][string]$DatabaseUrl
)
$ErrorActionPreference = 'Stop'

$Name = 'Personal Money Console'
$Setup = (Resolve-Path $Installer).Path
$Script = Join-Path $PSScriptRoot '..\installer\money-console.iss'
$AppId = [regex]::Match((Get-Content $Script -Raw), 'AppId=\{(\{[0-9A-F-]+\})').Groups[1].Value
$Key = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\${AppId}_is1"
$Folder = Join-Path $env:LOCALAPPDATA "Programs\$Name"
$Exe = Join-Path $Folder "$Name.exe"
$StartMenu = Join-Path ([Environment]::GetFolderPath('Programs')) "$Name.lnk"
$Desktop = Join-Path ([Environment]::GetFolderPath('Desktop')) "$Name.lnk"
$Data = Join-Path ([IO.Path]::GetTempPath()) "money-console-check-$PID"

function Assert([bool]$Condition, [string]$Message) {
    if (-not $Condition) { throw "FAILED: $Message" }
    Write-Host "ok  $Message"
}

function Wait-Until([scriptblock]$Condition, [int]$Seconds) {
    $limit = (Get-Date).AddSeconds($Seconds)
    while (-not (& $Condition)) {
        if ((Get-Date) -gt $limit) { return $false }
        Start-Sleep -Milliseconds 200
    }
    return $true
}

function Install([string]$Step) {
    $arguments = '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/TASKS=desktopicon'
    $process = Start-Process $Setup $arguments -PassThru -Wait
    Assert ($process.ExitCode -eq 0) "$Step finishes without errors"
}

function Open-Application([string]$Url, [string]$Title) {
    $start = New-Object Diagnostics.ProcessStartInfo $Exe
    $start.UseShellExecute = $false
    $start.WorkingDirectory = $Folder
    foreach ($variable in @($start.EnvironmentVariables.Keys)) {
        if ($variable -like 'MONEY_CONSOLE*' -or $variable -like 'QT_*') {
            $start.EnvironmentVariables.Remove($variable)
        }
    }
    $start.EnvironmentVariables['WIN_PD_OVERRIDE_LOCAL_APPDATA'] = $Data
    if ($Url) { $start.EnvironmentVariables['MONEY_CONSOLE_DATABASE_URL'] = $Url }
    $process = [Diagnostics.Process]::Start($start)
    $script:Opened += $process
    $isOpen = Wait-Until { $process.Refresh(); $process.MainWindowTitle -like $Title } 60
    Assert $isOpen "the window '$Title' opens"
    return $process
}

if ((Test-Path $Key) -or (Test-Path $Folder)) {
    throw "$Name is already installed here. This check would uninstall it."
}
$Opened = @()
New-Item -ItemType Directory $Data | Out-Null
try {
    Install 'the first installation'
    Assert (Test-Path $Exe) 'the program is in its folder'
    Assert (Test-Path $StartMenu) 'there is a shortcut in the start menu'
    Assert (Test-Path $Desktop) 'there is a shortcut on the desktop'
    Assert ((Get-ItemProperty $Key).DisplayName -like "$Name*") 'Windows lists the program'

    $process = Open-Application '' 'Configuraci*PostgreSQL'
    [void]$process.CloseMainWindow()
    Assert ($process.WaitForExit(15000)) 'it closes'

    # The database has no users yet, so the program asks to create the administrator.
    $SignIn = 'Crear el administrador*'
    $process = Open-Application $DatabaseUrl $SignIn
    $old = Join-Path $Folder '_internal\from_an_old_version.txt'
    Set-Content $old 'x'
    Install 'the update while the program is open'
    Assert ($process.WaitForExit(15000)) 'the update closed the program'
    Assert ((Test-Path $Exe) -and -not (Test-Path $old)) 'the update replaced the old files'
    $process = Open-Application $DatabaseUrl $SignIn
    [void]$process.CloseMainWindow()
    Assert ($process.WaitForExit(15000)) 'it closes'

    $settings = Join-Path $Data 'money_console\config.toml'
    Assert (Test-Path $settings) 'the settings are out of the program folder'
    Start-Process (Join-Path $Folder 'unins000.exe') '/VERYSILENT', '/SUPPRESSMSGBOXES' -Wait
    Assert (Wait-Until { -not (Test-Path $Folder) } 30) 'uninstalling deletes the program'
    Assert (-not ((Test-Path $StartMenu) -or (Test-Path $Desktop))) 'and its shortcuts'
    Assert (-not (Test-Path $Key)) 'and its entry in Windows'
    Assert (Test-Path $settings) 'but not the settings'
    $log = Get-ChildItem $Data -Recurse -Filter app.log
    Assert ($null -ne $log) 'there is a log'
    Assert ($null -eq ($log | Select-String ' ERROR ')) 'and it has no errors'
}
finally {
    foreach ($process in $Opened) { if (-not $process.HasExited) { $process.Kill() } }
    Get-ChildItem $Data -Recurse -Filter app.log | Get-Content -Encoding UTF8 -Tail 20
    Remove-Item $Data -Recurse -Force
}
