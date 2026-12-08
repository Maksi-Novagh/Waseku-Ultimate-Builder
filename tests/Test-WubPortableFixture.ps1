<# Disposable negative-test suite for WUB portable ZIP auditor.
   Uses ONLY a user-provided already-produced WUB preview ZIP.
   Never changes that ZIP, the game, Steam, mods, saves or license files.
   Extracts a copy under Windows TEMP, invokes the standalone verifier,
   mutates that disposable copy, then deletes the entire fixture.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$ArtifactPath
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
# Failed child PowerShell calls are expected in the rejection scenarios.
$PSNativeCommandUseErrorActionPreference = $false

function Require([bool]$condition, [string]$reason) {
    if (-not $condition) { throw "[WUB PORTABLE FIXTURE] $reason" }
}
function RunAudit([string]$artifact, [bool]$shouldPass, [string]$expected) {
    $lines = @(& pwsh -NoProfile -File $auditor -ArtifactPath $artifact 2>&1)
    $exitCode = $LASTEXITCODE
    $message = $lines -join [Environment]::NewLine
    if ($shouldPass) {
        Require ($exitCode -eq 0) ('BASELINE_AUDIT_FAILED: ' + $message)
        Require ($message.Contains('[PASS] Portable CLI starts')) (
            'BASELINE_CLI_SMOKE_NOT_RUN')
    } else {
        Require ($exitCode -ne 0) ('UNSAFE_ARCHIVE_WAS_ACCEPTED: ' + $expected)
        Require ($message.Contains($expected)) ('UNEXPECTED_REFUSAL: ' + $message)
    }
}
if ($env:OS -ne 'Windows_NT') {
    throw '[WUB PORTABLE FIXTURE] WINDOWS_REQUIRED'
}
$auditor = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '../native/Test-WubPortable.ps1'))
Require (Test-Path -LiteralPath $auditor -PathType Leaf) 'AUDITOR_MISSING'
$zipPath = (Resolve-Path -LiteralPath $ArtifactPath -ErrorAction Stop).ProviderPath
Require ([IO.Path]::GetExtension($zipPath) -ieq '.zip') 'ZIP_REQUIRED'
Require (((Get-Item -LiteralPath $zipPath -Force).Attributes -band
    [IO.FileAttributes]::ReparsePoint) -eq 0) 'ZIP_LINK_REFUSED'
$package = [IO.Path]::GetFileNameWithoutExtension($zipPath)
Require ($package -match '^WUB-\d+\.\d+\.\d+-preview\.\d+-win-x64$') (
    'INVALID_PORTABLE_ZIP_NAME')

$root = Join-Path ([IO.Path]::GetTempPath()) (
    'WUB-Portable-Fixture-' + [guid]::NewGuid().ToString('N'))
