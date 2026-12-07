<# Build the WMR Host's actual mod lifecycle and local bridge without
   requiring an installed game or generated Unity/IL2CPP interop assemblies.
   The optional Unity IMGUI overlay is excluded from this compile-only mode.
   No DLL is copied into Data Center; this does NOT prove in-game loading.
#>
[CmdletBinding()]
param(
    [string]$LoaderNet6,
    [switch]$UseOfficialReference,
    [string]$OfficialArchivePath
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
function Fail([string]$why) { throw "[WUB HOST BUILD] $why" }

if (-not (Get-Command dotnet -ErrorAction SilentlyContinue)) {
    Fail 'DOTNET_SDK_NOT_FOUND'
}
if ($OfficialArchivePath -and -not $UseOfficialReference) {
    Fail 'OFFICIAL_ARCHIVE_PATH_REQUIRES_USE_OFFICIAL_REFERENCE'
}
if ($UseOfficialReference) {
    $referenceTool = Join-Path $PSScriptRoot 'Get-WubMelonReference.ps1'
    if ($OfficialArchivePath) {
        $raw = & $referenceTool -ArchivePath $OfficialArchivePath
    } else {
        $raw = & $referenceTool
    }
    # This invokes a PowerShell script, not a native executable.
    # $LASTEXITCODE may be undefined under StrictMode on a successful run.
    # Validate the helper's success state and its structured JSON response.
    if (-not $?) { Fail 'OFFICIAL_REFERENCE_FETCH_FAILED_SEE_HELPER_DIAGNOSTICS' }
    if (-not $raw) { Fail 'OFFICIAL_REFERENCE_EMPTY_RESPONSE' }
    try { $refInfo = ($raw -join [Environment]::NewLine) | ConvertFrom-Json -ErrorAction Stop }
    catch { Fail ('OFFICIAL_REFERENCE_OUTPUT_INVALID: ' + $_.Exception.Message) }
    if ($refInfo.schema -ne 'wub.melon-reference.v1' -or
        $refInfo.mode -ne 'compile_only' -or
        $refInfo.official_version -ne '0.7.3' -or
        $refInfo.game_files_modified -ne $false -or
        -not $refInfo.reference_dll -or
        -not (Test-Path -LiteralPath ([string]$refInfo.reference_dll) -PathType Leaf)) {
        Fail 'OFFICIAL_REFERENCE_NOT_VERIFIED'
    }
    $LoaderNet6 = [IO.Path]::GetDirectoryName(
        [IO.Path]::GetFullPath([string]$refInfo.reference_dll))
}
if (-not $LoaderNet6) {
    $LoaderNet6 = Join-Path $env:LOCALAPPDATA 'WUB\References\MelonLoader-v0.7.3'
}
try { $references = (Resolve-Path -LiteralPath $LoaderNet6 -ErrorAction Stop).ProviderPath }
catch { Fail 'MELONLOADER_REFERENCE_FOLDER_NOT_FOUND_USE_OFFICIAL_REFERENCE' }
$api = Join-Path $references 'MelonLoader.dll'
if (-not (Test-Path -LiteralPath $api -PathType Leaf)) {
    Fail 'MELONLOADER_REFERENCE_DLL_MISSING'
}
if ((Get-Item -LiteralPath $api).Attributes -band [IO.FileAttributes]::ReparsePoint) {
    Fail 'MELONLOADER_REFERENCE_REPARSE_POINT'
}
$project = Join-Path $PSScriptRoot 'Wmr.Host/Wmr.Host.csproj'
Write-Host "[WUB HOST] Compiling managed Host + SDK without Unity IMGUI (NO GAME ACCESS)"
& dotnet build $project -c Release --nologo -v minimal '-p:WubHeadlessHost=true' "-p:LoaderNet6=$references"
if ($LASTEXITCODE -ne 0) { Fail 'MINIMAL_HOST_COMPILATION_FAILED' }
$hostBin = Join-Path $PSScriptRoot 'Wmr.Host/bin/headless/Release/net6.0/Wmr.Host.dll'
if (-not (Test-Path -LiteralPath $hostBin -PathType Leaf)) {
    Fail 'MINIMAL_HOST_BINARY_MISSING'
}
if ((Get-Item -LiteralPath $hostBin).Length -lt 1024) {
    Fail 'MINIMAL_HOST_BINARY_TOO_SMALL'
}

# Release gate: run a managed contract test against the ACTUAL StudioBridge.cs.
# It compiles against test-only inert MelonLoader stubs and writes exclusively
# to a disposable TEMP fixture. No game process, mod, or loader is started.
$contractProject = Join-Path $PSScriptRoot '../tests/WmrBridgeContract/WmrBridgeContract.csproj'
if (-not (Test-Path -LiteralPath $contractProject -PathType Leaf)) {
    Fail 'STUDIO_BRIDGE_CONTRACT_PROJECT_MISSING'
}
Write-Host "[WUB HOST] Testing production Studio bridge protocol with isolated .NET stubs"
& dotnet run --project $contractProject --configuration Release --no-launch-profile
if ($LASTEXITCODE -ne 0) { Fail 'STUDIO_BRIDGE_CONTRACT_TESTS_FAILED' }

# Emit a hash-bound, compile-only receipt. A separate clean-game installer
# may only use this lightweight Host when the ACTUAL patched MelonLoader
# managed DLL has the exact same SHA-256 as our compilation reference.
# Copy SDK into the same private build output; never copy any API reference
# or compiled files into Data Center from this build script.
$sdkBin = Join-Path $PSScriptRoot 'Wmr.SDK/bin/Release/net6.0/Wmr.SDK.dll'
if (-not (Test-Path -LiteralPath $sdkBin -PathType Leaf)) {
    Fail 'MINIMAL_HOST_SDK_BINARY_MISSING'
}
$binDir = [IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($hostBin))
$bundledSdk = Join-Path $binDir 'Wmr.SDK.dll'
Copy-Item -LiteralPath $sdkBin -Destination $bundledSdk -Force -ErrorAction Stop
$receipt = [ordered]@{
    schema = 'wmr.headless-smoke-build.v1'
    mode = 'headless-smoke'
    target_framework = 'net6.0'
    gui_included = $false
    in_game_callbacks_verified = $false
    melonloader_reference_sha256 = (Get-FileHash -LiteralPath $api -Algorithm SHA256).Hash.ToLowerInvariant()
    host_sha256 = (Get-FileHash -LiteralPath $hostBin -Algorithm SHA256).Hash.ToLowerInvariant()
    sdk_sha256 = (Get-FileHash -LiteralPath $bundledSdk -Algorithm SHA256).Hash.ToLowerInvariant()
}
$receiptPath = Join-Path $binDir 'wmr.headless-smoke-build.json'
$receipt | ConvertTo-Json -Depth 3 |
    Set-Content -LiteralPath $receiptPath -Encoding utf8 -NoNewline -ErrorAction Stop
Write-Host "[PASS] Build-only smoke receipt: $receiptPath"
Write-Host "[NOTE] This does not authorize or install the Host; an exact game loader match is required."

Write-Host "[PASS] Host core DLL: $hostBin"
Write-Host "[SHA256] $((Get-FileHash -LiteralPath $hostBin -Algorithm SHA256).Hash.ToLowerInvariant())"
Write-Host "[REFERENCE SHA256] $((Get-FileHash -LiteralPath $api -Algorithm SHA256).Hash.ToLowerInvariant())"
Write-Host "[IMPORTANT] Build-only validation: no IL2CPP/game callback or full in-game IMGUI tested."
Write-Host "[SAFE] No Data Center executable, loader, mods, config or saves modified."
