# WasekuAtlasProbe v0.3.2 — fix cloned RackMount names and inspect placement data metadata
## Critical v0.3 regression confirmed (2026-12-04)

The first v0.3 Steam run completed all **63,681** loaded-scene objects, with zero skipped/pending nodes and a working CSV export, but returned only **217 RackMounts** versus **1,049 native RackMounts** in the preceding partial v0.2 scan. The difference is **416 missing on each floor**. Code analysis identified the exact cause: Unity clone names contain a space (`RackMount (1)`), but v0.3 checked `RackMount(` and then skipped native inspection after the non-rack candidate quota filled. Details: [v0.3 scan evidence](ATLAS_V3_REAL_SCENE_EVIDENCE.md).

**Do not use the old `output/atlas-v03/rack_mount_atlas.csv` as a complete map.** Version 0.3.2 now handles the names regardless of scenery quota and records native confirmation of all suffixed mounts. The **v0.3.2 Windows test has now confirmed the fix**: 1,049 mounts (537 at Y=1; 512 at Y=6), 832 suffixed native-confirmed names, 62,433 scene objects visited and a 1,049-row CSV with zero duplicate coordinates. The next step is a separate [offline live-vs-historical geometry audit](LIVE_ATLAS_GEOMETRY_AUDIT.md).

Native `RackMount` methods discovered include `InstallRack(bool,int,bool)` and `InstantiateRack(InteractObjectData)`. Version 0.3.2 also lists **field names and field type names** from the `InteractObjectData` parameter type. It **does not call these methods, read those fields or modify rack state**.



**2026-12-04** — The user has confirmed a real Steam launch with MelonLoader
v0.7.3, the Unity 6000.6 metadata108 struct handlers, scene hooks, successful
injection of `MonoEnumeratorWrapper` and `SM_Component`, and normal exit.
The remaining `Il2CppSystem.Private.CoreLib` resolver lines were nonfatal
in that run.

## Real in-game result (2026-12-04)

The user **compiled and installed AtlasProbe 0.1 successfully**. Its first
read-only scan of `BaseScene` produced 400 candidates after visiting 6,500
objects, zero skipped objects and real objects named `RackMount` with the
native `RackMount` component. Candidate heights included Y=1 and Y=6. This
proves the inspector works, **not** that it found every rack-pad or any
persistent pad UID: both original safety caps were hit.

**AtlasProbe 0.2 has now passed a real Steam scan**: 1,049 verified native RackMount objects (537 at Y=1, 512 at Y=6) with five native field names/types, and 0 skipped objects. However its 60,000-object traversal limit left 767 nodes queued. See [the verified evidence](ATLAS_V2_REAL_SCENE_EVIDENCE.md).

**AtlasProbe 0.3.2** is the next version on `main`. It extends traversal to 150,000 objects, retains per-frame work bounds, captures up to 2,200 RackMounts separately from scenery, lists up to 96 native RackMount method signatures **without calling them**, and can export a coordinate-based CSV inventory. The 0.3.2 hotfix still needs a Windows build and in-game test.

## What it does

- A MelonLoader .NET 6 **mod** scoped to process `Data Center.exe`.
- **Only on explicit request**, traverses loaded Unity scenes incrementally,
  at most 96 objects per Unity update, with caps of 150,000 visited objects,
  2,200 reserved `RackMount` rows, 160 *other* candidate rows, and 5 scans
  per process. Per-node child/depth/queue caps are also measured and reported.
- Reads the native `RackMount` component *type name*, GameObject hierarchy,
  instance ID and position. For the first confirmed native RackMount, lists
  at most 64 **field names and field type names** and 96 **method signatures** via exported IL2CPP metadata APIs. It does **not** read those field values or call arbitrary
  property getters, save methods, construction or placement methods.
- Reports whether the census is complete, how many mounts were dropped,
  and the breakdown of RackMount Y coordinates (to distinguish floors).
  `scan.inprogress` distinguishes a still-running scan from an empty result.
- Writes private `UserData/WasekuAtlasProbe/summary.json` and
  `UserData/WasekuAtlasProbe/capture.jsonl`. No `.save` or `.meta` reads.
- **Instance IDs are not persistent rack-pad UIDs.** This is a discovery step,
  not a placement engine.

## Test now — no MelonLoader rebuild

The previous game test used an active reversible MelonLoader session with AtlasProbe 0.2 installed. Leave that test loader installed for this mod-only update, but close Data Center before replacing the DLL.
Leave it installed. Make sure Data Center is closed and run from the repo root:

