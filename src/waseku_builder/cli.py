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
from .legacy_import import convert_historical_applications
from .fabric_planner import (load_fabric_csv, plan_ethernet, audit_san, export_network, export_san_audit, FabricPlanError)
from .san_repair import preview_san_repair, export_san_repair_preview
from .physical_layout import PhysicalPlanError, plan_physical_layout, export_physical_layout
from .rack_reconciliation import (ReconciliationError, prepare_rack_review, write_rack_review, preview_rack_reconciliation, export_reconciliation_preview)
from .build_sequence import BuildSequenceError, plan_build_sequence, export_build_sequence
from .save_comparison import SaveCompareError, compare_saves, export_save_comparison
from .live_atlas_bridge import (
    LiveAtlasError, LIVE_FIELDS, REFERENCE_FIELDS, OBSERVED_FIELDS,
    read_limited_csv, load_live_summary, audit_live_atlas, export_live_atlas_audit,
    inspect_live_atlas_discrepancy,
)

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
    hist = sub.add_parser("optimize-historical", help="Optimize YOUR OWN local historical applications CSV (never modifies a game save)")
    hist.add_argument("--apps", type=Path, required=True, help="Local Waseku_PLAN_114_applications.csv")
    hist.add_argument("--catalog", type=Path, required=True, help="Local/estimated model specs JSON")
    hist.add_argument("--out-dir", type=Path, required=True)
    hist.add_argument("--expect-applications", type=int, help="Fail if CSV row count differs")
    hist.add_argument("--baseline-racks", type=int, help="Earlier compute-only rack count for a comparison")
    net = sub.add_parser("plan-network", help="Model dual-fabric Ethernet for a local compute_racks.csv")
    net.add_argument("--racks", type=Path, required=True)
    net.add_argument("--out-dir", type=Path, required=True)
    net.add_argument("--max-downlinks", type=int, default=8)
    net.add_argument("--spines-per-fabric", type=int, default=4)
    san = sub.add_parser("audit-san", help="Audit PRIVATE historical SAN CSVs; no writes to game files")
    san.add_argument("--sr", type=Path, required=True)
    san.add_argument("--boxes", type=Path, required=True)
    san.add_argument("--out-dir", type=Path, required=True)
    san.add_argument("--fc-switches-per-fabric", type=int, default=46)
    fix = sub.add_parser("preview-san-repair", help="PREVIEW missing A/B FC box links; never changes game or source CSVs")
    fix.add_argument("--sr", type=Path, required=True)
    fix.add_argument("--boxes", type=Path, required=True)
    fix.add_argument("--out-dir", type=Path, required=True)
    fix.add_argument("--fc-switches-per-fabric", type=int, default=46)
    live_audit = sub.add_parser("audit-live-atlas", help="READ-ONLY audit of actual game RackMount geometry vs private historical positions")
    live_audit.add_argument("--live-atlas", type=Path, required=True, help="Local output/atlas-v032/rack_mount_atlas.csv")
    live_audit.add_argument("--live-summary", type=Path, required=True, help="Local output/atlas-v032/atlas_summary.json")
    live_audit.add_argument("--reference", type=Path, required=True, help="Private historical reference_mounts_537.csv")
    live_audit.add_argument("--observed", type=Path, help="Optional PRIVATE older observed_racks_v8.csv")
    live_audit.add_argument("--out-dir", type=Path, required=True, help="New private output folder (no overwrites)")
    live_audit.add_argument("--expect-live", type=int, help="Reject if number of real live mounts differs")
    drift = sub.add_parser("inspect-atlas-discrepancy", help="READ-ONLY inspect the two CSV outliers from audit-live-atlas")
    drift.add_argument("--audit-dir", type=Path, required=True, help="Existing local audit result folder (no writes)")
    physical = sub.add_parser("plan-physical", help="PREVIEW 2-floor rack coordinates, preserving every observed existing rack")
    physical.add_argument("--reference", type=Path, required=True, help="Local authorized historic pad CSV")
    physical.add_argument("--observed", type=Path, required=True, help="Local observed racks from an actual save")
    physical.add_argument("--racks", type=Path, required=True, help="compute_racks.csv from local optimize-historical run")
    physical.add_argument("--out-dir", type=Path, required=True)
    physical.add_argument("--expect-compute", type=int, help="Fail if compute rack count differs from expected")
    physical.add_argument("--expect-existing", type=int, help="Fail if observed existing rack count differs")
    physical.add_argument("--expect-planned", type=int, help="Fail if total new planned rack count differs")
    review = sub.add_parser("prepare-rack-review", help="Create an UNREVIEWED inventory checklist for existing racks")
    review.add_argument("--observed", type=Path, required=True)
    review.add_argument("--out", type=Path, required=True, help="Local CSV path, refusing overwrite")
    reconcile = sub.add_parser("preview-rack-reconciliation", help="Preview only user-verified rack reuse/removal proposals")
    reconcile.add_argument("--observed", type=Path, required=True)
    reconcile.add_argument("--review", type=Path, required=True)
    reconcile.add_argument("--placements", type=Path, required=True)
    reconcile.add_argument("--out-dir", type=Path, required=True)
    reconcile.add_argument("--expect-existing", type=int)
    reconcile.add_argument("--expect-roles", type=int)
    sequence = sub.add_parser("preview-build-order", help="Export blocked and gated construction phases, never builds in-game")
    sequence.add_argument("--placements", type=Path, required=True, help="Local new_rack_placements.csv")
    sequence.add_argument("--existing", type=Path, required=True, help="Local existing_racks_reserved.csv")
    sequence.add_argument("--out-dir", type=Path, required=True)
    sequence.add_argument("--expect-new", type=int, help="Reject if number of proposed racks differs")
    sequence.add_argument("--expect-existing", type=int, help="Reject if number of preserved racks differs")
    comparison = sub.add_parser("compare-saves", help="READ-ONLY comparison of game-created .save snapshots")
    comparison.add_argument("--before", type=Path, required=True, help="Local copy of an earlier game-created save")
    comparison.add_argument("--after", type=Path, required=True, help="Local copy of a later game-created save")
    comparison.add_argument("--out-dir", type=Path, required=True, help="Output directory for sanitized CSV and JSON")
    comparison.add_argument("--expect-added", type=int, help="Fail if added rack count differs")
    args = parser.parse_args(argv)
    try:
        if args.command == "compare-saves":
            save_diff = compare_saves(args.before, args.after)
            if args.expect_added is not None and save_diff["summary"]["added_rack_count"] != args.expect_added:
                raise SaveCompareError(
                    f"Expected {args.expect_added} added rack(s), got {save_diff['summary']['added_rack_count']}"
                )
            export_save_comparison(save_diff, args.out_dir)
            result = save_diff["summary"]
        elif args.command == "preview-build-order":
            placements = load_csv(args.placements)
            existing_racks = load_csv(args.existing)
            if args.expect_new is not None and len(placements) != args.expect_new:
                raise BuildSequenceError(f"Expected {args.expect_new} proposed racks, got {len(placements)}")
            if args.expect_existing is not None and len(existing_racks) != args.expect_existing:
                raise BuildSequenceError(f"Expected {args.expect_existing} existing racks, got {len(existing_racks)}")
            order_preview = plan_build_sequence(placements, existing_racks)
            export_build_sequence(order_preview, args.out_dir)
            result = order_preview["summary"]
        elif args.command == "prepare-rack-review":
            observed = load_csv(args.observed)
            review_rows = prepare_rack_review(observed)
            write_rack_review(review_rows, args.out)
            result = {
                "status": "UNREVIEWED - manual in-game inspection required",
                "existing_racks_to_review": len(review_rows),
                "review_csv": str(args.out),
                "racks_automatically_reused": 0,
                "game_saves_written": False,
            }
        elif args.command == "preview-rack-reconciliation":
            observed = load_csv(args.observed)
            review_rows = load_csv(args.review)
            roles = load_csv(args.placements)
            if args.expect_existing is not None and len(observed) != args.expect_existing:
                raise ReconciliationError("Observed rack count differs from --expect-existing")
            if args.expect_roles is not None and len(roles) != args.expect_roles:
                raise ReconciliationError("Planned role count differs from --expect-roles")
            preview = preview_rack_reconciliation(observed, review_rows, roles)
            export_reconciliation_preview(preview, args.out_dir)
            result = preview["summary"]
        elif args.command == "inspect-atlas-discrepancy":
            result = inspect_live_atlas_discrepancy(args.audit_dir)
        elif args.command == "audit-live-atlas":
            live_rows = read_limited_csv(args.live_atlas, LIVE_FIELDS)
            history = read_limited_csv(args.reference, REFERENCE_FIELDS)
            observed = read_limited_csv(args.observed, OBSERVED_FIELDS) if args.observed else []
            summary = load_live_summary(args.live_summary)
            live_audit_result = audit_live_atlas(
                live_rows, summary, history, observed, expect_live=args.expect_live,
            )
            export_live_atlas_audit(live_audit_result, args.out_dir)
            result = {
                **live_audit_result["summary"],
                "output_files": [
                    "geometry_audit.json", "live_verified_mount_review.csv",
                    "unmatched_live_coordinates.csv", "missing_historical_coordinates.csv",
                ],
            }
        elif args.command == "plan-physical":
            reference = load_csv(args.reference)
            observed = load_csv(args.observed)
            compute = load_csv(args.racks)
            if args.expect_compute is not None and len(compute) != args.expect_compute:
                raise PhysicalPlanError(f"Expected {args.expect_compute} compute racks, got {len(compute)}")
            if args.expect_existing is not None and len(observed) != args.expect_existing:
                raise PhysicalPlanError(f"Expected {args.expect_existing} observed racks, got {len(observed)}")
            layout = plan_physical_layout(reference, observed, compute)
            if args.expect_planned is not None and layout["summary"]["planned_new_racks"] != args.expect_planned:
                raise PhysicalPlanError(f"Expected {args.expect_planned} new rack placements")
            export_physical_layout(layout, args.out_dir)
            result = layout["summary"]
        elif args.command == "plan-network":
            fabric_plan = plan_ethernet(
                load_fabric_csv(args.racks),
                max_downlinks_per_aggregation=args.max_downlinks,
                spine_count_per_fabric=args.spines_per_fabric,
            )
            export_network(fabric_plan, args.out_dir)
            result = fabric_plan["summary"]
        elif args.command == "preview-san-repair":
            repair_preview = preview_san_repair(
                load_fabric_csv(args.sr), load_fabric_csv(args.boxes),
                fc_switches_per_fabric=args.fc_switches_per_fabric,
            )
            export_san_repair_preview(repair_preview, args.out_dir)
            result = repair_preview["summary"]
        elif args.command == "audit-san":
            san_report = audit_san(
                load_fabric_csv(args.sr), load_fabric_csv(args.boxes),
                fc_switches_per_fabric=args.fc_switches_per_fabric,
            )
            export_san_audit(san_report, args.out_dir)
            result = san_report
        elif args.command == "optimize-historical":
            catalog = json.loads(args.catalog.read_text(encoding="utf-8-sig"))
            config, source = convert_historical_applications(args.apps, catalog)
            if args.expect_applications is not None and source["application_count"] != args.expect_applications:
                raise ValueError(f"Expected {args.expect_applications} applications, got {source['application_count']}")
            plan = optimize(config)
            export_plan(plan, args.out_dir)
            comparison = {
                "scope": "compute-only planning, historical model assumptions, NOT game-verified",
                "baseline_servers": source["baseline_server_count"],
                "new_servers": plan.summary["servers"],
                "server_delta": (plan.summary["servers"] - source["baseline_server_count"])
                    if source["baseline_server_count"] is not None else None,
                "baseline_compute_racks": args.baseline_racks,
                "new_compute_racks": plan.summary["compute_racks"],
                "rack_delta": (plan.summary["compute_racks"] - args.baseline_racks)
                    if args.baseline_racks is not None else None,
                "compute_only_cost_delta": (
                    plan.summary["compute_total_cost"] - (
                        source["baseline_server_equipment_cost"] +
                        args.baseline_racks * (config["rack"]["rack_price"] + config["rack"]["leaf_pair_price"])
                    )
                    if args.baseline_racks is not None and source["baseline_server_equipment_cost"] is not None else None
                ),
                "game_saves_written": False,
            }
            (args.out_dir / "source_summary.json").write_text(json.dumps(source, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            (args.out_dir / "baseline_comparison.json").write_text(json.dumps(comparison, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            result = {"source": source, "plan": plan.summary, "comparison": comparison,
                      "output_files": ["summary.json", "applications.csv", "compute_racks.csv", "servers.csv", "source_summary.json", "baseline_comparison.json"]}
        elif args.command == "optimize":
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
    except (OSError, AtlasError, SaveHeaderError, GameLayoutError, FabricPlanError, ValueError) as exc:
        parser.exit(2, f"Error: {exc}\n")
    return 2

if __name__ == "__main__":
    raise SystemExit(main())
