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
$compiled = Join-Path $runtime 'Wub.IntegrationProbe/bin/Release/net6.0/Wub.IntegrationProbe.dll'
$reference = Join-Path $env:LOCALAPPDATA 'WasekuMelonLoaderCompat/stage/MelonLoader/net6/MelonLoader.dll'
Require (Test-Path -LiteralPath $compiled -PathType Leaf) 'BUILD_PROBE_FIRST'
Require (Test-Path -LiteralPath $reference -PathType Leaf) 'MELONLOADER_STAGE_REFERENCE_MISSING'

$root = Join-Path ([IO.Path]::GetTempPath()) ('wub-probe-fixture-' + [guid]::NewGuid().ToString('N'))
$game = Join-Path $root 'FakeSteam/steamapps/common/Data Center'
$workspace = Join-Path $root 'FakeWorkspace'
try {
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

    $report = & $installer -Mode Status -GameDir $game -Workspace $workspace | ConvertFrom-Json
    Require ($LASTEXITCODE -eq 0) 'PREFLIGHT_SCRIPT_FAILED'
    Require ($report.ready_to_review_install -eq $true) 'PREFLIGHT_NOT_READY'
    Require ($report.blocker -eq 'NONE') 'UNEXPECTED_PREFLIGHT_BLOCKER'

    & $installer -Mode Install -GameDir $game -Workspace $workspace -AcceptRisk | Out-Host
    Require ($LASTEXITCODE -eq 0) 'INSTALL_FAILED'
    $placed = Join-Path $game 'Mods/Wub.IntegrationProbe.dll'
    $journal = Join-Path $game 'UserData/Wmr/probe-install.json'
    Require (Test-Path -LiteralPath $placed -PathType Leaf) 'INSTALLED_DLL_MISSING'
    Require (Test-Path -LiteralPath $journal -PathType Leaf) 'INSTALL_JOURNAL_MISSING'
    Require (((Get-FileHash $placed -Algorithm SHA256).Hash) -eq
             ((Get-FileHash $compiled -Algorithm SHA256).Hash)) 'INSTALLED_PROBE_HASH_MISMATCH'

    & $installer -Mode Restore -GameDir $game -Workspace $workspace | Out-Host
    Require ($LASTEXITCODE -eq 0) 'RESTORE_FAILED'
    Require (-not (Test-Path -LiteralPath $placed)) 'PROBE_NOT_REMOVED'
    Require (-not (Test-Path -LiteralPath $journal)) 'JOURNAL_NOT_REMOVED'
    Require (((Get-FileHash $legacy -Algorithm SHA256).Hash) -eq $legacyHash) 'EXISTING_PLUGIN_CHANGED'
    Write-Host "[PASS] Synthetic reversible install/restore, SHA256 and third-party plugin preservation."
    Write-Host "[SAFE] Only disposable temp fixtures were written. No Data Center executable, save, DLL or proxy modified."
} finally {
    if (Test-Path -LiteralPath $root) {
        Remove-Item -LiteralPath $root -Recurse -Force
    }
}
