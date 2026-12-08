# WUB — Public release strategy / first-run quality gates

**Priority since 2026-12-07:** a reliable and approachable **mod loader first**.
The offline map, trainer and shop remain on the product roadmap but are
**post-release enhancements**. A working Studio window alone is not a
validated mod loader or a stable public release.

## 2026-12-07 native integration gate build (current source)

The user's latest Windows run rebuilt WUB Native Core, CLI and WinUI 3
Studio successfully using pinned WinAppSDK 2.7.0. CTest 1/1 PASS,
including the new twelfth integration-gate suite. CLI
`integration-gate` on their current Data Center directory returned
`BLOCKED_FOREIGN_PROXY`, with automatic Host installation denied and no
game or save files changed. The native decision agrees with the prior
read-only PowerShell report.

`Start-Process` for WMR-Studio.exe returned to PowerShell with no error,
but **this does not prove that the window appeared or displayed the
new integration warning correctly**. A separate `Diagnose-Studio.ps1
-NoLaunch` check and visual inspection of **Connexion au jeu** are still
needed. The game itself remains excluded from loader-install tests until
a separate clean, licensed Steam installation exists.

## 2026-12-08 live Studio confirmation and loader footprint guard

A fresh `native/Diagnose-Studio.ps1 -ObserveSeconds 10` run on
Windows reported **PID 1556 RUNNING**, **Responding: True**, main
window handle **30936632** and the expected WUB Studio title.
The application startup trace reached dashboard rendering and window
activation. The **Connexion au jeu** page remains to be visually checked;
these logs do not prove live Data Center callbacks.

The latest game-root file inventory shows `winmm.dllk`,
`OnlineFix64.dll`, `OnlineFix.ini` and `dlllist.txt`, with no
`winmm.dll` listed under that exact name. These are **third-party loader
remnants requiring review**; their presence does not prove which DLL,
if any, is active. The new source refuses clean-install bootstrap,
probe and Host installation on such remnants, independently of active
alternate proxy DLLs. Expanded synthetic Python/PowerShell/C++
regressions **passed on Windows on 2026-12-08** (Python 18/18, four
PowerShell suites, native CTest 1/1). The actual read-only PowerShell
and native CLI diagnostics both returned `BLOCKED_THIRD_PARTY_LOADER`,
with the four named remnants, no verified host and no game/save writes.

The existing game folder is not a suitable integration test
environment. Do not edit third-party files or attempt a proxy-chain.

## 2026-12-08 portable preview QA tooling (new source)

Standalone `native/Test-WubPortable.ps1` now validates a WUB
preview ZIP or extracted root on Windows without Visual Studio,
Git, Python or CMake. It checks archive entry safety, full SHA-256
manifest, version/schema, absence of bundled third-party game
loader files, and runs the packaged CLI `version` command.
An optional `-LaunchSmoke` launches only WUB Studio and observes
the UI process/window. See [Portable QA](WUB_PORTABLE_QA.md).

**Windows 2026-12-08 evidence:** the standalone auditor PASSED on both
preview.1 and preview.2, including ZIP extraction, full SHA-256 files,
manifest, and CLI version. The user successfully built preview.2
from clean source; publisher CTest passed twice (1/1 each) and archive
round-trip checksum PASS. Local preview.2 ZIP SHA-256:
`6c60f5fd01f9eedb181c42b9e8c0d43399fd3482852d72b9b836de0d8f29b442`.

**Windows 2026-12-08 follow-up PASS:** the negative archive fixture refused
README tampering, unlisted files, SHA-listed third-party loader artifacts,
missing CLI and ZIP traversal, then revalidated the restored copy.
The extracted preview.2 GUI smoke also PASSED (PID 23532,
responsive WinUI window with expected WUB title). These are same-PC
results, not a clean Windows profile test.

**Still pending:** fresh Windows profile or second-PC prerequisites,
onboarding, UI review of Connexion au jeu and actual game mod loading. The ZIP is
not verified as an uploaded GitHub Release attachment.

`tests/Test-WubPortableFixture.ps1` performed its disposable negative
checks and **PASSED on Windows 2026-12-08**; no game files or original
portable ZIP were changed.

## 2026-12-08 isolated first-run preparation (new source)

