# Import historical application requirements locally

This optional bridge ingests a **player-held, local** `Waseku_PLAN_114_applications.csv` file extracted from the player's own Data Center save during previous research. That CSV is **not included** in the public repository.

## Quick start (PowerShell)

1. Save your existing historical `Waseku_PLAN_114_applications.csv` in a private location outside the repository. It is not a game `.save`, and the importer does not read or modify saves.
2. Open a PowerShell terminal in the GitHub clone and update it.
3. Run:

```powershell
git pull origin main
py -3 -m unittest discover -s tests -v
$env:PYTHONPATH = "src"
py -3 -m waseku_builder.cli optimize-historical --apps "D:\\WasekuPrivate\\Waseku_PLAN_114_applications.csv" --catalog ".\\data\\examples\\historical_catalog_assumptions.json" --out-dir ".\\output\\historical-private" --expect-applications 114 --baseline-racks 437
```

Replace the private CSV path with the actual location. This repository does **not** distribute that input CSV, its corresponding save, personal network settings or client names.

Outputs in the ignored `output/historical-private/`: `summary.json`, `source_summary.json`, `baseline_comparison.json`, `applications.csv`, `compute_racks.csv`, `servers.csv`.

### What is imported

- `client_id` and `app_index` become stable, de-identified IDs such as `C01-A0`.
- `category` becomes the server family.
- `target_iops` becomes the required capacity.
- `ip_limit_safe` becomes the per-application maximum server count.
- `min_servers_due_SR_or_SAN` becomes the minimum server count.
- Historical `total_servers` and `equipment_cost` are used **only for comparison**.
- Client names, subnet CIDRs, VLANs and client IDs as plaintext identifiers are **not exported** into the generated server plan.

### Historical local research sample (2026-12-03)

| Compute metric | Previous proposal | New heuristic trial |
| --- | ---: | ---: |
| Applications | 114 | 114 |
| Required nominal IOPS | 32,290,000 | 32,290,000 |
| Servers | 5,530 | 5,530 |
| Compute racks | 437 | 430 |
| Server cost | 3,645,550 | 3,645,550 |
| Rack + leaf cost | 764,750 | 752,500 |
| **Compute subtotal** | **4,410,300** | **4,398,050** |

**Difference: 7 compute racks and 12,250 game dollars less, based on the old provisional price assumptions.** The 430-rack plan was calculated offline using one local user's data and does **not** establish overall datacenter feasibility, a globally optimal design, or compatibility with game placement/save mechanics. In-game network, cabling, SAN, power and topology requirements remain unchecked.

Only the *small* catalog assumptions JSON and the importer implementation are published. Before using these figures in-game, verify every server model price, capacity and physical rule in the actual game build.
