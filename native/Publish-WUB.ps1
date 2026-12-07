<# 
WUB public preview packager, for Windows x64 maintainers.
Creates a hash-inventoried portable ZIP without modifying Data Center.
This is NOT a MelonLoader installer, code-signing tool or proof of game integration.
#>
[CmdletBinding()]
param(
    [ValidatePattern('^[0-9]+\.[0-9]+\.[0-9]+-preview\.[0-9]+$')]
    [string]$Version = '0.1.0-preview.1',
    [string]$OutputDirectory = (Join-Path $PSScriptRoot 'dist')
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Fail([string]$Reason) {
    throw "[WUB PUBLISH] $Reason"
}

if ($env:OS -ne 'Windows_NT') { Fail 'WINDOWS_X64_REQUIRED' }
$repository = (Resolve-Path (Join-Path $PSScriptRoot '..')).ProviderPath
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Fail 'GIT_REQUIRED_TO_RECORD_REPRODUCIBLE_COMMIT'
}
Push-Location $repository
try {
    $commit = (& git rev-parse HEAD).Trim()
    if ($LASTEXITCODE -ne 0 -or $commit -notmatch '^[a-f0-9]{40}$') {
        Fail 'REPOSITORY_COMMIT_UNAVAILABLE'
    }
    $dirty = @(& git status --porcelain --untracked-files=no)
    if ($LASTEXITCODE -ne 0 -or $dirty.Count -gt 0) {
        Fail 'TRACKED_FILES_MODIFIED_COMMIT_CHANGES_FIRST'
    }
} finally {
    Pop-Location
}

# No skip-build option for public artifacts: the package's commit must match
# the source that was just compiled and tested.
& (Join-Path $PSScriptRoot 'Build-Native.ps1') -Mode Studio -Arch x64
if ($LASTEXITCODE -ne 0) { Fail 'WINDOWS_NATIVE_BUILD_OR_CTEST_FAILED' }

$build = Join-Path $PSScriptRoot 'out/x64'
$studio = Join-Path $build 'Wmr.Studio/Release'
$appExe = Join-Path $studio 'WMR-Studio.exe'
$cli = Join-Path $build 'Release/wmr-native.exe'
foreach ($file in @($appExe, $cli)) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
        Fail ('REQUIRED_RELEASE_BINARY_MISSING: ' + [IO.Path]::GetFileName($file))
    }
}
if (-not (Get-Command ctest -ErrorAction SilentlyContinue)) {
    Fail 'CTEST_REQUIRED_TO_VERIFY_RELEASE'
}
& ctest --test-dir $build -C Release --output-on-failure
if ($LASTEXITCODE -ne 0) { Fail 'CTEST_FAILED_REFUSE_TO_PACKAGE' }

# CLI process is a read-only offline version check, never a game launch.
$versionReply = & $cli version
if ($LASTEXITCODE -ne 0) { Fail 'CLI_VERSION_SMOKE_FAILED' }
try { $info = ($versionReply -join [Environment]::NewLine) | ConvertFrom-Json }
catch { Fail 'CLI_VERSION_JSON_INVALID' }
if ($info.python_required -ne $false -or $info.language -ne 'C++20' -or
    $info.steam_app_id -ne '4170200') {
    Fail 'CLI_VERSION_EXPECTATIONS_NOT_MET'
}

$dlls = @(Get-ChildItem -LiteralPath $studio -Filter '*.dll' -File)
if ($dlls.Count -eq 0) { Fail 'APP_LOCAL_DEPENDENCY_FILES_MISSING' }
$forbidden = @('winmm.dll', 'winhttp.dll', 'version.dll',
               'OnlineFix64.dll', 'MelonLoader.dll', 'GameAssembly.dll',
               'UnityPlayer.dll', 'steam_api64.dll')
