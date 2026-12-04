# Windows PowerShell 7+: reproduce an EXTERNAL, isolated source build.
# Never installs anything into Data Center. Never modifies user .save/.meta.
# This is an experimental *compile candidate*; no in-game support is claimed.
[CmdletBinding()]
param(
    [ValidateSet("Prepare", "Build")]
    [string] $Mode = "Prepare",

    [string] $Workspace = (Join-Path $env:LOCALAPPDATA "WasekuMelonLoaderCompat")
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$env:DOTNET_CLI_TELEMETRY_OPTOUT = "1"
$env:DOTNET_SKIP_FIRST_TIME_EXPERIENCE = "1"

$Pins = [ordered]@{
    "MelonLoader" = @{
        Url = "https://github.com/LavaGang/MelonLoader.git"
        # Git tag v0.7.3 is ANNOTATED. Its tag-object SHA (5a3c4838...)
        # resolves to the actual commit below. `git rev-parse HEAD` returns
        # this peeled commit, not the annotated tag object's own SHA.
        Commit = "982ed9981ac5b0619648a2e79bcc02fd8861db33"
    }
    "Il2CppInterop" = @{
        Url = "https://github.com/BepInEx/Il2CppInterop.git"
        Commit = "d4535df0840963916a6bd2df2d935453e035b9eb"
    }
    "Cpp2IL" = @{
        Url = "https://github.com/SamboyCoding/Cpp2IL.git"
        Commit = "b5ad444b82267cb1e4b88b8b373c008105bdea52"
    }
}

$PackageVersion = "1.6.0-waseku.5"

function Invoke-Verified {
    param([string] $Executable, [string[]] $Arguments)
    Write-Host ("[RUN] " + $Executable + " " + ($Arguments -join " "))
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Executable exited with code $LASTEXITCODE"
    }
}

function Assert-Tool {
    param([string] $Name)
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Required tool missing from PATH: $Name"
    }
}

function Ensure-PinnedCheckout {
    param([string] $Name, [string] $Folder)
    $info = $Pins[$Name]
    if (-not (Test-Path -LiteralPath (Join-Path $Folder ".git"))) {
        if (Test-Path -LiteralPath $Folder) {
            throw "${Name}: folder already exists without .git. Choose a clean Workspace."
        }
        New-Item -ItemType Directory -Path $Folder -Force | Out-Null
        Invoke-Verified git @("-C", $Folder, "init", "-q")
        Invoke-Verified git @("-C", $Folder, "remote", "add", "origin", $info.Url)

        # Sparse checkout prevents downloading bundled third-party game test
        # binaries from Cpp2IL. Nothing is committed back to these repositories.
        if ($Name -eq "Cpp2IL") {
            Invoke-Verified git @("-C", $Folder, "sparse-checkout", "init", "--cone")
            Invoke-Verified git @("-C", $Folder, "sparse-checkout", "set",
                "Cpp2IL", "Cpp2IL.Core", "LibCpp2IL", "StableNameDotNet",
                "WasmDisassembler", "Cpp2IL.Plugin.StrippedCodeRegSupport",
                "Cpp2IL.Plugin.BuildReport", "Cpp2IL.Plugin.ControlFlowGraph",
                "Cpp2IL.Plugin.Mfuscator", "Cpp2IL.Plugin.Pdb")
        }
        Invoke-Verified git @("-C", $Folder, "-c", "protocol.version=2",
            "fetch", "--depth", "1", "--filter=blob:none", "origin", $info.Commit)
        Invoke-Verified git @("-C", $Folder, "checkout", "--detach", "FETCH_HEAD")
    }
    $actual = (& git -C $Folder rev-parse HEAD).Trim()
    if ($LASTEXITCODE -ne 0 -or $actual -ne $info.Commit) {
        throw "$Name commit mismatch: $actual; expected $($info.Commit)"
    }
}

Assert-Tool "git"
Assert-Tool "py"

# Fail fast in Build mode before network cloning or touching any source tree.
# Prepare intentionally works with the user's installed .NET SDK 8.
if ($Mode -eq "Build") {
    Assert-Tool "dotnet"
    $sdk10Installed = @(& dotnet --list-sdks | Where-Object { $_ -match '^10\.0\.\d+\s' })
    if ($sdk10Installed.Count -eq 0) {
        throw ".NET SDK 10.x is required for the pinned Cpp2IL net10.0 build. Found: $(dotnet --list-sdks). Install SDK 10 from https://dotnet.microsoft.com/download/dotnet/10.0; Prepare mode works without it."
    }
}

$Workspace = [System.IO.Path]::GetFullPath($Workspace)
New-Item -Path $Workspace -ItemType Directory -Force | Out-Null

foreach ($name in $Pins.Keys) {
    Ensure-PinnedCheckout $name (Join-Path $Workspace $name)
}

