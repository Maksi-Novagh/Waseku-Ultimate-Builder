# Conservative 450-rack physical layout preview

**Status: offline projection only. Never builds in-game racks, never edits a save, never injects a DLL.**

## Local input data

This tool needs three CSVs, all on the user's own machine:

- `reference_mounts_537.csv` — historical community-editor reference of 512 ground-floor hall pads, 24 DMZ pads, and 1 special point. Permission to redistribute the source data has NOT been established; do not commit it.
- `observed_racks_v8.csv` — 32 user-save rack positions and UIDs: 22 on F1, 4 on F2, 6 in DMZ. This is a snapshot, not evidence that the game is unchanged now.
- `compute_racks.csv` — output of the locally validated `optimize-historical` command (430 compute racks).

Place the reference and observed CSVs in a private folder, e.g. `D:\WasekuPrivate\PRIVATE_INPUT`. The third CSV is already in your ignored `output/historical-private` folder.

## PowerShell usage

```powershell
git pull origin main
py -3 -m unittest discover -s tests -v
$env:PYTHONPATH = "src"
py -3 -m waseku_builder.cli plan-physical --reference "D:\WasekuPrivate\PRIVATE_INPUT\reference_mounts_537.csv" --observed "D:\WasekuPrivate\PRIVATE_INPUT\observed_racks_v8.csv" --racks ".\output\historical-private\compute_racks.csv" --out-dir ".\output\physical-private" --expect-compute 430 --expect-existing 32 --expect-planned 450
```

Output (inside ignored `output/physical-private`):

- `physical_summary.json` — counts and warnings
- `new_rack_placements.csv` — proposed **empty** pads only, 450 rows
- `existing_racks_reserved.csv` — 32 observed racks kept untouched
- `physical_atlas.csv` — 1,049 candidate points with explicit occupancy state

## Verified offline sample (2026-12-03)

| Rack role | Proposed new racks |
| --- | ---: |
| Compute | 430 |
| SAN auxiliary/storage | 12 |
| Network distribution | 4 |
| Network spine | 2 |
| Network DMZ | 2 |
| **Total new planned** | **450** |

| Area | New planned | Existing reserved | Physical total after all additions |
| --- | ---: | ---: | ---: |
| F1 | 224 | 22 | 246 |
| F2 | 224 | 4 | 228 |
| DMZ | 2 | 6 | 8 |
| **Total** | **450** | **32** | **482** |

Of the 450 newly planned positions, **226 have a known historical pad UID (224 F1 + 2 DMZ)**. The other **224 are unoccupied projected F2 coordinates with unknown UID**. Of the 512 projected F2 candidates, 4 observed positions have real save UIDs, leaving **508 unobserved UIDs**, which are never fabricated.

**The term '450 racks' here refers to 450 additional functional rack roles.** The 32 currently installed racks are deliberately NOT assumed to fit any of these roles, because their existing hardware has not been reconciled. Until that reconciliation happens, the conservative plan yields 482 physical rack objects if built. Reusing verified racks might reduce the total, but this tool does not silently reassign them.

## Planning logic

- Copies historical first-floor X/Z coordinates to projected F2 positions at Y+5.0, following Waseku's 2026-12-03 explanation that the raised floor uses the same layout.
- Places compute racks approximately evenly between F1 and F2.
- Splits SAN racks and 6 non-DMZ network racks equally between floors; puts 2 DMZ roles in DMZ.
- Sorts potential empty pads by historical aisle/line/slot when available.
- Rejects duplicate or mismatched observed mount UIDs; rejects any placement overlap or insufficient free space.
- Never treats the four known F2 rack UIDs as guesses for the 508 other F2 positions.

## Explicit limitations

An XY or XYZ position does not prove a pad is available for construction in a given game session. We have not validated physical aisle access, cable reach, Ethernet and Fibre Channel cabling, FC zoning, item heights for auxiliary racks, DLC/version availability, or all second-floor pads. Existing racks may have moved since the snapshot. No automatic placement is offered until a safe runtime integration works with IL2CPP metadata version 108 and a one-rack save/reload test passes.

Current regression suite adds seven synthetic tests to the 47 validated Windows tests (54 total pending Windows confirmation). No paid GitHub Actions required.
