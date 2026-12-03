# Windows PowerShell 7: discover or activate MSVC x64 for NativeAOT.
# Dot-source this helper from Build-Native.ps1. It only defines a function.
# In Activate mode environment variables change ONLY in this PowerShell
# process; no registry, machine, user, game, or save settings are changed.

function Test-WasekuMSVC {
    [CmdletBinding()]
    param([switch] $Activate)

    $requiredTools = @("cl.exe", "link.exe", "lib.exe", "rc.exe")
    $requiredVariables = @(
        "PATH", "INCLUDE", "LIB", "LIBPATH", "VCINSTALLDIR",
        "VCToolsInstallDir", "VCToolsVersion", "VSINSTALLDIR",
        "WindowsSdkDir", "WindowsSdkVersion", "WindowsSDKLibVersion",
        "UniversalCRTSdkDir", "UCRTVersion", "VSCMD_ARG_HOST_ARCH",
        "VSCMD_ARG_TGT_ARCH", "VSCMD_VER", "VisualStudioVersion",
        "ExtensionSdkDir", "WindowsSDKBinPath", "WindowsLibPath"
    )

    # Do not mistake Git's "link.exe" for the Microsoft C++ PE linker.
    function Get-MsvcToolPaths {
        param([string] $CandidatePath)
        $folders = @($CandidatePath -split ";" | Where-Object { $_ -ne "" })
        $found = @{}
        foreach ($tool in $requiredTools) {
            foreach ($folder in $folders) {
                try {
                    $candidate = Join-Path $folder $tool
                    if ([System.IO.File]::Exists($candidate)) {
                        $found[$tool] = $candidate
                        break
                    }
                }
                catch [System.ArgumentException] {
                    continue
                }
            }
        }
        return $found
    }

    $existing = Get-MsvcToolPaths -CandidatePath $env:PATH
    # PowerShell continuation is valid AFTER a binary operator.
    # Putting -and at the start of the next line breaks the parser.
    $existingValid = (
        ($existing.Count -eq $requiredTools.Count) -and
        ($existing["cl.exe"] -match '\\VC\\Tools\\MSVC\\') -and
        ($existing["link.exe"] -match '\\VC\\Tools\\MSVC\\') -and
        ($existing["lib.exe"] -match '\\VC\\Tools\\MSVC\\') -and
        ($existing["link.exe"] -match '\\Hostx64\\x64\\') -and
        (-not [string]::IsNullOrWhiteSpace($env:LIB)) -and
        (-not [string]::IsNullOrWhiteSpace($env:INCLUDE))
    )
    if ($existingValid) {
        Write-Host "[MSVC] Existing x64 C++ developer environment detected (cl/link/lib/rc)."
        return
    }

    # vswhere is installed with VS 2022/2026 and can locate Community,
    # Professional, Enterprise, or Build Tools installations. We require
    # the installed VC.Tools.x86.x64 component, not merely the VS IDE.
    $vsProgramFiles = [System.Environment]::GetFolderPath(
        [System.Environment+SpecialFolder]::ProgramFilesX86
    )
    $vswherePath = Join-Path -Path $vsProgramFiles -ChildPath "Microsoft Visual Studio/Installer/vswhere.exe"
    if (-not (Test-Path -LiteralPath $vswherePath -PathType Leaf)) {
        $vswhereCmd = Get-Command "vswhere.exe" -CommandType Application -ErrorAction SilentlyContinue
        if ($vswhereCmd) {
            $vswherePath = $vswhereCmd.Source
        }
        else {
            throw "MSVC x64 linker not configured. vswhere.exe is also missing. Install/modify Visual Studio 2026 with 'Desktop development with C++' and Windows SDK, then rerun Check. Existing .NET SDK 10 alone is insufficient."
        }
    }

    $vsArgs = @(
        "-latest", "-prerelease", "-products", "*", "-requires",
        "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
        "-property", "installationPath"
    )
    $instances = @(& $vswherePath @vsArgs)
    if ($LASTEXITCODE -ne 0) {
        throw "vswhere failed to locate Visual Studio C++ toolchains."
    }
    $vcvarsall = $null
    foreach ($instance in $instances) {
        $installPath = ([string] $instance).Trim()
        if (-not $installPath) { continue }
        $candidate = Join-Path $installPath "VC/Auxiliary/Build/vcvarsall.bat"
        if (Test-Path -LiteralPath $candidate -PathType Leaf) {
            $vcvarsall = $candidate
            break
        }
    }
    if (-not $vcvarsall) {
        throw "Visual Studio is present, but MSVC x64 tools are not installed. Open Visual Studio Installer -> Modify -> Desktop development with C++ (MSVC x64/x86 build tools and Windows 10/11 SDK), apply changes, then retry. NativeHost and .NET 10 are already compiled."
    }

    # vcvarsall is a .bat file: its environment changes do NOT propagate to
    # PowerShell directly. Execute it in a child cmd.exe, capture a filtered
    # environment map and verify tools BEFORE altering our own environment.
    # No output from 'set' is printed or stored to disk: this avoids leaking
    # inherited credentials or tokens into public console logs.
    $cmd = Join-Path $env:SystemRoot "System32/cmd.exe"
    if (-not (Test-Path -LiteralPath $cmd -PathType Leaf)) {
        throw "Windows cmd.exe not found."
    }
    $command = 'call "' + $vcvarsall + '" x64 >nul && set'
    $lines = @(& $cmd /d /c $command)
    if ($LASTEXITCODE -ne 0) {
        throw "vcvarsall.bat x64 failed. Repair/modify the Visual Studio C++ workload and Windows SDK."
    }
    $vars = @{}
    foreach ($line in $lines) {
        $value = [string] $line
        if ($value -match '^([A-Za-z_][A-Za-z0-9_]*)=(.*)$') {
            # Case-insensitive dictionary, like Windows' environment.
            $vars[$Matches[1]] = $Matches[2]
        }
    }
    if (-not $vars.ContainsKey("PATH")) {
        throw "MSVC environment initialization did not provide PATH."
    }
    $found = Get-MsvcToolPaths -CandidatePath $vars["PATH"]
    foreach ($tool in $requiredTools) {
        if (-not $found.ContainsKey($tool)) {
            if ($tool -eq "rc.exe") {
                throw "Windows SDK resource compiler rc.exe missing. In Visual Studio Installer, add Windows 10/11 SDK under Desktop development with C++."
            }
            throw "Visual Studio x64 toolchain incomplete: $tool missing. Install MSVC x64/x86 build tools."
        }
    }
    foreach ($tool in @("cl.exe", "link.exe", "lib.exe")) {
        if ($found[$tool] -notmatch '\\VC\\Tools\\MSVC\\') {
            throw "Non-MSVC executable resolved as $tool. Refusing ambiguous linker toolchain."
        }
    }
    if ($found["link.exe"] -notmatch '\\Hostx64\\x64\\') {
        throw "MSVC linker is not Hostx64/x64. Refusing incorrect native architecture."
    }
    if ([string]::IsNullOrWhiteSpace($vars["LIB"]) -or
        [string]::IsNullOrWhiteSpace($vars["INCLUDE"])) {
        throw "Visual Studio has no LIB/INCLUDE paths. Repair MSVC C++/Windows SDK components."
    }

    if ($Activate) {
        foreach ($name in $requiredVariables) {
            if ($vars.ContainsKey($name)) {
                [Environment]::SetEnvironmentVariable(
                    $name, [string] $vars[$name], "Process"
                )
            }
        }
        Write-Host "[MSVC] Activated installed VS x64 compiler/linker/Windows SDK in this build process."
    }
    else {
        Write-Host "[MSVC] Installed VS x64 compiler/linker/Windows SDK found; build preflight ready."
        Write-Host "[SAFE] No environment or machine settings changed by preflight."
    }
}
