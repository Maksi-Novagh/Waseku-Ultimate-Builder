# WUB — Minimal game-independent WMR Host build

**Minimal Host and Studio bridge contract validated on Windows, 2026-12-07:** 0 compiler warnings; 8/8 actual production `StudioBridge.cs` test cases PASS on the standalone .NET 10 LTS harness without `NETSDK1138`. Real in-game loading remains unverified.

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

## 2026-12-07 Windows compilation result and warning cleanup

The author's first Windows run with a cached local MelonLoader reference
successfully built both Wmr.SDK and the minimal Wmr.Host. After pulling
the earlier StrictMode fix, the second run also succeeded with
`-UseOfficialReference`.

The second binary's SHA-256 was
`11fb1b8ecf438a0f54f04c06b151f7061660e62120ac0fc6fc0ec3e78e943cce`.
This identifies the binary from that specific build, not a future release
or a game-tested mod.

Both runs had three non-blocking C# warnings:
`CS0649` for `Loader._debugGuiFailed` and `CS0169` for
`Loader._debugExpanded` and `Loader._hubTab`. These fields are exclusively
used by the Unity IMGUI overlay and are now declared in
`DebugOverlay.cs` instead of shared `Diagnostics.cs`. The minimal
build additionally uses `TreatWarningsAsErrors=true`. No functionality
was removed from the full variant.

**Source fixes are committed, but the new zero-warning build is not yet
verified on Windows.** Re-run only:

    git pull origin main
    pwsh -NoProfile -File .\runtime\Build-WmrHeadless.ps1 -UseOfficialReference

The desired outcome is Wmr.SDK and Wmr.Host compiling with **zero
warnings**. Do not copy the resulting DLL into the current game:
`FOREIGN_PROXY_PRESENT_NO_CHAINLOAD` remains a separate blocker.

## 2026-12-07: conditional GUI status compile fix

The next Windows build correctly enforced `TreatWarningsAsErrors` and
revealed a real error:

    StudioBridge.cs(96,33): error CS0103: '_debugGuiFailed' does not exist

Cause: `_debugGuiFailed` was moved into `DebugOverlay.cs`, which is
intentionally excluded from minimal builds, but the common
`StudioBridge.cs` still read that field when writing `hub_gui_ok`.

**Source fix, pending Windows rebuild:** minimal builds now declare
`WUB_HEADLESS_HOST` in the project configuration. The bridge writes
`hub_gui_ok=false` for that build; the complete Unity IMGUI build
retains its original `!_debugGuiFailed` result. The UI-only field stays
out of the headless compilation, avoiding both CS0103 and the original
CS0649 warning.

To validate on Windows (does not access Data Center):

    git pull origin main
    pwsh -NoProfile -File .\runtime\Build-WmrHeadless.ps1 -UseOfficialReference

Require a passing `Wmr.SDK` and `Wmr.Host` build with **zero warnings**.
Even if it passes, the true in-game connection remains unverified.

## 2026-12-07: zero-warning build and Studio bridge contract gate

**Last verified Windows compile:**
`Wmr.SDK` and `Wmr.Host` both built with zero warnings after the
`WUB_HEADLESS_HOST` fix (2026-12-07). The resulting Host DLL SHA-256 was
`4228f2d998fc6aedccb7b9bd1f8a970708193c9965f41a80d9f73b49353c7b99`.

The following **new source addition is not yet Windows-tested**:
`tests/WmrBridgeContract/` compiles the **production** `StudioBridge.cs`
with inert compile-local MelonLoader stubs and temporary fake user data.
It checks eight protocol scenarios: initial heartbeat, bad JSON, invalid
request ID, unsupported gameplay action, safe mode, one-time approved
refresh (only a test counter), STOPPED state on shutdown, and refusing to
create an unknown parent directory. No real mod assemblies are loaded.

`Build-WmrHeadless.ps1` now automatically compiles and executes that
test after building the managed Host, and refuses to report full success
if the contract fails. The test target is .NET 6 with major-version
runtime roll-forward for machines with a newer .NET runtime.

The native C++ game-bridge reader was also hardened: a heartbeat no longer
counts as a live Host connection unless `Mods/Wmr.Host/Wmr.Host.dll`
is present. Its synthetic regression fixture now checks that orphan status.

### Next local checks (no game installation)

    git pull origin main
    pwsh -NoProfile -File .\runtime\Build-WmrHeadless.ps1 -UseOfficialReference
    pwsh -NoProfile -File .\native\Build-Native.ps1 -Mode Core

Expected after a successful managed test:
`[PASS] 8 WMR Studio bridge contract scenarios`, followed by
`[PASS] Host core DLL`. Native Core must pass CTest too.

**These checks do not claim the Host is connected to Data Center**.
A real in-game callback in a clean, authorized loader setup remains the
next decisive milestone.

## 2026-12-07: contract and native regression suite PASS on Windows

User-verified on their Windows 11 system:

- `Build-WmrHeadless.ps1 -UseOfficialReference` built Wmr.SDK and
  minimal Wmr.Host (no warnings), then **passed all eight executable
  tests of the production StudioBridge.cs**, with disposable .NET stubs.
- The resulting Host DLL SHA-256 was
  `5af9ed2e46404335c3dc3aec876e6c668e552fe12a05bc6194b168d5651b6b8b`.
- `Build-Native.ps1 -Mode Core` built the C++ core/CLI and **CTest
  1/1 PASS**, including the orphaned Host heartbeat regression.
- Neither action modified a real game executable, loader, mod or save.

The standalone bridge-contract harness produced `NETSDK1138` because
it was still targeting .NET 6. **Only the standalone test harness**
now targets .NET 10 LTS, with `RollForward=Major` for machines that
have only a newer runtime (the user's .NET 11 runtime, for example).
Its next Windows execution is **pending**.

The actual `Wmr.Host.dll` stays on net6.0 because the current
MelonLoader 0.7.3 managed API compatibility has been verified only
at that target. .NET 6 is no longer supported by Microsoft, so
**upgrading the in-game Host runtime is an explicit public-release
compatibility/security gate**. Never mask this risk by silently
suppressing `NETSDK1138` for the real Host.

A single command validates the changed standalone test harness
without rebuilding the native C++ core:

    git pull origin main
    pwsh -NoProfile -File .\runtime\Build-WmrHeadless.ps1 -UseOfficialReference

The desired result is eight passed contract scenarios with no
`NETSDK1138` warning. This remains an offline build and validation
step, not proof of in-game loading.

## 2026-12-07: .NET 10 contract retest PASS; bootstrap conflict regression

The latest Windows verification reran the minimal Host build and
all **eight** production StudioBridge scenarios after the standalone
test harness moved to .NET 10 LTS. Everything passed, and the previous
`NETSDK1138` warning is gone. Verified Host binary SHA-256:
`b28605806258594023a7188503f6adca9cae7838635c3e928c78abb5c4739253`.

Source change for the next gate: the *read-only*
`runtime/Test-WmrBootstrap.ps1` now refuses to report a reversible
loader ready if a foreign `winmm.dll` or `winhttp.dll` exists,
even when the reversible loader files and journal are complete.
A new disposable TEMP fixture checks this behavior and verifies
that existing placeholder files and saves are not modified.

Run only the synthetic preflight regression, no game access:

    git pull origin main
    pwsh -NoProfile -File .\tests\Test-WmrBootstrapFixture.ps1

It has **not yet been verified on Windows**. It does not install
MelonLoader, rename a foreign proxy, or execute any game code.
See [real-game smoke readiness](WUB_REAL_GAME_SMOKE.md).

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
