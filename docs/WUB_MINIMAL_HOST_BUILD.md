# WUB — Minimal game-independent WMR Host build

**Implemented in source 2026-12-07; Windows build verification pending.**

## Why two Host build configurations?

Wmr.Host is a managed MelonMod. The C# mod lifecycle, approved WMR
package loader, local Studio bridge, and bounded log queue can be compiled
against the official MelonLoader managed API reference. The optional IMGUI
overlay in DebugOverlay.cs references generated Unity interop assemblies
only available after a suitable, verified Data Center MelonLoader run.

Do not force a full Host build against missing game-generated assemblies
simply to test the rest of the C# source. The build variants are:

| Mode | Included | Needs game directory? |
| --- | --- | --- |
| Minimal (new, compile-only) | Loader, StudioBridge, EventRuntime, ManagedHotReload, Diagnostics, Wmr.SDK | **No** |
| Full (existing) | Minimal components plus DebugOverlay.cs | **Yes**, plus patched MelonLoader and matching generated Unity/IL2CPP interop assemblies |

The minimal variant uses the same real WMR loader, mod management and
local bridge source; it omits only the optional Unity IMGUI overlay.
Diagnostics.cs provides the shared DebugLine queue to both variants.

## Test minimal mode on Windows

After the successful official reference setup used to compile
Wub.IntegrationProbe.dll, from the repository root:

    git pull origin main
    pwsh -NoProfile -File .\runtime\Build-WmrHeadless.ps1 -UseOfficialReference

The script uses the same SHA-256-pinned official v0.7.3 MelonLoader
archive and cached managed MelonLoader.dll. It does not need an
installed Data Center game, GameAssembly.dll, generated
Il2CppAssemblies, winmm.dll, or Python.

Expected on a successful build:

    [PASS] Host core DLL: ...\runtime\Wmr.Host\bin\headless\Release\net6.0\Wmr.Host.dll

The build reports a SHA-256 for the resulting binary. It does **not**
load the binary, run a game, install a mod, alter a save, or demonstrate
that the real game's loader can load the Host. No Windows GUI changes
are included in this minimal build.

An explicitly provided trusted MelonLoader net6 reference directory can
also be used:

    pwsh -NoProfile -File .\runtime\Build-WmrHeadless.ps1 -LoaderNet6 "C:\trusted\MelonLoader\net6"

## 2026-12-07 PowerShell StrictMode build-script fix

The first on-device invocation of `Build-WmrHeadless.ps1 -UseOfficialReference`
stopped **before the compiler was launched** because the script read
`$LASTEXITCODE` following a *PowerShell script invocation*. That variable
may be undefined under `Set-StrictMode`; it should be checked after
native commands such as `dotnet`, not assumed after a successful `.ps1`
helper call.

The script now checks the immediate PowerShell command success and validates
the helper's structured JSON and reference DLL path. The correction is
**committed but awaits a fresh Windows build test**.

If the official reference is already cached, an additional useful path is:

    pwsh -NoProfile -File .\runtime\Build-WmrHeadless.ps1 -LoaderNet6 "$env:LOCALAPPDATA\WUB\References\MelonLoader-v0.7.3"

This uses the verified compile-only API cache, not a game installation.
Do not place the resulting Host DLL in Data Center yet.

## Actual game callback is still a separate gate

Even after the minimal Host compiles, the next real-game milestones are:

1. On a properly authorized **clean** Steam test installation, validate a
   reversible patched Unity-6-compatible MelonLoader bootstrap.
2. Install only the independent Wub.IntegrationProbe in that test
   installation, prove OnUpdate heartbeats and a verified real-game PID,
   then restore it.
3. Build the **full** Host against the exact generated interop assemblies
   for that game build and validate its own Studio bridge.
4. Test an approved MelonLoader mod and plugin separately.
5. Produce clean-machine installation and restore evidence before calling
   WUB a stable public mod runner.

**The existing game installation contains foreign winmm.dll, so its
fail-closed FOREIGN_PROXY_PRESENT_NO_CHAINLOAD diagnostic remains correct.**
Nothing in this new build configuration changes or bypasses that condition.
