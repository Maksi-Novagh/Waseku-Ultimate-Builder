# Waseku Ultimate Builder

Community-driven, **unofficial** tools for planning and documenting large Data Center installations.

> Status: **alpha / research**. Targets Data Center beta 1.1.99. Nothing in this repository is an official Waseku product. There is **no working automatic in-game builder or save writer**.
>
> **Runtime milestone (Dec 4, 2026):** Real Steam logs confirm the patched MelonLoader v0.7.3 support module loads on Unity 6000.6.10f1 / IL2CPP metadata v108. AtlasProbe **0.1 compiled and scanned `BaseScene` in Data Center on Dec 4** (6,500 objects visited, 400 candidates, zero skipped; both caps reached). AtlasProbe **0.2** confirmed **1,049 native RackMounts** (537 at Y=1, 512 at Y=6) and five native field definitions; the 60,000-object traversal cap still left 767 queued nodes ([real scan evidence](docs/ATLAS_V2_REAL_SCENE_EVIDENCE.md)). **0.3** traversed all 63,681 scene nodes and exported a CSV but **undercounted mounts (217)** due to a `RackMount (n)` name-filter regression. Version **0.3.2 passed a real Steam scan** (1,049 native RackMounts across 62,433 scene objects; 832 suffixed clones confirmed) and exported a 1,049-row geometric atlas. Its native `InteractObjectData` metadata has been inspected by type only, not for values or placement. A new [read-only live/historic geometry audit](docs/LIVE_ATLAS_GEOMETRY_AUDIT.md) is available; **it does not authorize construction**. See [actual scan evidence](docs/ATLAS_V3_REAL_SCENE_EVIDENCE.md). See [first AtlasProbe test](docs/FIRST_ATLAS_PROBE.md).

## Goals

- **Atlas:** inspect rack mount points for the ground floor, second floor and DMZ.
- **Planner:** assign System X, RISC, Mainframe, GPU, core/spine/leaf, firewall and SAN racks.
- **Probe:** research Unity/MelonLoader runtime metadata **read-only**, with explicit opt-in.
- **Wiki:** document equipment, clients, networking, service requests and SAN.
- **Validation:** test proposed plans before any attempt to automate placement through game methods.

## WMR — Waseku Mod Runtime (new research prototype)

We are developing an **unofficial Data Center-only Workshop mod runtime** so
players will eventually install the runtime once, subscribe on Steam, and
load compatible mods without manually copying each Workshop DLL.

The source now includes a **hybrid** WMR runtime: it inventories existing
MelonLoader **mods and plugins**, provides a static PE metadata inspector and
reversible Workshop prelaunch staging, and offers both advanced C# mods and
simple **two-JSON-file event mods** (no compiler). A clickable **in-game
debug overlay** is authored to show mod events and `Debug(label,value)`
output. **Le Host C# a été compilé précédemment sous Windows, mais n'a toujours pas été testé dans Data Center.**
This is NOT a native MelonLoader replacement yet. Until its host is validated, the existing patched MelonLoader
remains the only proven bootstrap.

The proposed end-to-end product contract is in [RFC WMR-001 (proposal, in French)](docs/RFC_WMR_001_PRODUCT_RUNTIME_SPEC.md): preflight launcher + in-game Hub, legacy plugin/mod load phases, native WMR formats, Steam Workshop state, developer debugging, compatibility and safe recovery. This is a **design proposal, not a released feature**.

**WMR Studio natif (6 décembre) :** [C++20 + WinUI 3](docs/WMR_NATIVE_STUDIO.md) rassemble découverte Workshop/DevMods, SHA-256, Safe Mode, profils, diagnostic et [liaison avec Data Center](docs/WMR_DATA_CENTER_INTEGRATION.md) dans une interface Windows à **dix sections**. Le CLI `wmr-native.exe` utilise le même cœur C++ sans scripts Python. **Build natif Windows/WinUI 3 et CTest réussis, avec 352 tests Python réussis d'après le journal utilisateur du 6 décembre**. Le nouveau pont Studio↔jeu est publié en source, mais **n'a pas encore été compilé ni testé dans Data Center**. Les outils historiques NRBF/AtlasProbe/legacy restent présents jusqu'à leur migration vérifiée.

**Blocage actuel du pilote Data Center :** `MelonLoader/net6/MelonLoader.dll` est absent du dossier du jeu. Diagnostic **sans modification du jeu** : `pwsh -NoProfile -File .\runtime\Test-WmrBootstrap.ps1 -GameDir "D:\SteamLibrary\steamapps\common\Data Center"`. La version C++/WinUI fonctionne; ne pas lancer `Install-Wmr.ps1 -Mode Install` avant d'avoir vérifié la session réversible. [Procédure de récupération](docs/WMR_DATA_CENTER_INTEGRATION.md).

