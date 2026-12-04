# AtlasProbe 0.3 in-game result and name-filter regression — 2026-12-04

**Evidence:** user-supplied PowerShell transcript, Steam Data Center Unity 6000.6.10f1, `BaseScene`, read-only runtime inspection.

## What worked

- A manual scan finished naturally after **63,681 objects**; `pending_nodes_at_finish = 0`, `skipped_objects = 0`, `traversal_children_skipped = 0`.
- The local CLI exported `rack_mount_atlas.csv` plus `atlas_summary.json`, with **0 ambiguous coordinate rows**.
- Native `RackMount` metadata exposed five fields:
  `outlineEffect`, `isRackInstantiated`, `rackTemplateId`,
  `disolveMaterial`, `originalRackMaterial`. No field values were read.
- The module returned **15 RackMount method signatures**. Particularly useful, **not called or yet safety validated**:

| Native method | Arguments | Return | Research implication |
| --- | --- | --- | --- |
| `InstallRack` | `bool, int, bool` | `IEnumerator` | Possible game-controlled installation coroutine; verify dependencies and user actions before testing |
| `InstantiateRack` | `InteractObjectData` | `UnityEngine.GameObject` | Possible rack creation from the game's interaction/persistence data |
| `RevealRackRemote` | `Nullable<Color>, string` | `IEnumerator` | Likely multiplayer synchronization / reveal |
| `CoopRemoteRemoveRack` | none | `void` | Mutating, must NOT invoke in a read-only scan |
| `CheatInsertRack` | `GameObject, int` | `void` | Cheat/debug path; NOT a verified safe placement API |
| `OnLoad` | none | `void` | Lifecycle |
| `OnDestroy` | none | `void` | Lifecycle |

## Why the first v0.3 CSV is incomplete despite the "complete" flag

| Source | Level Y≈1 | Level Y≈6 | Total |
| --- | ---: | ---: | ---: |
| v0.2 partial scene traversal (60,000 visited) | 537 | 512 | **1,049** |
| v0.3 complete scene traversal (63,681 visited) | 121 | 96 | **217** |
| **Previously observed but missed in v0.3** | **416** | **416** | **832** |

The discrepancy can be explained by a specific, newly introduced **scanner bug**:

1. Unity clone names in the previous scan included `RackMount (1)`, `RackMount (2)` (space before the parenthesis).
2. The scanner checked `name.StartsWith("RackMount(")`, **without the space**. Such clones were therefore not recognized as mounts by name.
3. AtlasProbe 0.3 optimized native component inspection by stopping inspections of *other name matches* once `MaxOtherCandidates=160` was reached.
4. Clones no longer got their native `RackMount` type inspected and were undercounted.
5. The `complete_rack_mount_census=true` field represented a fully traversed *queue* under these flawed name heuristics, **not a proof of all RackMount components or persistent pad IDs**.

The first `output/atlas-v03/rack_mount_atlas.csv` contains **only 217 rows** and must **not** be used as a complete planning inventory.

## v0.3.2 source fix

- Recognize exact `RackMount` and both `RackMount (n)` and `RackMount(n)` patterns independently of the 160-entry scenery quota.
- Report `suffixed_rack_mount_names_seen`, `suffixed_rack_mount_names_native_confirmed` and `named_rack_mounts_without_native_component` separately.
- Explicitly distinguish scene traversal completion from global native component enumeration in the report.
- Follow `InstantiateRack(InteractObjectData)` parameter type to list only that native type's field names/types. No constructors, placement, field-value reads or save methods are called.
- The prior 217-row export is **not modified or overwritten**; re-run the scan and export to a **new output folder**.

**Status:** source changes and synthetic tests pushed directly to `main`; v0.3.2 Windows compilation and the new game scan are pending. It is an expectation, not yet proof, that the count returns to at least 1,049. Counts may also vary with loaded world state.
