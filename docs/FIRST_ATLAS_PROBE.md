# First real WasekuAtlasProbe 0.1 test — Data Center 1.1.99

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

**AtlasProbe 0.2**, now on `main`, fixes the truncated census while retaining
bounded per-frame work. Its compilation and in-game operation **still require
a Windows test**; do not treat historical candidate pad totals as confirmed.

## What it does

- A MelonLoader .NET 6 **mod** scoped to process `Data Center.exe`.
- **Only on explicit request**, traverses loaded Unity scenes incrementally,
  at most 70 objects per Unity update, with caps of 60,000 visited objects,
  1,400 reserved `RackMount` rows, 160 *other* candidate rows, and 5 scans
  per process. Per-node child/depth/queue caps are also measured and reported.
- Reads the native `RackMount` component *type name*, GameObject hierarchy,
  instance ID and position. For the first confirmed native RackMount, lists
  at most 64 **field names and field type names only** via exported IL2CPP
  metadata APIs. It does **not** read those field values or call arbitrary
  property getters, save methods, construction or placement methods.
- Reports whether the census is complete, how many mounts were dropped,
  and the breakdown of RackMount Y coordinates (to distinguish floors).
  `scan.inprogress` distinguishes a still-running scan from an empty result.
- Writes private `UserData/WasekuAtlasProbe/summary.json` and
  `UserData/WasekuAtlasProbe/capture.jsonl`. No `.save` or `.meta` reads.
- **Instance IDs are not persistent rack-pad UIDs.** This is a discovery step,
  not a placement engine.

## Test now — no MelonLoader rebuild

The last reported temporary MelonLoader session is **still active**, and AtlasProbe 0.1 was installed into it.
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
