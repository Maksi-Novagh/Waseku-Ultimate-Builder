# Offline compute-rack optimizer (alpha)

**Status:** real Python implementation; tested only with synthetic workloads, **not** validated against Data Center's runtime rules. It does NOT change, parse, or create a game save.

## Inputs

Supply an authorized local JSON configuration with three sections:

- rack: height_u, reserve_u (top U set aside for two leaf switches), max_servers (per-rack port/quantity limit), rack_price, leaf_pair_price, segregate_families (boolean).
- models: at most **two** server models per family; each has family, unique model, height_u, iops, price.
- applications: id, family, target_iops, optional max_servers (e.g. game/network-derived per-application IPv4 limit), optional min_servers (e.g. service request requirement).

Unit prices are user-supplied. Keep price and capacity sources separate from personal saves. The repository ships a **synthetic fixture**, not the player's 114-application dataset.

## Usage (Windows, repository root)

    git pull origin main
    py -3 -m unittest discover -s tests -v
    $env:PYTHONPATH = "src"
    py -3 -m waseku_builder.cli optimize --config ".\data\examples\optimizer_synthetic.json" --out-dir ".\output\optimizer-demo"

Outputs:

- summary.json — costs, total IOPS, racks and explicit unvalidated constraints.
- applications.csv — target and nominal capacity per application.
- compute_racks.csv — rack family, height and server count.
- servers.csv — proposed model, rack and U placement.

All output files are under the ignored output/ folder.

## What it actually optimizes

1. Tries up to eight shadow-price settings per rack for U and ports.
2. Enumerates all combinations of **one or two SKUs** for each application's IOPS target.
3. Enforces per-application minimum and maximum server counts.
4. Packs servers into 47U or user-specified racks using best-fit-decreasing.
5. Enforces usable U and maximum count of servers per rack.
6. Compares measured **compute-only** costs of the eight candidate plans.

**This is a heuristic**, not a mathematical global optimum and not an in-game validation. It cannot yet model SAN allocations, rack power, cable lengths/SFPs, routing, VLAN switching, throughput through uplinks, LACP, firewall rules, staff, second-floor physical adjacency or live in-game billing. Prices are illustrative until verified against the current branch.

## Safety and scope

The tool exports static files only. It never writes .save/.meta, injects DLLs, starts Unity or uses the failed binary save-injection technique.

When the player supplies their actual 114 demands and verified model prices **locally**, we can compare a preliminary compute-only calculation to the previous 437-rack estimate. Do not copy real saves or unlicensed editor assets into the public repository.
