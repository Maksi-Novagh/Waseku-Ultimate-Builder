# WMR — Waseku Mod Runtime (unofficial design and v0.1 source)

**December 5, 2026. Status: architecture + first source prototype, NOT a
validated installed runtime.** WMR is an independent community project, not
an official Waseku or Valve mod loader. The only verified working bootstrap
in this repository is the patched MelonLoader 0.7.3 Unity 6000.6.10f1 /
IL2CPP metadata108 integration tested on December 4.

## Goal

After a one-time WMR installation, a Data Center player should be able to:

1. Subscribe to an item on the **existing** Steam Workshop for AppID 4170200.
2. Let Steam install/update the Workshop item in its own content folder.
3. See compatible mods, versions, dependencies, enable/disable status,
   conflicts and safety alerts in the future in-game WMR manager.
4. Enable a mod once, then start Data Center without copying a Workshop DLL
   manually into the game's Mods folder.

This goal is NOT fully delivered by the v0.1 source. In particular, there
is currently **no verified in-game mod browser, no automatic Steamworks
subscription verification, no installer and no independent native hook**.
An experimental IMGUI developer overlay exists in source only. Do not promise zero-click
installation until these pieces are tested in the real game.

## Why not rewrite all of MelonLoader first?

The game runs Unity 6000.6 IL2CPP. The working MelonLoader bootstrap required
our pinned native fixes, a Cpp2IL/Il2CppInterop metadata108 generator, Unity
class/assembly struct handlers, MonoEnumeratorWrapper class injection and
runtime verification. Repeating all of this in a completely new native
bootstrap would take time and make third-party MelonLoader mods incompatible.

First, make **our own mod API and managed host** work on top of the verified
native bootstrap. Later we can consider a separate game-specific DLL bootstrap,
provided we can maintain Unity version changes, native detours, managed host
resolution, reversible installation and third-party compatibility.

In the initial design only ONE runtime host DLL needs to live in the game's
Mods folder; actual WMR mods load **directly from Steam's content folders**.

    Steam / Data Center.exe
      -> proven MelonLoader 0.7.3 compatibility bootstrap (temporary)
      -> Wmr.Host.dll + Wmr.SDK.dll  (installed ONCE, not yet automated)
      -> approved Workshop item folder / <itemID> / MyMod.dll (no per-mod copy)

**Hybrid compatibility update (Dec 5):** WMR now has a static PE
metadata inspector for existing Melon mods/plugins, a managed reversible
prelaunch bridge, an opt-in original data-only `wmr.events.v1` format,
and an authored in-game IMGUI debug panel. The latest status and test
commands are in [WMR hybrid modding](WMR_HYBRID_MODDING.md).
These are source milestones; **the new WMR code is not yet validated
by a successful Windows build or Data Center runtime test**.

## Components already in source

- runtime/Wmr.SDK: minimal net6.0 API v1 with IWmrMod, IWmrContext,
  lifecycle OnLoad / OnSceneLoaded / OnUpdate and declared capabilities
- runtime/Wmr.Host: MelonMod host specialized to Data Center.exe. Reads
  UserData/Wmr/enabled.json, rechecks item IDs, manifest metadata, exact
  approved SHA-256, path boundaries and reparse points, then loads precisely
  the approved DLL bytes from Steam Workshop using the default .NET context.
  This source has NOT been compiled or run in Data Center yet.
- runtime/wmr_manager.py: OFFLINE scanner for game-specific Workshop folders;
  handles manifest schema validation, hashes and explicit approval previews.
  This is NOT a Steam API client or a subscription verifier.
- runtime/wmr_legacy.py and Wmr.LegacyInspector: static metadata inventory of
  existing Melon mods/plugins; explicit reversible prelaunch staging, preserving
  the original plugin-before-mod loader phase
- runtime/wmr_events.py and Wmr.Host/EventRuntime.cs: original no-compile
  two-JSON-file `wmr.events.v1` event packages, bounded messages only
- runtime/Wmr.Host/DebugOverlay.cs: experimental in-game WMR debug panel
  and `IWmrContext.Debug` for SDK creators (build and game test pending)
- runtime/examples/HelloWorld: creator sample mod and wmr.mod.json manifest
- tests/test_wmr_runtime.py: synthetic tests; do not require Steam or Unity

## The WMR package format

Each future compatible Workshop item contains:

    <SteamLibrary>/steamapps/workshop/content/4170200/<published-file-ID>/
      wmr.mod.json
      MyMod.dll

