<# Guarded MelonLoader integration-probe smoke test for an AUTHORIZED,
   reversible Data Center loader session. Status is read-only. Install/Restore
   touch only a single WUB-owned Mods DLL and its hash journal.
   Never change any proxy DLL, third-party mod, game executable or save.
#>
[CmdletBinding()]
param(
    [ValidateSet('Status', 'Install', 'Restore')]
    [string]$Mode = 'Status',
    [Parameter(Mandatory=$true)][string]$GameDir,
    [string]$Workspace = (Join-Path $env:LOCALAPPDATA 'WasekuMelonLoaderCompat'),
    [switch]$AcceptRisk,
    [switch]$FixtureOnly
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
function Fail([string]$Code) {
    Write-Error "[WUB PROBE] $Code" -ErrorAction Continue
    exit 2
}
function Present([string]$Path) { Test-Path -LiteralPath $Path }
function Leaf([string]$Path) { Test-Path -LiteralPath $Path -PathType Leaf }
function IsLink([string]$Path) {
    if (-not (Present $Path)) { return $false }
    return (((Get-Item -LiteralPath $Path -Force).Attributes -band
             [IO.FileAttributes]::ReparsePoint) -ne 0)
}
function Hash([string]$Path) {
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256 -ErrorAction Stop).Hash.ToLowerInvariant()
}
function NoLink([string]$Path) {
    if (IsLink $Path) { Fail 'REPARSE_POINT_REFUSED' }
}

