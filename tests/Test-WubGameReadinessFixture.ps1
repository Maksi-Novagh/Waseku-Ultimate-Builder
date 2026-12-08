<# Disposable read-only regression for the combined WUB readiness reporter.
   No live game or mod loader is accessed; synthetic placeholder bytes only.
#>
[CmdletBinding()]
param()
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
function Require([bool]$ok, [string]$reason) {
    if (-not $ok) { throw "[WUB READINESS FIXTURE] $reason" }
}
function Put([string]$name, [string]$value) {
    $file = Join-Path $game $name
    New-Item -ItemType Directory -Force -Path ([IO.Path]::GetDirectoryName($file)) |
        Out-Null
    [IO.File]::WriteAllText($file, $value)
}
function Inspect {
    $lines = @(& pwsh -NoProfile -File $diagnostic -GameDir $game -Workspace $workspace 2>&1)
    Require ($LASTEXITCODE -eq 0) 'READINESS_COMMAND_FAILED'
    $result = ($lines -join [Environment]::NewLine) | ConvertFrom-Json -ErrorAction Stop
    Require ($result.schema -eq 'wub.game-readiness.v1') 'WRONG_SCHEMA'
    Require ($result.mode -eq 'read_only') 'REPORT_NOT_READ_ONLY'
    Require ($result.game_files_modified -eq $false) 'FALSE_MODIFICATION_CLAIM'
    Require ($result.game_saves_read_or_written -eq $false) 'SAVE_ACCESS_CLAIM'
    Require ($result.steam_entitlement_verified -eq $false) 'FALSE_STEAM_ENTITLEMENT'
    Require ($result.real_game_callbacks_verified -eq $false) 'FALSE_CALLBACK_PROOF'
    Require ($result.headless_installation_authorized -eq $false) 'FALSE_AUTHORIZATION'
    return $result
}
$diagnostic = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../runtime/Get-WubGameReadiness.ps1'))
Require (Test-Path -LiteralPath $diagnostic -PathType Leaf) 'READINESS_REPORTER_MISSING'
$root = Join-Path ([IO.Path]::GetTempPath()) (
    'wub-readiness-fixture-' + [guid]::NewGuid().ToString('N'))
