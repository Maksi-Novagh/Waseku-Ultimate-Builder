<# Disposable offline verification for the WMR Host installer and its
   SHA-256 journal rollback. No game code, MelonLoader, or DLL is executed.
   All fake files live in a new random directory under Windows TEMP.
#>
[CmdletBinding()]
param()
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
# Failed child PowerShell calls are an EXPECTED part of this test.
$PSNativeCommandUseErrorActionPreference = $false

function Require([bool]$condition, [string]$reason) {
    if (-not $condition) { throw "[WUB HOST FIXTURE] $reason" }
}
function Put([string]$path, [string]$content) {
    $directory = [IO.Path]::GetDirectoryName($path)
    New-Item -ItemType Directory -Force -Path $directory | Out-Null
    [IO.File]::WriteAllText($path, $content)
}
function ExpectBlocked([string]$mode, [bool]$acceptRisk, [string]$expectedReason,
                       [bool]$headlessSmoke = $false) {
    $arguments = @('-NoProfile', '-File', $installer, '-Mode', $mode,
                   '-GameDir', $game, '-FixtureOnly')
    if ($acceptRisk) { $arguments += '-AcceptRisk' }
    if ($headlessSmoke) { $arguments += '-HeadlessSmoke' }
    $message = & pwsh @arguments 2>&1
    Require ($LASTEXITCODE -eq 2) ("EXPECTED_FAILURE_NOT_RETURNED: " + $expectedReason)
    Require ((($message | Out-String) -match [regex]::Escape($expectedReason))) (
        "UNEXPECTED_REFUSAL_REASON: " + $expectedReason)
}
function VerifyOriginalFiles {
    foreach ($original in $preserved) {
        Require (Test-Path -LiteralPath $original.Path -PathType Leaf) 'EXISTING_FILE_WAS_DELETED'
        $hash = (Get-FileHash -LiteralPath $original.Path -Algorithm SHA256).Hash
        Require ($hash -eq $original.Sha256) 'EXISTING_FILE_WAS_MODIFIED'
    }
}

