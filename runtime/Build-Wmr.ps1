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
$loaderDll = Join-Path $root 'MelonLoader/net6/MelonLoader.dll'
if (-not (Test-Path -LiteralPath $loaderDll -PathType Leaf)) {
    Write-Warning "[WMR BUILD] The game loader is missing. This is expected after a reversible MelonLoader smoke restore, but it can also mean a partial installation."
    Write-Host "[WMR BUILD] Read-only diagnosis: pwsh -NoProfile -File .\runtime\Test-WmrBootstrap.ps1 -GameDir <game>"
    Fail "MELONLOADER_NOT_DEPLOYED_IN_DATA_CENTER"
}
foreach ($path in @(
    (Join-Path $root 'Data Center.exe'),
    (Join-Path $root 'MelonLoader/net6/MelonLoader.dll'),
    (Join-Path $root 'MelonLoader/net6/Il2CppInterop.Runtime.dll'),
    (Join-Path $root 'MelonLoader/Il2CppAssemblies/Il2Cppmscorlib.dll'),
    (Join-Path $root 'MelonLoader/Il2CppAssemblies/UnityEngine.CoreModule.dll'),
    (Join-Path $root 'MelonLoader/Il2CppAssemblies/UnityEngine.IMGUIModule.dll')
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
if (Get-Process -Name 'Data Center' -ErrorAction SilentlyContinue) {
    Fail "GAME_IS_RUNNING_CLOSE_IT_FOR_CONSISTENT_REFERENCES"
}
Write-Host "[WMR] Building dedicated .NET 6 host, SDK, static legacy inspector, author example (NO INSTALL)"
$inspector = Join-Path $PSScriptRoot 'Wmr.LegacyInspector/Wmr.LegacyInspector.csproj'
$example = Join-Path $PSScriptRoot 'examples/HelloWorld/HelloMod.csproj'
foreach ($app in @($inspector, $example)) {
    & dotnet build $app -c Release --nologo -v minimal
    if ($LASTEXITCODE -ne 0) { Fail "WMR_INSPECTOR_OR_EXAMPLE_BUILD_FAILED" }
}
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
$inspected = Join-Path $PSScriptRoot 'Wmr.LegacyInspector/bin/Release/net6.0/Wmr.LegacyInspector.dll'
$sample = Join-Path $PSScriptRoot 'examples/HelloWorld/bin/Release/net6.0/HelloMod.dll'
foreach ($file in @($inspected, $sample)) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
        Fail ("BUILD_OUTPUT_MISSING: " + [IO.Path]::GetFileName($file))
    }
    Write-Host "[OK] $([IO.Path]::GetFileName($file))"
}
Write-Host "[SAFE] Build only; no DLL installed, injected, staged or executed in Data Center."
