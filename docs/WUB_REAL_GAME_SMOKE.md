# WUB — Real-game integration: authorized clean-install smoke gates

2026-12-07 status: **read-only runbook only**; no new game loading is proven.

## Verified versus unverified

Verified on Windows: WUB native Core + Studio build, local portable ZIP
smoke, synthetic probe install/restore, C# MelonLoader callback probe
compilation, minimal Wmr.Host + Wmr.SDK compilation with zero warnings,
eight production StudioBridge contract scenarios on .NET 10 LTS, and
native CTest 1/1 PASS.

Not yet verified in the current build: real callback execution in Data Center,
the full Host Unity IMGUI build, Host connection to a real game process,
legacy MelonMod and MelonPlugin loading, and clean-machine distribution.

## Current game directory is NOT a valid integration test target

On 2026-12-07, read-only status showed `winmm.dll` with
Online-Fix-related files and no reversible MelonLoader or probe.
On **2026-12-08**, a fresh directory listing no longer showed
`winmm.dll` under that name, but did show `winmm.dllk`,
`OnlineFix64.dll`, `OnlineFix.ini` and `dlllist.txt`.

The latter files are an **unreviewed third-party loader footprint**, not
proof that a renamed DLL is currently loaded. A changed extension does
NOT establish a clean authorized game installation.

New source detects these support/renamed files separately from
active proxy filenames in the Python/PowerShell/native preflights and
refuses Host/probe installation. **All new Windows regressions passed on
2026-12-08**: Python 18/18, four PowerShell synthetic suites and native
CTest 1/1. Both real read-only reports returned
`BLOCKED_THIRD_PARTY_LOADER` with these four file names. There was
no new real-game install or mod execution.

Do not rename, delete, overwrite, configure, proxy-chain or patch these
third-party DLLs, and do not bypass license, Steam or game authentication
checks. The unavailable Online-Fix source is not required for WUB.

## Gate A — a separate licensed Steam installation

Use an independently authorized, clean Data Center Steam installation,
preferably a separate development machine/VM. Do not copy unverified
game executables or authentication files to create the test environment.
The test must not disrupt the existing game root.

Read-only commands from the repository root, substituting the clean game
installation's real path:

    $game = 'X:\SteamLibrary\steamapps\common\Data Center'
    pwsh -NoProfile -File .\runtime\Get-WubGameReadiness.ps1 -GameDir $game

This new convenience command combines the existing bootstrap, probe and
headless-Host-preview checks into one JSON summary. It reports the most
important blocker first, does not install or launch anything, and ALWAYS
sets steam_entitlement_verified and real_game_callbacks_verified to false.
**Windows test PASS, 2026-12-07:** the combined diagnostic passed the full disposable-fixture suite. On the existing game folder its real read-only output reported `BLOCKED_FOREIGN_PROXY` with `winmm.dll`, `reversible_loader_ready=false`, `probe_blocker=FOREIGN_PROXY_PRESENT_NO_CHAINLOAD`, and `headless_build_blocker=VERIFIED_MELONLOADER_NOT_PRESENT`. No saves or executable files were modified, and no Steam entitlement or real callbacks were claimed.

The three original, separately usable read-only commands are:

    pwsh -NoProfile -File .\runtime\Test-WmrBootstrap.ps1 -GameDir $game
    pwsh -NoProfile -File .\runtime\Test-WubGameProbe.ps1 -Mode Status -GameDir $game
    pwsh -NoProfile -File .\runtime\Install-Wmr.ps1 -Mode Preview -GameDir $game -HeadlessSmoke

All three commands inspect only. Steam AppID is 4170200. A vanilla game
does NOT have MelonLoader; therefore a missing loader is expected at this
stage. A game executable alone never proves authorization or entitlement.

If any tool reports a conflicting native DLL, unexpected loader state,
invalid journal, reparse-point risk or other blocker, STOP.

## Native Studio readiness review (Core/CLI/Studio build tested on Windows)

