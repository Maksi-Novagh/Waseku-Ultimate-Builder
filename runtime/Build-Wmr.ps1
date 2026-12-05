<# Read-only build of the WMR managed host for the existing verified loader.
   Does NOT install DLLs, patch Steam, open the game or run a mod.
#>
[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$GameDir)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
function Fail([string]$reason) {
    Write-Error "[WMR BUILD] $reason" -ErrorAction Continue
    exit 2
}

try { $root = (Resolve-Path -LiteralPath $GameDir -ErrorAction Stop).ProviderPath }
catch { Fail "GAME_DIR_NOT_FOUND" }
foreach ($path in @(
    (Join-Path $root 'Data Center.exe'),
    (Join-Path $root 'MelonLoader/net6/MelonLoader.dll')
)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        Fail ("REQUIRED_FILE_MISSING: " + [IO.Path]::GetFileName($path))
    }
}
if (-not (Get-Command dotnet -ErrorAction SilentlyContinue)) {
    Fail "DOTNET_SDK_NOT_FOUND"
}
$proj = Join-Path $PSScriptRoot 'Wmr.Host/Wmr.Host.csproj'
if (-not (Test-Path -LiteralPath $proj -PathType Leaf)) {
    Fail "HOST_PROJECT_MISSING"
}
Write-Host "[WMR] Building dedicated .NET 6 host and SDK (NO INSTALL)"
& dotnet build $proj -c Release --nologo "-p:GameDir=$root" -v minimal
if ($LASTEXITCODE -ne 0) { Fail "WMR_BUILD_FAILED" }

$bin = Join-Path $PSScriptRoot 'Wmr.Host/bin/Release/net6.0'
foreach ($name in @('Wmr.Host.dll', 'Wmr.SDK.dll')) {
    $file = Join-Path $bin $name
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
        Fail ("BUILD_OUTPUT_MISSING: " + $name)
    }
    $sha = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant()
    Write-Host "[OK] $name SHA256=$sha"
}
Write-Host "[SAFE] Nothing has been installed into Data Center. Runtime requires separate opt-in testing."
