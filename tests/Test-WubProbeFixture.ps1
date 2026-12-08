<# Disposable, offline test of the WUB probe's SHA-256 journaled installation.
   NEVER runs or launches a game, mod DLL, Unity code or third-party loader.
   Creates fake Data Center files ONLY under a new temporary directory.
#>
[CmdletBinding()]
param()
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
function Require([bool]$condition, [string]$message) {
    if (-not $condition) { throw "[WUB FIXTURE] $message" }
}
$runtime = (Resolve-Path (Join-Path $PSScriptRoot '..\runtime')).ProviderPath
$installer = Join-Path $runtime 'Test-WubGameProbe.ps1'
# Deliberately use non-executable synthetic byte content. This tests
# journaled file handling without requiring .NET, source patches, or DLL builds.
$root = Join-Path ([IO.Path]::GetTempPath()) ('wub-probe-fixture-' + [guid]::NewGuid().ToString('N'))
$compiled = Join-Path $root 'WUB-FIXTURE-NONEXECUTABLE-DLL.txt'
$reference = Join-Path $root 'FAKE-NONEXECUTABLE-MELONLOADER.txt'
$game = Join-Path $root 'FakeSteam/steamapps/common/Data Center'
$workspace = Join-Path $root 'FakeWorkspace'
try {
    New-Item -ItemType Directory -Force -Path $root | Out-Null
    'WUB_PROBE_FIXTURE_V1' | Set-Content -LiteralPath (
        Join-Path $root 'WUB_PROBE_FIXTURE_ONLY.txt') -Encoding ascii
    'MZ_WUB_FAKE_PROBE_FIXTURE_DO_NOT_EXECUTE' |
        Set-Content -LiteralPath $compiled -Encoding ascii
    'MZ_WUB_FAKE_MELONLOADER_FIXTURE_DO_NOT_EXECUTE' |
        Set-Content -LiteralPath $reference -Encoding ascii
    foreach ($sub in @('Mods', 'Plugins', 'UserData',
                       'MelonLoader/net6', '.waseku-live-loader-backup')) {
        New-Item -ItemType Directory -Path (Join-Path $game $sub) -Force | Out-Null
    }
    $fakeReference = Join-Path $workspace 'stage/MelonLoader/net6/MelonLoader.dll'
    New-Item -ItemType Directory -Path (Split-Path $fakeReference -Parent) -Force | Out-Null
    Copy-Item -LiteralPath $reference -Destination $fakeReference
    Copy-Item -LiteralPath $reference -Destination (Join-Path $game 'MelonLoader/net6/MelonLoader.dll')
    Set-Content -LiteralPath (Join-Path $game 'Data Center.exe') -Value 'FAKE FIXTURE NEVER EXECUTED'
    Set-Content -LiteralPath (Join-Path $game 'version.dll') -Value 'FAKE FIXTURE NEVER EXECUTED'
    '{"schema":1,"phase":"installed"}' | Set-Content -LiteralPath (
        Join-Path $game '.waseku-live-loader-backup/state.json')
    $legacy = Join-Path $game 'Plugins/KeepExistingPlugin.dll'
    Set-Content -LiteralPath $legacy -Value 'existing mod must remain unchanged'
    $legacyHash = (Get-FileHash -LiteralPath $legacy -Algorithm SHA256).Hash

    $report = & $installer -Mode Status -GameDir $game -Workspace $workspace -FixtureOnly | ConvertFrom-Json
    Require ($LASTEXITCODE -eq 0) 'PREFLIGHT_SCRIPT_FAILED'
    Require ($report.synthetic_fixture -eq $true) 'FIXTURE_MODE_NOT_REPORTED'
    Require ($report.ready_to_review_install -eq $true) 'PREFLIGHT_NOT_READY'
    Require ($report.blocker -eq 'NONE') 'UNEXPECTED_PREFLIGHT_BLOCKER'

    foreach ($artifact in @('winmm.dllk', 'OnlineFix64.dll', 'OnlineFix.ini', 'dlllist.txt')) {
        $path = Join-Path $game $artifact
        try {
            [IO.File]::WriteAllText($path, 'WUB_FAKE_THIRD_PARTY_LOADER_NOT_EXECUTED')
            $blocked = & $installer -Mode Status -GameDir $game -Workspace $workspace -FixtureOnly |
                ConvertFrom-Json
            Require ($LASTEXITCODE -eq 0) 'THIRD_PARTY_PREFLIGHT_SCRIPT_FAILED'
            Require ($blocked.blocker -eq 'THIRD_PARTY_LOADER_ARTIFACTS_REQUIRE_REVIEW') (
                'THIRD_PARTY_ARTIFACT_NOT_BLOCKED')
            Require ($blocked.ready_to_review_install -eq $false) (
                'THIRD_PARTY_ARTIFACT_ALLOWED_PROBE')
            Require (@($blocked.foreign_loader_artifacts).Contains($artifact)) (
                'THIRD_PARTY_ARTIFACT_NOT_REPORTED')
        } finally {
            if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Force }
        }
        Write-Host "[PASS] Probe preflight refuses $artifact remnants."
    }

    & $installer -Mode Install -GameDir $game -Workspace $workspace -FixtureOnly -AcceptRisk | Out-Host
    Require ($LASTEXITCODE -eq 0) 'INSTALL_FAILED'
    $placed = Join-Path $game 'Mods/Wub.IntegrationProbe.dll'
    $journal = Join-Path $game 'UserData/Wmr/probe-install.json'
    Require (Test-Path -LiteralPath $placed -PathType Leaf) 'INSTALLED_DLL_MISSING'
    Require (Test-Path -LiteralPath $journal -PathType Leaf) 'INSTALL_JOURNAL_MISSING'
    Require (((Get-FileHash $placed -Algorithm SHA256).Hash) -eq
             ((Get-FileHash $compiled -Algorithm SHA256).Hash)) 'INSTALLED_PROBE_HASH_MISMATCH'

    & $installer -Mode Restore -GameDir $game -Workspace $workspace -FixtureOnly | Out-Host
    Require ($LASTEXITCODE -eq 0) 'RESTORE_FAILED'
    Require (-not (Test-Path -LiteralPath $placed)) 'PROBE_NOT_REMOVED'
    Require (-not (Test-Path -LiteralPath $journal)) 'JOURNAL_NOT_REMOVED'
    Require (((Get-FileHash $legacy -Algorithm SHA256).Hash) -eq $legacyHash) 'EXISTING_PLUGIN_CHANGED'
    Write-Host "[PASS] Synthetic reversible install/restore, SHA256 and third-party plugin preservation."
    Write-Host "[SAFE] No C# probe, .NET SDK, MelonLoader binaries or real game required."
    Write-Host "[SAFE] Only disposable temp fixtures were written. No Data Center executable, save, DLL or proxy modified."
} finally {
    if (Test-Path -LiteralPath $root) {
        Remove-Item -LiteralPath $root -Recurse -Force
    }
}
