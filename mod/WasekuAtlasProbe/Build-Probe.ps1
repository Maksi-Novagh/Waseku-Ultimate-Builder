<#
  Build (and optionally install) the first read-only MelonLoader probe.
  Does NOT rebuild MelonLoader, Cpp2IL, or Unity assemblies.
  Installs only inside an active, rollback-protected live-loader smoke session.
#>
[CmdletBinding()]
param(
    [ValidateSet('Build', 'Install')]
    [string]$Mode = 'Build',

    [Parameter(Mandatory = $true)]
    [string]$GameDir
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Fail([string]$Reason) {
    Write-Error "[WASEKU PROBE] $Reason" -ErrorAction Continue
    exit 2
}

try {
    $root = (Resolve-Path -LiteralPath $GameDir -ErrorAction Stop).ProviderPath
} catch {
    Fail "GAME_DIRECTORY_NOT_FOUND"
}

$exe = Join-Path $root 'Data Center.exe'
$melon = Join-Path $root 'MelonLoader/net6/MelonLoader.dll'
$interop = Join-Path $root 'MelonLoader/net6/Il2CppInterop.Runtime.dll'
$unity = Join-Path $root 'MelonLoader/Il2CppAssemblies/UnityEngine.CoreModule.dll'
$corlib = Join-Path $root 'MelonLoader/Il2CppAssemblies/Il2Cppmscorlib.dll'
$project = Join-Path $PSScriptRoot 'WasekuAtlasProbe.csproj'
foreach ($file in @($exe, $melon, $interop, $corlib, $unity, $project)) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
        Fail ("REQUIRED_LOCAL_FILE_MISSING: " + [IO.Path]::GetFileName($file))
    }
}
if ($null -eq (Get-Command dotnet -ErrorAction SilentlyContinue)) {
    Fail "DOTNET_SDK_NOT_FOUND"
}
if (Get-Process -Name 'Data Center' -ErrorAction SilentlyContinue) {
    Fail "GAME_IS_RUNNING_CLOSE_IT_BEFORE_INSTALL_OR_BUILD"
}

Write-Host "[BUILD] Compiling WasekuAtlasProbe 0.3.2 against local MelonLoader + Unity assemblies"
& dotnet build $project -c Release --nologo "-p:GameDir=$root" -v minimal
if ($LASTEXITCODE -ne 0) {
    Fail "PROBE_DOTNET_BUILD_FAILED"
}

$built = Join-Path $PSScriptRoot 'bin/Release/net6.0/WasekuAtlasProbe.dll'
if (-not (Test-Path -LiteralPath $built -PathType Leaf)) {
    Fail "COMPILED_PROBE_DLL_MISSING"
}
$hash = (Get-FileHash -LiteralPath $built -Algorithm SHA256).Hash.ToLowerInvariant()
Write-Host "[OK] WasekuAtlasProbe.dll compiled. SHA256=$hash"

if ($Mode -eq 'Install') {
    # The previously successful MelonLoader smoke test created this reversible
    # installation. We NEVER create a new live installation by accident.
    $backup = Join-Path $root '.waseku-live-loader-backup'
    $statePath = Join-Path $backup 'state.json'
    if (-not (Test-Path -LiteralPath $statePath -PathType Leaf)) {
        Fail "NO_ACTIVE_REVERSIBLE_LOADER_SESSION"
    }
    try {
        $state = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
    } catch {
        Fail "INVALID_LOADER_SESSION_JOURNAL"
    }
    if ($state.schema -ne 1 -or $state.phase -ne 'installed') {
        Fail "LOADER_SESSION_NOT_INSTALLED"
    }
    $modsDir = Join-Path $root 'Mods'
    if (-not (Test-Path -LiteralPath $modsDir -PathType Container)) {
        Fail "MELONLOADER_MODS_DIRECTORY_MISSING"
    }
    foreach ($entry in @($backup, $modsDir)) {
        $attrs = [IO.File]::GetAttributes($entry)
        if (($attrs -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            Fail "REPARSE_POINT_REFUSED"
        }
    }

    $destination = Join-Path $modsDir 'WasekuAtlasProbe.dll'
    if (Test-Path -LiteralPath $destination) {
        $attrs = [IO.File]::GetAttributes($destination)
        if (($attrs -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            Fail "EXISTING_PROBE_DLL_SYMLINK_REFUSED"
        }
        if (-not (Test-Path -LiteralPath $destination -PathType Leaf)) {
            Fail "EXISTING_PROBE_NOT_A_FILE"
        }
    }
    $tmp = Join-Path $modsDir 'WasekuAtlasProbe.dll.tmp'
    if (Test-Path -LiteralPath $tmp) {
        Fail "PREVIOUS_TEMP_INSTALL_PENDING"
    }
    Copy-Item -LiteralPath $built -Destination $tmp
    try {
        # Rename after copy, while the game is closed.
        Move-Item -LiteralPath $tmp -Destination $destination -Force
    } catch {
        Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
        Fail "PROBE_INSTALL_FAILED"
    }

    $installedHash = (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($installedHash -ne $hash) {
        Fail "PROBE_INSTALLED_HASH_MISMATCH"
    }
    Write-Host "[OK] Probe installed into existing temporary Mods/ folder."
    Write-Host "[NEXT] Launch Data Center from Steam, load your normal world, then run probe_session.py request."
} else {
    Write-Host "[SAFE] Build only; no DLL copied into Data Center."
}
