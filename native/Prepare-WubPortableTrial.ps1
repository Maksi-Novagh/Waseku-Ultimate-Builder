<# Produce a transfer-ready offline WUB preview QA folder.
   Safe default writes ONLY within native/dist. Does not rebuild the
   existing ZIP, install any runtime, launch WUB, or touch Data Center.

   A kit is a private review artifact, not a signed public release.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$ArtifactPath
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $false

function Fail([string]$reason) { throw "[WUB TRIAL KIT] $reason" }
function RefuseLink([string]$path) {
    if (Test-Path -LiteralPath $path) {
        $item = Get-Item -LiteralPath $path -Force
        if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            Fail 'LINK_OR_REPARSE_POINT_REFUSED'
        }
    }
}
function Sha([string]$path) {
    return (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
}
if ($env:OS -ne 'Windows_NT') { Fail 'WINDOWS_REQUIRED' }
$zipPath = (Resolve-Path -LiteralPath $ArtifactPath -ErrorAction Stop).ProviderPath
if (-not (Test-Path -LiteralPath $zipPath -PathType Leaf)) {
    Fail 'ORIGINAL_PORTABLE_ZIP_REQUIRED'
}
RefuseLink $zipPath
$zipName = [IO.Path]::GetFileName($zipPath)
if ($zipName -notmatch '^(WUB-\d+\.\d+\.\d+-preview\.\d+-win-x64)\.zip$') {
    Fail 'UNEXPECTED_PORTABLE_ZIP_NAME'
}
$baseName = $Matches[1]

$auditor = Join-Path $PSScriptRoot 'Test-WubPortable.ps1'
$firstRun = Join-Path $PSScriptRoot 'Test-WubFirstRun.ps1'
foreach ($file in @($auditor, $firstRun)) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) {
        Fail 'REQUIRED_STANDALONE_QA_SCRIPT_MISSING'
    }
    RefuseLink $file
}

# Reuse the already built, reviewed artifact rather than publishing a new
# ZIP. The published ZIP's internal manifest and CLI must validate first.
Write-Host '[WUB TRIAL KIT] Verifying existing ZIP; no rebuild'
& pwsh -NoProfile -File $auditor -ArtifactPath $zipPath | Out-Host
if ($LASTEXITCODE -ne 0) { Fail 'EXISTING_PORTABLE_AUDIT_FAILED' }

$dist = Join-Path $PSScriptRoot 'dist'
RefuseLink $dist
if (-not (Test-Path -LiteralPath $dist -PathType Container)) {
    Fail 'LOCAL_DIST_DIRECTORY_MISSING'
}
$destination = Join-Path $dist ($baseName + '-SecondPC-Trial')
RefuseLink $destination
if (Test-Path -LiteralPath $destination) {
    Fail 'TRIAL_KIT_ALREADY_EXISTS_REFUSE_OVERWRITE'
}