try { $game = (Resolve-Path -LiteralPath $GameDir -ErrorAction Stop).ProviderPath }
catch { Fail 'INVALID_GAME_DIRECTORY' }
NoLink $game
$exe = Join-Path $game 'Data Center.exe'
if (-not (Leaf $exe)) { Fail 'GAME_EXECUTABLE_MISSING' }
NoLink $exe
$mods = Join-Path $game 'Mods'
$userdata = Join-Path $game 'UserData'
$wmr = Join-Path $userdata 'Wmr'
$target = Join-Path $mods 'Wub.IntegrationProbe.dll'
$stage = Join-Path $mods '.wub-probe-stage.tmp'
$journal = Join-Path $wmr 'probe-install.json'
$journalTemp = Join-Path $wmr '.probe-install-new.tmp'
$proxy = Join-Path $game 'version.dll'
$melon = Join-Path $game 'MelonLoader/net6/MelonLoader.dll'
$stateFile = Join-Path $game '.waseku-live-loader-backup/state.json'
$built = Join-Path $PSScriptRoot 'Wub.IntegrationProbe/bin/Release/net6.0/Wub.IntegrationProbe.dll'
if ($FixtureOnly) {
    # Fixture mode is *strictly* limited to our disposable TEMP layout.
    # This never permits a custom DLL for a live Steam installation.
    $fixtureRoot = $game
    for ($i = 0; $i -lt 4; $i++) {
        $fixtureRoot = Split-Path -LiteralPath $fixtureRoot -Parent
    }
    $tempRoot = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd(
        [char[]]@([char]92, [char]47)) + [IO.Path]::DirectorySeparatorChar
    $expectedGame = Join-Path $fixtureRoot 'FakeSteam/steamapps/common/Data Center'
    $marker = Join-Path $fixtureRoot 'WUB_PROBE_FIXTURE_ONLY.txt'
    if (-not $fixtureRoot.StartsWith($tempRoot, [StringComparison]::OrdinalIgnoreCase) -or
        [IO.Path]::GetFileName($fixtureRoot) -notmatch '^wub-probe-fixture-[a-f0-9]{32}
$foreign = @(
    foreach ($name in @('winhttp.dll', 'winmm.dll')) {
        if (Present (Join-Path $game $name)) { $name }
    }
)
$running = @((Get-Process -Name 'Data Center' -ErrorAction SilentlyContinue)).Count -gt 0
$stateValid = $false
if ((Leaf $stateFile) -and -not (IsLink $stateFile)) {
    try {
        if ((Get-Item -LiteralPath $stateFile).Length -le 65536) {
            $state = Get-Content -LiteralPath $stateFile -Raw -Encoding utf8 | ConvertFrom-Json
            $stateValid = ($state.schema -eq 1 -and $state.phase -eq 'installed')
        }
    } catch { $stateValid = $false }
}
$melonMatchesRef = $false
if ((Leaf $melon) -and (Leaf $refMelon) -and
    -not (IsLink $melon) -and -not (IsLink $refMelon)) {
    try { $melonMatchesRef = ((Hash $melon) -eq (Hash $refMelon)) }
    catch { $melonMatchesRef = $false }
}
$requiredPathsSafe = $true
foreach ($path in @($mods, $userdata, $wmr, $target, $stage, $journal,
                    $journalTemp, $proxy, $melon, $built, $refMelon)) {
    if (IsLink $path) { $requiredPathsSafe = $false }
}
$blocker = if ($foreign.Count -gt 0) { 'FOREIGN_PROXY_PRESENT_NO_CHAINLOAD' }
    elseif (-not $requiredPathsSafe) { 'UNSAFE_REPARSE_POINT' }
    elseif ($running) { 'CLOSE_DATA_CENTER_FIRST' }
    elseif (-not (Leaf $melon) -or -not (Leaf $proxy) -or -not $stateValid) {
        'VERIFIED_REVERSIBLE_MELONLOADER_NOT_ACTIVE'
    } elseif (-not $melonMatchesRef) { 'MELONLOADER_BUILD_REFERENCE_MISMATCH' }
    elseif (-not (Leaf $built)) { 'BUILD_PROBE_FIRST' }
    elseif (-not (Test-Path -LiteralPath $mods -PathType Container) -or
            -not (Test-Path -LiteralPath $userdata -PathType Container)) {
        'MELONLOADER_MODS_OR_USERDATA_MISSING'
    } elseif ((Present $target) -or (Present $stage) -or
              (Present $journal) -or (Present $journalTemp)) {
        'EXISTING_OR_INCOMPLETE_PROBE_REVIEW'
    } else { 'NONE' }

if ($Mode -eq 'Status') {
    [ordered]@{
        schema = 'wub.probe.preflight.v1'
        mode = 'read_only'
        synthetic_fixture = [bool]$FixtureOnly
        game_executable_present = $true
        game_running = $running
        foreign_proxy_names = $foreign
        reversible_loader_state_valid = $stateValid
        melonloader_present = (Leaf $melon)
        native_proxy_present = (Leaf $proxy)
        probe_build_present = (Leaf $built)
        probe_installed = (Leaf $target)
        probe_install_journal_present = (Leaf $journal)
        references_match_loader = $melonMatchesRef
        ready_to_review_install = ($blocker -eq 'NONE')
        blocker = $blocker
        game_files_modified = $false
        game_saves_read_or_written = $false
    } | ConvertTo-Json -Depth 4
    exit 0
}

if ($running) { Fail 'CLOSE_DATA_CENTER_FIRST' }
foreach ($path in @($mods, $userdata, $wmr, $target, $stage, $journal, $journalTemp)) {
    NoLink $path
}
if ($Mode -eq 'Install') {
    if (-not $AcceptRisk) { Fail 'EXPLICIT_ACCEPT_RISK_REQUIRED' }
    if ($blocker -ne 'NONE') { Fail $blocker }
    if (-not (Test-Path -LiteralPath $mods -PathType Container) -or
        -not (Test-Path -LiteralPath $userdata -PathType Container)) {
        Fail 'MODS_OR_USERDATA_MISSING'
    }
    # The reference DLL used for compilation must match the game loader.
    $expected = Hash $built
    if (-not (Present $wmr)) {
        New-Item -ItemType Directory -Path $wmr -ErrorAction Stop | Out-Null
    }
    NoLink $wmr
    $data = @{
        schema = 'wub.probe-install.v1'
        phase = 'prepared'
        filename = 'Wub.IntegrationProbe.dll'
        sha256 = $expected
    }
    # Preserve a journal BEFORE placing the mod in MelonLoader's scan folder.
    $data | ConvertTo-Json -Depth 4 |
        Set-Content -LiteralPath $journalTemp -Encoding utf8
    [IO.File]::Move($journalTemp, $journal)
    [IO.File]::Copy($built, $stage, $false)
    if ((Hash $stage) -ne $expected) {
        Fail 'STAGED_PROBE_HASH_MISMATCH_USE_RESTORE'
    }
    [IO.File]::Move($stage, $target)
    $data.phase = 'installed'
    $data | ConvertTo-Json -Depth 4 |
        Set-Content -LiteralPath $journalTemp -Encoding utf8
    Move-Item -LiteralPath $journalTemp -Destination $journal -Force
    Write-Host "[PASS] Probe installed: Mods/Wub.IntegrationProbe.dll"
    Write-Host "[SHA256] $expected"
    Write-Host "[NEXT] Start Data Center normally from authorized Steam install, then use 'wmr-native.exe game-probe --game-dir ...'."
    Write-Host "[RESTORE] Close Data Center, then Test-WubGameProbe.ps1 -Mode Restore -GameDir <game>."
    Write-Host "[SAFE] No third-party mod or save changed."
    exit 0
}

if ($Mode -eq 'Restore') {
    if (-not (Leaf $journal)) { Fail 'PROBE_JOURNAL_MISSING' }
    if ((Get-Item -LiteralPath $journal).Length -gt 8192) { Fail 'PROBE_JOURNAL_TOO_LARGE' }
    try { $data = Get-Content -LiteralPath $journal -Raw -Encoding utf8 | ConvertFrom-Json }
    catch { Fail 'PROBE_JOURNAL_UNREADABLE' }
    if ($data.schema -ne 'wub.probe-install.v1' -or
        $data.phase -notin @('prepared','installed') -or
        $data.filename -ne 'Wub.IntegrationProbe.dll' -or
        $data.sha256 -notmatch '^[a-f0-9]{64}$') {
        Fail 'PROBE_JOURNAL_UNTRUSTED'
    }
    if ((Present $target) -and (Present $stage)) {
        Fail 'PROBE_BOTH_STAGE_AND_TARGET_PRESENT'
    }
    $owned = if (Leaf $target) { $target } elseif (Leaf $stage) { $stage }
             else { Fail 'PROBE_FILE_MISSING_REVIEW_MANUALLY' }
    NoLink $owned
    if ((Hash $owned) -ne $data.sha256) { Fail 'PROBE_FILE_CHANGED_REFUSE_DELETION' }
    Remove-Item -LiteralPath $owned -Force
    Remove-Item -LiteralPath $journal -Force
    Write-Host "[PASS] Hash-verified WUB probe removed; all existing mods/plugins kept."
    Write-Host "[NOTE] Historical probe heartbeat may remain under UserData/Wmr/Probe; it is not considered live without the installed DLL."
    exit 0
}
 -or
        -not $game.Equals([IO.Path]::GetFullPath($expectedGame),
                          [StringComparison]::OrdinalIgnoreCase) -or
        -not (Leaf $marker) -or (IsLink $marker) -or
        ((Get-Content -LiteralPath $marker -Raw).Trim() -ne 'WUB_PROBE_FIXTURE_V1')) {
        Fail 'FIXTURE_ONLY_MODE_REQUIRES_DISPOSABLE_TEMP_GAME'
    }
    $built = Join-Path $fixtureRoot 'WUB-FIXTURE-NONEXECUTABLE-DLL.txt'
}
$refMelon = Join-Path $Workspace 'stage/MelonLoader/net6/MelonLoader.dll'
$foreign = @(
    foreach ($name in @('winhttp.dll', 'winmm.dll')) {
        if (Present (Join-Path $game $name)) { $name }
    }
)
$running = @((Get-Process -Name 'Data Center' -ErrorAction SilentlyContinue)).Count -gt 0
$stateValid = $false
if ((Leaf $stateFile) -and -not (IsLink $stateFile)) {
    try {
        if ((Get-Item -LiteralPath $stateFile).Length -le 65536) {
            $state = Get-Content -LiteralPath $stateFile -Raw -Encoding utf8 | ConvertFrom-Json
            $stateValid = ($state.schema -eq 1 -and $state.phase -eq 'installed')
        }
    } catch { $stateValid = $false }
}
$melonMatchesRef = $false
if ((Leaf $melon) -and (Leaf $refMelon) -and
    -not (IsLink $melon) -and -not (IsLink $refMelon)) {
    try { $melonMatchesRef = ((Hash $melon) -eq (Hash $refMelon)) }
    catch { $melonMatchesRef = $false }
}
$requiredPathsSafe = $true
foreach ($path in @($mods, $userdata, $wmr, $target, $stage, $journal,
                    $journalTemp, $proxy, $melon, $built, $refMelon)) {
    if (IsLink $path) { $requiredPathsSafe = $false }
}
$blocker = if ($foreign.Count -gt 0) { 'FOREIGN_PROXY_PRESENT_NO_CHAINLOAD' }
    elseif (-not $requiredPathsSafe) { 'UNSAFE_REPARSE_POINT' }
    elseif ($running) { 'CLOSE_DATA_CENTER_FIRST' }
    elseif (-not (Leaf $melon) -or -not (Leaf $proxy) -or -not $stateValid) {
        'VERIFIED_REVERSIBLE_MELONLOADER_NOT_ACTIVE'
    } elseif (-not $melonMatchesRef) { 'MELONLOADER_BUILD_REFERENCE_MISMATCH' }
    elseif (-not (Leaf $built)) { 'BUILD_PROBE_FIRST' }
    elseif (-not (Test-Path -LiteralPath $mods -PathType Container) -or
            -not (Test-Path -LiteralPath $userdata -PathType Container)) {
        'MELONLOADER_MODS_OR_USERDATA_MISSING'
    } elseif ((Present $target) -or (Present $stage) -or
              (Present $journal) -or (Present $journalTemp)) {
        'EXISTING_OR_INCOMPLETE_PROBE_REVIEW'
    } else { 'NONE' }

