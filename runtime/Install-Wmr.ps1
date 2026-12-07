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
    [switch]$FixtureOnly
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
                           'FakeBuild/Release/net6.0')) {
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
$loaderState = Join-Path $game '.waseku-live-loader-backup/state.json'
$alternateProxyNames = @(
    foreach ($candidate in @('winhttp.dll', 'winmm.dll')) {
        $entry = Get-Item -LiteralPath (Join-Path $game $candidate) -Force -ErrorAction SilentlyContinue
        if ($null -ne $entry) { $candidate }
    }
)
if ($Mode -eq 'Preview') {
    Write-Host "[WMR] Host installer PREVIEW only; does not modify Data Center."
    Write-Host "[WMR] Game executable present: $(Test-Path -LiteralPath $exe -PathType Leaf)"
    Write-Host "[WMR] Reversible MelonLoader DLL present: $(Test-Path -LiteralPath $melon -PathType Leaf)"
    Write-Host "[WMR] Reversible loader journal present: $(Test-Path -LiteralPath $loaderState -PathType Leaf)"
    Write-Host "[WMR] Alternate proxy conflict: $($alternateProxyNames.Count -gt 0)"
    Write-Host "[WMR] Alternate proxy names: $($alternateProxyNames -join ', ')"
    if ($alternateProxyNames.Count -gt 0) {
        Write-Warning "[WMR] BLOCKED: winhttp.dll/winmm.dll present. Inspect their origin, do not rename, delete, or bypass preflight."
    }
    Write-Host "[WMR] Host directory already present: $(Test-Path -LiteralPath (Join-Path $game 'Mods/Wmr.Host'))"
    Write-Host "[WMR] Host installer journal present: $(Test-Path -LiteralPath (Join-Path $game 'UserData/Wmr/host-install.json'))"
    Write-Host "[WMR] Built Wmr.Host.dll present: $(Test-Path -LiteralPath (Join-Path $PSScriptRoot 'Wmr.Host/bin/Release/net6.0/Wmr.Host.dll') -PathType Leaf)"
    if (-not (Test-Path -LiteralPath $melon -PathType Leaf)) {
        Write-Warning "[WMR] BLOCKED: no MelonLoader.dll in Data Center. DO NOT run Install. Diagnose with runtime/Test-WmrBootstrap.ps1 -GameDir <game>."
    }
    Write-Host "[WMR] Game saves and Designer Room: untouched."
    exit 0
}
# Install must prove the reversible loader is active. Restore is
# deliberately more permissive: if the loader was later removed or repaired,
# we can still roll back only the exact WMR-owned files using its hash journal.
$required = if ($Mode -eq 'Restore') { @($exe) } else { @($exe, $melon, $loaderState) }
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
$source = Join-Path $PSScriptRoot 'Wmr.Host/bin/Release/net6.0'
if ($FixtureOnly) {
    # These are inert text bytes with DLL-shaped names, never actual assemblies.
    # Source override is inaccessible for any real game directory.
    $source = Join-Path $fixtureRoot 'FakeBuild/Release/net6.0'
}
$files = @('Wmr.Host.dll', 'Wmr.SDK.dll', 'manifest.json')
if ($Mode -eq 'Install') {
    if (-not $AcceptRisk) { Fail 'EXPLICIT_ACCEPT_RISK_REQUIRED_FOR_INSTALL' }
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
    Write-Host "[NEXT] Launch Data Center; validate WMR GUI with zero approved mods."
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