$patchMarker = Join-Path $Workspace "waseku-patch-applied.json"
if (-not (Test-Path -LiteralPath $patchMarker)) {
    $checker = Join-Path $PSScriptRoot "AssemblyIntegrityChecker.cs"
    Invoke-Verified py @("-3", (Join-Path $PSScriptRoot "patch_source.py"),
        "--workspace", $Workspace, "--checker-source", $checker)
    [ordered]@{
        MelonLoader = $Pins.MelonLoader.Commit
        Il2CppInterop = $Pins.Il2CppInterop.Commit
        Cpp2IL = $Pins.Cpp2IL.Commit
        InteropPackageVersion = $PackageVersion
        Patch = "Read-only assembly checker, AsmResolver 6.0.1, Cpp2IL v108"
    } | ConvertTo-Json | Set-Content -LiteralPath $patchMarker -Encoding utf8
}
else {
    Write-Host "[INFO] Source patch marker already present. Reusing the isolated source tree."
}

# Second-stage idempotent fix for a previously prepared MelonLoader checkout.
# 0.7.3 Semver incorrectly classifies "development.1743" as older than
# "pre-release.18"; explicitly select the bundled .NET 10-compatible Cpp2IL.
# Run on every Prepare/Build: it is safe for the already patched workspace.
Invoke-Verified py @("-3", (Join-Path $PSScriptRoot "fix_netcore_gate.py"),
    "--workspace", $Workspace)
# Existing local source checkouts must receive the overload-helper fix and
# upgraded NuGet package version before repacking / rebuilding MelonLoader.
Invoke-Verified py @("-3", (Join-Path $PSScriptRoot "fix_generic_method_store_collisions.py"),
    "--workspace", $Workspace)
# Unity 6000.6: read native class-value flags through GameAssembly export;
# verifies corlib Object before injecting MonoEnumeratorWrapper.
Invoke-Verified py @("-3", (Join-Path $PSScriptRoot "fix_unity6000_class_value_type.py"),
    "--workspace", $Workspace)
# Unity 6000.6: the original guard checks ValueType OR EnumType;
# read BOTH native flags before class injection, keeping the guard active.
Invoke-Verified py @("-3", (Join-Path $PSScriptRoot "fix_unity6000_enum_type.py"),
    "--workspace", $Workspace)
# Unity 6000.6 metadata v108: use matching native Class and Assembly
# handlers and merged-interface allocation, not isolated field overrides.
Invoke-Verified py @("-3", (Join-Path $PSScriptRoot "apply_unity6000_metadata108_layout.py"),
    "--workspace", $Workspace)

if ($Mode -eq "Prepare") {
    Write-Host "[OK] Local source checkouts and patches prepared. The game has not been touched."
    Write-Host "[NEXT] Review upstream diffs with git -C Workspace/MelonLoader diff."
    Write-Host "[NEXT] Build only with Build-Compat.ps1 -Mode Build -Workspace PATH."
    return
}

# The SDK prerequisite was already checked before the source checkouts.

$ml = Join-Path $Workspace "MelonLoader"
$io = Join-Path $Workspace "Il2CppInterop"
$cpp = Join-Path $Workspace "Cpp2IL"
$feed = Join-Path $Workspace "local-nuget"
$stage = Join-Path $Workspace "stage"
New-Item -ItemType Directory -Path $feed, $stage -Force | Out-Null

# Prevent SDK 11 from silently replacing SDK 10. Only local source
# checkouts and workspace are changed, not system-wide SDK configuration.
function Set-IsolatedSdkPin {
    param([string] $ConfigPath)
    if (Test-Path -LiteralPath $ConfigPath) {
        $json = Get-Content -LiteralPath $ConfigPath -Raw | ConvertFrom-Json -AsHashtable
        if (-not ($json -is [System.Collections.IDictionary])) {
            throw "Unexpected SDK config structure: $ConfigPath"
        }
    }
    else {
        $json = [ordered]@{}
    }
    if ($json.Contains("sdk")) {
        $current = $json["sdk"]
        if (-not ($current -is [System.Collections.IDictionary])) {
            throw "Unexpected SDK config content: $ConfigPath"
        }
        if ($current.Contains("version") -and $current["version"] -notin @("8.0.0", "10.0.100")) {
            throw "Unrecognized SDK pin; refusing to overwrite: $ConfigPath"
        }
    }
    else {
        $json["sdk"] = [ordered]@{}
    }
    $json["sdk"]["version"] = "10.0.100"
    $json["sdk"]["rollForward"] = "latestFeature"
    $json["sdk"]["allowPrerelease"] = $false
    $desired = $json | ConvertTo-Json -Depth 12
    if (-not (Test-Path -LiteralPath $ConfigPath) -or
        (Get-Content -LiteralPath $ConfigPath -Raw).Trim() -ne $desired.Trim()) {
        Set-Content -LiteralPath $ConfigPath -Value $desired -Encoding utf8
    }
}
foreach ($sdkConfig in @(
    (Join-Path $Workspace "global.json"),
    (Join-Path $io "global.json"),
    (Join-Path $cpp "global.json")
)) {
    Set-IsolatedSdkPin $sdkConfig
}
# The dotnet CLI starts global.json discovery from the working directory.
# This script is a separate pwsh process; the caller's directory is unchanged.
Set-Location -LiteralPath $Workspace
$selectedSdk = (& dotnet --version).Trim()
if ($LASTEXITCODE -ne 0 -or $selectedSdk -notmatch '^10\.0\.\d+$') {
    throw "Pinned workspace SDK 10 selection failed: $selectedSdk"
}
Write-Host "[SDK] Isolated build is using .NET SDK $selectedSdk"

