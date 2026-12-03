# Waseku Ultimate Builder

Community-driven, **unofficial** tools for planning and documenting large Data Center installations.

> Status: **alpha / research**. Targets Data Center beta 1.1.99. Nothing in this repository is an official Waseku product. There is **no working automatic in-game builder or save writer**.

## Goals

- **Atlas:** inspect rack mount points for the ground floor, second floor and DMZ.
- **Planner:** assign System X, RISC, Mainframe, GPU, core/spine/leaf, firewall and SAN racks.
- **Probe:** research Unity/MelonLoader runtime metadata **read-only**, with explicit opt-in.
- **Wiki:** document equipment, clients, networking, service requests and SAN.
- **Validation:** test proposed plans before any attempt to automate placement through game methods.

## Current findings

| Area | Mount points | Confidence |
| --- | ---: | --- |
| First floor | 512 | Historic editor reference; cross-checked against 22 installed racks |
| Second floor | 512 candidate coordinates | Waseku confirmed the raised floor layout; only 4 rack UIDs observed |
| DMZ | 24 | Historic editor reference; cross-checked against 6 installed racks |
| Special/other | 1 | Historic editor reference; not counted as a normal rack |

The second floor appears elevated by **5 Unity units** (observed rack heights: Y=1 and Y=6). **Never infer an unobserved pad UID from coordinates.**

## Safety first

A previous experimental save adding a 33rd rack **froze the game during loading**. Its validity was not established by a successful binary decode. For that reason:

