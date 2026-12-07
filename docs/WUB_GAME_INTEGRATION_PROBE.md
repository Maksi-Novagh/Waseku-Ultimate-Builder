# WUB — Real-game integration: first MelonLoader callback probe

**2026-12-07 source milestone, NOT yet tested in Data Center.** This is an incremental integration proof, not a fully functioning WMR Host, plugin manager, trainer, or authorization bypass. The native Windows app/CLI has previously passed packaging and local extracted-ZIP smoke tests.

## Why a separate probe?

WUB's Windows front-end already starts and can discover Data Center, but we have no confirmed **in-game callback and live bridge** for the current WMR Host. The probe separates one question from the entire loader architecture:

> Can the patched MelonLoader load one small WUB-owned MelonMod and call its OnInitializeMelon, OnUpdate and OnDeinitializeMelon callbacks?

The C# probe uses **only MelonLoader APIs**, no UnityEngine/IL2CPP-generated types. It never uses network sockets, native injection, trainer methods, shop APIs, game saves, or dlllist.txt. It writes a small, versioned JSON heartbeat to the game-owned UserData/Wmr/Probe/status.json directory.

**Security:** A heartbeat alone does not establish a real-game connection.
The native game-probe command requires a recent heartbeat, correct application ID and schema, the presence of the installed probe DLL, and a process ID whose actual executable path matches the selected Data Center.exe.
WMR Host connected is deliberately separate from WUB probe connected.

## 2026-12-07 — Reference-free fixture and official API reference

The initial Windows integration run confirmed:
- Native C++/Studio compile **PASS** and CTest 1/1 **PASS**.
- The previous C# build stopped at MELONLOADER_REFERENCE_FOLDER_NOT_FOUND:
  the formerly patched managed stage was not in LOCALAPPDATA.
- The old rollback fixture then stopped at BUILD_PROBE_FIRST solely because
  it depended on that missing compiled DLL.
- Real-game preflight confirmed foreign winmm.dll, no installed MelonLoader,
  no reversible bootstrap journal, and a disconnected native game-probe reader.

We **do not require the private Online-Fix source** to compile WUB.
The fixture has now been made independent of every real DLL: it uses
non-executable synthetic placeholder bytes in a fresh Windows TEMP directory,
tests installer SHA-256 and rollback, then deletes the entire fixture.
The test-only FixtureOnly option is constrained to that exact TEMP layout.

For C# compilation when the patched managed stage is missing, choose the
explicit UseOfficialReference option:

    pwsh -NoProfile -File .\runtime\Build-WubGameProbe.ps1 -UseOfficialReference

The new Get-WubMelonReference.ps1 fetches only the official v0.7.3 Windows
GitHub release archive from LavaGang, checks its **full archive SHA-256**
against 5b2b2f3d1cd42b59ec886c5bdc2663edae87a0097a4f4a8f58c0965a99dda416
(as published in the official GitHub release metadata), and extracts only
the managed net6 MelonLoader.dll into LOCALAPPDATA/WUB/References.
It **never executes or installs the official loader**. This is a compilation
API reference, not a Unity 6 patched runtime and not proof of game
compatibility. The authenticated game install and foreign proxy blocker
remain unchanged.

The official download is opt-in. If unavailable, the build prints a clear
diagnostic instead of silently substituting an unknown DLL.

## 2026-12-07: second Windows validation and fixes

Second on-device test of probe tooling:

- Core/Studio MSVC 19.52 compiled and CTest 1/1 PASS, including the native probe status reader.
- Fixture reported a PowerShell parameter set error. Root cause:
  `Split-Path -LiteralPath <path> -Parent` is an invalid combination
  (PowerShell LiteralPathSet does not accept Parent).
  The fixture path walk now uses `[IO.Path]::GetDirectoryName()`.
- Build with official reference reported only a generic failure. The fetcher
  now prints the actual **failure phase** and exception kind, and the builder
  supports a manually downloaded official ZIP.
- Read-only game preflight still correctly shows
  `FOREIGN_PROXY_PRESENT_NO_CHAINLOAD` with `winmm.dll`. The real game has
  no reversible MelonLoader session or probe installed. Do not retry Install.

Re-test only the affected scripts (no native rebuild required for these
PowerShell-only fixes):

    git pull origin main
    pwsh -NoProfile -File .\tests\Test-WubProbeFixture.ps1
    pwsh -NoProfile -File .\runtime\Build-WubGameProbe.ps1 -UseOfficialReference