$extraction = Join-Path $root 'extracted'
$packageRoot = Join-Path $extraction $package
try {
    New-Item -ItemType Directory -Force -Path $extraction | Out-Null
    Expand-Archive -LiteralPath $zipPath -DestinationPath $extraction -ErrorAction Stop
    Require (Test-Path -LiteralPath $packageRoot -PathType Container) (
        'EXPECTED_PACKAGE_ROOT_MISSING')
    $checksums = Join-Path $packageRoot 'SHA256SUMS.txt'
    $readme = Join-Path $packageRoot 'README-FIRST.txt'
    $app = Join-Path $packageRoot 'App'
    $cli = Join-Path $app 'wmr-native.exe'

    # Start with the real published ZIP and exact extracted bytes.
    RunAudit $zipPath $true ''
    RunAudit $packageRoot $true ''
    Write-Host '[PASS] Original ZIP and extracted copy pass portable audit.'

    # Test checksum corruption with guaranteed byte-perfect restoration.
    $originalReadme = [IO.File]::ReadAllBytes($readme)
    try {
        [IO.File]::AppendAllText($readme, ([Environment]::NewLine + 'WUB_SYNTHETIC_TAMPER'))
        RunAudit $packageRoot $false 'CHECKSUM_MISMATCH'
    } finally {
        [IO.File]::WriteAllBytes($readme, $originalReadme)
    }
    Write-Host '[PASS] Tampered README is rejected by SHA-256.'

    # An unlisted file must be rejected even if the listed files are intact.
    $unlisted = Join-Path $app 'WUB-Fixture-Unlisted.txt'
    try {
        [IO.File]::WriteAllText($unlisted, 'NONEXECUTABLE_UNLISTED_FIXTURE')
        RunAudit $packageRoot $false 'PORTABLE_UNLISTED_OR_MISSING_FILES'
    } finally {
        if (Test-Path -LiteralPath $unlisted) {
            Remove-Item -LiteralPath $unlisted -Force
        }
    }
    Write-Host '[PASS] Unexpected bundled file is rejected.'

    # Even a valid SHA-256 entry must not make a third-party loader
    # artifact acceptable inside the packaged application.
    $foreign = Join-Path $app 'winmm.dllk'
    $originalChecksums = [IO.File]::ReadAllBytes($checksums)
    try {
        [IO.File]::WriteAllText($foreign, 'NONEXECUTABLE_FAKE_LOADER_NEVER_RUN')
        $hash = (Get-FileHash -LiteralPath $foreign -Algorithm SHA256).Hash.ToLowerInvariant()
        [IO.File]::AppendAllText($checksums, ($hash + '  App/winmm.dllk' + [Environment]::NewLine))
        RunAudit $packageRoot $false 'FORBIDDEN_GAME_OR_THIRD_PARTY_ARTIFACT_IN_PORTABLE'
    } finally {
        [IO.File]::WriteAllBytes($checksums, $originalChecksums)
        if (Test-Path -LiteralPath $foreign) {
            Remove-Item -LiteralPath $foreign -Force
        }
    }
    Write-Host '[PASS] SHA-listed third-party loader artifact is still refused.'

    # A missing original binary must not be hidden by valid other hashes.
    $movedCli = Join-Path $root 'temporarily-moved-cli.bin'
    Move-Item -LiteralPath $cli -Destination $movedCli
    try {
        RunAudit $packageRoot $false 'PORTABLE_REQUIRED_FILE_MISSING'
    } finally {
        Move-Item -LiteralPath $movedCli -Destination $cli
    }
    Write-Host '[PASS] Missing CLI executable is rejected.'

    # A ZIP with traversal entries is rejected BEFORE Expand-Archive.
    Add-Type -AssemblyName System.IO.Compression.ZipFile
    $evilZip = Join-Path $root 'WUB-invalid-traversal.zip'
    $archive = [IO.Compression.ZipFile]::Open(
        $evilZip, [IO.Compression.ZipArchiveMode]::Create)
    try {
        foreach ($entryName in @(
            "$package/manifest.json",
            "$package/App/WUB.exe",
            "$package/App/wmr-native.exe",
            "$package/../traversal.txt"
        )) {
            $entry = $archive.CreateEntry($entryName)
            $stream = $entry.Open()
            $stream.Dispose()
        }
    } finally {
        $archive.Dispose()
    }
    RunAudit $evilZip $false 'UNSAFE_ZIP_ENTRY_PATH'
    Require (-not (Test-Path -LiteralPath (Join-Path $root 'traversal.txt'))) (
        'ZIP_TRAVERSAL_WROTE_FILE')
    Write-Host '[PASS] ZIP path traversal rejected before extraction.'

    # Ensure temporary mutations restored exactly and no ZIP was touched.
    RunAudit $packageRoot $true ''
    Write-Host '[PASS] Portable copy fully restores to original valid archive state.'
    Write-Host '[SAFE] Test changed only disposable TEMP copies. No WUB GUI or Data Center launched.'
} finally {
    if (Test-Path -LiteralPath $root) {
        Remove-Item -LiteralPath $root -Recurse -Force
    }
}
