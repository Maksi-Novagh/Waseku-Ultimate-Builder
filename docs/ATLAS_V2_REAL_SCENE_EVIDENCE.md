# Real Data Center AtlasProbe v0.2 scan — 2026-12-04

**Source:** user-provided PowerShell console transcript captured on 2026-12-04, against the Steam Data Center Unity 6000.6.10f1 / metadata108 installation.

## Confirmed on Windows

- `py -3 -m unittest discover -s tests -q`: **257 tests OK**
- `WasekuAtlasProbe net6.0`: compiled successfully, installed to the reversible MelonLoader test session
- `probe_session.py request`: PASS, then correctly reported `SCAN_IN_PROGRESS`
- `probe_session.py report`: PASS, `BaseScene` loaded, 60,000 objects visited and **0 skipped objects**
- **1,049 native RackMount components** identified, all preserved (`rack_mounts_dropped=0`)
  - `Y≈1`: **537**
  - `Y≈6`: **512**
- **1,209 total captured candidates**, including 160 non-rack candidates
- 42,592 **non-rack** candidates not stored because of the separate 160-item quota, *not* missed native RackMounts
- **767 pending scene nodes** at the 60,000-object traversal limit
- `complete_rack_mount_census = false` and `truncated_by_object_cap = true`

These counts describe the actual, current loaded scene at the moment of the user test; **they are not a complete global game inventory or a proof of 1,049 persistent rack-pad UIDs**.

## Native RackMount field metadata observed (names/types only)

| Field | Native type | Interpretation (unconfirmed) |
| --- | --- | --- |
| `outlineEffect` | `EPOOutline.Outlinable` | Outline visual |
| `isRackInstantiated` | `System.Boolean` | Potential occupancy state |
| `rackTemplateId` | `System.String` | Potential rack template identifier, **not an observed pad UID** |
| `disolveMaterial` | `UnityEngine.Material` | Visual material |
| `originalRackMaterial` | `UnityEngine.Material` | Original material |

The probe did not read any of these values, invoke RackMount methods, call placement APIs, or write a save.

## Next run (AtlasProbe v0.3)

- Increase the bounded scan to **150,000 objects**, traversing to queue completion if possible. Retain per-frame processing caps to avoid a single heavy frame.
- Reserve up to **2,200 mount slots**, with native verification separate from other candidates, and avoid expensive native inspection for irrelevant scenery once its smaller quota is full.
- Discover only native method **names, return types and parameter type names** from the first RackMount class (no invocation).
- Output the geometry-based planning atlas (`rack_mount_atlas.csv` + `atlas_summary.json`) using `probe_session.py atlas`, explicitly labeling all identifiers as **coordinate preview keys, not game-native IDs**.
- If the traversal remains incomplete, the atlas must mark itself partial; **never claim 100% coverage** until the queue drains with zero skip/drop counts.

**Status of v0.3: source changes are on `main`; Windows compilation and the next game run are pending.**