$installer = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../runtime/Install-Wmr.ps1'))
Require (Test-Path -LiteralPath $installer -PathType Leaf) 'HOST_INSTALLER_NOT_FOUND'
$root = Join-Path ([IO.Path]::GetTempPath()) ('wub-host-fixture-' + [guid]::NewGuid().ToString('N'))
$game = Join-Path $root 'FakeSteam/steamapps/common/Data Center'
$source = Join-Path $root 'FakeBuild/Release/net6.0'
$target = Join-Path $game 'Mods/Wmr.Host'
$pending = Join-Path $game 'Mods/.Wmr.Host-stage'
$journal = Join-Path $game 'UserData/Wmr/host-install.json'
$state = Join-Path $game '.waseku-live-loader-backup/state.json'
try {
    Put (Join-Path $root 'WUB_HOST_FIXTURE_ONLY.txt') 'WUB_HOST_FIXTURE_V1'
    Put (Join-Path $game 'Data Center.exe') 'FAKE_DATA_CENTER_EXE_DO_NOT_EXECUTE'
    Put (Join-Path $game 'MelonLoader/net6/MelonLoader.dll') 'FAKE_MELONLOADER_DO_NOT_EXECUTE'
    Put (Join-Path $game 'version.dll') 'FAKE_PROXY_DO_NOT_EXECUTE'
    Put $state '{"schema":1,"phase":"installed"}'
    Put (Join-Path $game 'Plugins/KeepExistingPlugin.dll') 'THIRD_PARTY_PLUGIN_KEEP'
    Put (Join-Path $game 'Mods/KeepExistingMod.dll') 'THIRD_PARTY_MOD_KEEP'
    Put (Join-Path $game 'UserData/Saves/user-save.sav') 'USER_SAVE_NEVER_TOUCH'
    Put (Join-Path $game 'UserData/Wmr/keep-user-notes.txt') 'USER_DATA_NEVER_TOUCH'
    Put (Join-Path $source 'Wmr.Host.dll') 'FAKE_WMR_HOST_DLL_NOT_EXECUTED'
    Put (Join-Path $source 'Wmr.SDK.dll') 'FAKE_WMR_SDK_DLL_NOT_EXECUTED'

    $preserved = @(
        Get-ChildItem -LiteralPath $game -Recurse -File -Force |
            ForEach-Object {
                [pscustomobject]@{
                    Path = $_.FullName
                    Sha256 = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash
                }
            }
    )
    # Preview writes diagnostics via Write-Host (PowerShell information stream 6).
    # Capture that stream explicitly; 4>&1 captures verbose, not Write-Host.
    $preview = & $installer -Mode Preview -GameDir $game -FixtureOnly 6>&1 |
        Out-String
    Require ($LASTEXITCODE -eq 0) 'PREVIEW_FAILED'
    Require (-not (Test-Path -LiteralPath $target)) 'PREVIEW_CREATED_HOST'
    Require (-not (Test-Path -LiteralPath $journal)) 'PREVIEW_CREATED_JOURNAL'
    Write-Host '[PASS] Preview remains read-only on a structurally ready fixture.'

    ExpectBlocked 'Install' $false 'EXPLICIT_ACCEPT_RISK_REQUIRED_FOR_INSTALL'
    Require (-not (Test-Path -LiteralPath $target)) 'NO_CONSENT_CREATED_HOST'
    Write-Host '[PASS] Host install requires explicit consent.'

    $foreign = Join-Path $game 'winmm.dll'
    try {
        Put $foreign 'FAKE_FOREIGN_PROXY_DO_NOT_EXECUTE'
        ExpectBlocked 'Install' $true 'OTHER_PROXY_DLL_PRESENT_REQUIRES_REVIEW'
        Require (-not (Test-Path -LiteralPath $target)) 'PROXY_CONFLICT_CREATED_HOST'
    } finally {
        if (Test-Path -LiteralPath $foreign) { Remove-Item -LiteralPath $foreign -Force }
    }
    Write-Host '[PASS] Foreign winmm.dll blocks Host installation.'

    foreach ($artifact in @('winmm.dllk', 'OnlineFix64.dll', 'OnlineFix.ini', 'dlllist.txt')) {
        $path = Join-Path $game $artifact
        try {
            Put $path 'FAKE_THIRD_PARTY_LOADER_REMNANT_NOT_EXECUTED'
            ExpectBlocked 'Install' $true 'THIRD_PARTY_LOADER_ARTIFACTS_REQUIRE_REVIEW'
            Require (-not (Test-Path -LiteralPath $target)) (
                'THIRD_PARTY_REMNANT_ALLOWED_HOST_INSTALL')
        } finally {
            if (Test-Path -LiteralPath $path) { Remove-Item -LiteralPath $path -Force }
        }
        Write-Host "[PASS] Host installer refuses third-party artifact $artifact."
    }

    # A managed MelonLoader.dll alone is insufficient: the reversible
    # native bootstrap must also be present before any Host installation.
    $nativeBootstrap = Join-Path $game 'version.dll'
    $savedBootstrap = Join-Path $root 'temporary-version-placeholder.txt'
    Move-Item -LiteralPath $nativeBootstrap -Destination $savedBootstrap
    try {
        ExpectBlocked 'Install' $true 'REQUIRED_REVERSIBLE_LOADER_FILE_MISSING: version.dll'
        Require (-not (Test-Path -LiteralPath $target)) 'MISSING_BOOTSTRAP_CREATED_HOST'
    } finally {
        Move-Item -LiteralPath $savedBootstrap -Destination $nativeBootstrap
    }
    Write-Host '[PASS] Host install refuses a missing native loader bootstrap.'

    # A leftover or unowned temp journal must not be overwritten.
    $unownedTemp = Join-Path $game 'UserData/Wmr/.host-install.tmp'
    try {
        Put $unownedTemp 'UNOWNED_TEMP_JOURNAL_MUST_SURVIVE'
        $originalTempHash = (Get-FileHash -LiteralPath $unownedTemp -Algorithm SHA256).Hash
        ExpectBlocked 'Install' $true 'UNOWNED_HOST_TEMP_JOURNAL_PRESENT'
        Require ((Get-FileHash -LiteralPath $unownedTemp -Algorithm SHA256).Hash -eq
            $originalTempHash) 'UNOWNED_TEMP_JOURNAL_WAS_OVERWRITTEN'
        Require (-not (Test-Path -LiteralPath $target)) 'TEMP_CONFLICT_CREATED_HOST'
    } finally {
        if (Test-Path -LiteralPath $unownedTemp) {
            Remove-Item -LiteralPath $unownedTemp -Force
        }
    }
    Write-Host '[PASS] Unowned staging journal is preserved and blocks installation.'

    & $installer -Mode Install -GameDir $game -FixtureOnly -AcceptRisk | Out-Host
    Require ($LASTEXITCODE -eq 0) 'HOST_INSTALL_FAILED'
    Require (Test-Path -LiteralPath $target -PathType Container) 'HOST_TARGET_MISSING'
    Require (-not (Test-Path -LiteralPath $pending)) 'PENDING_STAGE_REMAINS'
    Require (Test-Path -LiteralPath $journal -PathType Leaf) 'HOST_JOURNAL_MISSING'
    $data = Get-Content -LiteralPath $journal -Raw | ConvertFrom-Json
    Require ($data.schema -eq 'wmr.host-stage.v1') 'WRONG_JOURNAL_SCHEMA'
    Require ($data.phase -eq 'installed') 'JOURNAL_NOT_INSTALLED'
    Require (@($data.files).Count -eq 3) 'WRONG_JOURNAL_ENTRIES'
    foreach ($entry in $data.files) {
        $file = Join-Path $target $entry.name
        Require (Test-Path -LiteralPath $file -PathType Leaf) 'JOURNALED_FILE_MISSING'
        $hash = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant()
        Require ($hash -eq $entry.sha256) 'INSTALLED_FILE_HASH_MISMATCH'
    }
    Require (Test-Path -LiteralPath (Join-Path $target 'manifest.json') -PathType Leaf) 'HOST_MANIFEST_MISSING'
    Write-Host '[PASS] Host install uses a three-file SHA-256 journal.'

    # Unknown or modified bytes must cause rollback to fail closed, without
    # deleting the user-owned folder or journal. Then restore fixture bytes.
    $hostDll = Join-Path $target 'Wmr.Host.dll'
    Put $hostDll 'CHANGED_BYTES_SHOULD_BLOCK_REMOVAL'
    ExpectBlocked 'Restore' $false 'WMR_HOST_FILE_CHANGED_REFUSE_DELETION'
    Require (Test-Path -LiteralPath $hostDll -PathType Leaf) 'TAMPERED_HOST_REMOVED'
    Require (Test-Path -LiteralPath $journal -PathType Leaf) 'TAMPERED_JOURNAL_REMOVED'
    Copy-Item -LiteralPath (Join-Path $source 'Wmr.Host.dll') -Destination $hostDll -Force
    Write-Host '[PASS] Tampered Host DLL stops rollback without deleting anything.'

    # A legitimate Host restore must still work if the loader is no longer
    # present, or a foreign proxy appeared after its install.
    $savedState = Join-Path $root 'saved-loader-state.json'
    Move-Item -LiteralPath $state -Destination $savedState
    Put $foreign 'FAKE_FOREIGN_PROXY_APPEARED_AFTER_INSTALL'
    try {
        & $installer -Mode Restore -GameDir $game -FixtureOnly | Out-Host
        Require ($LASTEXITCODE -eq 0) 'HOST_RESTORE_FAILED_AFTER_LOADER_REMOVAL'
        Require (-not (Test-Path -LiteralPath $target)) 'OWNED_HOST_FOLDER_NOT_REMOVED'
        Require (-not (Test-Path -LiteralPath $journal)) 'OWNED_JOURNAL_NOT_REMOVED'
    } finally {
        if (Test-Path -LiteralPath $foreign) { Remove-Item -LiteralPath $foreign -Force }
        Move-Item -LiteralPath $savedState -Destination $state
    }
    Write-Host '[PASS] Host rollback removes only WMR-owned files even if loader is absent.'

    # Test the real headless-smoke installer selection and strict hash receipt.
    # This still uses inert, non-executable text with DLL-shaped names.
    $headlessSource = Join-Path $root 'FakeBuild/Headless/Release/net6.0'
    $minimalHost = Join-Path $headlessSource 'Wmr.Host.dll'
    $minimalSdk = Join-Path $headlessSource 'Wmr.SDK.dll'
    $receiptFile = Join-Path $headlessSource 'wmr.headless-smoke-build.json'
    Put $minimalHost 'FAKE_HEADLESS_WMR_HOST_DLL_NOT_EXECUTED'
    Put $minimalSdk 'FAKE_HEADLESS_WMR_SDK_DLL_NOT_EXECUTED'
    $minimalReceipt = [ordered]@{
        schema = 'wmr.headless-smoke-build.v1'
        mode = 'headless-smoke'
        target_framework = 'net6.0'
        gui_included = $false
        in_game_callbacks_verified = $false
        melonloader_reference_sha256 = (Get-FileHash -LiteralPath (
            Join-Path $game 'MelonLoader/net6/MelonLoader.dll') -Algorithm SHA256).Hash.ToLowerInvariant()
        host_sha256 = (Get-FileHash -LiteralPath $minimalHost -Algorithm SHA256).Hash.ToLowerInvariant()
        sdk_sha256 = (Get-FileHash -LiteralPath $minimalSdk -Algorithm SHA256).Hash.ToLowerInvariant()
    }
    $minimalReceipt | ConvertTo-Json -Depth 3 |
        Set-Content -LiteralPath $receiptFile -Encoding utf8 -NoNewline

    # Capture Write-Host's information stream rather than silently dropping it
    # while the user sees the text in the console.
    $headlessPreview = & $installer -Mode Preview -GameDir $game -FixtureOnly -HeadlessSmoke 6>&1 |
        Out-String
    Require ($LASTEXITCODE -eq 0) 'HEADLESS_PREVIEW_FAILED'
    Require ($headlessPreview.Contains('Headless smoke build/loader match: True')) (
        'HEADLESS_VALID_RECEIPT_NOT_RECOGNIZED')
    Require ($headlessPreview.Contains('Headless smoke blocker: NONE')) (
        'HEADLESS_PREVIEW_REPORTED_A_BLOCKER')
    Require (-not (Test-Path -LiteralPath $target)) 'HEADLESS_PREVIEW_CREATED_HOST'
    Write-Host '[PASS] Read-only headless smoke preview recognizes an exact loader match.'

    $validReference = $minimalReceipt.melonloader_reference_sha256
    $minimalReceipt.melonloader_reference_sha256 = 'f' * 64
    $minimalReceipt | ConvertTo-Json -Depth 3 |
        Set-Content -LiteralPath $receiptFile -Encoding utf8 -NoNewline
    ExpectBlocked 'Install' $true 'HEADLESS_REFERENCE_MISMATCH' $true
    Require (-not (Test-Path -LiteralPath $target)) 'WRONG_REFERENCE_INSTALLED_HOST'
    $minimalReceipt.melonloader_reference_sha256 = $validReference
    $minimalReceipt | ConvertTo-Json -Depth 3 |
        Set-Content -LiteralPath $receiptFile -Encoding utf8 -NoNewline
    Write-Host '[PASS] Headless Host refuses a different in-game MelonLoader DLL.'

    Put $minimalSdk 'FAKE_HEADLESS_SDK_CHANGED_UNDER_SAME_RECEIPT'
    ExpectBlocked 'Install' $true 'HEADLESS_BUILD_HASH_MISMATCH' $true
    Put $minimalSdk 'FAKE_HEADLESS_WMR_SDK_DLL_NOT_EXECUTED'
    Write-Host '[PASS] Headless Host refuses a tampered build artifact.'

    & $installer -Mode Install -GameDir $game -FixtureOnly -HeadlessSmoke -AcceptRisk |
        Out-Host
    Require ($LASTEXITCODE -eq 0) 'HEADLESS_HOST_INSTALL_FAILED'
    Require (Test-Path -LiteralPath $journal -PathType Leaf) 'HEADLESS_JOURNAL_MISSING'
    Require (Test-Path -LiteralPath (Join-Path $target 'Wmr.Host.dll') -PathType Leaf) (
        'HEADLESS_HOST_DLL_MISSING')
    Require ((Get-FileHash -LiteralPath (
        Join-Path $target 'Wmr.Host.dll') -Algorithm SHA256).Hash.ToLowerInvariant() -eq
        $minimalReceipt.host_sha256) 'INSTALLED_HEADLESS_HOST_SHA_MISMATCH'
    Require ((Get-FileHash -LiteralPath (
        Join-Path $target 'Wmr.SDK.dll') -Algorithm SHA256).Hash.ToLowerInvariant() -eq
        $minimalReceipt.sdk_sha256) 'INSTALLED_HEADLESS_SDK_SHA_MISMATCH'
    & $installer -Mode Restore -GameDir $game -FixtureOnly | Out-Host
    Require ($LASTEXITCODE -eq 0) 'HEADLESS_RESTORE_FAILED'
    Require (-not (Test-Path -LiteralPath $target)) 'HEADLESS_HOST_LEFT_INSTALLED'
    Require (-not (Test-Path -LiteralPath $journal)) 'HEADLESS_JOURNAL_LEFT_BEHIND'
    Write-Host '[PASS] Headless Host SHA-bound installation and rollback completed.'

    VerifyOriginalFiles
    Write-Host '[PASS] Existing mods, plugins, saves, loader files and user notes preserved.'
    Write-Host '[SAFE] Test used only fake non-executable files in Windows TEMP.'
} finally {
    if (Test-Path -LiteralPath $root) { Remove-Item -LiteralPath $root -Recurse -Force }
}