- This repository **does not include or create modified game saves**.
- Do not test experimental modifications against your only save.
- Back up \`.save\` and \`.meta\` files before any modding.
- Treat the optional IL2CPP probe as **uncompiled / unverified**, even if it is intended to read only.
- No third-party game binaries, private saves, purchased assets or unlicensed editor resources are checked in.

## Quick start (Python, no game modification)

Python 3.10+ and the standard library are enough to run the initial atlas tooling and tests.

```powershell
py -3 -m unittest discover -s tests -v
$env:PYTHONPATH = "src"
py -3 -m waseku_builder.cli --help
```

### Diagnose the local Unity installation

This command **does not run the game or modify its files**:

```powershell
$env:PYTHONPATH = "src"
py -3 -m waseku_builder.cli inspect-install --game-dir "C:\Program Files (x86)\Steam\steamapps\common\Data Center"
```

See [Local diagnostics](docs/LOCAL_DIAGNOSTICS.md) for what is inspected, output interpretation and privacy considerations.

### Build a rack atlas from your own authorized CSV data

The atlas CLI takes **your local CSV inputs**; this public repository intentionally omits the raw 537-row table extracted from a third-party save editor pending redistribution permission.

```powershell
$env:PYTHONPATH = "src"
py -3 -m waseku_builder.cli atlas --reference "D:\Waseku\mounts.csv" --observed "D:\Waseku\observed.csv" --out "D:\Waseku\atlas.csv"
```

### Offline optimizer (planning only)

    $env:PYTHONPATH = "src"
    py -3 -m waseku_builder.cli optimize --config ".\data\examples\optimizer_synthetic.json" --out-dir ".\output\optimizer-demo"

This produces compute-only planning CSVs and does **not** modify any game save. See [Offline optimizer](docs/OFFLINE_OPTIMIZER.md). Values in the example are synthetic, not authoritative game prices.

### Historical 114-application CSV import (private data stays local)

After downloading the CSV from your earlier planning session **to a private folder**, run:

```powershell
$env:PYTHONPATH = "src"
py -3 -m waseku_builder.cli optimize-historical --apps "D:\WasekuPrivate\Waseku_PLAN_114_applications.csv" --catalog ".\data\examples\historical_catalog_assumptions.json" --out-dir ".\output\historical-private" --expect-applications 114 --baseline-racks 437
```

The sample catalog contains **tentative historical prices and IOPS**, not independently verified current game specifications. The previous historical proposal used 437 compute racks; the new offline bin-packing trial found 430 with the same 5,530 servers. See [Local historical import](docs/HISTORICAL_IMPORT.md).
### Offline Ethernet and SAN audits

With a generated `compute_racks.csv`, run `plan-network` to model ports across two A/B fabrics. With your own local historical SAN request and storage-box CSVs, run `audit-san` to check capacity and identify missing redundant links.

```powershell
$env:PYTHONPATH = "src"
py -3 -m waseku_builder.cli plan-network --racks ".\output\historical-private\compute_racks.csv" --out-dir ".\output\network-private"
```

See [network and SAN audits](docs/NETWORK_SAN_AUDIT.md). The legacy SAN source files are **not** distributed through this public repo.

### SAN A/B repair preview

Run `preview-san-repair` on the **local** SAN request and storage-box CSVs to generate a minimum-link A/B connectivity proposal and validate total FC fabric port headroom. It exports only redacted action rows and a report. **It never modifies source inputs or game saves, and does not assign physical FC switch ports.**

See [network and SAN audits](docs/NETWORK_SAN_AUDIT.md#preview-san-ab-link-repairs-read-only).

### Physical rack placement preview (new, read-only)

Use `plan-physical` with your own **local** historic pad CSV, observed racks CSV and generated `compute_racks.csv`. It reserves all existing racks, projects F2 coordinates without inventing UIDs and outputs proposed coordinates. See [physical layout documentation](docs/PHYSICAL_LAYOUT.md).

**Important:** this first conservative plan adds 450 *new* functional roles to 32 preserved physical racks: **482 physical rack objects**, until existing rack roles are verified and reconciled. This does not claim that 450 total physical racks have been built or validated.

### Reconcile existing rack inventory (manual verification)

First run `prepare-rack-review` on your local 32-rack observation CSV; inspect each rack in the game and only then, if appropriate, set explicit reuse or removal proposals. Run `preview-rack-reconciliation` against the generated checklist and the 450 planned roles to compare conditional physical counts. Both commands are read-only with respect to the game and never silently mark existing racks as reusable.

See [existing rack reconciliation guide](docs/RACK_RECONCILIATION.md).

### Staged construction order (preview only)

Use `preview-build-order` on the **private** proposed placement CSV and preserved rack CSV to create a gated phase-by-phase construction order, blocked-F2-UID list and preflight checklist. **All 450 roles remain `approved_for_build=NO` until the game itself is verified.**

See [staged construction planning](docs/BUILD_SEQUENCE.md).

### Compare genuine game-created saves (read-only)

The `compare-saves` command can compare **two local .save copies** (before/after one rack placed with the game UI), reporting new/moved/removed rack UIDs, coordinates and equipment counts. It never writes game saves or exports personal account information. **It cannot discover unoccupied F2 pad UIDs.**

See [safe game-created save comparisons](docs/SAVE_COMPARISON.md).

### Experimental MelonLoader v108 compatibility source build

The `compat/melonloader` folder contains a **pinned, isolated compatibility build** for Data Center Unity 6000.6.10f1 / IL2CPP metadata 108. Windows testing on Dec 3 confirmed all selected components compiled (108/108 Python tests passed), using Cpp2IL with v108 support and Il2CppInterop upstream fixes #266/#297. **No DS-InteropFix dependency** is introduced. Native bootstrap packaging and **in-game operation remain unverified**; the stage folder is NOT install-ready.

See [MelonLoader v108 compatibility plan](docs/MELONLOADER_108_FIX.md). After a successful local `Build`, run the **read-only** `py -3 .\compat\melonloader\audit_stage.py --workspace "$env:LOCALAPPDATA\WasekuMelonLoaderCompat"` before even considering isolated runtime tests; this **never authorizes live installation**.

**Native bootstrap and dependencies:** NativeHost and NativeAOT `version.dll` are compiled, with **153/153 Windows tests** and all 497 pinned exports verified (the additional .NET `get_hostfxr_path` export is explained). Package DLL dependencies in `.deps.json` have **0 missing in the examined folders**. A new **zero-copy virtual overlay / .NET 6 runtime audit** checks how stage and native-candidate would fit together without creating another distribution or running the game: `pwsh -NoProfile -File .\compat\melonloader\Build-Native.ps1 -Mode Audit`. The status is still **NO-GO** for installation and IL2CPP 108 runtime until validated in isolation. See [the detailed procedure](docs/MELONLOADER_108_FIX.md).

## Source layout

- \`src/waseku_builder/\` — safe offline atlas builder, CSV CLI and Unity install probe
- \`tests/\` — synthetic fixtures: no game assets or real saves needed
- \`docs/\` — documented facts, assumptions, safety, roadmap
- \`mod/\` — experimental runtime-probe documentation (not required for offline planning)

## Project policy

All operations must be **preview / read-only by default**. Any future in-game deployment requires a separate explicit opt-in, a reversible test slot and a successful in-game save/reload verification. We do not run paid GitHub Actions for builds.

This is community research; not affiliated with or endorsed by Waseku.

**Licensing:** the author has not selected a license yet. Do not copy third-party editor data, assets or code into this repository without permission.
