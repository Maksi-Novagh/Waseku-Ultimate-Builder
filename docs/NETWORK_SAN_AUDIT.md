# Network and SAN offline audits (experimental)

These tools **do not launch Data Center, load MelonLoader, modify game saves, or install equipment**. Equipment capabilities and prices come from previously documented player assumptions, not an authoritative live simulation.

## 1. Ethernet fabric model

Run after the `optimize-historical` command from the README has created `output/historical-private/compute_racks.csv`:

```powershell
$env:PYTHONPATH = "src"
py -3 -m waseku_builder.cli plan-network --racks ".\output\historical-private\compute_racks.csv" --out-dir ".\output\network-private"
```

For the current historical plan of 430 compute racks, the default model uses 15 server ports per rack, 2 leaf switches per compute rack, 8 leaf uplinks per aggregation switch, 2 distinct spine uplinks per aggregation, and 4 spine switches per A/B fabric, each with a nominal 32 QSFP ports. These are **assumptions**.

| Provisional topology | Count |
| --- | ---: |
| Compute racks | 430 |
| Leaf switches | 860 |
| Aggregation switches | 108 (54 per fabric) |
| Spine switches | 8 (4 per fabric) |
| Leaf-to-aggregation links | 860 |
| Aggregation-to-spine links | 216 |
| SFP+ packs of five, assumed | 172 |
| QSFP+ packs of five, assumed | 87 |

The model's non-leaf network hardware subtotal is **581,900 in-game dollars**, with leaf switches **excluded** because they are already counted in the compute rack subtotal. The model **does not** validate route/VLAN configuration, LACP, ports as exposed in the game UI, cabling costs, or real failure tolerance. Compare against the old 437-rack topology separately; avoid counting leaf costs twice.

Exports: `network_summary.json`, `leaf_to_aggregation.csv`, `aggregation_to_spine.csv` and `network_switches.csv`. All are under ignored `output/`.

## 2. SAN storage and Fiber Channel audit

The private historical source files `Waseku_PLAN_25_SR_SAN.csv` and `Waseku_CONFIG_103_boites_SAN.csv` must be supplied **locally**, outside the public repository.

```powershell
$env:PYTHONPATH = "src"
py -3 -m waseku_builder.cli audit-san --sr "D:\WasekuPrivate\PRIVATE_INPUT\Waseku_PLAN_25_SR_SAN.csv" --boxes "D:\WasekuPrivate\PRIVATE_INPUT\Waseku_CONFIG_103_boites_SAN.csv" --out-dir ".\output\san-private" --fc-switches-per-fabric 46
```

Confirmed on the historical planning CSV (not in the running game):

| Capacity / connectivity | Historical value |
| --- | ---: |
| Storage service requests | 25 |
| Required and assigned storage | 12,692 TB |
| Nominal modeled effective capacity | 12,753.6 TB |
| Storage boxes | 103 |
| HBA cards | 403 |
| Fibre Channel switches | 92, 46 per fabric |
| Endpoint ports available per fabric | 644 (46 × [16−2 ISL]) |
| Currently used A / B endpoints | 635 / 636 |

**Three storage boxes have an uplink to just one fabric:** `SAN-BOX-033` (needs B), `SAN-BOX-046` (needs A) and `SAN-BOX-063` (needs B). To ensure at least one A/B path per box, the historical model needs **three extra links**. The resulting estimated spare FC ports would be **A: 8, B: 6**, so no extra 16-port switches are needed *under these assumptions*. This is **connectivity redundancy only**: it does not demonstrate full-speed operation after a fabric failure.

Result: `san_audit.json`, with capacity errors, redundancy issues and repair port headroom. It does not expose client names, IPs or subnet information.

## 3. Remaining blockers

- Current Data Center build: Unity 6000.6.10f1, IL2CPP metadata 108; bundled MelonLoader 0.7.3 Cpp2IL cannot generate assemblies.
- No independently verified in-game connection semantics or second-floor UID coverage.
- SAN zoning, ISL topology, storage-box hardware ports, cabling, and live service-request satisfaction remain unverified.
- No direct `.save` editing will resume until a reproducible one-object game-native insertion and reload test is successful.