# Stage next to the destination to avoid an incomplete published kit.
$stage = Join-Path $dist ('.wub-trial-stage-' + [guid]::NewGuid().ToString('N'))
$committed = $false
try {
    New-Item -ItemType Directory -Path $stage -ErrorAction Stop | Out-Null
    $items = @(
        @{ Source=$zipPath; Name=$zipName },
        @{ Source=$auditor; Name='Test-WubPortable.ps1' },
        @{ Source=$firstRun; Name='Test-WubFirstRun.ps1' }
    )
    foreach ($entry in $items) {
        $target = Join-Path $stage $entry.Name
        Copy-Item -LiteralPath $entry.Source -Destination $target -ErrorAction Stop
        if ((Sha $target) -cne (Sha $entry.Source)) {
            Fail ('TRANSFER_COPY_HASH_MISMATCH: ' + $entry.Name)
        }
    }

    $guide = @'
WUB - SECOND WINDOWS PC PORTABLE PREVIEW TRIAL
==============================================

This is an unsigned local preview for private testing. It is not a
public release, a Data Center installer, an authorized MelonLoader
environment, or evidence that game mods run.

1. Copy the ENTIRE SecondPC-Trial folder to another Windows 10/11 x64
   PC, a clean Windows profile, or a fresh Windows Sandbox/VM.

2. Make sure Windows App SDK Runtime compatible with 2.7.0 and the
   Microsoft Visual C++ x64 Redistributable are available. The ZIP
   contains app-local binaries, not a dependency installer. The app
   itself does not require Python, Visual Studio, Git or CMake.
   The optional audit commands below require PowerShell 7 (pwsh).

3. Open PowerShell 7 inside THIS FOLDER and run the offline audit:
   pwsh -NoProfile -File .\Test-WubPortable.ps1 -ArtifactPath '.\__ZIP__'

   It validates ZIP paths, the manifest, SHA-256 files, bundled DLL
   restrictions, and starts only the C++ CLI "version" command.

4. Extract to a NEW directory using Windows Explorer or:
   Expand-Archive -LiteralPath '.\__ZIP__' -DestinationPath '.\Extracted'

5. Close other WUB Studio instances. On a PC/account where Data Center
   is genuinely ABSENT, run:
   pwsh -NoProfile -File .\Test-WubFirstRun.ps1 -ArtifactPath '.\Extracted\__ROOT__' -RequireGameAbsent -WaitForClose

   This launches ONLY WUB.exe, not Data Center. It uses TEMP-isolated
   LOCALAPPDATA/APPDATA for WUB startup settings. The command should
   report a responsive WinUI window and sandboxed startup trace.
   The command waits for YOU to close WUB normally, then removes its
   temporary first-run sandbox. It does not close the app for you.

6. MANUALLY VERIFY the Welcome/Configure Data Center card, Settings,
   folder-picker dialog, and "Connexion au jeu" page. No game should
   be installed or modified to perform this test. Close the GUI normally.
   Record the Windows edition, presence of prerequisites, pass/fail
   for each screen and any startup error (not personal Steam details).
   Do not send logs containing personal directories or account details
   without reviewing/redacting them first.

If -RequireGameAbsent reports that Data Center is detected, that PC
does not qualify for the "game absent" acceptance test. Do not edit
Steam registry entries or game files to force a PASS.

The isolated first-run smoke leaves a disposable TEMP directory while
the GUI may be running. Close WUB before deleting that directory, and
never delete user-specific WUB settings under real LOCALAPPDATA.

No scripts in this kit create Windows users, change game files,
install MelonLoader or mods, touch saves, or verify game ownership.
'@
    $guide = $guide.Replace('__ZIP__',$zipName).Replace('__ROOT__',$baseName)
    $readmePath = Join-Path $stage 'README-SECOND-PC.txt'
    [IO.File]::WriteAllText($readmePath, $guide, [Text.UTF8Encoding]::new($false))

    [string[]]$manifestLines = @(
        '# SHA-256 of trial-kit files; does not replace internal ZIP SHA256SUMS.txt'
    )
    foreach ($file in (Get-ChildItem -LiteralPath $stage -File | Sort-Object Name)) {
        $manifestLines += ((Sha $file.FullName) + '  ' + $file.Name)
    }
    $transferManifest = Join-Path $stage 'SHA256-TRANSFER.txt'
    [IO.File]::WriteAllLines($transferManifest, $manifestLines,
        [Text.UTF8Encoding]::new($false))

    # File count, hashes and source ZIP identity must all agree before
    # a directory is made visible as the final trial kit.
    $actual = @(Get-ChildItem -LiteralPath $stage -File -Force)
    if ($actual.Count -ne 5) { Fail 'UNEXPECTED_KIT_FILE_COUNT' }
    foreach ($entry in $items) {
        $target = Join-Path $stage $entry.Name
        if ((Sha $target) -cne (Sha $entry.Source)) {
            Fail ('TRANSFER_STAGE_FILE_CHANGED: ' + $entry.Name)
        }
    }
    Move-Item -LiteralPath $stage -Destination $destination -ErrorAction Stop
    $committed = $true
    Write-Host "[PASS] Review kit assembled: $destination"
    Write-Host "[SHA256 ZIP] $(Sha $zipPath)"
    Write-Host '[NOTE] The kit is for offline QA on a clean Windows PC/user, not an installer or public release.'
    Write-Host '[SAFE] No Data Center executable, DLL, save, mod or Steam license file modified.'
} finally {
    if (-not $committed -and (Test-Path -LiteralPath $stage)) {
        Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue
    }
}
