<# Standalone WUB portable fresh-settings smoke. Windows + PowerShell 7.
   Does NOT create Windows users, change Steam, install a runtime or
   launch Data Center. A temporary LOCALAPPDATA/APPDATA isolates the
   WUB settings and startup trace for the child process only.

   A temp settings directory on a machine that has Steam installed
   does NOT simulate a different Windows account or absent game.
   -RequireGameAbsent is for a real fresh account/second PC.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$ArtifactPath,
    [ValidateRange(3,30)][int]$ObserveSeconds = 10,
    [switch]$RequireGameAbsent,
    [switch]$WaitForClose
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
function Fail([string]$reason) { throw "[WUB FIRST RUN] $reason" }
if ($env:OS -ne 'Windows_NT') { Fail 'WINDOWS_REQUIRED' }
$check = Join-Path $PSScriptRoot 'Test-WubPortable.ps1'
if (-not (Test-Path -LiteralPath $check -PathType Leaf)) {
    Fail 'STANDALONE_PORTABLE_AUDITOR_REQUIRED_NEXT_TO_THIS_SCRIPT'
}
$root = (Resolve-Path -LiteralPath $ArtifactPath -ErrorAction Stop).ProviderPath
if (-not (Test-Path -LiteralPath $root -PathType Container)) {
    Fail 'EXTRACTED_PORTABLE_ROOT_REQUIRED'
}
if (((Get-Item -LiteralPath $root -Force).Attributes -band
        [IO.FileAttributes]::ReparsePoint) -ne 0) {
    Fail 'PORTABLE_ROOT_LINK_REFUSED'
}

# Require the already-reviewed standalone ZIP/files/CLI audit to PASS.
# Redirect Write-Host/information stream so errors can be diagnosed.
$audit = @(& pwsh -NoProfile -File $check -ArtifactPath $root 6>&1 2>&1)
if ($LASTEXITCODE -ne 0 -or
    -not (($audit | Out-String).Contains('[PASS] Portable CLI starts'))) {
    Fail ('PORTABLE_AUDIT_FAILED: ' + ($audit | Out-String))
}
Write-Host '[PASS] Extracted portable checksum and CLI baseline verified.'

$cli = Join-Path $root 'App/wmr-native.exe'
$exe = Join-Path $root 'App/WUB.exe'
if (-not (Test-Path -LiteralPath $cli -PathType Leaf) -or
    -not (Test-Path -LiteralPath $exe -PathType Leaf)) {
    Fail 'PORTABLE_EXECUTABLE_MISSING'
}

$existing = @(Get-Process -Name 'WUB','WMR-Studio' -ErrorAction SilentlyContinue)
if ($existing.Count -gt 0) {
    Fail 'CLOSE_EXISTING_WUB_WINDOWS_BEFORE_FIRST_RUN_TEST'
}
$actual = @(& $cli discover 2>&1)
if ($LASTEXITCODE -ne 0) { Fail 'READ_ONLY_GAME_DISCOVERY_FAILED' }
try { $discovery = ($actual -join [Environment]::NewLine) |
    ConvertFrom-Json -ErrorAction Stop }
catch { Fail 'DISCOVERY_JSON_INVALID' }
if ($discovery.schema -ne 'wub.game-discovery.v1' -or
    $discovery.game_files_modified -ne $false -or
    $null -eq $discovery.found) {
    Fail 'DISCOVERY_SCHEMA_OR_SAFETY_INVALID'
}
Write-Host ("[WUB FIRST RUN] Game discovered in current Windows profile: {0}" -f
    [bool]$discovery.found)
if ($RequireGameAbsent -and $discovery.found -eq $true) {
    Fail 'GAME_PRESENT_THIS_IS_NOT_A_GAME_ABSENT_PROFILE'
}

$rootTemp = Join-Path ([IO.Path]::GetTempPath()) (
    'WUB-FirstRun-' + [guid]::NewGuid().ToString('N'))
