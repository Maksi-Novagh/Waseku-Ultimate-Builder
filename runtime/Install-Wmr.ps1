<# Install a built WMR host ONCE into an existing reversible MelonLoader
   Data Center session. Preview by default, explicit risk opt-in for install.
   Never change a save or executable and never overwrite another mod.
#>
[CmdletBinding()]
param(
    [ValidateSet('Preview', 'Install', 'Restore')]
    [string]$Mode = 'Preview',
    [Parameter(Mandatory=$true)][string]$GameDir,
    [switch]$AcceptRisk,
    [switch]$FixtureOnly,
    [switch]$HeadlessSmoke
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
function Fail([string]$code) {
    Write-Error "[WMR INSTALL] $code" -ErrorAction Continue
    exit 2
}
function Hash([string]$path) {
    return (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
}
function NoLink([string]$path) {
    if (Test-Path -LiteralPath $path) {
        $item = Get-Item -LiteralPath $path -Force
        if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            Fail "SYMLINK_OR_REPARSE_POINT_REFUSED"
        }
    }
}
function HeadlessBuildBlocker([string]$sourceDir, [string]$loaderDll) {
    # Never trust a stale, unbound minimal Host DLL. Both the DLLs and the
    # actual game-managed loader must exactly match a post-build receipt.
    $hostFile = Join-Path $sourceDir 'Wmr.Host.dll'
    $sdkFile = Join-Path $sourceDir 'Wmr.SDK.dll'
    $receiptFile = Join-Path $sourceDir 'wmr.headless-smoke-build.json'
    foreach ($path in @($sourceDir, $hostFile, $sdkFile, $receiptFile)) {
        if (-not (Test-Path -LiteralPath $path)) {
            return 'HEADLESS_BUILD_OR_RECEIPT_MISSING'
        }
        if (((Get-Item -LiteralPath $path -Force).Attributes -band
                [IO.FileAttributes]::ReparsePoint) -ne 0) {
            return 'HEADLESS_BUILD_REPARSE_POINT_REFUSED'
        }
    }
    foreach ($path in @($hostFile, $sdkFile, $receiptFile)) {
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
            return 'HEADLESS_BUILD_FILE_INVALID'
        }
    }
    if (-not (Test-Path -LiteralPath $loaderDll -PathType Leaf)) {
        return 'VERIFIED_MELONLOADER_NOT_PRESENT'
    }
    if (((Get-Item -LiteralPath $loaderDll -Force).Attributes -band
            [IO.FileAttributes]::ReparsePoint) -ne 0) {
        return 'MELONLOADER_REPARSE_POINT_REFUSED'
    }
    if ((Get-Item -LiteralPath $receiptFile).Length -gt 4096) {
        return 'HEADLESS_RECEIPT_OVERSIZED'
    }
    try {
        $record = Get-Content -LiteralPath $receiptFile -Raw -Encoding utf8 |
            ConvertFrom-Json -ErrorAction Stop
        if ($null -eq $record) { return 'HEADLESS_RECEIPT_INVALID_JSON' }
        $names = @($record.PSObject.Properties.Name)
        foreach ($requiredName in @('schema', 'mode', 'target_framework',
             'gui_included', 'in_game_callbacks_verified',
             'melonloader_reference_sha256', 'host_sha256', 'sdk_sha256')) {
            if ($requiredName -notin $names) {
                return 'HEADLESS_RECEIPT_INVALID_SCHEMA'
            }
        }
        if ($record.schema -ne 'wmr.headless-smoke-build.v1' -or
            $record.mode -ne 'headless-smoke' -or
            $record.target_framework -ne 'net6.0' -or
            $record.gui_included -ne $false -or
            $record.in_game_callbacks_verified -ne $false) {
            return 'HEADLESS_RECEIPT_INVALID_SCHEMA'
        }
        foreach ($key in @('melonloader_reference_sha256',
                           'host_sha256', 'sdk_sha256')) {
            $value = [string]$record.PSObject.Properties[$key].Value
            if ($value -cnotmatch '^[a-f0-9]{64}$') {
                return 'HEADLESS_RECEIPT_INVALID_SHA256'
            }
        }
        if ((Hash $hostFile) -ne [string]$record.host_sha256 -or
            (Hash $sdkFile) -ne [string]$record.sdk_sha256) {
            return 'HEADLESS_BUILD_HASH_MISMATCH'
        }
        if ((Hash $loaderDll) -ne [string]$record.melonloader_reference_sha256) {
            return 'HEADLESS_REFERENCE_MISMATCH'
        }
    } catch { return 'HEADLESS_RECEIPT_INSPECTION_FAILED' }
    return 'NONE'
}
try {
    $game = (Resolve-Path -LiteralPath $GameDir -ErrorAction Stop).ProviderPath
} catch { Fail 'GAME_DIRECTORY_MISSING' }
NoLink $game
if ($FixtureOnly) {
    # Never allow fake build inputs or installer tests in the user's game.
    # Require the exact disposable layout created by Test-WmrHostFixture.ps1.
    $fixtureRoot = $game
    for ($i = 0; $i -lt 4; $i++) {
        $fixtureRoot = [IO.Path]::GetDirectoryName($fixtureRoot)
    }
    $tempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd(
        [char[]]@([char]92, [char]47)) + [IO.Path]::DirectorySeparatorChar
    $expectedGame = Join-Path $fixtureRoot 'FakeSteam/steamapps/common/Data Center'
    $marker = Join-Path $fixtureRoot 'WUB_HOST_FIXTURE_ONLY.txt'
    if (-not $fixtureRoot.StartsWith($tempRoot, [StringComparison]::OrdinalIgnoreCase) -or
        [IO.Path]::GetFileName($fixtureRoot) -notmatch '^wub-host-fixture-[a-f0-9]{32}$' -or
        -not $game.Equals([IO.Path]::GetFullPath($expectedGame),
                          [StringComparison]::OrdinalIgnoreCase) -or
        -not (Test-Path -LiteralPath $marker -PathType Leaf)) {
        Fail 'FIXTURE_ONLY_MODE_REQUIRES_DISPOSABLE_TEMP_GAME'
    }
    NoLink $fixtureRoot
    NoLink $marker
    # Refuse directory junctions inside the fake Steam path; otherwise a
    # crafted TEMP fixture could silently redirect writes to a real game.
    foreach ($segment in @('FakeSteam', 'FakeSteam/steamapps',
                           'FakeSteam/steamapps/common',
                           'FakeSteam/steamapps/common/Data Center',
                           'FakeBuild', 'FakeBuild/Release',
                           'FakeBuild/Release/net6.0',
                           'FakeBuild/Headless',
                           'FakeBuild/Headless/Release',
                           'FakeBuild/Headless/Release/net6.0')) {
        NoLink (Join-Path $fixtureRoot $segment)
    }
    if ((Get-Content -LiteralPath $marker -Raw -Encoding utf8).Trim() -ne
            'WUB_HOST_FIXTURE_V1') {
        Fail 'INVALID_HOST_FIXTURE_MARKER'
    }
    $fakeExe = Join-Path $game 'Data Center.exe'
    if (-not (Test-Path -LiteralPath $fakeExe -PathType Leaf)) {
        Fail 'FAKE_DATA_CENTER_EXECUTABLE_MISSING'
    }
    NoLink $fakeExe
    if ((Get-Item -LiteralPath $fakeExe).Length -gt 128 -or
        [IO.File]::ReadAllText($fakeExe) -ne
            'FAKE_DATA_CENTER_EXE_DO_NOT_EXECUTE') {
        Fail 'FIXTURE_ONLY_REQUIRES_NONEXECUTABLE_GAME_PLACEHOLDER'
    }
}
$exe = Join-Path $game 'Data Center.exe'
$melon = Join-Path $game 'MelonLoader/net6/MelonLoader.dll'
$nativeBootstrap = Join-Path $game 'version.dll'
$loaderState = Join-Path $game '.waseku-live-loader-backup/state.json'
$source = Join-Path $PSScriptRoot 'Wmr.Host/bin/Release/net6.0'
if ($HeadlessSmoke) {
    $source = Join-Path $PSScriptRoot 'Wmr.Host/bin/headless/Release/net6.0'
}
if ($FixtureOnly) {
    # Only for a verified TEMP fixture. Never use these bytes in a real game.
    $fakeBuild = if ($HeadlessSmoke) {
        'FakeBuild/Headless/Release/net6.0'
    } else {
        'FakeBuild/Release/net6.0'
    }
    $source = Join-Path $fixtureRoot $fakeBuild
}
$alternateProxyNames = @(
    foreach ($candidate in @('winhttp.dll', 'winmm.dll')) {
        $entry = Get-Item -LiteralPath (Join-Path $game $candidate) -Force -ErrorAction SilentlyContinue
        if ($null -ne $entry) { $candidate }
    }
)
$foreignLoaderArtifacts = @(
    foreach ($candidate in @('winmm.dllk', 'OnlineFix64.dll', 'OnlineFix.ini', 'dlllist.txt')) {
        $entry = Get-Item -LiteralPath (Join-Path $game $candidate) -Force -ErrorAction SilentlyContinue
        if ($null -ne $entry) { $candidate }
    }
)
if ($Mode -eq 'Preview') {
    Write-Host "[WMR] Host installer PREVIEW only; does not modify Data Center."
    Write-Host "[WMR] Headless smoke build requested: $([bool]$HeadlessSmoke)"
    if ($HeadlessSmoke) {
        $headlessBlocker = HeadlessBuildBlocker $source $melon
        Write-Host "[WMR] Headless smoke build/loader match: $($headlessBlocker -eq 'NONE')"
        Write-Host "[WMR] Headless smoke blocker: $headlessBlocker"
        Write-Host "[WMR] This mode has NO Unity IMGUI and is NOT game-verified."
    }
    Write-Host "[WMR] Game executable present: $(Test-Path -LiteralPath $exe -PathType Leaf)"
    Write-Host "[WMR] Reversible MelonLoader DLL present: $(Test-Path -LiteralPath $melon -PathType Leaf)"
    Write-Host "[WMR] Native bootstrap version.dll present: $(Test-Path -LiteralPath $nativeBootstrap -PathType Leaf)"
    Write-Host "[WMR] Reversible loader journal present: $(Test-Path -LiteralPath $loaderState -PathType Leaf)"
    Write-Host "[WMR] Alternate proxy conflict: $($alternateProxyNames.Count -gt 0)"
    Write-Host "[WMR] Alternate proxy names: $($alternateProxyNames -join ', ')"
    Write-Host "[WMR] Third-party loader artifacts: $($foreignLoaderArtifacts -join ', ')"
    if ($alternateProxyNames.Count -gt 0) {
        Write-Warning "[WMR] BLOCKED: alternate DLL proxy present. Inspect origin; do not rename, delete, or bypass preflight."
    }
    if ($foreignLoaderArtifacts.Count -gt 0) {
        Write-Warning "[WMR] BLOCKED: third-party loader support files detected. These do not prove active loading but rule out a clean test install."
    }
    Write-Host "[WMR] Host directory already present: $(Test-Path -LiteralPath (Join-Path $game 'Mods/Wmr.Host'))"
    Write-Host "[WMR] Host installer journal present: $(Test-Path -LiteralPath (Join-Path $game 'UserData/Wmr/host-install.json'))"
    Write-Host "[WMR] Selected built Wmr.Host.dll present: $(Test-Path -LiteralPath (Join-Path $source 'Wmr.Host.dll') -PathType Leaf)"
    if (-not (Test-Path -LiteralPath $melon -PathType Leaf)) {
        Write-Warning "[WMR] BLOCKED: no MelonLoader.dll in Data Center. DO NOT run Install. Diagnose with runtime/Test-WmrBootstrap.ps1 -GameDir <game>."
    }
    Write-Host "[WMR] Game saves and Designer Room: untouched."
    exit 0
}
# Install must prove the reversible loader is active. Restore is
# deliberately more permissive: if the loader was later removed or repaired,
# we can still roll back only the exact WMR-owned files using its hash journal.
$required = if ($Mode -eq 'Restore') { @($exe) } else {
    @($exe, $melon, $nativeBootstrap, $loaderState)
}
foreach($file in $required) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
        Fail ("REQUIRED_REVERSIBLE_LOADER_FILE_MISSING: " + [IO.Path]::GetFileName($file))
    }
    NoLink $file
}
if ($Mode -eq 'Install') {
    if ($alternateProxyNames.Count -gt 0) {
        Fail 'OTHER_PROXY_DLL_PRESENT_REQUIRES_REVIEW'
    }
    if ($foreignLoaderArtifacts.Count -gt 0) {
        Fail 'THIRD_PARTY_LOADER_ARTIFACTS_REQUIRE_REVIEW'
    }
    NoLink $loaderState
    if ((Get-Item -LiteralPath $loaderState).Length -gt 65536) {
        Fail 'OVERSIZED_EXISTING_LOADER_STATE'
    }
    try { $state = Get-Content -LiteralPath $loaderState -Raw -Encoding utf8 |
        ConvertFrom-Json -ErrorAction Stop }
    catch { Fail 'INVALID_EXISTING_LOADER_STATE' }
    if ($state.schema -ne 1 -or $state.phase -ne 'installed') {
        Fail 'REVERSIBLE_LOADER_SESSION_NOT_ACTIVE'
    }
}
if (Get-Process -Name 'Data Center' -ErrorAction SilentlyContinue) {
    Fail 'DATA_CENTER_MUST_BE_CLOSED_FOR_HOST_INSTALL_OR_RESTORE'
}
$mods = Join-Path $game 'Mods'
$userdata = Join-Path $game 'UserData'
foreach($directory in @($mods, $userdata)) {
    if (-not (Test-Path -LiteralPath $directory -PathType Container)) {
        Fail 'MODS_OR_USERDATA_MISSING'
    }
    NoLink $directory
}
$wmrDir = Join-Path $userdata 'Wmr'
$target = Join-Path $mods 'Wmr.Host'
$pending = Join-Path $mods '.Wmr.Host-stage'
$journal = Join-Path $wmrDir 'host-install.json'
$tempJournal = Join-Path $wmrDir '.host-install.tmp'
$files = @('Wmr.Host.dll', 'Wmr.SDK.dll', 'manifest.json')
if ($Mode -eq 'Install') {
    if (-not $AcceptRisk) { Fail 'EXPLICIT_ACCEPT_RISK_REQUIRED_FOR_INSTALL' }
    if ($HeadlessSmoke) {
        $headlessBlocker = HeadlessBuildBlocker $source $melon
        if ($headlessBlocker -ne 'NONE') { Fail $headlessBlocker }
    }
    foreach($path in @($wmrDir, $target, $pending, $journal, $tempJournal)) { NoLink $path }
    if (Test-Path -LiteralPath $tempJournal) {
        # A previous or third-party journal temp file is not ours to overwrite.
        Fail 'UNOWNED_HOST_TEMP_JOURNAL_PRESENT'
    }
    if ((Test-Path -LiteralPath $target) -or
        (Test-Path -LiteralPath $pending) -or
        (Test-Path -LiteralPath $journal)) {
        Fail 'WMR_HOST_ALREADY_PRESENT_OR_INCOMPLETE_STAGE'
    }
    foreach($name in @('Wmr.Host.dll', 'Wmr.SDK.dll')) {
        $file = Join-Path $source $name
        if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
            Fail ("BUILD_FIRST_MISSING: " + $name)
        }
        NoLink $file
    }
    New-Item -ItemType Directory -Path $wmrDir -Force | Out-Null
    New-Item -ItemType Directory -Path $pending | Out-Null
    foreach($name in @('Wmr.Host.dll', 'Wmr.SDK.dll')) {
        Copy-Item -LiteralPath (Join-Path $source $name) -Destination (Join-Path $pending $name)
    }
    if ($HeadlessSmoke -and (HeadlessBuildBlocker $source $melon) -ne 'NONE') {
        Fail 'HEADLESS_SOURCE_CHANGED_DURING_INSTALL'
    }
    '{"name":"Waseku Mod Runtime Host","source":"WMR"}' |
        Set-Content -LiteralPath (Join-Path $pending 'manifest.json') -Encoding utf8
    $hashes = @()
    foreach($name in $files) {
        $hashes += @{ name=$name; sha256=Hash (Join-Path $pending $name) }
    }
    $journalData = @{
        schema='wmr.host-stage.v1'
        phase='prepared'
        files=$hashes
    }
    $journalData | ConvertTo-Json -Depth 6 |
        Set-Content -LiteralPath $tempJournal -Encoding utf8
    Move-Item -LiteralPath $tempJournal -Destination $journal
    Move-Item -LiteralPath $pending -Destination $target
    $journalData.phase = 'installed'
    $journalData | ConvertTo-Json -Depth 6 |
        Set-Content -LiteralPath $tempJournal -Encoding utf8
    Move-Item -LiteralPath $tempJournal -Destination $journal -Force
    Write-Host "[WMR] Installed into $target with rollback journal."
    if ($HeadlessSmoke) {
        Write-Host "[NOTE] Headless Host smoke: no in-game GUI. Use native game-bridge to verify callbacks."
    } else {
        Write-Host "[NEXT] Launch Data Center; validate WMR GUI with zero approved mods."
    }
    Write-Host "[NOTE] This does not install any Workshop mods or change saves."
    exit 0
}
# Restore only our own exactly hashed managed files.
if ($Mode -eq 'Restore') {
    if (-not (Test-Path -LiteralPath $journal -PathType Leaf)) {
        Fail 'WMR_HOST_INSTALL_JOURNAL_NOT_FOUND'
    }
    NoLink $journal
    try { $journalData = Get-Content -LiteralPath $journal -Raw | ConvertFrom-Json }
    catch { Fail 'INVALID_WMR_HOST_JOURNAL' }
    if ($journalData.schema -ne 'wmr.host-stage.v1' -or
        $journalData.phase -notin @('prepared','installed') -or
        @($journalData.files).Count -ne 3) {
        Fail 'UNTRUSTED_WMR_HOST_JOURNAL'
    }
    if ((Test-Path -LiteralPath $target) -and
        (Test-Path -LiteralPath $pending)) {
        Fail 'BOTH_STAGED_AND_INSTALLED_HOST_FOUND_REFUSE_DELETION'
    }
    $folder = $target
    if (-not (Test-Path -LiteralPath $folder)) { $folder = $pending }
    if (-not (Test-Path -LiteralPath $folder -PathType Container)) {
        Fail 'WMR_HOST_DIRECTORY_MISSING'
    }
    NoLink $folder
    $present = @(Get-ChildItem -LiteralPath $folder -Force)
    $journalNames = @($journalData.files | ForEach-Object { $_.name })
    if ($present.Count -ne 3 -or
        @($journalNames | Sort-Object -Unique).Count -ne 3 -or
        @($present | Where-Object { $_.Name -notin $files }).Count -gt 0) {
        Fail 'WMR_HOST_FOLDER_CHANGED_REFUSE_DELETION'
    }
    foreach($entry in $journalData.files) {
        if ($entry.name -notin $files) { Fail 'UNKNOWN_WMR_HOST_FILE_IN_JOURNAL' }
        $file = Join-Path $folder $entry.name
        if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
            Fail 'WMR_HOST_FILE_MISSING'
        }
        NoLink $file
        if ((Hash $file) -ne $entry.sha256) {
            Fail 'WMR_HOST_FILE_CHANGED_REFUSE_DELETION'
        }
    }
    Remove-Item -LiteralPath $folder -Recurse -Force
    Remove-Item -LiteralPath $journal
    Write-Host "[WMR] Host removed; all pre-existing Mods, Plugins and saves untouched."
    exit 0
}