After rebuilding the native Core and Studio, the desktop **Connexion au jeu**
page now maps the existing read-only bootstrap, probe and Host reader
results into an explicit user-facing next step. A foreign winmm.dll or
winhttp.dll takes priority over all supposed readiness; the page no
longer displays direct Host installation commands in that blocked state.

From the repository on Windows, to validate the new native logic:

    pwsh -NoProfile -File .\native\Build-Native.ps1 -Mode Studio
    & .\native\out\x64\Release\wmr-native.exe integration-gate --game-dir $game

The C++ fixture now contains twelve offline regression suites, including
a specific integration-gate suite. Expected on the existing installation:
`category=BLOCKED_FOREIGN_PROXY`, `can_install_host_automatically=false`,
`steam_entitlement_verified=false`. The latter two flags NEVER grant
permission to install a Host.

**Windows build and CTest PASSED, 2026-12-07.** The native CLI's real read-only result was `BLOCKED_FOREIGN_PROXY`, and no game files were changed. The `Start-Process` launch command was issued for `WMR-Studio.exe`, but this alone does not establish a visible, responsive window or prove the **Connexion au jeu** page displays the new guidance. If Studio is already open, inspect it without launching another instance:

    pwsh -NoProfile -File .\native\Diagnose-Studio.ps1 -NoLaunch

**2026-12-08 live check PASS:** `Diagnose-Studio.ps1 -ObserveSeconds 10`
reported PID `1556`, `RUNNING`, `Responding: True`, a nonzero
main window handle `30936632` and the expected WUB Studio title.
The startup log confirms dashboard rendering and window activation.
The **Connexion au jeu** page has not yet been visually inspected.

To repeat live diagnostics after any new Studio build:

    pwsh -NoProfile -File .\native\Diagnose-Studio.ps1 -ObserveSeconds 10

Keep the launched window open during observation, then inspect the **Connexion au jeu** screen for the foreign-proxy warning. This is a UI verification step only; no loader installation should follow in the current game directory.

## 2026-12-08 offline regression: loader remnants

The newest guard treats the following game-root names as **suspicious
third-party artifacts requiring review**, distinct from active DLL proxy
names: `winmm.dllk`, `OnlineFix64.dll`, `OnlineFix.ini`,
`dlllist.txt`. A single match is enough to prevent clean-install
classification and any WUB Host/probe/bootstrap install attempt.

New tests use fake files only under disposable directories:

    py -3 -m unittest discover -s tests -p test_live_loader_smoke.py
    pwsh -NoProfile -File .\tests\Test-WmrBootstrapFixture.ps1
    pwsh -NoProfile -File .\tests\Test-WubProbeFixture.ps1
    pwsh -NoProfile -File .\tests\Test-WmrHostFixture.ps1
    pwsh -NoProfile -File .\tests\Test-WubGameReadinessFixture.ps1
    pwsh -NoProfile -File .\native\Build-Native.ps1 -Mode Studio

After these pass, the **read-only** reports on the existing game may
correctly return `BLOCKED_THIRD_PARTY_LOADER` even with no
`winmm.dll` name present. If an actual DLL proxy name also exists,
`BLOCKED_FOREIGN_PROXY` takes precedence. The supported action is
still an independently licensed, separate clean Steam test installation.

**Windows test PASS, 2026-12-08:** Python 18/18, the four PowerShell
synthetic fixtures and native CTest 1/1 all passed. Both read-only
PowerShell and CLI reports for the actual game folder returned
`BLOCKED_THIRD_PARTY_LOADER`; no game files were changed.
Never rename/delete third-party files to change the classification.

## Gate B — reversible MelonLoader bootstrap

The Unity 6 / IL2CPP / metadata108 patched loader had an earlier authorized
smoke on 2026-12-04. That is not proof of compatibility with the current
test installation. Only after a separately reviewed reversible bootstrap,
using the existing compat/melonloader toolchain in the clean installation,
verify MelonLoader startup logs, generated interop assemblies and
restoration. Do not mix the first no-mod bootstrap test with the Host.

## Gate C — independent MelonMod probe

