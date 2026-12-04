# Windows PowerShell 7: build the pinned MelonLoader NativeHost and NativeAOT
# version.dll *only* into an isolated LOCALAPPDATA candidate directory.
# Does NOT install DLLs into Data Center, invoke the game, edit saves, or
# load untrusted game binaries. This is NOT a complete installable mod loader.
[CmdletBinding()]
param(
    [ValidateSet("Check", "Build", "Audit")]
    [string] $Mode = "Check",
    [string] $Workspace = (Join-Path $env:LOCALAPPDATA "WasekuMelonLoaderCompat")
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$env:DOTNET_CLI_TELEMETRY_OPTOUT = "1"

function Assert-Executable {
    param([string] $Name)
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Required tool missing from PATH: $Name"
    }
}

function Invoke-Verified {
    param([string] $Executable, [string[]] $Arguments)
    Write-Host ("[RUN] " + $Executable + " " + ($Arguments -join " "))
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Executable exited with code $LASTEXITCODE"
    }
}

# Restrict every write to the designated LOCALAPPDATA workspace. Never take
# a game folder argument, and do not accept a path outside LOCALAPPDATA.
$Workspace = [System.IO.Path]::GetFullPath($Workspace)
$localPrefix = [System.IO.Path]::GetFullPath($env:LOCALAPPDATA).TrimEnd(
    [char[]]@([char]92, [char]47)
) + [System.IO.Path]::DirectorySeparatorChar
if (-not $Workspace.StartsWith($localPrefix, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Refusing workspace outside LOCALAPPDATA."
}
if ([System.IO.Path]::GetFileName($Workspace.TrimEnd([char[]]@([char]92, [char]47))) -ne "WasekuMelonLoaderCompat") {
    throw "Expected dedicated WasekuMelonLoaderCompat workspace; refusing arbitrary destination."
}

$melon = Join-Path $Workspace "MelonLoader"
$mainStage = Join-Path $Workspace "stage"
$native = Join-Path $Workspace "native-candidate"
$repoScriptDir = $PSScriptRoot
$readOnlyStageAudit = Join-Path $repoScriptDir "audit_stage.py"
$nativeAudit = Join-Path $repoScriptDir "audit_native.py"
$exportAudit = Join-Path $repoScriptDir "audit_bootstrap_exports.py"
$layoutAudit = Join-Path $repoScriptDir "audit_runtime_layout.py"
$overlayAudit = Join-Path $repoScriptDir "audit_overlay_plan.py"
$importAudit = Join-Path $repoScriptDir "audit_native_imports.py"

Assert-Executable "py"
if (-not (Test-Path -LiteralPath (Join-Path $melon ".git"))) {
    throw "Pinned MelonLoader source checkout missing. Run Build-Compat.ps1 -Mode Prepare first."
}
if (-not (Test-Path -LiteralPath (Join-Path $mainStage "waseku-build-manifest.json"))) {
    throw "Managed stage build manifest is missing. Run Build-Compat.ps1 -Mode Build first."
}
$pin = "982ed9981ac5b0619648a2e79bcc02fd8861db33"
Assert-Executable "git"
$actualPin = (& git -C $melon rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or $actualPin -ne $pin) {
    throw "MelonLoader checkout commit mismatch: refusing mismatched native bootstrap."
}
foreach ($relative in @(
    "MelonLoader.NativeHost/MelonLoader.NativeHost.csproj",
    "MelonLoader.Bootstrap/MelonLoader.Bootstrap.csproj",
    "MelonLoader.Bootstrap/Exports.def",
    "MelonLoader.Bootstrap/Deps/win-x64/dobby.lib",
    "MelonLoader.Bootstrap/Deps/win-x64/plthook.lib"
)) {
    if (-not (Test-Path -LiteralPath (Join-Path $melon $relative) -PathType Leaf)) {
        throw "Missing pinned native source/dependency: $relative"
    }
}

# Even when Audit/Check is used, we never modify the stage during inspection.
# This audit returns exit code 0 only for a complete managed-component
# inventory; it deliberately does not grant deployment permission.
Invoke-Verified py @("-3", $readOnlyStageAudit, "--workspace", $Workspace)

# The native compiler/linker must be activated from Visual Studio (vcvarsall)
# even when VS 2026 is installed: an ordinary pwsh shell usually lacks it.
# The helper never installs software and does not change machine settings.
. (Join-Path $repoScriptDir "MSVCToolchain.ps1")

if ($Mode -eq "Check") {
    Test-WasekuMSVC
    Write-Host "[OK] Native source files and managed stage inventory found."
    Write-Host "[SAFE] Check did not compile or install anything."
    Write-Host "[NEXT] -Mode Build compiles NativeHost and version.dll into LOCALAPPDATA only."
    exit 0
}
if ($Mode -eq "Audit") {
    # Audit is read-only and needs no MSVC activation or recompilation.
    Invoke-Verified py @("-3", $nativeAudit, "--workspace", $Workspace)
    Invoke-Verified py @("-3", $exportAudit, "--workspace", $Workspace)
    Invoke-Verified py @("-3", $layoutAudit, "--workspace", $Workspace)
    Invoke-Verified py @("-3", $overlayAudit, "--workspace", $Workspace, "--check-system-runtime")
    Invoke-Verified py @("-3", $importAudit, "--workspace", $Workspace)
    exit 0
}

# Import PATH/LIB/INCLUDE from VS vcvarsall.bat only into this pwsh process.
# Abort before any native build if MSVC or Windows SDK is missing.
Test-WasekuMSVC -Activate

Assert-Executable "dotnet"
$sdk10Installed = @(& dotnet --list-sdks | Where-Object { $_ -match '^10\.0\.\d+\s' })
if ($sdk10Installed.Count -eq 0) {
    throw "A full .NET SDK 10.x is required for this source build."
}
# Build-Compat has created a local global.json to pin SDK 10, without
# altering system defaults or upstream Git history.
$workspaceSdkPin = Join-Path $Workspace "global.json"
if (-not (Test-Path -LiteralPath $workspaceSdkPin -PathType Leaf)) {
    throw "SDK 10 global.json is missing from the isolated workspace."
}
Push-Location $Workspace
try {
    $selectedSdk = (& dotnet --version).Trim()
    if ($LASTEXITCODE -ne 0 -or $selectedSdk -notmatch '^10\.0\.\d+$') {
        throw "Expected pinned SDK 10.x, got $selectedSdk"
    }
    Write-Host "[SDK] Native candidate source build using SDK $selectedSdk"

    # No removal of the last candidate: incremental builds can reuse verified
    # artifacts; audit remains NO_GO until full runtime testing.
    if (Test-Path -LiteralPath $native) {
        $item = Get-Item -LiteralPath $native -Force
        if (($item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw "Refusing native-candidate reparse point/symlink."
        }
    }
    New-Item -Path $native -ItemType Directory -Force | Out-Null

    $props = @(
        "-p:Platform=x64",
        "-p:ForceRID=win-x64",
        "-p:DotNetTarget=net6",
        "-p:BootstrapTarget=net9",
        "-p:Il2CppInteropVersion=1.6.0-waseku.3",
        "-p:AsmResolverVersion=6.0.1",
        "-p:SolutionDir=$melon\",
        "-p:MLOutDir=$native",
        "-p:PublishDir=$native\"
    )

    # Compile NativeHost first, with the same patched MelonLoader source.
    Invoke-Verified dotnet (@(
        "build", (Join-Path $melon "MelonLoader.NativeHost/MelonLoader.NativeHost.csproj"),
        "-c", "Release", "-f", "net6", "-r", "win-x64"
    ) + $props)

    $nativeHostPath = Join-Path $native "MelonLoader/net6/MelonLoader.NativeHost.dll"
    if (-not (Test-Path -LiteralPath $nativeHostPath -PathType Leaf)) {
        throw "NativeHost compiled but expected assembly is absent: MelonLoader/net6/MelonLoader.NativeHost.dll"
    }

    # Pinned upstream v0.7.3 uses BootstrapTarget=net9, PublishAot and
    # a RenameBinary MSBuild target to produce version.dll from
    # MelonLoader.Bootstrap.dll. This may require VS C++ Build Tools and
    # Windows SDK. Let MSBuild report missing prerequisites; never fetch
    # random replacement binaries.
    Invoke-Verified dotnet (@(
        "build", (Join-Path $melon "MelonLoader.Bootstrap/MelonLoader.Bootstrap.csproj"),
        "-c", "Release", "-f", "net9", "-r", "win-x64"
    ) + $props)

    $bootstrap = Join-Path $native "version.dll"
    if (-not (Test-Path -LiteralPath $bootstrap -PathType Leaf)) {
        throw "NativeAOT build finished but expected upstream-renamed version.dll is absent."
    }

    # Record provenance but deliberately never claim a deployable package.
    [ordered]@{
        Status = "NATIVE_BOOTSTRAP_COMPILED_NOT_TESTED"
        MelonLoaderSource = $pin
        TargetArchitecture = "win-x64"
        NativeHostFramework = "net6"
        BootstrapFramework = "net9"
        ManagedStage = "stage"
        NativeCandidate = "native-candidate"
        DSInteropFixDependency = $false
        GameFilesModified = $false
        GameSavesWritten = $false
        DeploymentApproved = $false
    } | ConvertTo-Json -Depth 3 | Set-Content -LiteralPath (
        Join-Path $native "waseku-native-manifest.json"
    ) -Encoding utf8

    Invoke-Verified py @("-3", $nativeAudit, "--workspace", $Workspace)
    Invoke-Verified py @("-3", $exportAudit, "--workspace", $Workspace)
    Invoke-Verified py @("-3", $layoutAudit, "--workspace", $Workspace)
    Invoke-Verified py @("-3", $overlayAudit, "--workspace", $Workspace, "--check-system-runtime")
    Invoke-Verified py @("-3", $importAudit, "--workspace", $Workspace)
    Write-Host "[OK] Native compilation candidate available in isolated workspace."
    Write-Host "[NO-GO] Not an installable game package; never copy version.dll to the live game."
}
finally {
    Pop-Location
}
