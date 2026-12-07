<# Build the WUB MelonLoader integration probe OFFLINE.
   No Data Center executable, DLL, proxy, saves or Steam files are modified.
   The probe references only the MelonLoader.dll from the pinned local build.
#>
[CmdletBinding()]
param(
    [string]$LoaderNet6 = (Join-Path $env:LOCALAPPDATA 'WasekuMelonLoaderCompat\stage\MelonLoader\net6')
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
function Fail([string]$reason) {
    Write-Error "[WUB PROBE BUILD] $reason" -ErrorAction Continue
    exit 2
}
if (-not (Get-Command dotnet -ErrorAction SilentlyContinue)) {
    Fail 'DOTNET_SDK_MISSING'
}
try { $references = (Resolve-Path -LiteralPath $LoaderNet6 -ErrorAction Stop).ProviderPath }
catch { Fail 'MELONLOADER_REFERENCE_FOLDER_NOT_FOUND' }
$melon = Join-Path $references 'MelonLoader.dll'
if (-not (Test-Path -LiteralPath $melon -PathType Leaf)) {
    Fail 'MELONLOADER_REFERENCE_MISSING'
}
if ((Get-Item -LiteralPath $melon).Attributes -band [IO.FileAttributes]::ReparsePoint) {
    Fail 'MELONLOADER_REFERENCE_REPARSE_POINT'
}
$project = Join-Path $PSScriptRoot 'Wub.IntegrationProbe/Wub.IntegrationProbe.csproj'
Write-Host "[WUB PROBE] Building .NET 6 MelonLoader callback probe (NO INSTALL)"
& dotnet build $project -c Release --nologo -v minimal "-p:MelonLoaderNet6=$references"
if ($LASTEXITCODE -ne 0) { Fail 'PROBE_BUILD_FAILED' }
$binary = Join-Path $PSScriptRoot 'Wub.IntegrationProbe/bin/Release/net6.0/Wub.IntegrationProbe.dll'
if (-not (Test-Path -LiteralPath $binary -PathType Leaf)) { Fail 'PROBE_DLL_MISSING' }
Write-Host "[PASS] Probe DLL: $binary"
Write-Host "[SHA256] $((Get-FileHash -LiteralPath $binary -Algorithm SHA256).Hash.ToLowerInvariant())"
Write-Host "[REFERENCE SHA256] $((Get-FileHash -LiteralPath $melon -Algorithm SHA256).Hash.ToLowerInvariant())"
Write-Host "[SAFE] Probe has not run. No game files or saves changed."
Write-Host "[NEXT] Run Test-WubGameProbe.ps1 -Mode Status before considering a guarded, reversible test installation."
