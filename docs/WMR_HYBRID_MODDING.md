# WMR Hybrid Modding — compatibility with MelonLoader and our own easy formats

Status: **source prototype** on GitHub main, December 5, 2026.
The old pinned MelonLoader bootstrap + WasekuAtlasProbe have already worked
in Data Center. **The new WMR legacy scanner, host, GUI and declarative format
have not yet been compiled/tested on the user's Windows game installation.**

## Supported paths in source

| Format | Game load mechanism | User action | Status |
| --- | --- | --- | --- |
| Existing MelonLoader **plugin** | Auto-stage in **Plugins/WMRLegacy_ID/** before game launch | One opt-in and prelaunch sync | Source, untested with real Workshop plugin |
| Existing MelonLoader **mod** | Auto-stage in **Mods/WMRLegacy_ID/** before game launch | One opt-in and prelaunch sync | Source, untested with real Workshop mod |
| Already installed Melon DLL in Mods/Plugins | Normal MelonLoader early/mod phase, plus static WMR inventory | **Do not copy or reload** | Source, untested on user's installed DLLs |
| WMR managed mod `wmr.mod.v1` | Host loads approved DLL bytes from Workshop folder by SHA-256 | One approval, future in-game manager | Source, game test pending |
| WMR **events** `wmr.events.v1` | Host reads JSON only and triggers bounded on-load/scene/interval messages | No compiler for creators | Source, game test pending |

**No manual dragging of individual Workshop DLLs is needed once a verified
WMR launcher/installer exists.** The current CLI stages approved legacy
packages automatically, but the one-time installer, always-on prelaunch
update watcher and Steamworks subscription verification are future work.

The original MelonLoader version 0.7.3 loads Plugins before Mods; the
pinned `MelonFolderHandler` discovers nested Mods/Plugins packages when
they have `manifest.json`. These mechanics are why early legacy plugins
cannot simply be activated via the WMR host's OnUpdate. WMR preserves the
existing MelonLoader callbacks instead of trying to emulate them.

Some old mods rely on custom native DLLs, external dependencies, Harmony
patching, historical Melon APIs or specific game builds. The static inspector
can recognize direct `MelonMod` / `MelonPlugin` subclasses (including
legacy assembly metadata attributes) without loading a DLL, but **it cannot
promise every third-party mod will run**. Packages with ambiguous entrypoints
or unsupported file types are rejected for review, not silently installed.

## One native .NET inspector for legacy packages

`runtime/Wmr.LegacyInspector` uses `System.Reflection.PortableExecutable`
and `System.Reflection.Metadata`. It reads PE/ECMA-335 metadata and
looks for assembly `MelonInfoAttribute`, `MelonModInfoAttribute` or
`MelonPluginInfoAttribute`, plus a concrete subclass of `MelonMod` or
`MelonPlugin`. It does **not** call `Assembly.Load`, instantiate a mod or
run game APIs.

`runtime/wmr_legacy.py` handles installed DLC/workshop candidates and
reversible staging in managed folders. Each source file is hashed; approval
files bind exact package contents. It checks for duplicate assembly names
already installed in Plugins/Mods, refuses symlinks, requires Data Center
to be closed and an existing rollback-protected MelonLoader session.

Stage/revert is explicit because old MelonLoader DLLs are **full-trust code**.
The program never modifies or parses a game save. It keeps its stage journal
inside `UserData/Wmr/legacy-stage.json` and will only delete a managed folder
on restore if all its files still match the journal. **The program does not
verify Steam subscription state yet**: a downloaded Workshop folder can be stale.

## WMR's easy, no-build event mods

Authors can create a basic WMR mod by publishing just two files:

```text
wmr.mod.json
events.json
```

See `runtime/examples/EventPack`, which uses:

```json
{
  "schema": "wmr.events.v1",
  "on_load": ["Bonjour de WMR !"],
  "on_scene_loaded": ["Scene chargée : {scene}"],
  "on_interval": ["WMR event pack is alive."],
  "interval_seconds": 60
}
```

The `wmr.mod.json` declares a unique ID, version, capabilities and
`"entry_data": "events.json"`. This example is completely data-driven:
no Visual Studio, no DLL and no direct IL2CPP references. Interval callbacks
are limited to 10 seconds minimum, and only the documented `{scene}`
placeholder is supported. There is NO `eval`, arbitrary scripting,
network/file access or placement commands in this v1 grammar.

For advanced features, creators compile C# against `Wmr.SDK` and use
`IWmrMod` and `IWmrContext` instead of inheriting `MelonMod`.
The SDK has `OnLoad`, `OnSceneLoaded`, `OnUpdate`,
`Log(message)` and `Debug(label,value)`. The SDK does not require game
assembly references for logging or event-based extensions.

## In-game debug panel

Once the WMR host is installed and actually started (not yet verified),
a small `WMR: show debugger` button should appear via Unity IMGUI.
It shows the WMR managed/event mod counts and the most recent 15 bounded
events, warnings and developer `Debug(label,value)` messages.
Exceptions are logged in full by MelonLoader and the offending WMR mod's
callbacks are disabled for the rest of that session; this is **not**
a sandbox and cannot stop a malicious hanging native/C# mod.

The host and overlay are source-only until Windows compilation confirms
`UnityEngine.IMGUIModule.dll` and callbacks work in this game version.

## First Windows test — no installation or game modification

Close Data Center. In the GitHub clone:

```powershell
git pull origin main
py -3 -m unittest discover -s tests -q
pwsh -NoProfile -File .\runtime\Build-Wmr.ps1 -GameDir "D:\SteamLibrary\steamapps\common\Data Center"
```

The build-only script compiles Wmr.SDK, Wmr.Host (with Unity IMGUI),
Wmr.LegacyInspector and the C# HelloMod sample. It does NOT copy any DLL to
the game. If an assembly is missing or compilation fails, **send the build
output** so it can be fixed without touching the working MelonLoader version.

Inventory existing mods/plugins already installed in the game:

```powershell
py -3 .\runtime\wmr_legacy.py scan-installed --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
```

Inventory legacy mods/plugins found under the Workshop content folder
(the Workshop may be on a different Steam library):

```powershell
py -3 .\runtime\wmr_legacy.py scan --workshop-root "D:\SteamLibrary\steamapps\workshop\content\4170200"
```

Inventory WMR managed and declarative event packs:

```powershell
py -3 .\runtime\wmr_manager.py scan --workshop-root "D:\SteamLibrary\steamapps\workshop\content\4170200"
```

The legacy scanner reports `legacy_plugins`, `legacy_mods`,
`rejected` and important `dependencies_review_required` flags; it
does not load any of them. WMR-format packages use different manifests
and are not duplicated by the legacy scanner.

## Legacy installation/rollback path (later, explicit opt-in only)

After reviewing exactly which Workshop item is safe to trust, staging
could be done through:

```powershell
py -3 .\runtime\wmr_legacy.py plan --workshop-root "D:\SteamLibrary\steamapps\workshop\content\4170200" --game-dir "D:\SteamLibrary\steamapps\common\Data Center" --items REPLACE_WITH_REAL_ITEM_ID --out ".\output\legacy-approval.json"
py -3 .\runtime\wmr_legacy.py apply --game-dir "D:\SteamLibrary\steamapps\common\Data Center" --plan-file ".\output\legacy-approval.json" --accept-code-risk
```

**Do not run the apply command just to test the scanner.** It changes the
game's Mods/Plugins folder and will cause the approved code to execute at
the next game launch. Wait until build results and a test save/rollback
environment are verified. The command above does not auto-download Workshop
items; it only works on already downloaded candidates.

After closing the game, stage rollback is:

```powershell
py -3 .\runtime\wmr_legacy.py restore --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
```

The journal prevents deletion when files changed since the stage.

## Next milestones

1. Windows build and static inventory, compare real plugin/mod detection and
   investigate any inspector compile failures.
2. Install WMR host ONCE in a reversible session, verify in-game console/GUI
   with **zero approved mods**. Validate the no-code EventPack first.
3. Test one known and explicitly approved legacy **mod**; rollback and
   confirm normal launch.
4. Test one legacy **plugin** that needs pre-mod callbacks; verify it is
   loaded in MelonLoader's original Plugin phase, not after Mods.
5. Connect ISteamUGC subscriber/installed state and install callbacks
   to replace raw directory scans as the true Workshop source of truth.
6. Build one-time installer, in-game mod browser (enable/disable/update),
   dependencies/conflict checks and structured developer debugging.
7. Eventually decide whether an independent native Unity 6 IL2CPP hook
   should replace our pinned MelonLoader bootstrap without breaking older mods.

**Designer Room stays out of scope and protected.** No builder/placement
actions are added to WMR by this phase. All mod code remains unofficial.