# Constrain ONLY the Generator's local .csproj to netstandard2.1.
# Its upstream project advertises net472 as well, so dotnet pack --no-build
# otherwise looks for a net472 DLL that we deliberately never built (NU5026).
# Do NOT pass global -p:TargetFrameworks: it breaks Common's restore
# through Generator's ProjectReference and causes NETSDK1005.
# Idempotent for a previously prepared source tree and no game file writes.
Invoke-Verified py @("-3", (Join-Path $PSScriptRoot "fix_generator_target.py"),
    "--workspace", $Workspace)

# Build matching Il2CppInterop 1.6.0 source packages, including the upstream
# July #266 fix (duplicate <>O) and Dec 2 #297 fix (AsmResolver 6.0.1).
$packageProjects = @(
    @{ Path = "Il2CppInterop.Common/Il2CppInterop.Common.csproj"; Framework = "netstandard2.0" },
    @{ Path = "Il2CppInterop.Generator/Il2CppInterop.Generator.csproj"; Framework = "netstandard2.1" },
    @{ Path = "Il2CppInterop.Runtime/Il2CppInterop.Runtime.csproj"; Framework = "net6.0" },
    @{ Path = "Il2CppInterop.HarmonySupport/Il2CppInterop.HarmonySupport.csproj"; Framework = "net6.0" }
)
foreach ($project in $packageProjects) {
    $projectFile = Join-Path $io $project.Path

    # Upstream Directory.Build.props sets GeneratePackageOnBuild=true.
    # This can disable the *implicit* build inside dotnet pack and trigger
    # NU5026 (missing assembly). Build explicitly first, then pack the SAME
    # configuration and framework without rebuilding. Disable auto-pack on
    # build to avoid cyclic Build<->Pack targets.
    $sharedArgs = @(
        "-p:TargetFramework=$($project.Framework)",
        "-p:Version=$PackageVersion",
        "-p:PackageVersion=$PackageVersion",
        "-p:GeneratePackageOnBuild=false"
    )
    # NEVER force TargetFrameworks (plural) through global MSBuild props.
    # It propagates into the Generator's ProjectReference to Common, which
    # really targets netstandard2.0. Doing so changed the restore graph
    # and caused NETSDK1005. TargetFramework (singular) selects the
    # requested netstandard2.1 inner build without overriding references.
    # dotnet build performs a fresh restore for this configuration.

    Write-Host "[BUILD] Compiling $($project.Path) before NuGet packaging."
    Invoke-Verified dotnet (@("build", $projectFile, "-c", "Release") + $sharedArgs)

    Write-Host "[PACK] Packaging already-built $($project.Path)."
    Invoke-Verified dotnet (@(
        "pack", $projectFile, "-c", "Release", "--no-build",
        "-o", $feed
    ) + $sharedArgs)

    $expectedPackageName = [IO.Path]::GetFileNameWithoutExtension($projectFile)
    $expectedPackage = Join-Path $feed "$expectedPackageName.$PackageVersion.nupkg"
    if (-not (Test-Path -LiteralPath $expectedPackage)) {
        throw "Expected NuGet package was not generated: $expectedPackage"
    }
}
foreach ($name in @("Common", "Generator", "Runtime", "HarmonySupport")) {
    $nupkg = Join-Path $feed "Il2CppInterop.$name.$PackageVersion.nupkg"
    if (-not (Test-Path -LiteralPath $nupkg)) {
        throw "Local package missing: $nupkg"
    }
}

# Register the local package feed only inside the CLONED MelonLoader config.
$nugetConfig = Join-Path $ml "NuGet.config"
if (-not ((Get-Content -LiteralPath $nugetConfig -Raw) -match 'WasekuPinnedLocal')) {
    Invoke-Verified dotnet @("nuget", "add", "source", $feed, "--name", "WasekuPinnedLocal", "--configfile", $nugetConfig)
}

