<# Disposable, READ-ONLY regression for Test-WmrBootstrap.ps1.
   The fixture creates fake non-executable bytes ONLY beneath Windows TEMP.
   In particular, it does not call loader installers or touch a real game.
#>
[CmdletBinding()]
param()
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
function Require([bool]$ok, [string]$reason) {
    if (-not $ok) { throw "[WUB BOOTSTRAP FIXTURE] $reason" }
}
function Put([string]$name, [string]$value) {
    $file = Join-Path $game $name
    $parent = [IO.Path]::GetDirectoryName($file)
    New-Item -ItemType Directory -Force -Path $parent | Out-Null
    [IO.File]::WriteAllText($file, $value)
}
function Preflight {
    $json = & $bootstrap -GameDir $game -Workspace $workspace
    Require ($null -ne $json -and @($json).Count -gt 0) 'PREFLIGHT_EMPTY_RESPONSE'
    $result = ($json -join [Environment]::NewLine) | ConvertFrom-Json -ErrorAction Stop
    Require ($result.schema -eq 'wmr.bootstrap.preflight.v1') 'WRONG_PREFLIGHT_SCHEMA'
    Require ($result.game_files_changed -eq $false) 'PREFLIGHT_REPORTED_GAME_MUTATION'
    Require ($result.data_center_saves_read_or_written -eq $false) 'PREFLIGHT_REPORTED_SAVE_ACCESS'
    Require ($result.steam_ownership_verified -eq $false) 'PRETENDED_STEAM_OWNERSHIP'
    Require ($result.host_game_callbacks_verified -eq $false) 'PRETENDED_GAME_CALLBACK'
    return $result
}
$bootstrap = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../runtime/Test-WmrBootstrap.ps1'))
Require (Test-Path -LiteralPath $bootstrap -PathType Leaf) 'BOOTSTRAP_SCRIPT_MISSING'
$root = Join-Path ([IO.Path]::GetTempPath()) ('wub-bootstrap-fixture-' + [guid]::NewGuid().ToString('N'))
$game = Join-Path $root 'FakeSteam/steamapps/common/Data Center'
$workspace = Join-Path $root 'no-workspace'
try {
    Put 'Data Center.exe' 'WUB_FAKE_EXE_NOT_EXECUTED'
    Put 'version.dll' 'WUB_FAKE_VERSION_PROXY_NOT_EXECUTED'
    Put 'MelonLoader/net6/MelonLoader.dll' 'WUB_FAKE_MANAGED_LOADER_NOT_EXECUTED'
    Put 'MelonLoader/net6/Il2CppInterop.Runtime.dll' 'WUB_FAKE_INTEROP_NOT_EXECUTED'
    Put 'MelonLoader/Il2CppAssemblies/Il2Cppmscorlib.dll' 'WUB_FAKE_MSCORLIB_NOT_EXECUTED'
    Put 'MelonLoader/Il2CppAssemblies/UnityEngine.CoreModule.dll' 'WUB_FAKE_UNITY_CORE_NOT_EXECUTED'
    Put 'MelonLoader/Il2CppAssemblies/UnityEngine.IMGUIModule.dll' 'WUB_FAKE_UNITY_GUI_NOT_EXECUTED'
    Put '.waseku-live-loader-backup/state.json' '{"schema":1,"phase":"installed"}'
    Put 'UserData/Saves/keep-user-save.txt' 'WUB_TEST_SAVE_NEVER_ACCESSED'
    $preserve = @(
        Get-ChildItem -LiteralPath $game -Recurse -File -Force |
            ForEach-Object {
                [pscustomobject]@{
                    Path = $_.FullName
                    Sha256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash
                }
            }
    )

    $clean = Preflight
    Require ($clean.reversible_loader_ready -eq $true) 'CLEAN_LAYOUT_REJECTED'
    Require ($clean.alternate_proxy_conflict -eq $false) 'FOREIGN_PROXY_INVENTED'
    Require ($clean.category -eq 'REVERSIBLE_LOADER_PRESENT') 'CLEAN_CATEGORY_WRONG'
    Write-Host '[PASS] Structurally complete synthetic loader recognized (not authorization or runtime proof).'

    foreach ($proxy in @('winmm.dll', 'winhttp.dll')) {
        $path = Join-Path $game $proxy
        try {
            [IO.File]::WriteAllText($path, 'WUB_FAKE_FOREIGN_PROXY_NOT_EXECUTED')
            $foreign = Preflight
            Require ($foreign.alternate_proxy_conflict -eq $true) 'FOREIGN_PROXY_NOT_DETECTED'
            Require ($foreign.reversible_loader_ready -eq $false) 'FOREIGN_PROXY_STILL_LOADER_READY'
            Require ($foreign.category -eq 'ALTERNATE_PROXY_PRESENT_REQUIRES_REVIEW') 'FOREIGN_PROXY_PRIORITY_WRONG'
            Require (($foreign.conflicting_proxy_names -contains $proxy)) 'FOREIGN_PROXY_NAME_MISSING'
            Require ($foreign.next_action.StartsWith('STOP:')) 'FOREIGN_PROXY_MISSING_STOP'
            Require ($foreign.may_review_reversible_prepare -eq $false) 'UNSAFE_PREPARE_ALLOWED'
        } finally {
            if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Force }
        }
        Write-Host "[PASS] Conflict $proxy blocks a complete synthetic loader without modifying it."
    }

    foreach ($artifact in @('winmm.dllk', 'OnlineFix64.dll', 'OnlineFix.ini', 'dlllist.txt')) {
        $path = Join-Path $game $artifact
        try {
            [IO.File]::WriteAllText($path, 'WUB_FAKE_DORMANT_LOADER_FILE_NOT_EXECUTED')
            $report = Preflight
            Require ($report.alternate_proxy_conflict -eq $false) 'DORMANT_FILE_CALLED_ACTIVE_PROXY'
            Require ($report.foreign_loader_conflict -eq $true) 'DORMANT_FILE_NOT_DETECTED'
            Require ($report.reversible_loader_ready -eq $false) 'DORMANT_FILE_LOADER_READY'
            Require ($report.category -eq 'THIRD_PARTY_LOADER_FILES_REQUIRES_REVIEW') (
                'DORMANT_FILE_CATEGORY_WRONG')
            Require (@($report.foreign_loader_artifacts).Contains($artifact)) (
                'DORMANT_FILE_MISSING_FROM_REPORT')
            Require ($report.may_review_reversible_prepare -eq $false) (
                'DORMANT_FILE_ALLOWED_BOOTSTRAP_PREPARE')
            Require ($report.next_action.StartsWith('STOP:')) 'DORMANT_FILE_NO_STOP'
        } finally {
            if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Force }
        }
        Write-Host "[PASS] Unreviewed loader artifact $artifact blocks clean smoke."
    }

    $missing = Join-Path $game 'MelonLoader/Il2CppAssemblies/UnityEngine.IMGUIModule.dll'
    Rename-Item -LiteralPath $missing -NewName 'UnityEngine.IMGUIModule.dll.fake-missing'
    try {
        $incomplete = Preflight
        Require ($incomplete.reversible_loader_ready -eq $false) 'PARTIAL_LOADER_READY'
        Require ($incomplete.category -eq 'INCOMPLETE_OR_CONFLICTING_LOADER_SESSION_REVIEW_MANUALLY') 'PARTIAL_CATEGORY_WRONG'
    } finally {
        Rename-Item -LiteralPath ($missing + '.fake-missing') -NewName 'UnityEngine.IMGUIModule.dll'
    }
    Write-Host '[PASS] Missing interop file is not classified as ready.'

    foreach ($file in $preserve) {
        Require (Test-Path -LiteralPath $file.Path -PathType Leaf) 'PREEXISTING_FILE_DELETED'
        $current = (Get-FileHash -LiteralPath $file.Path -Algorithm SHA256).Hash
        Require ($current -eq $file.Sha256) 'PREEXISTING_FILE_MODIFIED'
    }
    Write-Host '[PASS] All original fixture DLL and save hashes unchanged.'
    Write-Host '[SAFE] No Data Center executable, real loader, third-party proxy, mod or save touched.'
} finally {
    if (Test-Path -LiteralPath $root) {
        Remove-Item -LiteralPath $root -Recurse -Force
    }
}