`native/Test-WubFirstRun.ps1` now supports a portable preview GUI
smoke using a temporary LOCALAPPDATA/APPDATA, confirms a WinUI startup
trace in that sandbox, and separately checks native no-game discovery
against an empty synthetic Steam library. No real Data Center
files, Steam account or existing WUB preferences are modified by its
intended test flow. **Windows run PASS, 2026-12-08**: portable SHA/CLI verification, empty synthetic Steam discovery, WinUI PID 8448 responding and startup trace confined to TEMP. Steam was still discoverable in the real current Windows account, so this is not proof of game-absent onboarding.

**This is NOT a fresh Windows user or VM test.** Normal Steam discovery
also reads the Windows user registry; the helper does not override
that. A genuine clean-account/second-PC first-run test and visual
review remain outstanding.

## 2026-12-08 second-PC trial-kit tooling (new source)

`native/Prepare-WubPortableTrial.ps1` is an opt-in, non-overwriting
assembler for the existing verified preview.2 ZIP. It rechecks archive
integrity, copies the ZIP and both standalone QA scripts into a
transfer-ready folder under `native/dist`, writes SHA-256 transfer
checksums and second-PC instructions. It does NOT publish a GitHub
Release, rebuild the application or install/load any game DLL.

The first-run checker also now supports `-WaitForClose`: after a
manual GUI close it removes its own disposable LOCALAPPDATA sandbox.
These **new source changes still need a Windows run**. R1 remains
open until a real clean-account/second-PC onboarding check is done.

## What is actually verified?

### WUB 0.1.0-preview.1 — first successful packaging (2026-12-07)

- Local clean tracked source revision `3d96ae260c6a2c154ed4e6be75a3cdfe685ec465` compiled with MSVC 19.52, WinApp SDK 2.7.0 and Windows SDK 10.0.26100.0.
- CMake built `wmr_core.lib`, `wmr-native.exe`, `wmr-native-tests.exe` and `WMR-Studio.exe`.
- CTest `wmr-native-core` **1/1 PASS** both during the build and during the publish gate.
- `native/Publish-WUB.ps1 -Version '0.1.0-preview.1'` created and round-trip checksum-verified `native/dist/WUB-0.1.0-preview.1-win-x64.zip`.
- Reported ZIP SHA-256: `e4e3f047564ad32ed0cc1c16d606b2fde9afaa261c281ae9b9644aacc7fc6d40`.
- No game executable, DLL, save, config or license file was changed by the build/package pipeline.
- **At this build phase not tested:** extracted App/WUB.exe launch, Steam auto-discovery, WinAppSDK on a second PC, MelonLoader runtime, WMR Host and install/rollback integration. **Follow-up local extracted-ZIP smoke succeeded:** CLI version was correct, discover found D:/SteamLibrary and the Workshop folder, and the user supplied a screenshot of the functioning WUB GUI. This does not substitute for a fresh-PC test.

This checksum identifies **that specific local archive**. A later source revision or rebuild may produce a different archive hash. The archive exists on the author's PC, not as a verified GitHub Release attachment.


- Native C++20 Core, CLI, CTest and WinUI 3 Studio built successfully on the
  author's Windows machine on Dec 7. A Studio process was responsive and had
  the correct WUB title.
- Core built and passed CTest **after MAP0** changes on Dec 7. The manual
  map-summary command in the initial log pointed at .jsonm (typo), so
  it did not test real CLI JSON parsing.
- The patched MelonLoader support module loaded in a reversible Steam test
  on Dec 4, but **WUB-managed MelonLoader mod/plugin launch and WMR Host have
  not been validated** after the repository cleanup.
- The installer refuses mixed/unreviewed DLL proxies. No assumption that
  a third-party dlllist.txt can safely load the MelonLoader bootstrap.

## WMR Host compile-only milestone (2026-12-07)

**Verified on Windows:** Wmr.SDK and minimal Wmr.Host build with **zero
errors and zero warnings** against the official verified MelonLoader
v0.7.3 managed compile-only reference. Host SHA-256 for the latest
tested build: `4228f2d998fc6aedccb7b9bd1f8a970708193c9965f41a80d9f73b49353c7b99`.

**Also verified on Windows:** the eight scenarios of the production
`StudioBridge.cs` contract passed with inert fixtures; native C++ Core
CTest 1/1 PASS (including orphaned-heartbeat rejection). The validated
minimal Host build SHA-256 is
`5af9ed2e46404335c3dc3aec876e6c668e552fe12a05bc6194b168d5651b6b8b`.

