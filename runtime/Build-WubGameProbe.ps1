<# Build the WUB MelonLoader integration probe OFFLINE.
   No Data Center executable, DLL, proxy, saves or Steam files are modified.
   The probe references only the MelonLoader.dll from the pinned local build.
#>
[CmdletBinding()]
param(
    [string]$LoaderNet6 = (Join-Path $env:LOCALAPPDATA 'WasekuMelonLoaderCompat\stage\MelonLoader\net6'),
    [switch]$UseOfficialReference,
    [string]$OfficialArchivePath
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
if ($OfficialArchivePath -and -not $UseOfficialReference) {
    Fail 'OFFICIAL_ARCHIVE_PATH_REQUIRES_USE_OFFICIAL_REFERENCE'
}
if ($UseOfficialReference) {
    Write-Host "[WUB PROBE] Using official v0.7.3 compile-only MelonLoader API."
    try {
        $getRef = Join-Path $PSScriptRoot 'Get-WubMelonReference.ps1'
        if ($OfficialArchivePath) {
            $raw = & $getRef -ArchivePath $OfficialArchivePath
        } else {
            $raw = & $getRef
        }
        $refInfo = ($raw -join [Environment]::NewLine) | ConvertFrom-Json -ErrorAction Stop
        if ($refInfo.schema -ne 'wub.melon-reference.v1' -or
            $refInfo.mode -ne 'compile_only' -or
            $refInfo.official_version -ne '0.7.3' -or
            -not (Test-Path -LiteralPath $refInfo.reference_dll -PathType Leaf)) {
            throw 'UNTRUSTED_OFFICIAL_REFERENCE_OUTPUT'
        }
        $LoaderNet6 = [IO.Path]::GetDirectoryName(
            [IO.Path]::GetFullPath([string]$refInfo.reference_dll))
    } catch {
        Write-Warning ("[WUB PROBE] Official reference failed: " +
            $_.Exception.GetType().Name + " / " + $_.Exception.Message)
        Fail 'OFFICIAL_REFERENCE_UNAVAILABLE_SEE_WUB_REF_ERROR_PHASE'
    }
}
try { $references = (Resolve-Path -LiteralPath $LoaderNet6 -ErrorAction Stop).ProviderPath }
catch {
    Write-Host "[WUB PROBE] Local patched MelonLoader stage not found."
    Write-Host "[WUB PROBE] For compilation only, rerun with -UseOfficialReference."
    Fail 'MELONLOADER_REFERENCE_FOLDER_NOT_FOUND'
}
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
if ($UseOfficialReference) {
    Write-Host "[NOTE] This is an upstream API reference for compiling the probe ONLY."
    Write-Host "[NOTE] It does not recreate the Unity 6 patched loader or authorize probe installation."
}

Write-Host "[SAFE] Probe has not run. No game files or saves changed."
Write-Host "[NEXT] Run Test-WubGameProbe.ps1 -Mode Status before considering a guarded, reversible test installation."