```powershell
git pull origin main
py -3 -m unittest discover -s tests -q
pwsh -NoProfile -File .\mod\WasekuAtlasProbe\Build-Probe.ps1 -Mode Install -GameDir "D:\SteamLibrary\steamapps\common\Data Center"
```

If C# compilation fails, **stop and send the compilation errors** — we can
correct the exact signatures of the generated Unity wrappers. Do not add a
different mod or copy third-party binaries.

If the command succeeds, launch Data Center normally from Steam and **load
a normal, game-created save**. Keep the world open. From a *second* PowerShell
session in the repository directory, run:

```powershell
py -3 .\mod\WasekuAtlasProbe\probe_session.py request --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
```

If the first report says `SCAN_IN_PROGRESS`, avoid a second request; the mod is still traversing the scene. When MelonLoader prints `[WASEKU] Capture finished`, get a bounded
summary with:

```powershell
py -3 .\mod\WasekuAtlasProbe\probe_session.py report --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
```

**Send the JSON summary**, especially `rack_mounts_detected`,
`rack_mounts_captured`, `rack_mount_y_clusters_rounded`,
`complete_rack_mount_census` and `rack_mount_native_field_schema`.
Also mention which floor was visible. These are native Unity observations, not yet validated stable pad UIDs. If the
probe does not load or crashes, close the game and run the existing
`live_loader_smoke.py report` instead to capture the exception.

The capture is kept private inside the temporary game UserData folder until
you restore. To retain it **before restoring**, run:

```powershell
py -3 .\mod\WasekuAtlasProbe\probe_session.py export --game-dir "D:\SteamLibrary\steamapps\common\Data Center" --out ".\output\my-private-atlas-capture"
```

Review this private file before sharing: raw Unity object names may be
unredacted. Do not commit `output/` or generated interop DLLs. You may then
close Data Center and restore the original loader with
`live_loader_smoke.py restore`.

## Troubleshooting

- `REQUIRED_LOCAL_FILE_MISSING: UnityEngine.CoreModule.dll`: generated
  assemblies are absent or moved; send this exact error and do not install.
- `NO_ACTIVE_REVERSIBLE_LOADER_SESSION`: you already restored your loader;
  run `live_loader_smoke.py prepare --live-test` first (only if you want to
  explicitly run a new modded session).
- `PROBE_NOT_INITIALIZED_CHECK_MOD_LOADING`: inspect `Loading Mods` and
  related errors with `live_loader_smoke.py report`.
- `SCAN_PENDING_OR_NOT_REQUESTED`: the request has not been processed yet.
  Keep the game open and check for the `[WASEKU]` log line.
- `candidate_objects: 0`: the C# module loaded, but no matching GameObjects
  or native component names were found in this loaded scene; we will adapt
  the filters with the actual metadata.
- If the game crashes during scanning, stop and send the log. It is an
  **experimental runtime inspection** and not guaranteed crash-proof.

Next technical goal: use the **verified** native RackMount component field
names/types to select a small allowlist of primitive fields for a later
explicit read-only UID probe, then compare scene anchors with game-created
before/after saves. Do not infer persistence from object instance IDs.

## Export a planning atlas (v0.3 after the scan)

When `report` confirms `READ_ONLY_SCENE_PROBE_CAPTURE` for the latest scan, export a private **geometry-only planning CSV** to the gitignored `output/` folder:

```powershell
py -3 .\mod\WasekuAtlasProbe\probe_session.py atlas --game-dir "D:\SteamLibrary\steamapps\common\Data Center" --out ".\output\atlas-v032"
```

This produces `rack_mount_atlas.csv` with scene, X/Y/Z, rounded floor, native verification and an explicit `coordinate_preview_key`, plus `atlas_summary.json` with level counts, duplicate coordinates and completeness. **These keys are not game UIDs, and the atlas does not encode occupancy**. The exporter refuses an in-progress scan or an existing export folder containing previous outputs.

Send the CLI `report` and `atlas` summaries. If it says `SCAN_IN_PROGRESS`, run only `report` again after the capture completes. If the C# build fails, send compiler errors; there is no need to recompile MelonLoader.

The key lines in the new report are `suffixed_rack_mount_names_seen`, `suffixed_rack_mount_names_native_confirmed`, `named_rack_mounts_without_native_component`, `rack_mount_y_clusters_rounded`, `loaded_scene_traversal_complete`, and `instantiate_rack_parameter_field_schema`. An emptied scene queue does **not** by itself prove a full global native class census.
