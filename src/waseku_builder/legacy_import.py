"""Convert a player's locally stored historical 114-application CSV to optimizer input.

Does not publish inputs, deserialize saves, or interact with the game.
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import csv
from typing import Mapping

from .offline_optimizer import PlanError, from_config

REQUIRED_FIELDS = frozenset({"client_id", "app_index", "category", "target_iops", "ip_limit_safe", "min_servers_due_SR_or_SAN"})
MAX_CSV_BYTES = 4_000_000
MAX_APPLICATIONS = 10_000


def _int(value: object, field: str, *, allow_zero: bool = True) -> int:
    if value is None or str(value).strip() == "":
        raise PlanError(f"Missing {field}")
    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise PlanError(f"Invalid integer in {field}") from exc
    if str(value).strip() != str(parsed) or parsed < (0 if allow_zero else 1):
        raise PlanError(f"Invalid nonnegative integer in {field}")
    return parsed


def convert_historical_applications(csv_path: str | Path, catalog: Mapping) -> tuple[dict, dict]:
    """Return an optimizer-ready private config and redacted source aggregates.

    This importer intentionally discards client names, subnets and VLANs.
    App identity is stable within a save as C<client_id>-A<app_index>.
    """
    path = Path(csv_path)
    if path.stat().st_size > MAX_CSV_BYTES:
        raise PlanError("CSV exceeds the 4 MB local import limit")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not REQUIRED_FIELDS.issubset(reader.fieldnames):
            missing = REQUIRED_FIELDS.difference(reader.fieldnames or [])
            raise PlanError("Historical CSV lacks required columns: " + ", ".join(sorted(missing)))
        apps = []
        ids = set()
        client_ids = set()
        families = Counter()
        baseline_servers = 0
        baseline_cost = 0
        baseline_complete = True
        for number, row in enumerate(reader, start=2):
            if number > MAX_APPLICATIONS + 1:
                raise PlanError("Too many application records")
            c = _int(row.get("client_id"), f"row {number} client_id")
            ix = _int(row.get("app_index"), f"row {number} app_index")
            app_id = f"C{c:02d}-A{ix}"
            if app_id in ids:
                raise PlanError(f"Duplicate client/app identity: {app_id}")
            ids.add(app_id)
            client_ids.add(c)
            family = str(row.get("category", "")).strip()
            if not family:
                raise PlanError(f"Missing category on row {number}")
            target = _int(row.get("target_iops"), f"row {number} target_iops", allow_zero=False)
            max_servers = _int(row.get("ip_limit_safe"), f"row {number} ip_limit_safe", allow_zero=False)
            min_servers = _int(row.get("min_servers_due_SR_or_SAN"), f"row {number} min_servers_due_SR_or_SAN")
            if min_servers > max_servers:
                raise PlanError(f"App {app_id} requires more servers than IP capacity")
            apps.append({"id": app_id, "family": family, "target_iops": target,
                         "max_servers": max_servers, "min_servers": min_servers})
            families[family] += 1
            if row.get("total_servers") not in (None, "") and row.get("equipment_cost") not in (None, ""):
                baseline_servers += _int(row["total_servers"], f"row {number} total_servers")
                baseline_cost += _int(row["equipment_cost"], f"row {number} equipment_cost")
            else:
                baseline_complete = False
    if not apps:
        raise PlanError("CSV contains no applications")
    if not isinstance(catalog, Mapping) or "rack" not in catalog or "models" not in catalog:
        raise PlanError("Catalog must contain rack and models sections")
    config = {"rack": catalog["rack"], "models": catalog["models"], "applications": apps}
    # Validate exactly the same configuration that the optimizer will use.
    from_config(config)
    summary = {
        "application_count": len(apps),
        "client_count": len(client_ids),
        "iops_required": sum(app["target_iops"] for app in apps),
        "sum_min_server_constraints": sum(app["min_servers"] for app in apps),
        "families": dict(sorted(families.items())),
        "baseline_available": baseline_complete,
        "baseline_server_count": baseline_servers if baseline_complete else None,
        "baseline_server_equipment_cost": baseline_cost if baseline_complete else None,
        "privacy": "client names / subnets / VLANs not exported",
        "input_files_modified": False,
        "game_saves_written": False,
    }
    return config, summary