If the last command reports a DOWNLOAD phase error, download the official
`MelonLoader.x64.zip` from
https://github.com/LavaGang/MelonLoader/releases/tag/v0.7.3
using a browser, then execute:

    pwsh -NoProfile -File .\runtime\Build-WubGameProbe.ps1 -UseOfficialReference -OfficialArchivePath "$env:USERPROFILE\Downloads\MelonLoader.x64.zip"

The **entire archive** must match the pinned official SHA-256. A mismatched
ZIP is rejected, not loaded. This does not install MelonLoader or modify
Data Center. Do not use any third-party mirror or arbitrary downloaded DLL.

The current game preflight has not changed; there is no need to rerun it
unless the legitimate installation configuration changes.

## 2026-12-07: third Windows test — offline integration checks PASS

New evidence from the author's Windows terminal:

- The synthetic probe fixture ran end-to-end: copied the synthetic
  non-executable file into a disposable game folder, verified SHA-256,
  restored it, and confirmed a pre-existing plugin was unchanged.
- `Build-WubGameProbe.ps1 -UseOfficialReference` retrieved the cached official
  API reference and successfully compiled `Wub.IntegrationProbe.dll` for
  .NET 6. The build had two non-blocking nullable warnings:
  CS8600 (`temporary`) and CS8618 (`_directory`).
- Probe binary SHA-256 for **that specific build**:
  `1a78432c0b14958c9d028bc17093c81860b479e5c9548896ace3661abc33ac05`.
  Managed compile reference SHA-256:
  `bdd43dc0f3893c208c95389b863ab61c967ae14204da0dd8051647e754c8709b`.
- The source now uses nullable-safe fields/locals and enables
  `TreatWarningsAsErrors` so future probes cannot be released with C#
  warnings. **A warning-free rebuild after that change is pending.**
- No file in the actual game directory was modified and there is still
  no in-game callback evidence. The foreign proxy guard remains active.

The **next local verification** is only:

    git pull origin main
    pwsh -NoProfile -File .\runtime\Build-WubGameProbe.ps1 -UseOfficialReference

The expected result is success **without warnings**. If it fails, capture
the first compiler diagnostic. Do not retry probe installation against the
current third-party loader installation.

## 2026-12-07: warning-free C# probe verified, minimal Host build added

The latest Windows command rebuilt the real MelonLoader integration probe
with zero warnings and TreatWarningsAsErrors active. This particular build's
SHA-256 is:

    0bbecc77a8df9d9b4df12406cbca6dd37ad252e6e88d61dd03e3d5dcb35032c8

This proves compile-time compatibility with the pinned official MelonLoader
v0.7.3 API reference, not that Data Center has loaded or run the probe.

A separate **compile-only minimal WMR Host** configuration is now in source:
its mod lifecycle, approved WMR mod loading and Studio heartbeat bridge can
be compiled without the optional Unity IMGUI overlay and without generated
game interop assemblies. This preserves the complete Host source and does
not install anything. The minimal Host build is **pending Windows verification**.

    git pull origin main
    pwsh -NoProfile -File .\runtime\Build-WmrHeadless.ps1 -UseOfficialReference

See [minimal Host instructions](WUB_MINIMAL_HOST_BUILD.md) for what this does
and does not prove.

## Safe commands to run NOW on the current Windows installation

From repo root:

    git pull origin main
    pwsh -NoProfile -File .\native\Build-Native.ps1 -Mode Studio
    pwsh -NoProfile -File .\tests\Test-WubProbeFixture.ps1
    pwsh -NoProfile -File .\runtime\Build-WubGameProbe.ps1 -UseOfficialReference

    $game = 'D:\SteamLibrary\steamapps\common\Data Center'
    pwsh -NoProfile -File .\runtime\Test-WubGameProbe.ps1 -Mode Status -GameDir $game
    & .\native\out\x64\Release\wmr-native.exe game-probe --game-dir $game

The **offline rollback fixture** is intentionally run BEFORE the C# build.
It needs no MelonLoader DLL, .NET SDK, Internet connection or Windows game
installation. It creates a fake Data Center directory in Windows TEMP,
copies synthetic non-executable bytes there, checks SHA-256 and the rollback
journal, restores them, and checks that an existing fake plugin was untouched.
A successful fixture does not establish a working in-game loader.

