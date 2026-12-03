"""CLI for the offline Waseku mounting-pad planner."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from .atlas import load_csv, write_csv, build_atlas, assign_roles, AtlasError
from .save_header import inspect_header, SaveHeaderError
from .unity_install import inspect_install, GameLayoutError
from .melon_status import inspect_loader
from .offline_optimizer import optimize, export_plan

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Waseku Ultimate Builder: safe offline tools")
    sub = parser.add_subparsers(dest="command", required=True)
    a = sub.add_parser("atlas", help="Build CSV atlas from YOUR OWN authorized inputs")
    a.add_argument("--reference", type=Path, required=True, help="CSV: zone,uid,x,y,z")
    a.add_argument("--observed", type=Path, help="CSV: uid,x,y,z (from your own save)")
    a.add_argument("--roles", type=Path, help="CSV: rack_id,zone,role")
    a.add_argument("--out", type=Path, required=True)
    h = sub.add_parser("header", help="Read only the NRBF header/checksum of a .save file")
    h.add_argument("save", type=Path)
    i = sub.add_parser("inspect-install", help="Check Unity game files WITHOUT launching the game")
    i.add_argument("--game-dir", type=Path, required=True, help="Unity game install directory")
    m = sub.add_parser("loader-status", help="Summarize MelonLoader logs WITHOUT sharing private text")
    m.add_argument("--game-dir", type=Path, required=True)
    o = sub.add_parser("optimize", help="Calculate a HEURISTIC rack plan from your local JSON; never writes game saves")
    o.add_argument("--config", type=Path, required=True)
    o.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "optimize":
            config = json.loads(args.config.read_text(encoding="utf-8-sig"))
            plan = optimize(config)
            export_plan(plan, args.out_dir)
            result = dict(plan.summary)
            result["output_files"] = ["summary.json", "applications.csv", "compute_racks.csv", "servers.csv"]
        elif args.command == "header":
            result = inspect_header(args.save)
        elif args.command == "inspect-install":
            result = inspect_install(args.game_dir)
        elif args.command == "loader-status":
            result = inspect_loader(args.game_dir)
        else:
            refs = load_csv(args.reference)
            observed = load_csv(args.observed) if args.observed else []
            atlas, result = build_atlas(refs, observed)
            if args.roles:
                atlas = assign_roles(atlas, load_csv(args.roles))
                result["roles_assigned"] = sum(bool(r["assigned"]) for r in atlas)
            write_csv(args.out, atlas)
            result["atlas_csv"] = str(args.out)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    except (OSError, AtlasError, SaveHeaderError, GameLayoutError, ValueError) as exc:
        parser.exit(2, f"Error: {exc}\n")
    return 2

if __name__ == "__main__":
    raise SystemExit(main())