The isolated test harness previously generated `NETSDK1138` because
it targeted .NET 6. Its source now targets supported **.NET 10 LTS**;
this test-only change needs a Windows re-test. The **real** WMR Host
still targets .NET 6 for MelonLoader compatibility, which is an
end-of-support security and compatibility risk to resolve before
public stable release.

None of this proves that MelonLoader can load the Host in Data Center,
or that WUB is ready to distribute as a functioning mod runner.

## Latest Studio bridge validation (2026-12-07)

The isolated .NET 10 LTS bridge harness ran on Windows with
**8/8 PASS** and no NETSDK1138 warning. Minimal WMR Host and SDK
compiled successfully, zero warnings. Host DLL SHA-256:
`b28605806258594023a7188503f6adca9cae7838635c3e928c78abb5c4739253`.

A separate read-only bootstrap preflight hardening now refuses
conflicting `winmm.dll` / `winhttp.dll` even alongside an otherwise
complete reversible-loader layout. Its synthetic regression
`tests/Test-WmrBootstrapFixture.ps1` is committed but awaits
Windows validation. None of these tests execute a mod or the game.

## Bootstrap preflight and Host rollback verification

- The read-only `Test-WmrBootstrapFixture.ps1` **passed on Windows
  2026-12-07** for clean, foreign-proxy and incomplete synthetic layouts,
  with original file/save hashes preserved.
- `Test-WmrHostFixture.ps1` **passed on Windows 2026-12-07**:
  consent, foreign-proxy refusal, unowned stage refusal, SHA-256
  journal, tamper protection, restore without the loader and
  unchanged mods/plugins/saves in a disposable TEMP layout.
- A new **headless-smoke** build receipt now pins the exact loader
  reference, minimal Host and SDK via SHA-256. The opt-in installer
  refuses a mismatched loader. Expanded TEMP-only fixture scenarios
  and receipt build are **pending Windows verification**.
- The normal Host installer still refuses the current game directory's
  foreign proxy and cannot be tested as a real loader there.
- No real in-game WMR Host callback has been verified.

## First-run and distribution work now in source

- Steam registry + Steam libraryfolders.vdf native C++ discovery (including
  secondary libraries), capped inputs and a normal manual path selection.
- An empty or invalid game directory displays a friendly setup screen instead
  of making the whole dashboard unavailable.
- The My Mods view inventories existing Mods/ and Plugins/ DLL filenames
  without executing them, with explicit unverified status.
- A native Windows **portable preview** packager:
  native/Publish-WUB.ps1. It compiles from the current clean Git revision,
  requires CTest success and smoke-checks the offline native CLI before
  assembling an x64 ZIP containing App/WUB.exe, App/wmr-native.exe and the
  locally built app-side DLL dependencies. A SHA-256 manifest, source commit
  and README-FIRST.txt describe what is included and what is not verified.
- Package does **not** contain the game, MelonLoader, game saves, Workshop
  mods, third-party proxy DLLs, or a Python runtime.
- The script does **not** upload or release an artifact on GitHub.

The Windows build, CTest and archive round-trip **now pass**. The first-run, clean-device and in-game runner checks remain pending.
Do not post the archive as a stable WUB release until those checks pass.

## Developer: create a local portable preview

Windows x64, with PowerShell 7, VS 2026 C++, CMake, Git, WinApp CLI, and
the required Windows App SDK/Visual C++ developer environment installed:

    git pull origin main
    pwsh -NoProfile -File .\native\Build-Native.ps1 -Mode Studio
    & .\native\out\x64\Release\wmr-native.exe discover
    & .\native\out\x64\Release\wmr-native.exe map-summary --file .\native\examples\wub-synthetic-map.json
    pwsh -NoProfile -File .\native\Publish-WUB.ps1 -Version '0.1.0-preview.1'

The publish script builds and runs CTest itself; the first explicit build
above is optional. It outputs native/dist/WUB-0.1.0-preview.1-win-x64.zip
plus a SHA-256 of that ZIP. It refuses to overwrite an existing ZIP.

If the publish gate fails, fix the **first** failure, rebuild and rerun; do
not disable the tests or edit game files to make publishing succeed.

## End-user: portable preview requirements