$local = Join-Path $rootTemp 'LocalAppData'
$roaming = Join-Path $rootTemp 'RoamingAppData'
$proc = $null
$launched = $false
try {
    New-Item -ItemType Directory -Force -Path $local, $roaming | Out-Null
    $settings = Join-Path $local 'WMR/Studio/settings.json'
    if (Test-Path -LiteralPath $settings) {
        Fail 'SANDBOX_SETTINGS_NOT_EMPTY'
    }

    # Also exercise a truly empty *synthetic* Steam library with the native
    # discovery API. This does not change the Windows registry or Steam.
    $emptySteam = Join-Path $rootTemp 'EmptySteam'
    New-Item -ItemType Directory -Path $emptySteam | Out-Null
    $emptyReply = @(& $cli discover --steam-root $emptySteam 2>&1)
    if ($LASTEXITCODE -ne 0) { Fail 'EMPTY_STEAM_DISCOVERY_FAILED' }
    try {
        $empty = ($emptyReply -join [Environment]::NewLine) |
            ConvertFrom-Json -ErrorAction Stop
    } catch { Fail 'EMPTY_STEAM_DISCOVERY_JSON_INVALID' }
    if ($empty.schema -ne 'wub.game-discovery.v1' -or
        $empty.found -ne $false -or
        $empty.game_files_modified -ne $false) {
        Fail 'EMPTY_STEAM_DISCOVERY_WRONG_RESULT'
    }
    Write-Host '[PASS] Native discovery handles an empty synthetic Steam library.'

    # Set environment variables only for the Start-Process operation;
    # Windows copies them into the child WUB process at launch.
    $oldLocal = $env:LOCALAPPDATA
    $oldRoaming = $env:APPDATA
    try {
        $env:LOCALAPPDATA = $local
        $env:APPDATA = $roaming
        $proc = Start-Process -FilePath $exe -WorkingDirectory (
            [IO.Path]::GetDirectoryName($exe)) -PassThru
        $launched = $true
    } finally {
        $env:LOCALAPPDATA = $oldLocal
        $env:APPDATA = $oldRoaming
    }

    Start-Sleep -Seconds $ObserveSeconds
    $proc.Refresh()
    if ($proc.HasExited) { Fail 'FRESH_SETTINGS_GUI_EXITED_EARLY' }
    if (-not $proc.Responding -or $proc.MainWindowHandle -eq 0 -or
        -not $proc.MainWindowTitle.StartsWith('WUB')) {
        Fail 'FRESH_SETTINGS_GUI_NOT_RESPONSIVE'
    }
    Write-Host ("[PASS] Fresh-settings WUB.exe responsive. PID={0}, Title={1}" -f
        $proc.Id, $proc.MainWindowTitle)

    $startup = Join-Path $local 'WMR/Studio/startup.log'
    if (-not (Test-Path -LiteralPath $startup -PathType Leaf)) {
        Fail 'SANDBOX_STARTUP_TRACE_MISSING'
    }
    $trace = Get-Content -LiteralPath $startup -Raw -Encoding utf8
    if (-not $trace.Contains("pid=$($proc.Id) StudioApp.window-activated")) {
        Fail 'SANDBOX_WINDOW_ACTIVATION_MISSING'
    }
    Write-Host '[PASS] Startup trace written only to the sandboxed WUB settings folder.'
    if ($discovery.found) {
        Write-Host '[NOTE] Steam game was detected via the actual Windows profile. This does NOT verify no-game onboarding.'
    } else {
        Write-Host '[NOTE] Game not detected. Inspect the Welcome/Configure Data Center card manually.'
    }
    Write-Host '[NOTE] Inspect Settings and Connexion au jeu visually, then close WUB normally.'
    if ($WaitForClose) {
        Write-Host '[WUB FIRST RUN] Waiting for YOU to close the WUB window normally; sandbox will then be deleted.'
        $proc.WaitForExit()
        $proc.Refresh()
        if ($proc.ExitCode -ne 0) { Fail 'FRESH_SETTINGS_GUI_NONZERO_EXIT' }
        Write-Host '[PASS] First-run WUB window closed normally; sandbox cleanup enabled.'
    } else {
        Write-Host "[NOTE] Temporary first-run data retained while GUI may be running: $rootTemp"
        Write-Host '[NOTE] Use -WaitForClose on future runs for automatic cleanup after you close the GUI.'
    }
    Write-Host '[SAFE] No game launch, mod install, license update or edit to original WUB settings.'
} finally {
    # Never delete a temporary LOCALAPPDATA tree while a live child GUI
    # may still be using it. Clean failed/early-exit fixtures automatically.
    if (-not $launched -or ($null -ne $proc -and $proc.HasExited)) {
        if (Test-Path -LiteralPath $rootTemp) {
            Remove-Item -LiteralPath $rootTemp -Recurse -Force
        }
    }
}
