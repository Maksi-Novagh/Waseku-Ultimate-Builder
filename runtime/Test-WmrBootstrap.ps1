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

function InspectForeignLoaderArtifacts([string]$gameRoot) {
    # These are file-presence indicators, NOT proof a particular DLL is loaded.
    # Require review even if the original winmm.dll is no longer present.
    $found = @()
    foreach ($name in @('winmm.dllk', 'OnlineFix64.dll', 'OnlineFix.ini', 'dlllist.txt')) {
        $path = Join-Path $gameRoot $name
        if ($null -ne (Get-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue)) {
            $found += $name
        }
    }
    return $found
}
function InspectAlternateProxies([string]$gameRoot) {
    $records = @()
    # These are the exact DLL names blocked by live_loader_smoke.py.
    foreach ($name in @('winhttp.dll', 'winmm.dll')) {
        $path = Join-Path $gameRoot $name
        $entry = Get-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue
        if ($null -eq $entry) { continue }
        $reparse = (($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0)
        $detail = [ordered]@{
            name = $name
            bytes = $null
            sha256 = $null
            signature_status = 'NOT_CHECKED'
            claimed_company = $null
            claimed_product = $null
            inspection = 'NOT_INSPECTED'
            reparse_point = $reparse
        }
        if ($reparse -or $entry.PSIsContainer) {
            $detail.inspection = 'UNSAFE_LINK_OR_NOT_A_REGULAR_FILE'
        } else {
            $detail.bytes = [int64]$entry.Length
            if ($detail.bytes -gt 134217728) {
                $detail.inspection = 'FILE_TOO_LARGE_FOR_HASH'
            } else {
                try {
                    $detail.sha256 = (Get-FileHash -LiteralPath $path -Algorithm SHA256 -ErrorAction Stop).Hash.ToLowerInvariant()
                    $detail.inspection = 'READ_ONLY_HASH_OK'
                } catch {
                    $detail.inspection = 'HASH_UNAVAILABLE'
                }
            }
            try {
                $signature = Get-AuthenticodeSignature -LiteralPath $path -ErrorAction Stop
                $detail.signature_status = [string]$signature.Status
            } catch {
                $detail.signature_status = 'UNAVAILABLE'
            }
            try {
                $version = $entry.VersionInfo
                if ($null -ne $version) {
                    $detail.claimed_company = [string]$version.CompanyName
                    $detail.claimed_product = [string]$version.ProductName
                }
            } catch {
                # PE version resources can be missing or malformed.
            }
        }
        $records += [pscustomobject]$detail
    }
    return $records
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
    $alternateProxies = @(InspectAlternateProxies $game)
    $alternateProxyNames = @($alternateProxies | ForEach-Object { $_.name })
    $alternateProxyConflict = ($alternateProxies.Count -gt 0)
    $foreignLoaderArtifacts = @(InspectForeignLoaderArtifacts $game)
    $foreignLoaderConflict = ($alternateProxyConflict -or $foreignLoaderArtifacts.Count -gt 0)
    $gameRunning = @(Get-Process -Name 'Data Center' -ErrorAction SilentlyContinue).Count -gt 0

    $phase = 'INSPECT_BUILD_WORKSPACE'
    $workspacePresent = ExistsDir $Workspace
    $stageMelon = ($workspacePresent -and (OneFile $Workspace 'stage/MelonLoader/net6/MelonLoader.dll'))
    $candidateNative = ($workspacePresent -and (OneFile $Workspace 'native-candidate/version.dll'))
    $candidateManifest = ($workspacePresent -and (OneFile $Workspace 'native-candidate/waseku-native-manifest.json'))
    $candidateCpp2il = ($workspacePresent -and (OneFile $Workspace 'stage/MelonLoader/Dependencies/Il2CppAssemblyGenerator/Cpp2IL/Cpp2IL.exe'))

    $phase = 'CLASSIFY_STATE'
    # A structurally complete reversible loader is NOT usable when
    # another proxy owns the game's DLL bootstrap path. Keep this condition
    # identical in spirit to the native preflight and probe installer.
    $loaderReady = $melon -and $interop -and $corlib -and $unity -and
        $imgui -and $proxy -and $stateValid -and $statePhase -eq 'installed' -and
        (-not $foreignLoaderConflict)
    $workspaceLayout = $stageMelon -and $candidateNative -and
        $candidateManifest -and $candidateCpp2il
    $backupConflict = (ExistsDir $backup) -or $statePresent
    $canReviewPrepare = ((-not $backupConflict) -and (-not $wmrHostDllPresent) -and (-not $hostJournal) -and (-not $gameRunning) -and (-not $melon) -and (-not $proxy) -and (-not $foreignLoaderConflict) -and $workspaceLayout)
    $category = if ($alternateProxyConflict) {
        'ALTERNATE_PROXY_PRESENT_REQUIRES_REVIEW'
    } elseif ($foreignLoaderArtifacts.Count -gt 0) {
        'THIRD_PARTY_LOADER_FILES_REQUIRES_REVIEW'
    } elseif ($loaderReady) {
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
    $nextAction = if ($alternateProxyConflict) {
        'STOP: inspect alternate DLL proxy origin; do not rename, remove, or bypass this guard'
    } elseif ($foreignLoaderArtifacts.Count -gt 0) {
        'STOP: third-party loader support files remain; do not rename, remove or reuse. Use a separate clean authorized Steam installation'
    } elseif ($loaderReady) {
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
        alternate_proxy_conflict=$alternateProxyConflict
        foreign_loader_artifacts=$foreignLoaderArtifacts
        foreign_loader_conflict=$foreignLoaderConflict
        conflicting_proxy_names=$alternateProxyNames
        conflicting_proxy_files=$alternateProxies
        game_interop_dll_present=$interop
        game_il2cpp_corlib_present=$corlib
        game_unity_core_present=$unity
        game_unity_imgui_present=$imgui
        loader_backup_directory_present=(ExistsDir $backup)
        loader_state_present=$statePresent
        loader_state_phase=$statePhase
        loader_state_valid=$stateValid
        reversible_loader_ready=$loaderReady
        # These checks validate structural preflight only. Steam entitlement,
        # proxy provenance, and actual in-game callbacks cannot be inferred.
        game_runtime_verified=$false
        steam_ownership_verified=$false
        host_game_callbacks_verified=$false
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