if ($Mode -eq 'Status') {
    [ordered]@{
        schema = 'wub.probe.preflight.v1'
        mode = 'read_only'
        game_executable_present = $true
        game_running = $running
        foreign_proxy_names = $foreign
        reversible_loader_state_valid = $stateValid
        melonloader_present = (Leaf $melon)
        native_proxy_present = (Leaf $proxy)
        probe_build_present = (Leaf $built)
        probe_installed = (Leaf $target)
        probe_install_journal_present = (Leaf $journal)
        references_match_loader = $melonMatchesRef
        ready_to_review_install = ($blocker -eq 'NONE')
        blocker = $blocker
        game_files_modified = $false
        game_saves_read_or_written = $false
    } | ConvertTo-Json -Depth 4
    exit 0
}

if ($running) { Fail 'CLOSE_DATA_CENTER_FIRST' }
foreach ($path in @($mods, $userdata, $wmr, $target, $stage, $journal, $journalTemp)) {
    NoLink $path
}
if ($Mode -eq 'Install') {
    if (-not $AcceptRisk) { Fail 'EXPLICIT_ACCEPT_RISK_REQUIRED' }
    if ($blocker -ne 'NONE') { Fail $blocker }
    if (-not (Test-Path -LiteralPath $mods -PathType Container) -or
        -not (Test-Path -LiteralPath $userdata -PathType Container)) {
        Fail 'MODS_OR_USERDATA_MISSING'
    }
    # The reference DLL used for compilation must match the game loader.
    $expected = Hash $built
    if (-not (Present $wmr)) {
        New-Item -ItemType Directory -Path $wmr -ErrorAction Stop | Out-Null
    }
    NoLink $wmr
    $data = @{
        schema = 'wub.probe-install.v1'
        phase = 'prepared'
        filename = 'Wub.IntegrationProbe.dll'
        sha256 = $expected
    }
    # Preserve a journal BEFORE placing the mod in MelonLoader's scan folder.
    $data | ConvertTo-Json -Depth 4 |
        Set-Content -LiteralPath $journalTemp -Encoding utf8
    [IO.File]::Move($journalTemp, $journal)
    [IO.File]::Copy($built, $stage, $false)
    if ((Hash $stage) -ne $expected) {
        Fail 'STAGED_PROBE_HASH_MISMATCH_USE_RESTORE'
    }
    [IO.File]::Move($stage, $target)
    $data.phase = 'installed'
    $data | ConvertTo-Json -Depth 4 |
        Set-Content -LiteralPath $journalTemp -Encoding utf8
    Move-Item -LiteralPath $journalTemp -Destination $journal -Force
    Write-Host "[PASS] Probe installed: Mods/Wub.IntegrationProbe.dll"
    Write-Host "[SHA256] $expected"
    Write-Host "[NEXT] Start Data Center normally from authorized Steam install, then use 'wmr-native.exe game-probe --game-dir ...'."
    Write-Host "[RESTORE] Close Data Center, then Test-WubGameProbe.ps1 -Mode Restore -GameDir <game>."
    Write-Host "[SAFE] No third-party mod or save changed."
    exit 0
}