$game = Join-Path $root 'FakeSteam/steamapps/common/Data Center'
$workspace = Join-Path $root 'unused-workspace'
try {
    Put 'Data Center.exe' 'NONEXECUTABLE_FAKE_GAME'
    Put 'version.dll' 'NONEXECUTABLE_FAKE_VERSION_PROXY'
    Put 'MelonLoader/net6/MelonLoader.dll' 'NONEXECUTABLE_FAKE_MELON'
    Put 'MelonLoader/net6/Il2CppInterop.Runtime.dll' 'NONEXECUTABLE_FAKE_INTEROP'
    Put 'MelonLoader/Il2CppAssemblies/Il2Cppmscorlib.dll' 'NONEXECUTABLE_FAKE_MSCORLIB'
    Put 'MelonLoader/Il2CppAssemblies/UnityEngine.CoreModule.dll' 'NONEXECUTABLE_FAKE_UNITY'
    Put 'MelonLoader/Il2CppAssemblies/UnityEngine.IMGUIModule.dll' 'NONEXECUTABLE_FAKE_IMGUI'
    Put '.waseku-live-loader-backup/state.json' '{"schema":1,"phase":"installed"}'
    Put 'Mods/existing-mod.txt' 'KEEP_EXISTING_MOD'
    Put 'Plugins/existing-plugin.txt' 'KEEP_EXISTING_PLUGIN'
    Put 'UserData/Saves/user-save.sav' 'KEEP_EXISTING_SAVE'
    $preserve = @(
        Get-ChildItem -LiteralPath $game -Recurse -File -Force |
            ForEach-Object {
                [pscustomobject]@{
                    Path = $_.FullName
                    Sha256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash
                }
            }
    )

    $clean = Inspect
    Require ($clean.category -eq 'PROBE_PREFLIGHT_BLOCKED') 'CLEAN_LAYOUT_CATEGORY'
    Require ($clean.reversible_loader_ready -eq $true) 'SYNTHETIC_LOADER_NOT_READY'
    Require ($clean.probe_preflight_ready_to_review -eq $false) 'FAKE_PROBE_WAS_APPROVED'
    Require ($clean.headless_receipt_matches_game_loader -eq $false) (
        'FAKE_LOADER_MATCHED_REAL_RECEIPT')
    Write-Host '[PASS] Structurally complete synthetic loader stays blocked at probe preflight.'

    foreach ($name in @('winmm.dll', 'winhttp.dll')) {
        $path = Join-Path $game $name
        try {
            [IO.File]::WriteAllText($path, 'NONEXECUTABLE_FAKE_FOREIGN_PROXY')
            $report = Inspect
            Require ($report.category -eq 'BLOCKED_FOREIGN_PROXY') (
                'FOREIGN_PROXY_NOT_TOP_PRIORITY: ' + $name)
            Require ($report.reversible_loader_ready -eq $false) (
                'FOREIGN_PROXY_LOADER_STILL_READY: ' + $name)
            Require (@($report.foreign_proxy_names).Contains($name)) (
                'FOREIGN_PROXY_MISSING_FROM_REPORT: ' + $name)
            Require ($report.next_gate.StartsWith('STOP_KEEP_FOREIGN_DLLS_UNCHANGED')) (
                'FOREIGN_PROXY_DID_NOT_STOP')
        } finally {
            if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Force }
        }
        Write-Host "[PASS] $name blocks all later integration stages."
    }

    foreach ($artifact in @('winmm.dllk', 'OnlineFix64.dll', 'OnlineFix.ini', 'dlllist.txt')) {
        $path = Join-Path $game $artifact
        try {
            [IO.File]::WriteAllText($path, 'NONEXECUTABLE_THIRD_PARTY_LOADER_REMNANT')
            $report = Inspect
            Require ($report.category -eq 'BLOCKED_THIRD_PARTY_LOADER') (
                'THIRD_PARTY_REMNANT_WAS_NOT_BLOCKED')
            Require (@($report.foreign_proxy_names).Count -eq 0) (
                'REMNANT_MISIDENTIFIED_AS_ACTIVE_PROXY')
            Require (@($report.foreign_loader_artifacts).Contains($artifact)) (
                'REMNANT_NOT_IN_READINESS_INVENTORY')
            Require ($report.reversible_loader_ready -eq $false) (
                'REMNANT_APPROVED_REVERSIBLE_LOADER')
            Require ($report.next_gate.StartsWith('STOP_KEEP_THIRD_PARTY_ARTIFACTS')) (
                'REMNANT_FAILED_TO_STOP_INSTALL')
        } finally {
            if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Force }
        }
        Write-Host "[PASS] Read-only readiness refuses $artifact remnants."
    }

    $interop = Join-Path $game 'MelonLoader/Il2CppAssemblies/UnityEngine.IMGUIModule.dll'
    Rename-Item -LiteralPath $interop -NewName 'UnityEngine.IMGUIModule.dll.not-present'
    try {
        $incomplete = Inspect
        Require ($incomplete.category -eq 'BOOTSTRAP_NOT_READY') (
            'INCOMPLETE_LOADER_REPORTED_READY')
        Require ($incomplete.reversible_loader_ready -eq $false) (
            'INCOMPLETE_INTEROP_LOADER_READY')
    } finally {
        Rename-Item -LiteralPath ($interop + '.not-present') -NewName (
            'UnityEngine.IMGUIModule.dll')
    }
    Write-Host '[PASS] Incomplete MelonLoader interop is not ready.'

    foreach ($file in $preserve) {
        Require (Test-Path -LiteralPath $file.Path -PathType Leaf) (
            'EXISTING_FILE_WAS_DELETED')
        $currentHash = (Get-FileHash -LiteralPath $file.Path -Algorithm SHA256).Hash
        Require ($currentHash -eq $file.Sha256) 'EXISTING_FILE_MODIFIED'
    }
    Write-Host '[PASS] All existing synthetic files and saves unchanged.'
    Write-Host '[SAFE] No real Data Center files, DLLs, loader, mods or saves accessed.'
} finally {
    if (Test-Path -LiteralPath $root) { Remove-Item -LiteralPath $root -Recurse -Force }
}