For a framework-dependent unpackaged WinUI 3 app on an unfamiliar PC:

1. Install the supported **Windows App SDK 2.7** runtime (not the WinApp CLI
   developer tool), as documented by Microsoft.
2. Install the Microsoft **Visual C++ x64 Redistributable**.
3. Extract the **entire** ZIP, then double-click App/WUB.exe. Do not
   separate the executable from its DLLs.
4. WUB searches the Steam registry and library folders. If Data Center is
   installed in an unusual location, configure its folder under Settings.
5. The app does not require Python or Visual Studio to **run**. The build
   machine needs development tools; the end-user PC does not.

Microsoft documentation:
- [Unpackaged framework-dependent deployment](https://learn.microsoft.com/en-us/windows/apps/windows-app-sdk/deploy-unpackaged-apps)
- [Deploy WinUI unpackaged](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/unpackage-winui-app)
- [Windows App SDK downloads](https://learn.microsoft.com/en-us/windows/apps/windows-app-sdk/downloads)

A ZIP is a **portable preview**, not a signed MSI/MSIX installer. Windows
may warn about a downloaded unsigned executable. Do not instruct users to
turn off Defender, SmartScreen, or other security controls. Future public
releases should use a signed installer and predictable per-user upgrades.

## In-game integration status (2026-12-07)

**Follow-up verified on Windows:** offline fixture installation and
SHA-256 rollback PASS, with the original synthetic plugin unchanged.
Official MelonLoader 0.7.3 API-only reference was used to compile the
minimal .NET 6 probe (2 nullable warnings). The warnings have been fixed
in source and are now treated as build errors; the rebuilt binary is
not yet validated. This is **not** a game-side loading success, and
`winmm.dll` remains a hard blocker for installing the probe into the
current game installation.



The first Windows probe build encountered a missing patched MelonLoader
reference folder; the old fixture was blocked as a consequence. A pinned
official upstream v0.7.3 compile-only reference fetcher and a fully synthetic
rollback fixture are now committed for Windows revalidation. Both are
development-side tools and never install MelonLoader into Data Center.



A minimal independent C# MelonLoader callback probe, a guarded test-only installer,
and a PID-verified native heartbeat reader have been added to the repo
(see [probe guide](WUB_GAME_INTEGRATION_PROBE.md)). They are **not yet built
or smoke-tested on Windows**. A probe success does not equal a functioning
WMR Host. The known foreign winmm.dll is still a hard stop for the existing
game install path.

## Stable release acceptance gates (all mandatory)

- [ ] **Native build on clean Windows**: current commit's CLI, Core/CTest,
      WinUI UI start and settings picker work on x64.
- [ ] **Fresh-user launch**: no hardcoded developer paths; auto-detection
      works from Steam library config and manual picker also works.
- [ ] **Portable smoke on another Windows device/VM**: runtime prereqs,
      dependencies, drag/drop ZIP extraction, launch, restart and logs.
- [ ] **No-mod game launch**: reversible boot of the **authorized** game,
      verified clean exit and rollback.
- [ ] **MelonLoader mod and plugin**: at least one approved, known-good mod
      and one plugin run under the original lifecycle in Data Center; no
      duplicate loading, callback ordering proven, errors diagnosed.
- [ ] **WMR native mod**: one data-only event pack and one approved managed
      mod, with logs, activation/deactivation and restart behavior confirmed.
- [ ] **Failure handling**: unknown third-party proxies block deployment;
      no replacing/chaining foreign DLLs or bypassing license/authentication
      checks. Corrupt config/dependency missing/stale game paths do not
      crash the desktop app.
- [ ] **Security**: hash-bound approval, backup/recovery tested on disposable
      fixture and untrusted DLLs never automatically executed.
- [ ] **Release engineering**: license/legal review for redistributed
      dependencies, code signing, reproducible artifact hashes, clean second-PC
      smoke and a clear uninstall/update path.
- [ ] **Usability**: UI presents accurate installed/blocked status,
      meaningful logs, onboarding, recovery and no fake "Connected" display.

Only after these tests should a **stable** public release be labeled as
working. Before then, publish only clearly marked tester previews, not
advertising the project as an operational mod loader.

## After the stable mod loader

The offline 3D map, live player overlay, authorized trainer operations and
desktop in-game shop are important WUB goals, but must not block the first
useful, stable mod manager/runner release.
