# WUB — Waseku Ultimate Builder

**The unofficial Windows companion app for Data Center.** WUB combines MelonLoader compatibility, its own WMR mod ecosystem, a trainer, an offline-capable 3D datacenter map, live player tracking, and a desktop front end for the game's equipment shop.

**Status (2026-12-07): experimental alpha / research, not a feature-complete game companion.** This project is not affiliated with Waseku, Valve, or MelonLoader. Game-facing write actions are opt-in and fail closed; real game callbacks and compatibility have not yet been established.

## Product vision

| WUB feature | Intended experience | Current status |
| --- | --- | --- |
| MelonLoader compatibility | Use existing MelonLoader mods **and** plugins without recreating their loading lifecycle | Patched MelonLoader startup previously verified; WUB Host end-to-end integration pending |
| WMR native mods | Easier declarative event packs and opt-in C# mods with manifest, lifecycle and supported hot reload | SDK, host and event/runtime prototypes exist; live validation pending |
| Mod security & management | Approvals, SHA-256, dependency checks, per-mod diagnostics and Workshop updates | Native inventory/approval core exists; complete risk analyzer and Steamworks pending |
| Trainer | Local diagnostics and eventually consent-gated, game-validated actions | Old trainer removed during scope cleanup; requires new implementation |
| Offline 3D map | Explore datacenter layout without the running game | Historical read-only geometry discovered; 3D renderer and snapshot format not yet implemented |
| Live player marker | Show where the player is on the map in a connected session | Proposed; no verified live position API |
| Drag-to-teleport | Drag player to a valid floor location, confirm, teleport in authorized offline play | Proposed; no verified action API, disabled |
| Buy game products from WUB | Browse the in-game PC catalog and make ordinary in-game purchases from the desktop app | Proposed; no catalog or purchase API verified, disabled |

**Offline means the 3D geometry is viewable with Data Center closed**. Live player location, teleport and purchases require Data Center running, an authenticated local bridge and proven game methods. No save edits or bypass of the game's in-game currency/stock checks.

## Verified managed runtime progress

**Windows evidence, 2026-12-07:** Wmr.SDK and minimal Wmr.Host compile
with zero errors/warnings against the pinned MelonLoader 0.7.3 managed
compile reference. The standalone .NET 10 Studio bridge harness passed all
8 real StudioBridge.cs scenarios; native C++ Core CTest passed 1/1.
The independent Wub.IntegrationProbe DLL also compiled without warnings.

The **B0c** loader preflight fixture passed with both foreign DLL conflicts
(winmm.dll and winhttp.dll) and incomplete synthetic loader layouts. The
**B0d/B0e** WMR Host installer and expanded headless-smoke fixtures passed:
opt-in consent, SHA-256-bound receipt and DLLs, wrong-loader rejection,
tampered SDK refusal, journaled install/restore, and preservation of
pre-existing files and saves. All fixture game binaries are inert text.

Verified minimal Host + receipt build SHA-256 from the latest reported
Windows build:

    058d58decf61540f1f7cb230b22351b893b455c08a7a0a83a8e689900fa2468c

The host's **in-game execution is NOT verified**. An official MelonLoader
reference is compile-only and not guaranteed to match the patched game
loader. The actual Host currently targets end-of-support net6.0; runtime
compatibility/security review remains an explicit public-release gate.

A **new unified read-only readiness report** now combines the existing
loader, probe and headless Host preview checks:

    pwsh -NoProfile -File .\runtime\Get-WubGameReadiness.ps1 -GameDir 'D:\SteamLibrary\steamapps\common\Data Center'

This summary does not launch Data Center, install DLLs, modify saves,
verify Steam entitlement or establish that a Host ever ran in game.
**Windows-validated, 2026-12-07:** its TEMP-only fixture passed and a
real read-only inspection returned `BLOCKED_FOREIGN_PROXY` for the
current `winmm.dll` installation, with no files touched. Re-run the
fixture without accessing a real game:

    pwsh -NoProfile -File .\tests\Test-WubGameReadinessFixture.ps1

