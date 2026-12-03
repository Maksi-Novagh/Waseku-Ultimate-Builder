# Read-only staged construction plan

**All placements are unapproved.** This module is a static sequencing aid, **not an installer**, rack placement script, Unity patch, save writer or claim that all 450 roles are ready to build.

## Quick start (PowerShell)

After running the previous `plan-physical` command and manually checking that you still have the same save snapshot:

```powershell
git pull origin main
py -3 -m unittest discover -s tests -v
$env:PYTHONPATH = "src"
py -3 -m waseku_builder.cli preview-build-order --placements ".\output\physical-private\new_rack_placements.csv" --existing ".\output\physical-private\existing_racks_reserved.csv" --out-dir ".\output\build-order-private" --expect-new 450 --expect-existing 32
```

Files created in the ignored local `output/build-order-private` directory:

- `build_sequence_summary.json` — counts and blocking conditions
- `construction_order.csv` — 450 proposed roles arranged into phases, all `approved_for_build=NO`
- `missing_pad_uids.csv` — the 224 second-floor proposals with unknown pad UIDs
- `preflight_gates.csv` — nine verification tasks, all initially `NOT_VERIFIED`

## Offline result for the historical 450-role plan

| Planning stage | Rack roles | Notes |
| --- | ---: | --- |
| 01 - candidate one-rack pilot | 1 | F1 compute rack, e.g. `CALC-0001`; placement **not authorized** |
| 02 - backbone spine | 2 | Network spine equipment not game-verified |
| 03 - distribution | 4 | Aggregation switches need real port/cabling checks |
| 04 - DMZ edge | 2 | No implicit reuse of 6 existing DMZ racks |
| 05 - SAN storage | 12 | FC topology and 3 A/B repairs still only modeled |
| 06 - compute F1 | 214 | First-floor historic UIDs available, not live verified |
| 07 - compute F2 | 215 | F2 pad UIDs not recovered; blocked |
| **Total new roles** | **450** | **None approved** |

Of these proposals, 226 have a **historic reference UID** and 224 have a missing second-floor UID. The game itself has not proved any new rack placement works. Existing 32 rack positions remain separately reserved. If all new racks were added without reuse, there would be 482 physical rack objects; this is a planning-only arithmetic result.

## Safety gates

The tool emits nine pending gates before any real construction can be claimed, covering:

- Backup of game-created saves and metadata outside Steam Cloud.
- Manual inventory of the current racks (all 32 are still `UNREVIEWED` in the user's latest report).
- Live availability of intended first-floor, DMZ and second-floor pads.
- Compatible game-native one-rack placement and successful save/reload verification.
- Actual rack, equipment, price, power, link, SAN and service-request constraints.
- Genuine F2 UIDs, not inferred or copied from F1.

All output rows contain `approved_for_build=NO` and no in-game actions. A **known UID is not an authorization to place anything**. The previously observed MelonLoader metadata v108 incompatibility is still a blocker for runtime scanning.

## Data provenance

`new_rack_placements.csv` and `existing_racks_reserved.csv` are generated privately using a user-held historical atlas and game-created save observations. They may contain UIDs and coordinates from a third-party editor resource with unclear redistribution rights. Do **not** check them into the public repository. All tests are synthetic and use no real saves.

This module adds eight synthetic tests (64 previously verified on Windows + 8 = 72 pending Windows confirmation).
