# Reconcile the verified live 1,049-mount atlas with historical planning data

**Status (2026-12-04):** The user has now **compiled and run WasekuAtlasProbe
0.3.2 in Steam Data Center** with 264/264 previous Python tests passing.
The real game scan visited 62,433 loaded-scene objects, had zero skipped/pending
nodes, found 1,049 **native-confirmed RackMounts**, detected all 832 suffixed
RackMount (n) names, and exported 1,049 distinct coordinates to
output/atlas-v032. Floor counts were **537 at Y≈1** and **512 at Y≈6**.

The scanner also discovered RackMount.InstantiateRack(InteractObjectData)
and listed the argument type's **field metadata only**: uid (Int32), value
(Single[]), saveIntArray (Int32[]), saveIntArray2 (Int32[]), position (Vector3),
rotation (Quaternion), labelText (String), coopLooseId (String), and
rackTemplateId (String). These are **not observed values**. In particular,
InteractObjectData.uid is NOT yet established to be a mount-pad UID.

This module is a *separate local, offline geometry audit*. It does not need
MelonLoader or a running game. It does not modify a game save or install a mod.

## Inputs

1. Your existing **real** probe export:
   output/atlas-v032/rack_mount_atlas.csv and atlas_summary.json
2. Your previously supplied **private historical** reference_mounts_537.csv,
   with zone, uid, x, y, z. This older reference has 512 hall pads, 24 DMZ
   pads, and one special position. It is not to be committed to GitHub.
3. Optionally, your historical observed_racks_v8.csv (32 older installed
   racks). Those positions can be checked against the live geometry, but
   they **do not prove current occupancy**.

The exporter crosschecks CSV rows, native component verification, unique
coordinate-preview keys, height counts, summary format, no missing rows,
and every expected floor/UID assumption. A disagreement is reported for
review, not silently corrected.

It compares the **actual** F2 coordinates from the game against the
old F1 layout translated +5 meters. It *never guesses or assigns a
second-floor pad UID*. It never promotes historical first-floor UIDs
into verified current-game UIDs either.

## Windows PowerShell command

Run from the root of your GitHub clone with the game open **or closed**:

```powershell
git pull origin main
py -3 -m unittest discover -s tests -q
$env:PYTHONPATH = "src"
py -3 -m waseku_builder.cli audit-live-atlas --live-atlas ".\output\atlas-v032\rack_mount_atlas.csv" --live-summary ".\output\atlas-v032\atlas_summary.json" --reference "D:\WasekuPrivate\PRIVATE_INPUT\reference_mounts_537.csv" --observed "D:\WasekuPrivate\PRIVATE_INPUT\observed_racks_v8.csv" --expect-live 1049 --out-dir ".\output\live-vs-historical-v032"
```

If observed_racks_v8.csv is not available, omit the --observed argument.
Do **not** substitute invented historical data; the reference file must be
your real local copy. If it is stored elsewhere, use its actual path.
Do **not** put a private snapshot in this public GitHub repository.

The target output folder must not already exist. This avoids overwriting
previous audit evidence.

### UID parsing update (2026-12-04)

The first version of `audit-live-atlas` rejected historical signed UIDs,
although the project's older `atlas.py` already accepted them. A real Windows
run passed **277 Python tests** but stopped with `INVALID_HISTORICAL_UID`;
the offending raw private UID was not included in the console output. The
parser now accepts signed 32-bit integers in decimal notation (including
`-42`, `+12`, and `00042`) and retains negative values, without promoting
them to live pad identifiers. It still refuses nonnumeric, unsafe, or
out-of-range values. A future validation error identifies the CSV source and
the **CSV line number**, not the private UID text, e.g.
`INVALID_HISTORICAL_UID in reference CSV line 27 (expected signed Int32)`.
Do not edit the source CSV or strip signs to bypass the validation.

After pulling the fix, rerun the same command with the **same output folder**:
the failed previous run stopped before exporting, so it should not have
created any audit files. If the folder exists, choose another new name
rather than overwriting evidence.

## Outputs (private, ignored by Git)

- geometry_audit.json — totals, floor/zone counts, exact geometry reconciliation
  status, snapshot match counts, missing points, explicit safety warnings.
- live_verified_mount_review.csv — each current live coordinate, its
  historical reference geometry match, its old UID if any (clearly **unverified**),
  snapshot presence (historical only), and three hard-blocked fields:
  current_occupancy=UNKNOWN, current_pad_uid_verified=NO,
  automatic_placement_allowed=NO.
- unmatched_live_coordinates.csv — actual scene positions not explained by
  historical geometry; never discard these.
- missing_historical_coordinates.csv — positions in the historical projection
  that were not observed in the live scene.

Status GEOMETRY_RECONCILED_REVIEW_ONLY means **only the geometry** of the
historical and live datasets agrees. Even with this result, it is not safe
to assume a mount is free, that an old UID can be used to call
InstantiateRack, or that any of the proposed 450 racks can be built.

If the command fails on the historical geometry, share just the
geometry_audit.json summary **if produced**, or the error code. Do not send
your raw private UID CSV without reviewing it.

## Next safe research

- Read **only** the permitted RackMount occupancy flag for selected
  manually inspected locations (or reconcile against a fresh game-created
  test save); verify its interpretation against the game UI.
- Learn whether InteractObjectData.uid identifies the rack type, a saved
  rack instance, or something else. Do not assume it is a pad UID.
- Map native game placement preconditions and resources; start with a
  UI-only one-rack pilot in a backed-up test save, compare before/after
  snapshots, and reload to verify persistence.
- Only after these checks may a separate **one-object** native-API
  integration be considered; no bulk placement is enabled now.


## Real first audit result and single-point diagnosis (2026-12-04)

The user ran this audit successfully after the signed Int32 fix, with **280
Python tests OK**. The resulting evidence was:

- Live native verified: **1,049**
- Historic reference: **537** (plus 512 F2 projections = 1,049)
- Live positions matching historical geometry: **1,048**
- Live positions without history: **1**
- Historic/projected positions without a live match: **1**
- **All 32 old installed rack anchors matched by XYZ**
- F1 hall **512**, F2 **512**, DMZ **24**, and one **UNKNOWN**
- **0** currently verified pad UIDs or occupancy statuses
- Status `GEOMETRY_MISMATCH_REVIEW_ONLY` is correct and must not be overridden.

This one-to-one mismatch might be the historic special `OTHER` position, a
slight move, or a genuinely different point. Do **not** broaden matching
tolerance globally to force a perfect result.

We added a **separate non-mutating diagnostic** that reuses the already
exported mismatch CSVs. No game or mod restart; no private UID values shown:

```powershell
git pull origin main
py -3 -m unittest discover -s tests -q
$env:PYTHONPATH = "src"
py -3 -m waseku_builder.cli inspect-atlas-discrepancy --audit-dir ".\output\live-vs-historical-v032"
```

For exactly one mismatch on each side, it prints the live XYZ, historical XYZ,
XYZ delta, Euclidean distance in Unity coordinates and historical zone.
`historical_point_may_be_special_other` indicates only the historical
category, **not a confirmed identity**. The program refuses contradictory
counts and never reads or displays private UID values. It cannot change the
physical layout or "approve" a mount.

If this highlights an `OTHER` coordinate difference, review the actual
special point in the game and check the provenance of its original reference
before editing any historical file.
