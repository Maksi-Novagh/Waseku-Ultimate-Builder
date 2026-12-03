# Manual reconciliation of 32 existing racks

**No rack is reused or removed automatically.** This module requires a user to verify each existing rack's current equipment in the running Data Center game. A game-created save reporting `numServers=0` does **not** prove a rack is empty: it may contain switches, SAN boxes, patch panels, cables or other equipment.

## 1. Generate a private review checklist

From your cloned GitHub repository:

```powershell
git pull origin main
py -3 -m unittest discover -s tests -v
$env:PYTHONPATH = "src"
py -3 -m waseku_builder.cli prepare-rack-review --observed "D:\WasekuPrivate\PRIVATE_INPUT\observed_racks_v8.csv" --out ".\output\reconciliation-private\rack_review.csv"
```

The generated CSV has exactly one row for each of the 32 installed rack positions, and **every row starts** with `review_status=UNREVIEWED` and `reviewed_in_game=NO`. It will not overwrite an existing review sheet.

Review each rack **manually inside the game**. In the CSV:

- Leave `UNREVIEWED` if you have not inspected it.
- Choose `PRESERVE` if the rack must retain its current purpose or is not safely reusable.
- Choose `REUSE_CONFIRMED` only if you inspected all current equipment and verified the rack can be assigned a specific **same-zone** planned rack role. Then enter `reviewed_in_game=YES`, the exact target ID from `new_rack_placements.csv` in `target_rack_id`, and a meaningful `evidence_note`, plus a nonempty `current_equipment_notes` inventory.
- Choose `REMOVAL_CANDIDATE` only if you inspected the rack in-game and confirmed that its future removal could be considered. Enter `reviewed_in_game=YES`, an `evidence_note` and `current_equipment_notes` inventory, and leave `target_rack_id` empty. This is **not permission to delete or an actual deletion**.
- Fill `current_equipment_notes` with the equipment you saw, including switches, SAN devices, cables or other components. Never infer emptiness from the server count alone.

Do not edit `rack_uid`, `zone`, `x`, `y` or `z`: the tool validates them against the original observed snapshot. It also rejects duplicate target rack IDs and moves across floors.

## 2. Generate a conditional layout preview

```powershell
py -3 -m waseku_builder.cli preview-rack-reconciliation --observed "D:\WasekuPrivate\PRIVATE_INPUT\observed_racks_v8.csv" --review ".\output\reconciliation-private\rack_review.csv" --placements ".\output\physical-private\new_rack_placements.csv" --out-dir ".\output\reconciliation-private\preview" --expect-existing 32 --expect-roles 450
```

Outputs:

- `reconciliation_summary.json`: counts, review completion, and separate physical-count scenarios.
- `reuse_matches.csv`: only explicitly reviewed existing UID-to-new-role matches, with `physical_changes_applied=NO`.
- `removal_candidates.csv`: user-reviewed possible removals; `physical_changes_applied=NO`.
- `new_racks_still_to_build.csv`: remaining proposed new positions after hypothetical reuse.

**No source data or game saves are written.** These files are local/private because they can contain observed pad UIDs and coordinates from a player save.

## 3. Mathematical bounds from the current proposal

| Rack role area | Existing observed | New planned roles | Maximum same-zone reuse |
| --- | ---: | ---: | ---: |
| F1 | 22 | 224 | 22 |
| F2 | 4 | 224 | 4 |
| DMZ | 6 | 2 | 2 |
| **Total** | **32** | **450** | **28** |

If we make no reuse claims, adding all planned roles results in **482 physical rack objects** (450 + 32). Even if every possible existing rack can fill a compatible role, four **surplus DMZ racks** remain, giving a floor of **454 physical objects** without decommissioning. Reaching exactly **450** would require all 28 same-zone role matches to be confirmed and the four additional DMZ racks to be explicitly removed or otherwise reconfigured for valid roles. Neither can be assumed automatically.

This is strictly a rack-count constraint. It does NOT validate physical placements, game UI equipment compatibility, switch behavior, remaining F2 pad UIDs, or placement/reload success. Rack removal must not be attempted before backing up and verifying there are no dependencies.

## 4. Safeguards

- No automatically approved reuse, including on racks with `numServers=0`.
- Must match exact snapshot UID and coordinates; no stale or substituted review sheet silently accepted.
- Explicit `YES` and evidence note required for either a reuse or removal **proposal**.
- Existing rack role reuse must target a distinct planned role on the same floor/DMZ zone.
- Refuses to overwrite a manually edited review CSV.
- No public upload of player saves, private coordinates or third-party pad map.
- Always distinguishes a proposed physical count from the current actual number of installed racks.

Suite: 54 previous Windows-confirmed tests + 10 new synthetic reconciliation tests = **64 tests pending Windows confirmation**.
