<# Offline second-PC verification of an already built WUB portable preview.
   Requires Windows + PowerShell 7 only. No Visual Studio, Git, CMake, or
   Python. Does not install Microsoft runtimes, MelonLoader, mods, or WUB.
   -ArtifactPath accepts the ZIP produced by native/Publish-WUB.ps1, or its
   extracted WUB-<version>-win-x64 root folder.
   -LaunchSmoke is opt-in. It may read local Steam libraries through WUB's
   normal first-run UI, but never launches or changes Data Center.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$ArtifactPath,
    [switch]$LaunchSmoke,
    [ValidateRange(2,20)][int]$ObserveSeconds = 8
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Fail([string]$reason) { throw "[WUB PORTABLE CHECK] $reason" }
function NotLink([string]$path) {
    if ((Test-Path -LiteralPath $path) -and
        (((Get-Item -LiteralPath $path -Force).Attributes -band
          [IO.FileAttributes]::ReparsePoint) -ne 0)) {
        Fail 'LINK_OR_REPARSE_POINT_REFUSED'
    }
}
function ReadJson([string]$path) {
    try {
        return (Get-Content -LiteralPath $path -Raw -Encoding utf8 |
            ConvertFrom-Json -ErrorAction Stop)
    } catch { Fail 'MANIFEST_JSON_INVALID' }
}
if ($env:OS -ne 'Windows_NT') { Fail 'WINDOWS_REQUIRED' }
$artifact = (Resolve-Path -LiteralPath $ArtifactPath -ErrorAction Stop).ProviderPath
NotLink $artifact
$temp = $null
$guiLaunched = $false
try {
    if (Test-Path -LiteralPath $artifact -PathType Leaf) {
        if ([IO.Path]::GetExtension($artifact) -ine '.zip') {
            Fail 'EXPECTED_PORTABLE_ZIP_OR_EXTRACTED_DIRECTORY'
        }
        # Inspect archive structure before Expand-Archive to limit path
        # traversal, duplicate-entry and ZIP bomb risks.
        Add-Type -AssemblyName System.IO.Compression.ZipFile
        $zip = [IO.Compression.ZipFile]::OpenRead($artifact)
        try {
            $entries = @($zip.Entries)
            if ($entries.Count -lt 4 -or $entries.Count -gt 350) {
                Fail 'UNEXPECTED_ZIP_ENTRY_COUNT'
            }
            $roots = [System.Collections.Generic.HashSet[string]]::new(
                [StringComparer]::OrdinalIgnoreCase)
            $seen = [System.Collections.Generic.HashSet[string]]::new(
                [StringComparer]::OrdinalIgnoreCase)
            [long]$bytes = 0
            foreach ($entry in $entries) {
                $name = [string]$entry.FullName
                if ([string]::IsNullOrWhiteSpace($name) -or
                    $name.StartsWith('/') -or $name.Contains('\') -or
                    $name.Contains(':') -or
                    $name -match '(^|/)\.{1,2}(/|$)') {
                    Fail 'UNSAFE_ZIP_ENTRY_PATH'
                }
                if ($name -match '^([^/]+)/') {
                    $rootName = [string]$Matches[1]
                } else {
                    Fail 'UNSAFE_ZIP_ENTRY_PATH'
                }
                if ($rootName -notmatch '^WUB-\d+\.\d+\.\d+-preview\.\d+-win-x64$') {
                    Fail 'UNEXPECTED_PORTABLE_ROOT_NAME'
                }
                $null = $roots.Add($rootName)
                if (-not $seen.Add($name)) { Fail 'DUPLICATE_ZIP_ENTRY' }
                if ((($entry.ExternalAttributes -shr 16) -band 0xF000) -eq 0xA000) {
                    Fail 'UNSAFE_ZIP_SYMLINK'
                }
                if ($entry.Length -gt 268435456) { Fail 'OVERSIZED_ZIP_ENTRY' }
                $bytes += $entry.Length
                if ($bytes -gt 805306368) { Fail 'OVERSIZED_ZIP_CONTENT' }
            }
            if ($roots.Count -ne 1) { Fail 'ZIP_CONTAINS_MULTIPLE_ROOTS' }
            foreach ($oneRoot in $roots) {
                $packageName = $oneRoot
                break
            }
        } finally { $zip.Dispose() }
        $temp = Join-Path ([IO.Path]::GetTempPath()) (
            'WUB-Portable-Verify-' + [guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $temp | Out-Null
        Expand-Archive -LiteralPath $artifact -DestinationPath $temp -ErrorAction Stop
        $root = Join-Path $temp $packageName
        Write-Host "[WUB PORTABLE] Extracted ZIP to disposable Windows TEMP directory"
    } elseif (Test-Path -LiteralPath $artifact -PathType Container) {
        $root = $artifact
    } else {
        Fail 'PORTABLE_ARTIFACT_NOT_FOUND'
    }

    $root = [IO.Path]::GetFullPath($root).TrimEnd(
        [char[]]@([char]92, [char]47))
    if ([IO.Path]::GetFileName($root) -notmatch
            '^WUB-\d+\.\d+\.\d+-preview\.\d+-win-x64$') {
        Fail 'INVALID_EXTRACTED_ROOT_NAME'
    }
    NotLink $root
    $manifestPath = Join-Path $root 'manifest.json'
    $checksums = Join-Path $root 'SHA256SUMS.txt'
    $readme = Join-Path $root 'README-FIRST.txt'
    $app = Join-Path $root 'App'
    $exe = Join-Path $app 'WUB.exe'
    $cli = Join-Path $app 'wmr-native.exe'
    foreach ($path in @($manifestPath,$checksums,$readme,$app,$exe,$cli)) {
        if (-not (Test-Path -LiteralPath $path)) { Fail 'PORTABLE_REQUIRED_FILE_MISSING' }
        NotLink $path
    }
    $manifest = ReadJson $manifestPath
    if ($null -eq $manifest) { Fail 'MANIFEST_JSON_EMPTY' }
    if ($manifest.schema -ne 'wub.portable-preview.v1' -or
        $manifest.version -notmatch '^\d+\.\d+\.\d+-preview\.\d+$' -or
        $manifest.platform -ne 'windows-x64' -or
        $manifest.frontend -ne 'C++20 / WinUI 3' -or
        $manifest.windows_app_sdk -ne '2.7.0' -or
        $manifest.commit -notmatch '^[a-f0-9]{40}$' -or
        $manifest.game_mod_loader_validated -ne $false -or
        $manifest.in_game_host_validated -ne $false -or
        $manifest.installer_modifies_game -ne $false -or
        $manifest.python_runtime_required -ne $false) {
        Fail 'PORTABLE_MANIFEST_UNEXPECTED_VALUES'
    }
    if ([IO.Path]::GetFileName($root) -cne
            "WUB-$($manifest.version)-win-x64") {
        Fail 'PORTABLE_VERSION_FOLDER_MISMATCH'
    }
    if ((Get-Item -LiteralPath $checksums).Length -gt 262144) {
        Fail 'OVERSIZED_CHECKSUM_MANIFEST'
    }
    $listed = [System.Collections.Generic.HashSet[string]]::new(
        [StringComparer]::OrdinalIgnoreCase)
    $prefix = $root + [IO.Path]::DirectorySeparatorChar
    foreach ($line in (Get-Content -LiteralPath $checksums -Encoding ascii)) {
        if ($line -cmatch '^([a-f0-9]{64})  ([^\\:]+)$') {
            $expectedHash = $Matches[1]
            $relative = $Matches[2]
        } else {
            Fail 'CHECKSUM_MANIFEST_INVALID_ROW'
        }
        if ($relative.StartsWith('/') -or
            $relative -match '(^|/)\.{1,2}(/|$)' -or
            $relative -eq 'SHA256SUMS.txt' -or
            -not $listed.Add($relative)) {
            Fail 'CHECKSUM_MANIFEST_UNSAFE_OR_DUPLICATED_PATH'
        }
        $file = [IO.Path]::GetFullPath((Join-Path $root (
            $relative.Replace('/',[IO.Path]::DirectorySeparatorChar))))
        if (-not $file.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase) -or
            -not (Test-Path -LiteralPath $file -PathType Leaf)) {
            Fail 'CHECKSUM_ENTRY_MISSING_OR_OUTSIDE_PACKAGE'
        }
        NotLink $file
        $parent = [IO.Path]::GetDirectoryName($file)
        while (-not $parent.Equals($root,[StringComparison]::OrdinalIgnoreCase)) {
            if (-not $parent.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase)) {
                Fail 'UNSAFE_CHECKSUM_ENTRY_PARENT'
            }
            NotLink $parent
            $parent = [IO.Path]::GetDirectoryName($parent)
        }
        $actualHash = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($actualHash -cne $expectedHash) { Fail 'CHECKSUM_MISMATCH' }
    }
    if (-not $listed.Contains('manifest.json') -or
        -not $listed.Contains('README-FIRST.txt') -or
        -not $listed.Contains('App/WUB.exe') -or
        -not $listed.Contains('App/wmr-native.exe')) {
        Fail 'CHECKSUM_REQUIRED_FILE_NOT_LISTED'
    }
    $files = @(Get-ChildItem -LiteralPath $root -File -Recurse -Force)
    if ($files.Count -ne ($listed.Count + 1)) {
        Fail 'PORTABLE_UNLISTED_OR_MISSING_FILES'
    }
    foreach ($file in $files) {
        NotLink $file.FullName
    }
    foreach ($directory in (Get-ChildItem -LiteralPath $root -Directory -Recurse -Force)) {
        NotLink $directory.FullName
    }
    $forbidden = @('winmm.dll','winhttp.dll','winmm.dllk',
       'version.dll','OnlineFix64.dll','OnlineFix.ini','dlllist.txt',
       'MelonLoader.dll','GameAssembly.dll','UnityPlayer.dll',
       'steam_api64.dll')
    foreach ($name in $forbidden) {
        if (Test-Path -LiteralPath (Join-Path $app $name)) {
            Fail 'FORBIDDEN_GAME_OR_THIRD_PARTY_ARTIFACT_IN_PORTABLE'
        }
    }
    if (@(Get-ChildItem -LiteralPath $app -Filter '*.dll' -File).Count -eq 0) {
        Fail 'PORTABLE_APP_LOCAL_DLLS_MISSING'
    }
    Write-Host "[PASS] ZIP/extracted package manifest, version, SHA-256 and DLL allowlist"

    # CLI offline smoke: no Steam launch and no game executable invoked.
    $reply = @(& $cli version 2>&1)
    if ($LASTEXITCODE -ne 0) { Fail 'PORTABLE_CLI_FAILED' }
    try {
        $versionInfo = ($reply -join [Environment]::NewLine) |
            ConvertFrom-Json -ErrorAction Stop
    } catch { Fail 'PORTABLE_CLI_INVALID_JSON' }
    if ($versionInfo.language -ne 'C++20' -or
        $versionInfo.steam_app_id -ne '4170200' -or
        $versionInfo.python_required -ne $false) {
        Fail 'PORTABLE_CLI_UNEXPECTED_VERSION'
    }
    Write-Host '[PASS] Portable CLI starts and reports expected C++20/AppID metadata'

    if ($LaunchSmoke) {
        $existing = @(
            Get-Process -Name 'WUB','WMR-Studio' -ErrorAction SilentlyContinue)
        if ($existing.Count -gt 0) {
            Fail 'CLOSE_OTHER_WUB_INSTANCES_BEFORE_PORTABLE_GUI_SMOKE'
        }
        Write-Host '[WUB PORTABLE] Launching WUB.exe only (never Data Center)'
        $proc = Start-Process -FilePath $exe -WorkingDirectory $app -PassThru
        $guiLaunched = $true
        Start-Sleep -Seconds $ObserveSeconds
        $proc.Refresh()
        if ($proc.HasExited) { Fail 'PORTABLE_STUDIO_EXITED_BEFORE_OBSERVATION' }
        if (-not $proc.Responding -or $proc.MainWindowHandle -eq 0 -or
            -not $proc.MainWindowTitle.StartsWith('WUB')) {
            Fail 'PORTABLE_STUDIO_WINDOW_NOT_RESPONSIVE'
        }
        Write-Host ("[PASS] Portable WinUI window responding: PID={0}, Title={1}" -f
            $proc.Id,$proc.MainWindowTitle)
        Write-Host '[NOTE] Window stays open for user review; close it normally.'
    } else {
        Write-Host '[NOTE] GUI not launched. -LaunchSmoke is optional and user-initiated.'
    }
    Write-Host "[PASS] WUB $($manifest.version) Windows x64 portable offline audit"
    Write-Host '[NOTE] Fresh Windows account/second PC dependencies remain a separate verification gate.'
    Write-Host '[SAFE] No Data Center executable, DLL, mod, save or license file changed.'
} finally {
    if ($null -ne $temp -and (Test-Path -LiteralPath $temp)) {
        # The GUI must not be launched from a disposable extraction, because
        # the temp root must remain available until its window is closed.
        if ($guiLaunched) {
            Write-Host "[WUB PORTABLE] Retaining temporary GUI test extraction: $temp"
        } else {
            Remove-Item -LiteralPath $temp -Recurse -Force
        }
    }
}