These actions run the **native build, an isolated synthetic fixture, an offline probe build, and read-only game diagnostics**. No command installs or runs a probe in the real game. By default, the C# build uses the patched local stage under LOCALAPPDATA/WasekuMelonLoaderCompat/stage/MelonLoader/net6; with UseOfficialReference it uses the verified upstream compile-only cache instead. You can also supply LoaderNet6 with a trusted, previously built local reference directory. The build does **not** copy a DLL into Data Center.

### Current known blocking condition

The previously examined Data Center installation contains a foreign
winmm.dll proxy and OnlineFix64.dll. Therefore the expected probe preflight blocker is:

    "blocker": "FOREIGN_PROXY_PRESENT_NO_CHAINLOAD"

If reported, **STOP**. Do not copy, rename, delete, proxy-chain or edit any third-party loader or its dlllist.txt. Do not modify the loader to bypass license/authentication checks. The blocking status is an intentional protection, not a defect in the C# probe.

If building the probe fails, save the **first** .NET compiler diagnostic and fix that instead of modifying the game.

## Actual opt-in test: only on an authorized, clean reversible loader session

Use a **separate, properly authorized Steam installation/test environment**
without conflicting proxy DLLs. A successful read-only preflight requires:

- Game closed, Data Center.exe present, Mods/ and UserData/ normal;
- Verified, already deployed patched MelonLoader and matching pinned MelonLoader.dll build reference;
- Reversible loader journal whose schema=1 and phase=installed;
- No winhttp.dll or winmm.dll, no preexisting WUB probe or probe journal;
- The .NET probe binary was successfully compiled.

Only if the probe Status report explicitly says ready_to_review_install=true and blocker=NONE, after backup/review and explicit consent, this developer-only reversible test is available:

    pwsh -NoProfile -File .\runtime\Test-WubGameProbe.ps1 -Mode Install -GameDir $game -AcceptRisk

This places only Mods/Wub.IntegrationProbe.dll and the hash-locked
UserData/Wmr/probe-install.json journal. It does **not** install MelonLoader,
change any proxy or touch another mod. Start Data Center normally from Steam.

In a **second** PowerShell session, with the game running:

    & .\native\out\x64\Release\wmr-native.exe game-probe --game-dir $game

Expected after a successful callback loop:
- connected=true, status_reason=PROBE_CONNECTED;
- a positive update_ticks value that increases as the game runs;
- MelonLoader/Latest.log contains [WUB-PROBE] Loaded by MelonLoader.

This would only prove an actual MelonMod load and OnUpdate callback +
WUB desktop **read-only** status integration. It does **not** prove that
WMR Host is installed or that legacy MelonPlugins work yet.

After stopping Data Center, restore this single WUB-owned DLL:

    pwsh -NoProfile -File .\runtime\Test-WubGameProbe.ps1 -Mode Restore -GameDir $game

Restore refuses deletion if the file changed or if the journal does not
match. An interrupted install can leave a staged temporary file plus journal; use
the same guarded restore path and inspect any failure rather than deleting
unknown game files. A historical status.json may remain and is never
counted as a live connection without the installed probe and valid process.

## Next milestone after the probe succeeds

1. Build the actual runtime/Wmr.Host/Wmr.Host.csproj against
   generated Unity/IL2CPP interop assemblies from the verified game run.
2. Perform its separate hash-locked reversible install; do not mix the
   probe with the Host during the first Host smoke.
3. Prove Host CONNECTED with its independent wmr.bridge.status.v1 reader.
4. Test one approved legacy MelonMod, then one MelonPlugin, with log evidence,
   explicit user consent, restart semantics and rollback.
5. Only then enable public one-click in-game mod installation in WUB.

## Technical files

- runtime/Wub.IntegrationProbe/Probe.cs — minimal C# MelonMod.
- runtime/Build-WubGameProbe.ps1 — offline build.
- runtime/Test-WubGameProbe.ps1 — read-only preflight, opt-in install/restore.
- native/Wmr.Core/src/GameProbe.cpp — verified status reader.
- native/Wmr.Cli/main.cpp — game-probe diagnostic command.
- native/Wmr.Studio/main.cpp — probe status beside, not instead of, Host.
- native/Wmr.Core/tests/CoreTests.cpp — synthetic PID, stale heartbeat and
  malformed schema rejection tests.