Once the clean loader is fully reversible, rerun the probe Status
preflight. Its built probe reference must match the in-game managed
MelonLoader DLL exactly; the upstream compile-only cache is not proof of
runtime compatibility.

Only when the preflight says blocker=NONE and after explicit consent,
test the guarded probe install on the clean environment. Launch the
authorized game normally through Steam, then inspect:

    & .\native\out\x64\Release\wmr-native.exe game-probe --game-dir $game

Look for PROBE_CONNECTED, verified live game PID and increasing update_ticks.
Close the game and use the probe's hash-verified Restore operation. A
probe heartbeat does not prove that the full WMR Host works.

## Gate D — full Host and legacy mods/plugins

After a successful probe-and-restore:

1. Build the FULL Host using runtime/Build-Wmr.ps1 against the *exact*
   loader and generated Unity/IL2CPP assemblies in the clean game.
2. Run runtime/Install-Wmr.ps1 -Mode Preview and review blockers,
   artifacts and rollback journal.
3. Only on the clean authorized test install, opt into WUB-owned Host
   installation with explicit consent and a verified rollback path.
4. Start Data Center normally with zero approved WMR mods and check:

       & .\native\out\x64\Release\wmr-native.exe game-bridge --game-dir $game

5. Verify RUNNING/CONNECTED, proper STOPPED/disconnected status, GUI status,
   logs and complete hash-verified rollback.
6. Only then test one reviewed legacy MelonMod and one MelonPlugin in
   separate sessions, and confirm loading from real game logs.

Stable public release remains blocked until in-game and clean-PC gates pass.

## New offline conflict regression (no game access)

The read-only bootstrap preflight now treats foreign winmm.dll/winhttp.dll
as higher priority than even a complete reversible-loader file tree.
A new disposable TEMP fixture tests both proxy conflicts, missing interop,
and preservation of synthetic files and saves:

    pwsh -NoProfile -File .\tests\Test-WmrBootstrapFixture.ps1

**Validated on Windows on 2026-12-07:** clean synthetic loader,
foreign winmm.dll, foreign winhttp.dll, missing interop and original
file/save hash preservation all PASS. The test did not launch Data Center
or MelonLoader.

## Next offline step — WMR Host installer restore suite

A new fixture at `tests/Test-WmrHostFixture.ps1` now tests the full
WMR Host installer with synthetic non-executable DLL placeholders in
Windows TEMP. It verifies preview-only behavior, consent, foreign proxy
refusal, three-file SHA-256 install journal, tamper-protected deletion,
restoration after the loader has gone missing, and preservation of
pre-existing mods, plugins, saves and user notes.

The production installer now refuses pre-existing unknown temporary
journal files and uses an explicit `-FixtureOnly` flag limited to
a randomly named Windows TEMP game layout. It cannot substitute test
sources when invoked against a normal game directory.

**Validated on Windows on 2026-12-07:** Preview, consent,
foreign winmm.dll, unowned stage file, SHA-256 journaling, modified-DLL
refusal, restoration after loader removal and original file/save hashes
all PASS using non-executable TEMP-only fixtures.

## Next offline step — minimal Host build receipt

A new optional **headless-smoke** path can eventually install the
minimal GUI-free Host into a separately authorized clean game. It
requires an exact SHA-256 match between the MelonLoader.dll used for
compilation and the DLL in the actual game, plus hashes of both Host
and SDK outputs. The ordinary full Host path stays unchanged.

**Both receipt generation and the expanded headless Host fixture now PASS
on Windows (2026-12-07).** This is synthetic/offline validation only.
To regress those checks:

    git pull origin main
    pwsh -NoProfile -File .\runtime\Build-WmrHeadless.ps1 -UseOfficialReference
    pwsh -NoProfile -File .\tests\Test-WmrHostFixture.ps1

The official MelonLoader 0.7.3 reference is compile-only: a patched
game loader with different SHA-256 will be refused by the installer,
as it should. For the specific authorized game procedure after probe
success, see [headless Host smoke](WUB_HEADLESS_SMOKE.md).
