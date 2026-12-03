"""Read-only minimum A/B SAN link repair preview.

This never edits the input CSV, a game save, or the game installation. An
aggregate FC port budget is NOT evidence that a specific FC switch or storage
box has a free, compatible physical connector.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Iterable, Mapping

from .fabric_planner import FabricPlanError, audit_san

ACTIONS_COLUMNS = [
    "box_id", "sr_number", "fabric_to_connect", "add_links", "before_A",
    "before_B", "proposed_A", "proposed_B", "fc_switch_port_assignment",
    "physical_port_verified", "game_applied",
]


def preview_san_repair(
    requests: Iterable[Mapping[str, object]],
    storage_boxes: Iterable[Mapping[str, object]],
    *,
    fc_switches_per_fabric: int = 46,
    fc_physical_ports: int = 16,
    isl_reserved_ports: int = 2,
    hba_capacity_tb: int = 32,
) -> dict:
    """Propose the smallest additions for >=1 link on each fabric per box.

    This is connectivity coverage only. It doesn't verify physical box ports,
    per-switch availability, FC zoning, or full-speed single-fabric failover.
    """
    reqs = [dict(row) for row in requests]
    boxes = [dict(row) for row in storage_boxes]
    options = {
        "fc_switches_per_fabric": fc_switches_per_fabric,
        "fc_physical_ports": fc_physical_ports,
        "isl_reserved_ports": isl_reserved_ports,
        "hba_capacity_tb": hba_capacity_tb,
    }
    before = audit_san(reqs, boxes, **options)
    unfixable = [
        error for error in before["capacity_errors"]
        if not error.startswith("Fabric ")
    ]
    if unfixable:
        raise FabricPlanError(
            "SAN source has non-connectivity capacity errors; A/B link planning "
            "cannot repair these: " + "; ".join(unfixable[:4])
        )

    issues = {
        row["box_id"]: row for row in before["redundancy_issues"]
    }
    actions: list[dict] = []
    proposed = []
    for box in boxes:
        changed = dict(box)
        bid = str(changed["box_id"]).strip()
        issue = issues.get(bid)
        if issue:
            a = int(changed["uplinks_fc_A"])
            b = int(changed["uplinks_fc_B"])
            add_a = issue["add_uplinks_A"]
            add_b = issue["add_uplinks_B"]
            changed["uplinks_fc_A"] = str(a + add_a)
            changed["uplinks_fc_B"] = str(b + add_b)
            for fabric, amount in (("A", add_a), ("B", add_b)):
                if amount:
                    actions.append({
                        "box_id": bid,
                        "sr_number": issue["sr_number"],
                        "fabric_to_connect": fabric,
                        "add_links": amount,
                        "before_A": a,
                        "before_B": b,
                        "proposed_A": a + add_a,
                        "proposed_B": b + add_b,
                        "fc_switch_port_assignment": "UNDETERMINED",
                        "physical_port_verified": "NO",
                        "game_applied": "NO",
                    })
        proposed.append(changed)

    after = audit_san(reqs, proposed, **options)
    planned_a = sum(row["add_links"] for row in actions if row["fabric_to_connect"] == "A")
    planned_b = sum(row["add_links"] for row in actions if row["fabric_to_connect"] == "B")
    if after["summary"]["fc_endpoints_A"] != before["summary"]["fc_endpoints_A"] + planned_a:
        raise AssertionError("Fabric A port accounting mismatch")
    if after["summary"]["fc_endpoints_B"] != before["summary"]["fc_endpoints_B"] + planned_b:
        raise AssertionError("Fabric B port accounting mismatch")
    if len(after["redundancy_issues"]) > 0:
        raise AssertionError("Proposed repair did not cover all storage boxes")
    feasible = not after["capacity_errors"] and not after["post_repair_errors"]
    return {
        "summary": {
            "status": "DRAFT ONLY - aggregate FC port model, not in-game validated",
            "requests": before["summary"]["sr_count"],
            "storage_boxes": before["summary"]["storage_box_count"],
            "boxes_missing_AB_before": before["summary"]["single_fabric_box_count"],
            "boxes_missing_AB_after_preview": after["summary"]["single_fabric_box_count"],
            "actions_count": len(actions),
            "extra_links_A": planned_a,
            "extra_links_B": planned_b,
            "fc_endpoints_before_A": before["summary"]["fc_endpoints_A"],
            "fc_endpoints_before_B": before["summary"]["fc_endpoints_B"],
            "fc_endpoints_after_A": after["summary"]["fc_endpoints_A"],
            "fc_endpoints_after_B": after["summary"]["fc_endpoints_B"],
            "fc_spare_ports_after_A": after["summary"]["fc_spare_ports_A"],
            "fc_spare_ports_after_B": after["summary"]["fc_spare_ports_B"],
            "aggregate_port_budget_sufficient": feasible,
            "specific_switch_port_assignment_verified": False,
            "physical_storage_box_ports_verified": False,
            "single_fabric_failover_capacity_verified": False,
            "changes_applied_in_game": False,
            "game_saves_written": False,
        },
        "actions": actions,
        "after_preview_capacity_errors": after["capacity_errors"],
        "after_preview_post_repair_errors": after["post_repair_errors"],
        "remaining_checks": [
            "Confirm each affected storage box has a free compatible FC connector",
            "Find physical FC switch and per-port availability; total fabric capacity is not sufficient proof",
            "Validate FC zoning, ISL topology, cabling, optics and the game's own SAN semantics",
            "Check service-request status and full-speed resilience after one fabric fails",
            "Use a separate backed-up in-game save for all manual installation tests",
        ],
    }


def export_san_repair_preview(report: dict, directory: str | Path) -> None:
    """Export only sanitized plan artifacts; never export original source rows."""
    out = Path(directory)
    out.mkdir(parents=True, exist_ok=True)
    (out / "san_repair_preview.json").write_text(
        json.dumps({key: value for key, value in report.items() if key != "actions"}, indent=2) + "\n",
        encoding="utf-8",
    )
    with (out / "san_repair_actions.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=ACTIONS_COLUMNS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(report["actions"])
