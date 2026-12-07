# WUB — Real-game integration: first MelonLoader callback probe

**2026-12-07 source milestone, NOT yet tested in Data Center.** This is an incremental integration proof, not a fully functioning WMR Host, plugin manager, trainer, or authorization bypass. The native Windows app/CLI has previously passed packaging and local extracted-ZIP smoke tests.

## Why a separate probe?

WUB's Windows front-end already starts and can discover Data Center, but we have no confirmed **in-game callback and live bridge** for the current WMR Host. The probe separates one question from the entire loader architecture:

> Can the patched MelonLoader load one small WUB-owned MelonMod and call its OnInitializeMelon, OnUpdate and OnDeinitializeMelon callbacks?

The C# probe uses **only MelonLoader APIs**, no UnityEngine/IL2CPP-generated types. It never uses network sockets, native injection, trainer methods, shop APIs, game saves, or dlllist.txt. It writes a small, versioned JSON heartbeat to the game-owned UserData/Wmr/Probe/status.json directory.

**Security:** A heartbeat alone does not establish a real-game connection.
The native game-probe command requires a recent heartbeat, correct application ID and schema, the presence of the installed probe DLL, and a process ID whose actual executable path matches the selected Data Center.exe.
WMR Host connected is deliberately separate from WUB probe connected.

## Safe commands to run NOW on the current Windows installation

From repo root:

    git pull origin main
    pwsh -NoProfile -File .\native\Build-Native.ps1 -Mode Studio
    pwsh -NoProfile -File .\runtime\Build-WubGameProbe.ps1

    $game = 'D:\SteamLibrary\steamapps\common\Data Center'
    pwsh -NoProfile -File .\runtime\Test-WubGameProbe.ps1 -Mode Status -GameDir $game
    & .\native\out\x64\Release\wmr-native.exe game-probe --game-dir $game

Optional **offline rollback fixture** (only after the C# build succeeds):

    pwsh -NoProfile -File .\tests\Test-WubProbeFixture.ps1

This creates a fake Data Center directory in Windows TEMP, installs the
probe into that *fixture*, checks SHA-256, restores it, and proves an existing
fake plugin was untouched. It does NOT run the DLL or access your real game.
A successful fixture does not establish a working in-game loader.

All four actions above are build or **read-only diagnosis**; none installs or runs a probe in the game. The C# build uses the patched local MelonLoader reference under LOCALAPPDATA/WasekuMelonLoaderCompat/stage/MelonLoader/net6.
Pass -LoaderNet6 followed by a trusted folder if pinned *locally built* references are elsewhere. The build does **not** copy a DLL into Data Center.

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