Example:

```json
{
  "schema": "wmr.mod.v1",
  "id": "example.hello",
  "name": "Hello Data Center",
  "version": "0.1.0",
  "runtime_api": 1,
  "entry_assembly": "HelloMod.dll",
  "entry_type": "Wmr.Sample.HelloMod",
  "capabilities": ["logging", "events.scene"]
}
```

Source authors implement Wmr.SDK.IWmrMod; the example avoids direct Unity
and MelonLoader references. Existing third-party MelonLoader-only Workshop
DLLs do NOT automatically become WMR mods. Future compatibility requires an
opt-in legacy adapter; do not inject the same DLL from two loaders.

## First SAFE Windows validation (no installation)

From the repository root:

```powershell
git pull origin main
py -3 -m unittest discover -s tests -q
pwsh -NoProfile -File .\runtime\Build-Wmr.ps1 -GameDir "D:\SteamLibrary\steamapps\common\Data Center"
```

This compiles Wmr.Host.dll and Wmr.SDK.dll into gitignored bin directories.
**The build script does not copy, load or install either DLL.** Run it with
the game closed for a consistent local MelonLoader reference.

To inventory compatible packages already downloaded by Steam, specify the
ACTUAL Workshop folder for AppID 4170200 (not necessarily the same Steam
library where the game itself resides):

```powershell
py -3 .\runtime\wmr_manager.py scan --workshop-root "D:\SteamLibrary\steamapps\workshop\content\4170200"
```

A zero count of wmr_packages is EXPECTED until Workshop authors actually
publish the new wmr.mod.json format. Old MelonLoader mods are skipped, not
deleted or modified.

For a **local preview only** of explicitly approved item IDs:

```powershell
py -3 .\runtime\wmr_manager.py plan-enable --workshop-root "D:\SteamLibrary\steamapps\workshop\content\4170200" --items 1234567890 --accept-code-risk --out ".\output\wmr-approval-preview.json"
```

Replace the example item ID with a real WMR-format package ID. This writes
a local review JSON only. DO NOT manually install it to a game until the
managed host is compiled, tested and a reversible installer exists.

## Security and integrity

**A .NET DLL is full-trust executable code. Neither the mod manifest nor
WmrCapabilities is a security sandbox.** A malicious mod can access files,
network APIs and OS resources with the player's privileges. Steam Workshop
hosting is not a guarantee of harmless code.

- Default to no approved executable mods.
- Hash-pin each explicitly approved binary; require reapproval when it changes.
- Load checked bytes, not a file that could be swapped between hash and load.
- Reject symlink/reparse item paths, unexpected manifest fields, path traversal
  and oversized packages.
- Isolate per-mod exceptions. Slow update callbacks can be disabled, but
  malicious infinite loops cannot be safely stopped inside the same process.
- Avoid automatic execution of all subscribed Workshop DLLs.
- Never edit existing saves, the native GameAssembly.dll or designer-room
  content. The separate Designer Room remains protected.
- WMR will eventually need a user-facing permission/trust workflow and
  optional data-only safe mods or a properly sandboxed script environment.

Valve's Steamworks documentation recommends reading Workshop content in place
via ISteamUGC::GetItemInstallInfo and treating it as untrusted. That API, along
with GetSubscribedItems, GetItemState and ItemInstalled_t, belongs in the
next runtime integration phase. The current disk scan DOES NOT assert an active
subscription.

## Roadmap

A. [x] Define game-only API v1, package manifest, safe discovery and test
   source, and opt-in managed host source.
B. [ ] Verify WMR host and example compile on the user's Windows .NET SDK.
C. [ ] Validate loading exactly one approved sample mod in a reversible
   Data Center Steam test; confirm logs and no save changes.
D. [ ] Add Steamworks ISteamUGC subscription/download/install callbacks so
   workshop items are discovered by subscribed IDs, not stale folders.
E. [ ] Add a one-time, rollback-safe WMR installer and in-game mod browser
   with enable/disable, update notices, dependencies and crash diagnostics.
F. [ ] Add stable Data Center wrappers for inventory/racks/network/SAN and
   game events, using verified native fields and official game methods.
G. [ ] Provide controlled opt-in adapter for legacy MelonLoader mods, without
   duplicate loading or redistributing unlicensed third-party code.
H. [ ] Decide whether a truly independent native bootstrap is worth the
   maintenance burden after the managed host is proven.

We do not use paid GitHub Actions runners and no workshop mod is silently
copied, run or installed by this repository.