The existing game installation is NOT an integration test target.
On 2026-12-07 it contained `winmm.dll`. The 2026-12-08 directory listing
instead showed `winmm.dllk`, `OnlineFix64.dll`, `OnlineFix.ini` and
`dlllist.txt`. These support/renamed files do **not** prove a loader
is active, but the game folder is not a clean authorized test environment.
Do not rename, delete, chainload or otherwise change these files to
evade readiness checks. Use a separate licensed Steam installation.

A new **third-party loader footprint guard** now blocks the clean-install
classification and guarded bootstrap/Host/probe actions on those support
filenames, independently of active `winmm.dll`/`winhttp.dll` names.
**Windows validated on 2026-12-08:** 18 Python tests, four
synthetic PowerShell suites and native CTest 1/1 all passed. The two
real read-only diagnostics agree on `BLOCKED_THIRD_PARTY_LOADER` with
these four unreviewed files; no game/save writes or runtime Host proven.

The native C++ Core/CLI and WinUI Studio now also have a **read-only
integration-gate view**: it displays the exact blocker and safe next
step in the app rather than proposing Host install commands for a
foreign-proxy game root. The CLI parity command is:

    & .\native\out\x64\Release\wmr-native.exe integration-gate --game-dir 'D:\SteamLibrary\steamapps\common\Data Center'

**Windows-validated, 2026-12-07:** Studio, Core and CLI built successfully and native CTest 1/1 PASS. The actual CLI `integration-gate` correctly returned `BLOCKED_FOREIGN_PROXY`, `host_live=false` and `can_install_host_automatically=false`. **2026-12-08 live Studio process check PASS:** PID `1556`,
`Responding: True`, nonzero main window handle and correct title, with
dashboard rendering confirmed by startup log. The **Connexion au jeu**
screen itself is still pending visual inspection. The decision helper
never authorizes game installation or verifies Steam entitlement.
For a first real callback and Host heartbeat, use a separate properly
licensed clean Steam test installation and the documented reversible gates.

For the portable preview, the standalone ZIP integrity/CLI auditor at
`native/Test-WubPortable.ps1` **PASSED on Windows (2026-12-08)** for both
the previous preview.1 and the new preview.2 ZIP. The preview.2
publisher also passed native CTest twice and archive checks; local ZIP
SHA-256: `6c60f5fd01f9eedb181c42b9e8c0d43399fd3482852d72b9b836de0d8f29b442`.
**Windows 2026-12-08:** `-LaunchSmoke` of extracted preview.2 PASS
(PID 23532, responsive WUB WinUI title); TEMP-only negative fixture
also PASS for tampering, unlisted files, loader artifacts, missing CLI
and ZIP traversal. Fresh-user/second-PC first-run verification is
still pending. See
[portable second-PC QA](docs/WUB_PORTABLE_QA.md).

The standalone `native/Test-WubFirstRun.ps1` TEMP-isolated
settings/WinUI smoke **PASSED on Windows 2026-12-08** for preview.2:
CLI + empty synthetic Steam checks PASS, responding PID 8448 and a
sandboxed startup trace. The real user's Steam libraries still found
the game; game-absent onboarding is **not** yet verified. It cannot replace a genuine fresh Windows
account/PC onboarding test. See [Portable QA](docs/WUB_PORTABLE_QA.md).

For the remaining clean-PC onboarding check, a new optional
`native/Prepare-WubPortableTrial.ps1` assembles an offline
SecondPC-Trial folder from the existing preview.2 ZIP with transfer
SHA-256 checksums and both portable QA scripts. It does not rebuild
preview.2 or modify game files. **Kit creation is pending Windows
verification.** The first-run smoke now offers `-WaitForClose`
to clean temporary settings after a manual GUI close. See
[portable QA](docs/WUB_PORTABLE_QA.md).