**WMR Host en jeu :** [Launcher/Trainer et hot loading C#/JSON](docs/WMR_TRAINER_HOT_RELOAD.md) ; l'hôte est compilé sous Windows mais **pas encore installé ou testé dans Data Center**. Le trainer ne propose actuellement que des diagnostics et une vitesse locale réversible, sans triche d'inventaire ou construction.

See [WMR hybrid modding, examples, compatibility limits and safe local test](docs/WMR_HYBRID_MODDING.md), plus the [architecture](docs/WMR_ARCHITECTURE.md).
**No Workshop mod is automatically executed or installed by the new source.**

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
- The AtlasProbe 0.3.2 read-only IL2CPP scanner has been compiled and exercised in Steam, but WMR's new host is **not yet compiled or game-tested**.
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

### First real game metadata 108 test — **no game launch**

After **172/172 Windows tests** and clean static checks of the locally compiled MelonLoader stack, the next safe milestone is to execute pinned Cpp2IL directly against the **actual game metadata 108**, without generating DLL output or installing anything into Steam. Close Data Center, then use the real-data smoke runner:

```powershell
git pull origin main
py -3 .\compat\melonloader\smoke_cpp2il108.py --game-dir "D:\SteamLibrary\steamapps\common\Data Center"
```

See [the actual-game smoke test](docs/REAL_GAME_SMOKE_TEST.md) for what it does and does not prove. It does NOT validate the bootstrap in-game, touch saves, or install version.dll. The game's own loader remains unchanged.

### Experimental MelonLoader v108 compatibility source build

The `compat/melonloader` folder contains a **pinned, isolated compatibility build** for Data Center Unity 6000.6.10f1 / IL2CPP metadata 108. Windows has confirmed **172/172 tests**, managed and NativeAOT compilation, 497/497 MelonLoader exports (plus the documented nethost export), a conflict-free virtual layout and a clean **static** Windows import-name inventory. **No DS-InteropFix dependency** is introduced. **Real runtime validation succeeded on Dec 4** for the *loader itself*, under a manually opted-in reversible Steam smoke session. This does not yet validate the new WasekuAtlasProbe mod or game modification.

See [MelonLoader v108 compatibility plan](docs/MELONLOADER_108_FIX.md). After a successful local `Build`, run the **read-only** `py -3 .\compat\melonloader\audit_stage.py --workspace "$env:LOCALAPPDATA\WasekuMelonLoaderCompat"` before even considering isolated runtime tests; this **never authorizes live installation**.

**Native bootstrap and dependencies:** Windows **161/161 tests** confirm the native and managed builds, documented `get_hostfxr_path` extra export, 0 missing package DLLs, virtual 313-file layout with 0 conflicts and installed .NET 6. The read-only `Build-Native.ps1 -Mode Audit` now also checks the Windows PE import module names from the NativeAOT `version.dll` and the Git-pinned **source-level** Windows proxy forwarding strategy. It executes no game, never copies the distributions, and does not establish that Windows DLL imports, native hooks or Unity IL2CPP metadata108 will work at runtime. See [the full compatibility process](docs/MELONLOADER_108_FIX.md).

## Source layout

- \`src/waseku_builder/\` — safe offline atlas builder, CSV CLI and Unity install probe
- \`tests/\` — synthetic fixtures: no game assets or real saves needed
- \`docs/\` — documented facts, assumptions, safety, roadmap
- \`mod/\` — experimental runtime-probe documentation (not required for offline planning)
- `runtime/` — WMR .NET 6 SDK, managed host, Workshop metadata scanner and author sample (source-only)
- `native/` — WMR Studio C++20/WinUI 3, C++ CLI, module core, tests CTest et scripts de build Windows (non validés sur le PC à cette étape)

**Protected area:** the single historical `OTHER` point belongs to the **Designer Room**, reached through the engineer's computer. It is deliberately out of scope for rack planning, placement and automatic matching with BaseScene. Mapping it is optional future **read-only** work. See [the protection policy](docs/DESIGNER_ROOM_POLICY.md).

## Project policy

All operations must be **preview / read-only by default**. Any future in-game deployment requires a separate explicit opt-in, a reversible test slot and a successful in-game save/reload verification. We do not run paid GitHub Actions for builds.

This is community research; not affiliated with or endorsed by Waseku.

**Licensing:** the author has not selected a license yet. Do not copy third-party editor data, assets or code into this repository without permission.
