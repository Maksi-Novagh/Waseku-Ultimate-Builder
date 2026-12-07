<# Obtain a compile-time-only MelonLoader 0.7.3 API reference from
   LavaGang's official GitHub release. No installer is run; no game files
   are touched. The entire ZIP must match the pinned official SHA-256.
   -ArchivePath accepts an independently downloaded *exact* official ZIP.
#>
[CmdletBinding()]
param([string]$ArchivePath)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$phase = 'START'
$releaseUrl = 'https://github.com/LavaGang/MelonLoader/releases/download/v0.7.3/MelonLoader.x64.zip'
$releaseSha256 = '5b2b2f3d1cd42b59ec886c5bdc2663edae87a0097a4f4a8f58c0965a99dda416'
$cache = Join-Path $env:LOCALAPPDATA 'WUB\References\MelonLoader-v0.7.3'
$archive = Join-Path $cache 'MelonLoader.x64.zip'
$reference = Join-Path $cache 'MelonLoader.dll'

function Fail([string]$reason) { throw $reason }
function NoLink([string]$value) {
    if (Test-Path -LiteralPath $value) {
        $entry = Get-Item -LiteralPath $value -Force
        if (($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            Fail 'REFERENCE_CACHE_REPARSE_POINT'
        }
    }
}

try {
    $phase = 'VALIDATE_CACHE'
    foreach ($component in @((Join-Path $env:LOCALAPPDATA 'WUB'),
            (Join-Path $env:LOCALAPPDATA 'WUB\References'), $cache, $archive, $reference)) {
        NoLink $component
    }
    New-Item -ItemType Directory -Force -Path $cache | Out-Null

    $phase = 'SELECT_ARCHIVE'
    if ($ArchivePath) {
        $local = (Resolve-Path -LiteralPath $ArchivePath -ErrorAction Stop).ProviderPath
        if (-not (Test-Path -LiteralPath $local -PathType Leaf)) {
            Fail 'LOCAL_ARCHIVE_NOT_A_FILE'
        }
        NoLink $local
        if ((Get-Item -LiteralPath $local).Length -gt 67108864) {
            Fail 'LOCAL_ARCHIVE_OVERSIZED'
        }
        if ((Get-FileHash -LiteralPath $local -Algorithm SHA256).Hash.ToLowerInvariant() -ne $releaseSha256) {
            Fail 'LOCAL_ARCHIVE_OFFICIAL_SHA256_MISMATCH'
        }
        if (-not (Test-Path -LiteralPath $archive)) {
            Copy-Item -LiteralPath $local -Destination $archive -ErrorAction Stop
        }
    }

    $phase = 'DOWNLOAD_OR_VERIFY'
    if (Test-Path -LiteralPath $archive) {
        $oldHash = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($oldHash -ne $releaseSha256) {
            Fail 'CACHED_OFFICIAL_ARCHIVE_HASH_MISMATCH'
        }
    } else {
        $temporary = Join-Path $cache ('download-' + [guid]::NewGuid().ToString('N') + '.zip')
        try {
            Write-Host "[WUB REF] Downloading official MelonLoader 0.7.3 release ZIP for compilation only."
            Invoke-WebRequest -Uri $releaseUrl -OutFile $temporary -MaximumRedirection 10 -ErrorAction Stop
            $phase = 'VERIFY_DOWNLOADED_SHA256'
            $actual = (Get-FileHash -LiteralPath $temporary -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($actual -ne $releaseSha256) {
                Fail 'OFFICIAL_ARCHIVE_SHA256_MISMATCH'
            }
            [IO.File]::Move($temporary, $archive)
        } finally {
            if (Test-Path -LiteralPath $temporary) {
                Remove-Item -LiteralPath $temporary -Force
            }
        }
    }

    $phase = 'EXAMINE_OFFICIAL_ZIP'
    $zip = [IO.Compression.ZipFile]::OpenRead($archive)
    try {
        $matches = @($zip.Entries | Where-Object {
            $_.FullName.Replace('\', '/').ToLowerInvariant() -match '(^|/)melonloader/net6/melonloader\.dll$'
        })
        if ($matches.Count -ne 1) {
            Fail 'OFFICIAL_NET6_MELONLOADER_DLL_NOT_UNIQUE_OR_MISSING'
        }
        $entry = $matches[0]
        if ($entry.Length -lt 1024 -or $entry.Length -gt 33554432) {
            Fail 'OFFICIAL_REFERENCE_DLL_INVALID_SIZE'
        }

        $phase = 'EXTRACT_COMPILE_REFERENCE'
        $tempDll = Join-Path $cache ('.reference-' + [guid]::NewGuid().ToString('N') + '.tmp')
        try {
            $inputStream = $entry.Open()
            try {
                $outputStream = [IO.File]::Open($tempDll, [IO.FileMode]::CreateNew,
                    [IO.FileAccess]::Write, [IO.FileShare]::None)
                try { $inputStream.CopyTo($outputStream) }
                finally { $outputStream.Dispose() }
            } finally { $inputStream.Dispose() }
            if ((Get-Item -LiteralPath $tempDll).Length -ne $entry.Length) {
                Fail 'REFERENCE_DLL_EXTRACTION_TRUNCATED'
            }
            $header = [IO.File]::ReadAllBytes($tempDll)
            if ($header.Length -lt 1024 -or $header[0] -ne 77 -or $header[1] -ne 90) {
                Fail 'OFFICIAL_REFERENCE_DLL_INVALID_PE_HEADER'
            }
            [IO.File]::Move($tempDll, $reference, $true)
        } finally {
            if (Test-Path -LiteralPath $tempDll) {
                Remove-Item -LiteralPath $tempDll -Force
            }
        }
    } finally { $zip.Dispose() }

    $phase = 'COMPLETE'
    [ordered]@{
        schema = 'wub.melon-reference.v1'
        mode = 'compile_only'
        official_version = '0.7.3'
        source_url = $releaseUrl
        source_archive_sha256 = $releaseSha256
        reference_dll = $reference
        reference_sha256 = (Get-FileHash -LiteralPath $reference -Algorithm SHA256).Hash.ToLowerInvariant()
        game_files_modified = $false
        runtime_compatibility_verified = $false
    } | ConvertTo-Json -Depth 3
} catch {
    $type = $_.Exception.GetType().Name
    $message = [string]$_.Exception.Message
    if ($message.Length -gt 240) { $message = $message.Substring(0, 240) }
    Write-Error "[WUB REF] phase=$phase; type=$type; message=$message" -ErrorAction Continue
    Write-Host "[WUB REF] If GitHub download is blocked, get the ZIP manually from $releaseUrl"
    Write-Host "[WUB REF] Then rerun with -ArchivePath <path-to-verified-MelonLoader.x64.zip>."
    exit 2
}