if ($Mode -eq 'Restore') {
    if (-not (Leaf $journal)) { Fail 'PROBE_JOURNAL_MISSING' }
    if ((Get-Item -LiteralPath $journal).Length -gt 8192) { Fail 'PROBE_JOURNAL_TOO_LARGE' }
    try { $data = Get-Content -LiteralPath $journal -Raw -Encoding utf8 | ConvertFrom-Json }
    catch { Fail 'PROBE_JOURNAL_UNREADABLE' }
    if ($data.schema -ne 'wub.probe-install.v1' -or
        $data.phase -notin @('prepared','installed') -or
        $data.filename -ne 'Wub.IntegrationProbe.dll' -or
        $data.sha256 -notmatch '^[a-f0-9]{64}$') {
        Fail 'PROBE_JOURNAL_UNTRUSTED'
    }
    if ((Present $target) -and (Present $stage)) {
        Fail 'PROBE_BOTH_STAGE_AND_TARGET_PRESENT'
    }
    $owned = if (Leaf $target) { $target } elseif (Leaf $stage) { $stage }
             else { Fail 'PROBE_FILE_MISSING_REVIEW_MANUALLY' }
    NoLink $owned
    if ((Hash $owned) -ne $data.sha256) { Fail 'PROBE_FILE_CHANGED_REFUSE_DELETION' }
    Remove-Item -LiteralPath $owned -Force
    Remove-Item -LiteralPath $journal -Force
    Write-Host "[PASS] Hash-verified WUB probe removed; all existing mods/plugins kept."
    Write-Host "[NOTE] Historical probe heartbeat may remain under UserData/Wmr/Probe; it is not considered live without the installed DLL."
    exit 0
}
