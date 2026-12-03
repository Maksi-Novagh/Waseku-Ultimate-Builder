"""Purely offline Ethernet and SAN fabric capacity planner.

These are *models* based on provisional game equipment assumptions, not a
verified in-game topology. They never touch Unity or game saves.
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, InvalidOperation
import csv
import json
from math import ceil
from pathlib import Path
from typing import Iterable, Mapping


class FabricPlanError(ValueError):
    """Rejected invalid source data or impossible modeled network capacity."""


def _int(value: object, field: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or value is None:
        raise FabricPlanError(f"{field} must be an integer")
    try:
        result = int(str(value).strip())
    except (ValueError, TypeError) as exc:
        raise FabricPlanError(f"{field} must be an integer") from exc
    if str(value).strip() != str(result) or result < minimum:
        raise FabricPlanError(f"{field} must be >= {minimum}")
    return result


def _dec(value: object, field: str) -> Decimal:
    try:
        result = Decimal(str(value).strip())
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise FabricPlanError(f"{field} must be a finite decimal") from exc
    if not result.is_finite() or result < 0:
        raise FabricPlanError(f"{field} must be a finite nonnegative decimal")
    return result


def load_fabric_csv(path: str | Path) -> list[dict[str, str]]:
    path = Path(path)
    if path.stat().st_size > 5_000_000:
        raise FabricPlanError("Input CSV larger than 5 MB")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    if len(rows) > 20_000:
        raise FabricPlanError("Too many input rows")
    return rows


def plan_ethernet(
    compute_racks: Iterable[Mapping[str, object]],
    *,
    max_downlinks_per_aggregation: int = 8,
    spine_count_per_fabric: int = 4,
    spine_ports: int = 32,
) -> dict:
    """A/B leaf -> aggregation -> spine topology with explicit port budgets.

    Physical switch specifications and prices come from provisional historical
    player research, not verified current game behavior. Each compute rack
    uses 2 leaf switches (one in each independent fabric).
    """
    fanout = _int(max_downlinks_per_aggregation, "max_downlinks_per_aggregation", minimum=1)
    if fanout > 16:
        raise FabricPlanError("Aggregation switch has only 16 assumed SFP downlink ports")
    spine_count = _int(spine_count_per_fabric, "spine_count_per_fabric", minimum=2)
    spine_capacity = _int(spine_ports, "spine_ports", minimum=1)
    source = list(compute_racks)
    if not source:
        raise FabricPlanError("Compute rack list is empty")
    seen_ids: set[str] = set()
    racks: list[dict] = []
    for i, row in enumerate(source, start=1):
        rid = str(row.get("id", "")).strip()
        if not rid or rid in seen_ids:
            raise FabricPlanError(f"Invalid or duplicate rack ID at row {i}")
        seen_ids.add(rid)
        num_servers = _int(row.get("server_count"), f"rack {rid} server_count")
        units = _int(row.get("used_u"), f"rack {rid} used_u")
        if num_servers > 15 or units > 45:
            raise FabricPlanError(f"Rack {rid} exceeds 15 server ports or 45 compute U")
        racks.append({"id": rid, "server_count": num_servers, "used_u": units})
    racks.sort(key=lambda r: r["id"])
    aggregation_per_fabric = ceil(len(racks) / fanout)
    links_needed_per_fabric = aggregation_per_fabric * 2
    if links_needed_per_fabric > spine_count * spine_capacity:
        raise FabricPlanError("Insufficient spine ports for two uplinks per aggregation switch")

    leaf_links: list[dict] = []
    spine_links: list[dict] = []
    switches: list[dict] = []
    for fabric in ("A", "B"):
        for n in range(spine_count):
            switches.append({
                "switch_id": f"SPINE-{fabric}-{n + 1:02d}",
                "fabric": fabric, "role": "spine", "ports": spine_capacity,
                "used_ports": 0,
            })
        spines = switches[-spine_count:]
        for a in range(aggregation_per_fabric):
            agg_id = f"AGG-{fabric}-{a + 1:03d}"
            group = racks[a * fanout:(a + 1) * fanout]
            switches.append({
                "switch_id": agg_id, "fabric": fabric, "role": "aggregation",
                "ports": 16, "used_ports": len(group),
            })
            for downlink, rack in enumerate(group, start=1):
                leaf = f"{rack['id']}-LEAF-{fabric}"
                leaf_links.append({
                    "fabric": fabric, "rack_id": rack["id"],
                    "leaf_switch": leaf,
                    "leaf_switch_u": 46 if fabric == "A" else 47,
                    "leaf_uplink_port": 16,
                    "aggregation_switch": agg_id,
                    "aggregation_downlink_port": downlink,
                    "nominal_link_gbps": 10,
                })
                switches.append({
                    "switch_id": leaf, "fabric": fabric, "role": "leaf",
                    "ports": 16, "used_ports": rack["server_count"] + 1,
                })
            selected: list[str] = []
            for uplink in (1, 2):
                candidates = [
                    s for s in spines
                    if s["switch_id"] not in selected and s["used_ports"] < spine_capacity
                ]
                if not candidates:
                    raise FabricPlanError(f"Cannot allocate distinct spines for {agg_id}")
                chosen = min(candidates, key=lambda s: (s["used_ports"], s["switch_id"]))
                chosen["used_ports"] += 1
                selected.append(chosen["switch_id"])
                spine_links.append({
                    "fabric": fabric, "aggregation_switch": agg_id,
                    "aggregation_qsfp_port": uplink,
                    "spine_switch": chosen["switch_id"],
                    "spine_qsfp_port": chosen["used_ports"],
                    "nominal_link_gbps": 40,
                })

    sfp_modules = len(leaf_links)
    qsfp_modules = 2 * len(spine_links)
    sfp_packs = ceil(sfp_modules / 5)
    qsfp_packs = ceil(qsfp_modules / 5)
    leaf_cost = len(leaf_links) * 250
    aggregation_cost = aggregation_per_fabric * 2 * 3500
    spine_cost = spine_count * 2 * 3800
    transceiver_cost = sfp_packs * 250 + qsfp_packs * 1500
    summary = {
        "status": "provisional Ethernet topology, unverified in-game",
        "compute_racks": len(racks),
        "fabrics": 2,
        "leaf_switches": len(leaf_links),
        "aggregation_switches": aggregation_per_fabric * 2,
        "aggregation_switches_per_fabric": aggregation_per_fabric,
        "spine_switches": spine_count * 2,
        "spine_switches_per_fabric": spine_count,
        "leaf_to_aggregation_links": len(leaf_links),
        "aggregation_to_spine_links": len(spine_links),
        "sfp10_modules": sfp_modules,
        "sfp10_packs_of_five": sfp_packs,
        "qsfp40_modules": qsfp_modules,
        "qsfp40_packs_of_five": qsfp_packs,
        "estimated_leaf_cost_already_counted_in_compute": leaf_cost,
        "estimated_non_leaf_network_equipment_cost": aggregation_cost + spine_cost + transceiver_cost,
        "modeled_max_spine_ports_used": max(
            (s["used_ports"] for s in switches if s["role"] == "spine"), default=0,
        ),
        "important_limitations": [
            "Switch prices, uplink models and copper/SFP compatibility are historical assumptions",
            "No routing, LACP, VLAN, physical cabling, power or latency validation",
            "Two distinct spines per aggregation does not guarantee full throughput after one spine loss",
            "Leaf switches are already included in the compute-rack optimizer subtotal",
            "This plan does not create switches or cables inside the game",
        ],
        "game_saves_written": False,
    }
    return {
        "summary": summary, "leaf_links": leaf_links, "spine_links": spine_links,
        "switches": switches,
    }


def audit_san(
    requests: Iterable[Mapping[str, object]],
    storage_boxes: Iterable[Mapping[str, object]],
    *,
    fc_switches_per_fabric: int = 46,
    fc_physical_ports: int = 16,
    isl_reserved_ports: int = 2,
    hba_capacity_tb: int = 32,
) -> dict:
    """Check nominal capacity, HBA sizing, FC budgets, and A/B coverage.

    At least one FC link per box per fabric does not ensure full bandwidth
    under a single-fabric failure.
    """
    switch_count = _int(fc_switches_per_fabric, "fc_switches_per_fabric", minimum=1)
    physical_ports = _int(fc_physical_ports, "fc_physical_ports", minimum=1)
    reserved_ports = _int(isl_reserved_ports, "isl_reserved_ports")
    if reserved_ports >= physical_ports:
        raise FabricPlanError("ISL reserve consumes all FC switch ports")
    usable = physical_ports - reserved_ports
    hba_capacity = _int(hba_capacity_tb, "hba_capacity_tb", minimum=1)
    sr: dict[str, dict] = {}
    boxes_by_sr = defaultdict(list)
    errors: list[str] = []
    single_fabric_boxes: list[dict] = []
    required_total = Decimal(0)
    assigned_total = Decimal(0)
    effective_total = Decimal(0)
    total_hba = 0
    for n, row in enumerate(requests, start=1):
        ident = str(row.get("sr_number", "")).strip()
        if not ident or ident in sr:
            raise FabricPlanError(f"Duplicate or missing SAN service request at row {n}")
        requested = _dec(row.get("required_tb"), f"SR {ident} required_tb")
        hba = _int(row.get("hba_cards_at_32tb_each"), f"SR {ident} HBA count")
        declared_boxes = _int(row.get("boxes"), f"SR {ident} box count")
        if requested <= 0 or declared_boxes <= 0:
            raise FabricPlanError(f"SR {ident}: required capacity and boxes must be positive")
        effective = _dec(
            row.get("effective_tb_at_full_speed", "0"), f"SR {ident} effective capacity",
        )
        if effective and effective < requested:
            errors.append(f"SR {ident}: historical effective capacity below requirement")
        if hba * hba_capacity < requested:
            errors.append(f"SR {ident}: nominal HBA capacity below requirement")
        required_total += requested
        total_hba += hba
        sr[ident] = {"required": requested, "declared_boxes": declared_boxes}
    if not sr:
        raise FabricPlanError("SAN service request list is empty")
    seen_boxes = set()
    box_ports = {"A": 0, "B": 0}
    for n, row in enumerate(storage_boxes, start=1):
        bid = str(row.get("box_id", "")).strip()
        source_sr = str(row.get("storage_sr", "")).strip()
        if not bid or bid in seen_boxes:
            raise FabricPlanError(f"Duplicate or missing box ID at row {n}")
        seen_boxes.add(bid)
        if source_sr not in sr:
            errors.append(f"Box {bid}: unknown SAN request {source_sr}")
            continue
        assigned = _dec(row.get("assigned_tb"), f"Box {bid} assigned_tb")
        nominal = _dec(row.get("nominal_effective_tb"), f"Box {bid} nominal_effective_tb")
        if assigned > nominal:
            errors.append(f"Box {bid}: assigned capacity exceeds nominal effective capacity")
        a = _int(row.get("uplinks_fc_A"), f"Box {bid} uplinks_fc_A")
        b = _int(row.get("uplinks_fc_B"), f"Box {bid} uplinks_fc_B")
        needed = _int(
            row.get("uplinks_32g_required_for_assigned_capacity", a + b),
            f"Box {bid} required FC ports",
        )
        if a + b < needed:
            errors.append(f"Box {bid}: connected FC uplink count is insufficient")
        if a == 0 or b == 0:
            single_fabric_boxes.append({
                "box_id": bid, "sr_number": source_sr,
                "add_uplinks_A": 1 if a == 0 else 0,
                "add_uplinks_B": 1 if b == 0 else 0,
            })
        box_ports["A"] += a
        box_ports["B"] += b
        assigned_total += assigned
        effective_total += nominal
        boxes_by_sr[source_sr].append(assigned)
    for ident, s in sr.items():
        assigned = sum(boxes_by_sr[ident], Decimal(0))
        if assigned < s["required"]:
            errors.append(f"SR {ident}: assigned storage below requested capacity")
        if len(boxes_by_sr[ident]) != s["declared_boxes"]:
            errors.append(f"SR {ident}: storage box count differs from declared plan")
    current_ports = {fabric: total_hba + ports for fabric, ports in box_ports.items()}
    added_ports = {
        fabric: sum(b[f"add_uplinks_{fabric}"] for b in single_fabric_boxes)
        for fabric in ("A", "B")
    }
    budget = usable * switch_count
    for fabric, count in current_ports.items():
        if count > budget:
            errors.append(f"Fabric {fabric}: endpoints {count} exceed port budget {budget}")
    remaining_after_repair = {
        fabric: budget - current_ports[fabric] - added_ports[fabric]
        for fabric in ("A", "B")
    }
    post_repair_errors = list(errors)
    if any(n < 0 for n in remaining_after_repair.values()):
        post_repair_errors.append(
            "No spare FC switch ports to add minimum missing A/B storage-box links",
        )
    summary = {
        "status": "historical SAN plan capacity audit; not validated in game",
        "sr_count": len(sr), "storage_box_count": len(seen_boxes),
        "required_tb": float(required_total),
        "assigned_tb": float(assigned_total),
        "nominal_effective_tb": float(effective_total),
        "hba_card_count": total_hba,
        "hba_assumed_capacity_tb_per_card": hba_capacity,
        "storage_box_ports_A": box_ports["A"],
        "storage_box_ports_B": box_ports["B"],
        "fc_endpoints_A": current_ports["A"],
        "fc_endpoints_B": current_ports["B"],
        "fc_switches_per_fabric": switch_count,
        "usable_fc_ports_per_switch": usable,
        "fc_endpoint_port_capacity_per_fabric": budget,
        "fc_spare_ports_A": budget - current_ports["A"],
        "fc_spare_ports_B": budget - current_ports["B"],
        "single_fabric_box_count": len(single_fabric_boxes),
        "minimum_additional_links_for_AB_coverage": added_ports,
        "fc_spare_ports_after_min_AB_repair": remaining_after_repair,
        "requirements_and_capacity_checks_ok": not errors,
        "AB_storage_box_coverage_ok": not single_fabric_boxes,
        "minimum_AB_repair_fits_port_budget": not post_repair_errors,
        "important_limitations": [
            "A/B connectivity is not equivalent to surviving a full fabric outage at full speed",
            "Model counts HBA per fabric and assumes 32 TB per HBA from the historical plan",
            "Does not validate ISL topology, zoning, SAN switch cabling or current game semantics",
            "Historical effective capacity per disk is an in-game modeled quantity, not verified physical raw capacity",
        ],
        "game_saves_written": False,
    }
    return {
        "summary": summary, "capacity_errors": errors,
        "redundancy_issues": single_fabric_boxes, "post_repair_errors": post_repair_errors,
    }


def export_network(plan: dict, directory: str | Path) -> None:
    out = Path(directory)
    out.mkdir(parents=True, exist_ok=True)
    (out / "network_summary.json").write_text(
        json.dumps(plan["summary"], indent=2) + "\n", encoding="utf-8",
    )
    for name, key in (
        ("leaf_to_aggregation.csv", "leaf_links"),
        ("aggregation_to_spine.csv", "spine_links"),
        ("network_switches.csv", "switches"),
    ):
        rows = plan[key]
        if not rows:
            continue
        with (out / name).open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(rows[0]), extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)


def export_san_audit(result: dict, directory: str | Path) -> None:
    out = Path(directory)
    out.mkdir(parents=True, exist_ok=True)
    (out / "san_audit.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8",
    )
    # Output includes only SAN box and SR IDs, never client names or IP addresses.
