<# Read-only integration readiness report for Data Center / WUB.
   Combines the EXISTING loader, probe and headless Host preview checks.
   NEVER installs, repairs, launches, or modifies game files.
   Does NOT verify Steam ownership or any real MelonLoader callback.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$GameDir,
    [string]$Workspace = (Join-Path $env:LOCALAPPDATA 'WasekuMelonLoaderCompat')
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function GetJsonDiagnostic([string]$script, [string[]]$arguments) {
    # Isolation is intentional: both historical scripts use exit <n> for
    # errors, which must not terminate this aggregator's PowerShell session.
    $lines = @(& pwsh -NoProfile -File $script @arguments 2>$null)
    $code = $LASTEXITCODE
    if ($code -ne 0 -or $lines.Count -eq 0) { return $null }
    try {
        $json = ($lines -join [Environment]::NewLine) | ConvertFrom-Json -ErrorAction Stop
        if ($null -eq $json -or -not $json.schema) { return $null }
        return $json
    } catch { return $null }
}
function GetHeadlessPreview([string]$script, [string]$game) {
    # The installer Preview path has no write actions. Capture Write-Host
    # text emitted by a CHILD pwsh process as native stdout.
    $lines = @(& pwsh -NoProfile -File $script -Mode Preview -GameDir $game -HeadlessSmoke 2>$null)
    $code = $LASTEXITCODE
    if ($code -ne 0) { return 'HEADLESS_PREVIEW_UNAVAILABLE' }
    $message = $lines -join [Environment]::NewLine
    $match = [regex]::Match($message,
        '(?m)^\[WMR\] Headless smoke blocker: ([A-Z0-9_]+)\s*$')
    if (-not $match.Success) { return 'HEADLESS_PREVIEW_OUTPUT_INVALID' }
    return $match.Groups[1].Value
}
function Emit([object]$report, [int]$code = 0) {
    $report | ConvertTo-Json -Depth 7
    exit $code
}
$base = $PSScriptRoot
$bootstrapScript = Join-Path $base 'Test-WmrBootstrap.ps1'
$probeScript = Join-Path $base 'Test-WubGameProbe.ps1'
$hostScript = Join-Path $base 'Install-Wmr.ps1'
foreach ($script in @($bootstrapScript, $probeScript, $hostScript)) {
    if (-not (Test-Path -LiteralPath $script -PathType Leaf)) {
        throw 'WUB_READINESS_DEPENDENCY_MISSING'
    }
}
try {
    $game = (Resolve-Path -LiteralPath $GameDir -ErrorAction Stop).ProviderPath
    if (-not (Test-Path -LiteralPath (Join-Path $game 'Data Center.exe') -PathType Leaf)) {
        throw 'INVALID_GAME_ROOT'
    }
    if (((Get-Item -LiteralPath $game -Force).Attributes -band
          [IO.FileAttributes]::ReparsePoint) -ne 0) {
        throw 'UNSAFE_GAME_ROOT_REPARSE'
    }
} catch {
    Emit ([ordered]@{
        schema = 'wub.game-readiness.v1'
        mode = 'read_only'
        category = 'INVALID_OR_UNSAFE_GAME_ROOT'
        game_app_id = '4170200'
        steam_entitlement_verified = $false
        real_game_callbacks_verified = $false
        game_files_modified = $false
        game_saves_read_or_written = $false
        next_gate = 'STOP_VERIFY_GAME_PATH'
    }) 2
}
$bootstrap = GetJsonDiagnostic $bootstrapScript @('-GameDir', $game, '-Workspace', $Workspace)
$probe = GetJsonDiagnostic $probeScript @('-Mode', 'Status', '-GameDir', $game,
    '-Workspace', $Workspace)
$hostBlocker = GetHeadlessPreview $hostScript $game

$bootstrapValid = $null -ne $bootstrap -and
    $bootstrap.schema -eq 'wmr.bootstrap.preflight.v1' -and
    $bootstrap.category -ne 'ERROR'
$probeValid = $null -ne $probe -and
    $probe.schema -eq 'wub.probe.preflight.v1' -and
    $probe.mode -eq 'read_only' -and
    $probe.synthetic_fixture -eq $false