See [minimal Host build](docs/WUB_MINIMAL_HOST_BUILD.md),
[SHA-bound headless Host smoke](docs/WUB_HEADLESS_SMOKE.md) and
[authorized real-game integration gates](docs/WUB_REAL_GAME_SMOKE.md).

## Technology direction

- **Desktop app:** C++20 with WinUI 3 and Windows App SDK, CMake/MSVC/CTest.
- **Map renderer:** proposed Direct3D 11 + WinUI 3 `SwapChainPanel`, starting from synthetic low-poly geometry. Real game-derived snapshots will stay local and versioned.
- **Game runtime:** .NET/C# WMR Host layered onto pinned, locally patched MelonLoader for Data Center's Unity 6000.6 / IL2CPP metadata108 environment.
- **Mod compatibility:** MelonLoader remains responsible for legacy plugin/mod load phases; WMR handles WMR-native mods separately without loading the same assembly twice.
- **Bridge:** versioned, local-only, bounded read-only telemetry by default; sensitive game actions require per-request consent and game-side revalidation.
- **Delivery:** **no Python runtime requirement** in the final Windows product. Existing Python scripts are build/test migration debt, not a chosen runtime architecture.

WUB aims to make modding **simpler and more reliable**, not to claim that WMR mods automatically run faster or are inherently safe. Untrusted .NET mods execute with full user privileges; a metadata risk report is not an OS sandbox.

## What has been verified

- On **4 December 2026**, Data Center ran a patched MelonLoader support module, and a historic read-only AtlasProbe 0.3.2 scan found **1,049 rack mounts** across the game scene.
- On **6 December 2026**, WMR Studio compiled and started as a WinUI 3 desktop application; native CLI/core tests were exercised on Windows.
- On **7 December 2026**, obsolete Python datacenter planner modules, AtlasProbe code, trainer code and unrelated UI pages were removed from `main` to simplify dependencies. **The requested trainer/map features remain in WUB's product vision and must be rebuilt cleanly.** Historical versions remain in Git.
- The **WMR Host in-game integration after cleanup has not been validated**. The map renderer, live player tracking, teleport and shop are not implemented.
- An existing third-party proxy DLL currently blocks automatic loader preparation; never overwrite it or assume it can safely chainload the MelonLoader bootstrap.

## Repository layout

| Directory | Role |
| --- | --- |
| `native/` | Current C++20 native core, CLI, WinUI desktop app and CTest |
| `runtime/Wmr.Host/` | Experimental .NET MelonLoader Host, events, hot reload and local Studio bridge |
| `runtime/Wmr.SDK/` | WMR author API (still required for the native mod vision) |
| `runtime/Wmr.LegacyInspector/` | Read-only managed assembly metadata inspector |
| `compat/melonloader/` | Pinned Unity 6/IL2CPP compatibility build tooling; Python migration pending |
| `docs/WUB_PRODUCT_SPEC.md` | Product contract, map/teleport/shop safety constraints and milestones |
| `docs/ROADMAP.md` | Implementation progress and gates |

## Native Windows builds (do not install into the game)

```powershell
git pull origin main
pwsh -NoProfile -File .\native\Build-Native.ps1 -Mode Core
pwsh -NoProfile -File .\native\Build-Native.ps1 -Mode Studio
```

These are build-only commands. They do not prove an in-game WMR runtime session.

## Offline map foundation — MAP0 (new source, Windows build pending)

WUB now includes a strict, read-only JSON geometry snapshot validator in native C++ and a 5-box synthetic two-floor example. This is **not yet a 3D viewer**, and it does not read player coordinates or game files. See [offline map snapshot v1](docs/WUB_OFFLINE_MAP_V1.md). Run the latest Core build/CTest and `wmr-native.exe map-summary` before describing MAP0 as Windows-validated.

