<# Read-only diagnosis of the previously verified temporary Data Center loader.
   No installing, restore, copying, Steam launch, DLL execution or game save access.
   Original MelonLoader deployment belongs to compat/melonloader/live_loader_smoke.py.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$GameDir,
    [string]$Workspace = (Join-Path $env:LOCALAPPDATA 'WasekuMelonLoaderCompat')
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function ExistsLeaf([string]$p) {
    return (Test-Path -LiteralPath $p -PathType Leaf)
}
function ExistsDir([string]$p) {
    return (Test-Path -LiteralPath $p -PathType Container)
}
function IsReparse([string]$p) {
    if (-not (Test-Path -LiteralPath $p)) { return $false }
    $item = Get-Item -LiteralPath $p -Force -ErrorAction Stop
    return (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0)
}
function OneFile([string]$base, [string]$relative) {
    return (ExistsLeaf (Join-Path $base $relative))
}

try {
    $phase = 'RESOLVE_GAME'
    $game = (Resolve-Path -LiteralPath $GameDir -ErrorAction Stop).ProviderPath
    if (-not (ExistsDir $game) -or (IsReparse $game) -or
        -not (OneFile $game 'Data Center.exe')) {
        throw 'INVALID_DATA_CENTER_GAME_DIRECTORY'
    }
    $phase = 'READ_LOADER_STATE'
    $backup = Join-Path $game '.waseku-live-loader-backup'
    $stateFile = Join-Path $backup 'state.json'
    $statePresent = ExistsLeaf $stateFile
    $statePhase = 'absent'
    $stateValid = $false
    if ($statePresent) {
        if (IsReparse $stateFile) {
            $statePhase = 'unsafe'
        } else {
            try {
                if ((Get-Item -LiteralPath $stateFile).Length -gt 65536) {
                    throw 'OVERSIZED_STATE'
                }
                $state = Get-Content -LiteralPath $stateFile -Raw -Encoding utf8 |
                    ConvertFrom-Json -ErrorAction Stop
                if ($state.schema -eq 1 -and $state.phase -in @('preparing', 'installed')) {
                    $statePhase = [string]$state.phase
                    $stateValid = $true
                } else { $statePhase = 'invalid' }
            } catch {
                $statePhase = 'invalid'
            }
        }
    }

    $phase = 'INSPECT_GAME_FILES'
    $melon = OneFile $game 'MelonLoader/net6/MelonLoader.dll'
    $interop = OneFile $game 'MelonLoader/net6/Il2CppInterop.Runtime.dll'
    $corlib = OneFile $game 'MelonLoader/Il2CppAssemblies/Il2Cppmscorlib.dll'
    $unity = OneFile $game 'MelonLoader/Il2CppAssemblies/UnityEngine.CoreModule.dll'
    $imgui = OneFile $game 'MelonLoader/Il2CppAssemblies/UnityEngine.IMGUIModule.dll'
    $proxy = OneFile $game 'version.dll'
    # $Host is a built-in read-only PowerShell variable (case-insensitive).
    # Never use $host as a local filename-check variable.
    $wmrHostDllPresent = OneFile $game 'Mods/Wmr.Host/Wmr.Host.dll'
    $hostJournal = OneFile $game 'UserData/Wmr/host-install.json'
    $gameRunning = @(Get-Process -Name 'Data Center' -ErrorAction SilentlyContinue).Count -gt 0

    $phase = 'INSPECT_BUILD_WORKSPACE'
    $workspacePresent = ExistsDir $Workspace
    $stageMelon = ($workspacePresent -and (OneFile $Workspace 'stage/MelonLoader/net6/MelonLoader.dll'))
    $candidateNative = ($workspacePresent -and (OneFile $Workspace 'native-candidate/version.dll'))
    $candidateManifest = ($workspacePresent -and (OneFile $Workspace 'native-candidate/waseku-native-manifest.json'))
    $candidateCpp2il = ($workspacePresent -and (OneFile $Workspace 'stage/MelonLoader/Dependencies/Il2CppAssemblyGenerator/Cpp2IL/Cpp2IL.exe'))

    $phase = 'CLASSIFY_STATE'
    $loaderReady = $melon -and $interop -and $corlib -and $unity -and
        $imgui -and $proxy -and $stateValid -and $statePhase -eq 'installed'
    $workspaceLayout = $stageMelon -and $candidateNative -and
        $candidateManifest -and $candidateCpp2il
    $backupConflict = (ExistsDir $backup) -or $statePresent
    $canReviewPrepare = ((-not $backupConflict) -and (-not $wmrHostDllPresent) -and (-not $hostJournal) -and (-not $gameRunning) -and (-not $melon) -and (-not $proxy) -and $workspaceLayout)
    $category = if ($loaderReady) {
        'REVERSIBLE_LOADER_PRESENT'
    } elseif ($backupConflict -and -not $loaderReady) {
        'INCOMPLETE_OR_CONFLICTING_LOADER_SESSION_REVIEW_MANUALLY'
    } elseif (-not $melon -and $workspaceLayout) {
        'LOADER_ABSENT_COMPILED_CANDIDATE_PRESENT'
    } elseif (-not $melon) {
        'LOADER_ABSENT_BUILD_CANDIDATE_UNCONFIRMED'
    } else {
        'LOADER_PARTIALLY_PRESENT_OR_UNVERIFIED'
    }
    $nextAction = if ($loaderReady) {
        'Build-Wmr.ps1 then Install-Wmr.ps1 -Mode Preview'
    } elseif ($backupConflict) {
        'STOP: examine existing backup and current Mods/UserData; NEVER run prepare or restore blindly'
    } elseif ($canReviewPrepare) {
        'Candidate files exist. Inspect compat/melonloader/live_loader_smoke.py prepare --live-test; it performs independent provenance preflight and may alter the game only with explicit consent.'
    } else {
        'Review workspace build provenance and original loader state before any installation'
    }
    $phase = 'BUILD_RESULT'
    $result = [ordered]@{
        schema='wmr.bootstrap.preflight.v1'
        category=$category
        game_executable_present=$true
        game_running=$gameRunning
        game_loader_dll_present=$melon
        game_loader_proxy_present=$proxy
        game_interop_dll_present=$interop
        game_il2cpp_corlib_present=$corlib
        game_unity_core_present=$unity
        game_unity_imgui_present=$imgui
        loader_backup_directory_present=(ExistsDir $backup)
        loader_state_present=$statePresent
        loader_state_phase=$statePhase
        loader_state_valid=$stateValid
        reversible_loader_ready=$loaderReady
        wmr_host_present=$wmrHostDllPresent
        wmr_host_install_journal_present=$hostJournal
        workspace_present=$workspacePresent
        workspace_staged_melonloader_dll_present=$stageMelon
        workspace_native_proxy_present=$candidateNative
        workspace_manifest_present=$candidateManifest
        workspace_cpp2il_present=$candidateCpp2il
        candidate_files_present_unverified=$workspaceLayout
        may_review_reversible_prepare=$canReviewPrepare
        data_center_saves_read_or_written=$false
        game_files_changed=$false
        next_action=$nextAction
    }
    $phase = 'SERIALIZE_RESULT'
    $result | ConvertTo-Json -Depth 6
} catch {
    $errorName = if ($_.Exception.Message -eq 'INVALID_DATA_CENTER_GAME_DIRECTORY') {
        'INVALID_DATA_CENTER_GAME_DIRECTORY'
    } else {
        'BOOTSTRAP_PREFLIGHT_READ_ERROR'
    }
    # Do not echo arbitrary exception messages: they may contain private paths.
    # Record the stable phase, .NET exception type, and source line instead.
    $exceptionType = $_.Exception.GetType().Name
    $errorLine = [int]$_.InvocationInfo.ScriptLineNumber
    @{
        schema='wmr.bootstrap.preflight.v1'
        category='ERROR'
        reason=$errorName
        error_phase=$phase
        exception_type=$exceptionType
        script_line=$errorLine
        game_files_changed=$false
        data_center_saves_read_or_written=$false
    } | ConvertTo-Json -Compress
    exit 2
}
