# First real WasekuAtlasProbe 0.1 test — Data Center 1.1.99

**2026-12-04** — The user has confirmed a real Steam launch with MelonLoader
v0.7.3, the Unity 6000.6 metadata108 struct handlers, scene hooks, successful
injection of `MonoEnumeratorWrapper` and `SM_Component`, and normal exit.
The remaining `Il2CppSystem.Private.CoreLib` resolver lines were nonfatal
in that run.

The **first AtlasProbe mod source** is now on `main`. Its compilation and
execution in Data Center have **not yet been verified**. Do not claim that a
rack UID has been discovered until the resulting actual scene output exists.

## What it does

- A MelonLoader .NET 6 **mod** scoped to process `Data Center.exe`.
- **Only on explicit request**, traverses loaded Unity scenes incrementally,
  at most 70 objects per Unity update, with caps of 6,500 objects, 400 candidate
  rows, 28 levels of depth, and 5 separate scans per process.
- Extracts name, object hierarchy, world position, Unity instance ID, and
  limited native component *type names* for candidates. No arbitrary component
  properties or game-side save methods are invoked.
- Writes private `UserData/WasekuAtlasProbe/summary.json` and
  `UserData/WasekuAtlasProbe/capture.jsonl`. No `.save` or `.meta` reads.
- **Instance IDs are not persistent rack-pad UIDs.** This is a discovery step,
  not a placement engine.

## Test now — no MelonLoader rebuild

The last reported temporary MelonLoader session is **still active**.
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

When the MelonLoader window prints `[WASEKU] Capture finished`, get a bounded
summary with:

```powershell
py -3 .\mod\WasekuAtlasProbe\probe_session.py report --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
```

**Send the JSON summary and describe what scene/floor was open.** If the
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

Next technical goal: prove this mod loads, collect the first bounded
rack-mount component candidates, then locate the real pad UID fields using
specific read-only methods with guarded type/field access.