## Public preview packaging (source; Windows validation pending)

The current priorities are **a stable MelonLoader/WMR runner and a usable Windows app**. The map, trainer and shop come **after** the mod loader is proven. WUB now includes native read-only Steam multi-library discovery, a first-run folder picker, and a MelonLoader Mods/Plugins filename inventory.

For a **developer-built unsigned portable tester preview**, run on Windows x64 after pulling main:

    pwsh -NoProfile -File .\native\Publish-WUB.ps1 -Version '0.1.0-preview.1'

This runs the native Studio build and CTest, then packages App/WUB.exe, the offline CLI, app-local dependencies, a checksum list and setup instructions in native/dist/. It needs **no Python at runtime**. The resulting ZIP has **not** been built or tested on a clean second PC yet. It is not a mod loader release, MSIX installer or signed software.

The Windows App SDK Runtime 2.7 and Visual C++ x64 Redistributable are prerequisites for this framework-dependent unpackaged WinUI app. See [Public release and verification gates](docs/WUB_PUBLIC_RELEASE.md).

## Current game integration development (WUB probe)

WUB now includes a separate, developer-only **MelonLoader callback probe** in C#/.NET 6, an offline probe build script, a guarded hash-journal installer/restore, and a native `game-probe` status reader. It checks a live Data Center process before claiming a real game connection. It is not the final WMR Host or a public automatic mod installer.

Read [WUB game integration probe](docs/WUB_GAME_INTEGRATION_PROBE.md) before testing. With the current foreign `winmm.dll` loader in the game root, **only read-only Status is appropriate**; do not bypass the conflict guard or modify foreign DLLs.

Build and inspect without writing to the game:

    git pull origin main
    pwsh -NoProfile -File .\native\Build-Native.ps1 -Mode Studio
    pwsh -NoProfile -File .\runtime\Build-WubGameProbe.ps1
    $game = 'D:\SteamLibrary\steamapps\common\Data Center'
    pwsh -NoProfile -File .\runtime\Test-WubGameProbe.ps1 -Mode Status -GameDir $game
    & .\native\out\x64\Release\wmr-native.exe game-probe --game-dir $game

Optional synthetic rollback test after building the probe:

    pwsh -NoProfile -File .\tests\Test-WubProbeFixture.ps1

The rollback fixture no longer depends on a compiled DLL. If the patched
MelonLoader stage is missing, build the C# probe using the **official pinned
compile-only reference** (without changing your game):

    pwsh -NoProfile -File .\runtime\Build-WubGameProbe.ps1 -UseOfficialReference

The subsequent Windows run revalidated the native build and CTest, but
revealed a PowerShell `Split-Path -LiteralPath ... -Parent` parameter-set
error in the fixture, now fixed in source. Reference acquisition also needs
retesting with phase-specific diagnostics. If direct GitHub downloads fail,
use the pinned official ZIP manually:

    pwsh -NoProfile -File .\runtime\Build-WubGameProbe.ps1 -UseOfficialReference -OfficialArchivePath "$env:USERPROFILE\Downloads\MelonLoader.x64.zip"

The ZIP's official SHA-256 must match; this never installs MelonLoader into
Data Center. The real-game loader remains blocked on the current
foreign-proxy installation. The real-game loader remains
blocked on the current foreign-proxy installation.

## Next milestone

Stabilize first-run setup and packaging on Windows, validate the portable build on a clean Windows user account/VM, then prove a reversible no-mod loader boot and one legacy MelonLoader **mod** plus **plugin** in an authorized Steam installation. Only after a stable, reproducible mod-runner should the map, trainer, or shop gain priority.

See **[WUB Product Specification](docs/WUB_PRODUCT_SPEC.md)** and **[Roadmap](docs/ROADMAP.md)**.

No proprietary binaries, private saves, purchased assets or unlicensed editor materials are distributed in this repository.
