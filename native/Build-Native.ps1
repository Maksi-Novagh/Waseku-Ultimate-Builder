<# WMR native C++20 and WinUI3 local build. Never modifies Data Center.
   Mode Core builds/tests the portable engine; Mode Studio restores pinned
   Microsoft Windows App SDK packages and compiles the WinUI 3 front-end.
   Requires VS 2026 C++, CMake, Git and winapp CLI for Studio.
#>
[CmdletBinding()]
param(
    [ValidateSet('Core','Studio')]
    [string]$Mode = 'Studio',
    [ValidateSet('x64','arm64')]
    [string]$Arch = 'x64',
    [switch]$SkipTests
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
function Fail([string]$reason) {
    Write-Error "[WMR NATIVE] $reason" -ErrorAction Continue
    exit 2
}
$root = $PSScriptRoot
$guiRoot = Join-Path $root 'Wmr.Studio'
$out = Join-Path $root ("out\" + $Arch)
if (-not (Get-Command cmake -ErrorAction SilentlyContinue)) {
    Fail "CMAKE_NOT_FOUND: install CMake and Visual Studio C++ tools"
}
if ($Mode -eq 'Studio') {
    if (-not (Get-Command winapp -ErrorAction SilentlyContinue)) {
        Fail "WINAPP_CLI_MISSING: winget install --id Microsoft.WinAppCLI --exact --source winget"
    }
    Push-Location $guiRoot
    try {
        Write-Host "[WMR NATIVE] Restoring pinned WinAppSDK 2.7.0 headers and libraries"
        & winapp restore
        if ($LASTEXITCODE -ne 0) { Fail 'WINAPP_RESTORE_FAILED' }
    } finally { Pop-Location }
}
$withGui = if ($Mode -eq 'Studio') { 'ON' } else { 'OFF' }
$cmakeFlags = @(
    '-S', $root, '-B', $out,
    '-G', 'Visual Studio 18 2026',
    '-A', $Arch,
    '-DWMR_BUILD_TESTS=ON',
    "-DWMR_BUILD_GUI=$withGui"
)
Write-Host "[WMR NATIVE] Configuring C++20 core and $Mode on $Arch"
& cmake @cmakeFlags
if ($LASTEXITCODE -ne 0) { Fail 'CMAKE_CONFIGURE_FAILED' }

& cmake --build $out --config Release --parallel 4
if ($LASTEXITCODE -ne 0) { Fail 'NATIVE_BUILD_FAILED' }

if (-not $SkipTests) {
    & ctest --test-dir $out -C Release --output-on-failure
    if ($LASTEXITCODE -ne 0) { Fail 'NATIVE_TESTS_FAILED' }
}
$cli = Join-Path $out 'Release/wmr-native.exe'
if (-not (Test-Path -LiteralPath $cli -PathType Leaf)) {
    Fail 'NATIVE_CLI_MISSING_AFTER_BUILD'
}
Write-Host "[OK] Native C++ CLI: $cli"
if ($Mode -eq 'Studio') {
    $gui = Join-Path $out 'Wmr.Studio/Release/WMR-Studio.exe'
    if (-not (Test-Path -LiteralPath $gui -PathType Leaf)) {
        Fail 'WINUI_STUDIO_MISSING_AFTER_BUILD'
    }
    Write-Host "[OK] WMR Studio WinUI 3: $gui"
}
Write-Host "[SAFE] No Data Center executable, save, MelonLoader or mod DLL was changed."