foreach ($dll in $dlls) {
    if ($dll.Name -in $forbidden) {
        Fail ('GAME_OR_THIRD_PARTY_LOADER_DLL_IN_BUILD_FOLDER: ' + $dll.Name)
    }
    if (($dll.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
        Fail ('UNSAFE_DLL_LINK: ' + $dll.Name)
    }
}
$destination = [IO.Path]::GetFullPath($OutputDirectory)
if (-not (Test-Path -LiteralPath $destination)) {
    New-Item -ItemType Directory -Path $destination | Out-Null
}
if ((Get-Item -LiteralPath $destination).Attributes -band
    [IO.FileAttributes]::ReparsePoint) {
    Fail 'UNSAFE_OUTPUT_FOLDER_LINK'
}

$package = "WUB-$Version-win-x64"
$zip = Join-Path $destination "$package.zip"
if (Test-Path -LiteralPath $zip) { Fail 'PACKAGE_ALREADY_EXISTS_NO_OVERWRITE' }
$temp = Join-Path ([IO.Path]::GetTempPath()) ('WUB-Publish-' + [guid]::NewGuid().ToString('N'))
$root = Join-Path $temp $package
$app = Join-Path $root 'App'
New-Item -ItemType Directory -Path $app -Force | Out-Null
try {
    # Keep internal build filenames unchanged; public entry point is WUB.exe.
    Copy-Item -LiteralPath $appExe -Destination (Join-Path $app 'WUB.exe')
    Copy-Item -LiteralPath $cli -Destination (Join-Path $app 'wmr-native.exe')
    foreach ($dll in $dlls) {
        Copy-Item -LiteralPath $dll.FullName -Destination (Join-Path $app $dll.Name)
    }

    $readme = @"
WUB $Version - Windows x64 portable preview

START:
1. Install the Microsoft Visual C++ 2015-2022 Redistributable (x64):
   https://aka.ms/vs/17/release/vc_redist.x64.exe
2. Install the Windows App SDK runtime compatible with the 2.7.0 build:
   https://learn.microsoft.com/windows/apps/windows-app-sdk/downloads
3. Extract the entire archive, keeping all App/*.dll files with App/WUB.exe.
4. Double-click App/WUB.exe.
5. On first run, WUB searches local Steam libraries for Data Center.
   If absent, open Settings and select the game folder manually.

CURRENT PREVIEW FEATURES: Windows UI, local mod file inventory, diagnostics,
profiles, explicit WMR approvals, safe-mode toggles and offline tooling.
NOT VERIFIED: independent installation of MelonLoader, loading a Melon mod
or plugin through WUB, Workshop subscriptions and WMR Host in-game integration.
The 3D map renderer, trainer, player tracking and desktop shop are NOT in this
preview. This preview NEVER installs a game loader automatically.

Do not alter winmm.dll, winhttp.dll, dlllist.txt or any game's licence files.
An existing third-party proxy may block WMR installation until legitimate
compatibility is established. Never work around the installer conflict gate.

This is an UNOFFICIAL community application, not endorsed by Waseku or Valve.
This portable preview is not code-signed. Windows may show a SmartScreen
warning. Do not ignore security warnings from untrusted downloads.
WUB itself does not request Administrator rights. Prerequisite installers may.
No Python or Visual Studio is needed to run App/WUB.exe.
Game paths and settings are stored under the local Windows user's profile.

Troubleshooting:
  %LOCALAPPDATA%\WMR\Studio\startup.log
  App\wmr-native.exe version
  App\wmr-native.exe discover
Download releases only from the project's original official GitHub repo.
"@
    Set-Content -LiteralPath (Join-Path $root 'README-FIRST.txt') -Value $readme -Encoding utf8

    $manifest = [ordered]@{
        schema = 'wub.portable-preview.v1'
        version = $Version
        platform = 'windows-x64'
        commit = $commit
        product = 'WUB Companion'
        frontend = 'C++20 / WinUI 3'
        windows_app_sdk = '2.7.0'
        native_tests_passed = $true
        game_mod_loader_validated = $false
        in_game_host_validated = $false
        python_runtime_required = $false
        installer_modifies_game = $false
        distribution = 'portable-preview-not-signed'
    }
    $manifest | ConvertTo-Json -Depth 4 |
        Set-Content -LiteralPath (Join-Path $root 'manifest.json') -Encoding utf8

    $hashLines = @(
        Get-ChildItem -LiteralPath $root -File -Recurse | Sort-Object FullName |
        ForEach-Object {
            $relative = $_.FullName.Substring($root.Length + 1).Replace('\', '/')
            $hash = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
            "$hash  $relative"
        }
    )
    if ($hashLines.Count -lt 4) { Fail 'PACKAGED_FILES_INCOMPLETE' }
    $hashLines | Set-Content -LiteralPath (Join-Path $root 'SHA256SUMS.txt') -Encoding ascii
    Compress-Archive -Path $root -DestinationPath $zip -CompressionLevel Optimal -ErrorAction Stop
    if (-not (Test-Path -LiteralPath $zip -PathType Leaf)) {
        Fail 'ARCHIVE_NOT_CREATED'
    }
    # Re-extract the produced ZIP and verify each packaged file. A checksum
    # list guards against accidental corruption, not against an attacker who
    # can replace both the archive and its manifest.
    $verifyRoot = Join-Path $temp 'verify'
    Expand-Archive -LiteralPath $zip -DestinationPath $verifyRoot -ErrorAction Stop
    $extracted = Join-Path $verifyRoot $package
    $fileCount = 0
    foreach ($line in (Get-Content -LiteralPath (Join-Path $root 'SHA256SUMS.txt'))) {
        if ($line -notmatch '^([a-f0-9]{64})  (.+)
    Write-Host "[PASS] Portable WUB preview archived and checksum-verified: $zip"
    Write-Host "[SHA256] $sha"
    Write-Host "[READY FOR REVIEW] A second Windows PC without development tools must test extraction, prerequisites, UI launch and first-run discovery."
    Write-Host "[BLOCKED FOR STABLE RELEASE] MelonLoader mod/plugin and WMR Host installation are not yet validated end-to-end."
    Write-Host "[SAFE] No Data Center executable, DLL, save, config or license file was changed."
} finally {
    if (Test-Path -LiteralPath $temp) {
        Remove-Item -LiteralPath $temp -Recurse -Force
    }
}
) { Fail 'INVALID_HASH_MANIFEST_ENTRY' }
        $expected = $Matches[1]
        $relative = $Matches[2]
        if ($relative -match '(^/|^\\|:|\.\.)') { Fail 'UNSAFE_ARCHIVE_RELATIVE_PATH' }
        $path = Join-Path $extracted $relative.Replace('/', [IO.Path]::DirectorySeparatorChar)
        if (-not (Test-Path -LiteralPath $path -PathType Leaf) -or
            ((Get-Item -LiteralPath $path).Attributes -band
             [IO.FileAttributes]::ReparsePoint)) {
            Fail ('ARCHIVE_FILE_MISSING_OR_UNSAFE: ' + $relative)
        }
        $actual = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($actual -ne $expected) { Fail ('ARCHIVE_CHECKSUM_MISMATCH: ' + $relative) }
        ++$fileCount
    }
    $actualFiles = @(Get-ChildItem -LiteralPath $extracted -File -Recurse)
    if ($actualFiles.Count -ne ($fileCount + 1)) {
        Fail 'ARCHIVE_UNEXPECTED_FILE_COUNT'
    }
    $sha = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant()
    Write-Host "[PASS] Portable WUB preview archived: $zip"
    Write-Host "[SHA256] $sha"
    Write-Host "[READY FOR REVIEW] A second Windows PC without development tools must test extraction, prerequisites, UI launch and first-run discovery."
    Write-Host "[BLOCKED FOR STABLE RELEASE] MelonLoader mod/plugin and WMR Host installation are not yet validated end-to-end."
    Write-Host "[SAFE] No Data Center executable, DLL, save, config or license file was changed."
} finally {
    if (Test-Path -LiteralPath $temp) {
        Remove-Item -LiteralPath $temp -Recurse -Force
    }
}