# Build managed MelonLoader + its patched generator. No native bootstrap is
# replaced or built. All candidate outputs remain in Workspace/stage.
$props = @(
    "-p:Platform=x64",
    "-p:ForceRID=win-x64",
    "-p:Il2CppInteropVersion=$PackageVersion",
    "-p:AsmResolverVersion=6.0.1",
    "-p:SolutionDir=$ml\",
    "-p:MLOutDir=$stage"
)
Invoke-Verified dotnet (@("build", (Join-Path $ml "MelonLoader/MelonLoader.csproj"),
    "-c", "Release", "-f", "net6") + $props)
Invoke-Verified dotnet (@("build", (Join-Path $ml "Dependencies/Il2CppAssemblyGenerator/Il2CppAssemblyGenerator.csproj"),
    "-c", "Release", "-f", "net6") + $props)
Invoke-Verified dotnet (@("build", (Join-Path $ml "Dependencies/SupportModules/Il2Cpp/Il2Cpp.csproj"),
    "-c", "Release", "-f", "net6") + $props)

# Keep the already tested Cpp2IL v108 binary and plugin intact when possible.
# The new fix changes Il2CppInterop.Generator only: re-publishing Cpp2IL
# wastes time and risks changing the SHA256 trusted by the smoke preflight.
$cppStage = Join-Path $stage "MelonLoader/Dependencies/Il2CppAssemblyGenerator/Cpp2IL"
$cppExe = Join-Path $cppStage "Cpp2IL.exe"
$cppPlugin = Join-Path $cppStage "Plugins/Cpp2IL.Plugin.StrippedCodeRegSupport.dll"
$expectedCpp2ILHash = "6b095dd603239e155d40a43753bd175f4b61f6734510a4cd809ca919283ba652"
$reuseCpp = (Test-Path -LiteralPath $cppExe -PathType Leaf) -and
    (Test-Path -LiteralPath $cppPlugin -PathType Leaf) -and
    ((Get-FileHash -LiteralPath $cppExe -Algorithm SHA256).Hash.ToLowerInvariant() -eq $expectedCpp2ILHash)
if ($reuseCpp) {
    Write-Host "[REUSE] Already verified Cpp2IL v108 binary and plugin; no Cpp2IL publish needed."
}
else {
    $cppStage = Join-Path $stage "MelonLoader/Dependencies/Il2CppAssemblyGenerator/Cpp2IL"
    New-Item -ItemType Directory -Path $cppStage -Force | Out-Null
    Invoke-Verified dotnet @("publish", (Join-Path $cpp "Cpp2IL/Cpp2IL.csproj"),
        "-c", "Release", "-f", "net10.0", "-r", "win-x64",
        "--self-contained", "true", "-p:PublishTrimmed=false", "-p:PublishSingleFile=false",
        "-o", $cppStage)
    $pluginBuild = Join-Path $stage "Cpp2ILPluginBuild"
    Invoke-Verified dotnet @("build", (Join-Path $cpp "Cpp2IL.Plugin.StrippedCodeRegSupport/Cpp2IL.Plugin.StrippedCodeRegSupport.csproj"),
        "-c", "Release", "-f", "net10.0", "-o", $pluginBuild)
    $pluginName = "Cpp2IL.Plugin.StrippedCodeRegSupport.dll"
    $pluginPath = Join-Path $pluginBuild $pluginName
    if (-not (Test-Path -LiteralPath $pluginPath)) {
        throw "Pinned StrippedCodeRegSupport plugin missing after build"
    }
    New-Item -ItemType Directory -Path (Join-Path $cppStage "Plugins") -Force | Out-Null
    Copy-Item -LiteralPath $pluginPath -Destination (Join-Path $cppStage "Plugins/$pluginName")
}

# Do NOT install, inject, delete DS-InteropFix, overwrite DLLs in Data Center,
# regenerate game interop files, or edit the user's save.
$manifest = [ordered]@{
    Status = "EXPERIMENTAL COMPILED SOURCE CANDIDATE - NOT RUNTIME VERIFIED"
    UnityExpected = "6000.6.10f1"
    MetadataExpected = 108
    MelonLoaderSource = $Pins.MelonLoader.Commit
    Il2CppInteropSource = $Pins.Il2CppInterop.Commit
    Cpp2ILSource = $Pins.Cpp2IL.Commit
    Il2CppInteropPackage = $PackageVersion
    OutputDirectory = $stage
    DSInteropFixDependency = $false
    GameFilesModified = $false
    GameSavesWritten = $false
}
$manifest | ConvertTo-Json -Depth 3 | Set-Content -LiteralPath (Join-Path $stage "waseku-build-manifest.json") -Encoding utf8

Write-Host "[OK] Candidate compilation finished in the separate workspace."
Write-Host "[SAFE] No installation in Data Center occurred."
Write-Host "[NEXT] Inspect stage files + versions; do NOT copy the compiled pack into the live game yet."