$foreign = @()
$foreignLoaderArtifacts = @()
if ($bootstrapValid) {
    $foreign = @($bootstrap.conflicting_proxy_names | Where-Object { $null -ne $_ })
    $foreignLoaderArtifacts = @(
        $bootstrap.foreign_loader_artifacts | Where-Object { $null -ne $_ })
} else {
    # Fail closed even if one of the nested JSON diagnostics is unavailable.
    foreach ($candidate in @('winmm.dll', 'winhttp.dll')) {
        if (Test-Path -LiteralPath (Join-Path $game $candidate)) {
            $foreign += $candidate
        }
    }
    foreach ($candidate in @('winmm.dllk', 'OnlineFix64.dll', 'OnlineFix.ini', 'dlllist.txt')) {
        if (Test-Path -LiteralPath (Join-Path $game $candidate)) {
            $foreignLoaderArtifacts += $candidate
        }
    }
}
$loaderReady = $bootstrapValid -and ($bootstrap.reversible_loader_ready -eq $true)
$probeBlocker = if ($probeValid) { [string]$probe.blocker } else {
    'PROBE_DIAGNOSTIC_UNAVAILABLE'
}
$probePreflightReady = $probeValid -and
    ($probe.ready_to_review_install -eq $true) -and
    ($probeBlocker -eq 'NONE')
$hostReceiptMatches = $hostBlocker -eq 'NONE'

$category = if ($foreign.Count -gt 0) { 'BLOCKED_FOREIGN_PROXY' }
    elseif ($foreignLoaderArtifacts.Count -gt 0) {
        'BLOCKED_THIRD_PARTY_LOADER'
    } elseif (-not $bootstrapValid) { 'BLOCKED_BOOTSTRAP_DIAGNOSTIC' }
    elseif (-not $loaderReady) { 'BOOTSTRAP_NOT_READY' }
    elseif (-not $probeValid) { 'BLOCKED_PROBE_DIAGNOSTIC' }
    elseif (-not $probePreflightReady) { 'PROBE_PREFLIGHT_BLOCKED' }
    else { 'PROBE_PREFLIGHT_REVIEWABLE' }

$nextGate = switch ($category) {
    'BLOCKED_FOREIGN_PROXY' {
        'STOP_KEEP_FOREIGN_DLLS_UNCHANGED_USE_SEPARATE_CLEAN_AUTHORIZED_STEAM_INSTALL'
        break
    }
    'BLOCKED_THIRD_PARTY_LOADER' {
        'STOP_KEEP_THIRD_PARTY_ARTIFACTS_UNCHANGED_USE_SEPARATE_CLEAN_AUTHORIZED_STEAM_INSTALL'
        break
    }
    'BLOCKED_BOOTSTRAP_DIAGNOSTIC' {
        'STOP_REVIEW_READ_ONLY_BOOTSTRAP_DIAGNOSTICS'
        break
    }
    'BOOTSTRAP_NOT_READY' {
        'REVIEW_CLEAN_AUTHORIZED_REVERSIBLE_LOADER_BOOTSTRAP'
        break
    }
    'BLOCKED_PROBE_DIAGNOSTIC' {
        'STOP_REVIEW_READ_ONLY_PROBE_DIAGNOSTICS'
        break
    }
    'PROBE_PREFLIGHT_BLOCKED' {
        'REVIEW_PROBE_PREFLIGHT_BLOCKER_BEFORE_ANY_INSTALL'
        break
    }
    default {
        'REVIEW_PROBE_IN_CLEAN_AUTHORIZED_TEST_ENVIRONMENT_NO_AUTOMATIC_INSTALL'
        break
    }
}
Emit ([ordered]@{
    schema = 'wub.game-readiness.v1'
    mode = 'read_only'
    game_app_id = '4170200'
    category = $category
    foreign_proxy_names = @($foreign)
    foreign_loader_artifacts = @($foreignLoaderArtifacts)
    bootstrap_category = if ($bootstrapValid) { [string]$bootstrap.category } else {
        'DIAGNOSTIC_UNAVAILABLE'
    }
    reversible_loader_ready = [bool]$loaderReady
    probe_blocker = $probeBlocker
    probe_preflight_ready_to_review = [bool]$probePreflightReady
    headless_build_blocker = $hostBlocker
    headless_receipt_matches_game_loader = [bool]$hostReceiptMatches
    headless_installation_authorized = $false
    real_game_callbacks_verified = $false
    steam_entitlement_verified = $false
    game_files_modified = $false
    game_saves_read_or_written = $false
    next_gate = $nextGate
})
