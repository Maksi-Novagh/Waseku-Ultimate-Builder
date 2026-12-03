"""Read-only deployment sequencing for projected Waseku rack placements.

This produces a proposed order and explicit blocking gates. It does NOT
execute in-game operations, infer missing UIDs, or change any save or CSV.
"""
from __future__ import annotations

import csv
import json
import math
from collections import Counter
from pathlib import Path
from typing import Iterable, Mapping


class BuildSequenceError(ValueError):
    """Invalid, contradictory or unsafe physical-placement input."""


PHASE_ORDER = {
    "01_PILOT_CANDIDATE": 1,
    "02_BACKBONE_SPINE": 2,
    "03_BACKBONE_DISTRIBUTION": 3,
    "04_DMZ_EDGE": 4,
    "05_SAN_STORAGE": 5,
    "06_COMPUTE_F1": 6,
    "07_COMPUTE_F2": 7,
}
ROLE_PHASE = {
    "NETWORK_SPINE": "02_BACKBONE_SPINE",
    "NETWORK_DISTRIBUTION": "03_BACKBONE_DISTRIBUTION",
    "NETWORK_DMZ": "04_DMZ_EDGE",
    "SAN": "05_SAN_STORAGE",
}
ORDER_FIELDS = [
    "sequence", "phase", "rack_id", "rack_class", "family", "zone",
    "x", "y", "z", "pad_uid", "pad_uid_status", "requires_runtime_uid",
    "server_count", "used_u", "in_game_pad_verified", "cable_route_verified",
    "backup_verified", "game_native_build_method_verified", "approved_for_build",
    "blocking_reasons", "placement_state",
]
GATE_FIELDS = ["gate_id", "description", "status", "required_before"]
BLOCKED_FIELDS = ["rack_id", "zone", "x", "y", "z", "reason", "phase"]


def _position(row: Mapping[str, object]) -> tuple[str, float, float, float]:
    zone = str(row.get("zone", "")).strip().upper()
    if zone not in ("F1", "F2", "DMZ"):
        raise BuildSequenceError(f"Invalid placement zone: {zone!r}")
    values = []
    for ax in ("x", "y", "z"):
        try:
            val = float(row.get(ax))
        except (ValueError, TypeError) as exc:
            raise BuildSequenceError(f"Missing or invalid {ax}") from exc
        if not math.isfinite(val):
            raise BuildSequenceError(f"Non-finite {ax}")
        values.append(round(val, 2))
    return (zone, *values)


def _number(value: object, key: str, minimum: int, maximum: int) -> int:
    if value is None or isinstance(value, bool):
        raise BuildSequenceError(f"Invalid {key}")
    try:
        number = int(str(value).strip())
    except (ValueError, TypeError) as exc:
        raise BuildSequenceError(f"Invalid {key}") from exc
    if str(number) != str(value).strip() or number < minimum or number > maximum:
        raise BuildSequenceError(f"Invalid {key}")
    return number


def _phase(item: Mapping[str, object]) -> str:
    role = str(item["rack_class"])
    if role == "COMPUTE":
        if item["zone"] == "DMZ":
            raise BuildSequenceError("Compute rack in DMZ is not a supported role")
        return "06_COMPUTE_F1" if item["zone"] == "F1" else "07_COMPUTE_F2"
    if role not in ROLE_PHASE:
        raise BuildSequenceError(f"Unsupported rack role {role!r}")
    if role == "NETWORK_DMZ" and item["zone"] != "DMZ":
        raise BuildSequenceError("A DMZ edge rack must be placed in DMZ")
    if role != "NETWORK_DMZ" and item["zone"] == "DMZ":
        raise BuildSequenceError("Only NETWORK_DMZ role may use DMZ in this plan")
    return ROLE_PHASE[role]


def plan_build_sequence(
    proposed: Iterable[Mapping[str, object]],
    existing: Iterable[Mapping[str, object]],
) -> dict:
    """Sort proposed *new* racks into gated phases; existing racks stay reserved.

    This is a conservative planning aid. A known UID is evidence of a past
    reference mapping, NOT proof of a currently free pad or a safe placement.
    """
    existing_rows = list(existing)
    preserved = set()
    for row in existing_rows:
        position = _position(row)
        if position in preserved:
            raise BuildSequenceError("Duplicate existing rack position")
        if str(row.get("status", "")).strip() != "PRESERVE_UNTOUCHED":
            raise BuildSequenceError("Existing rack must be marked PRESERVE_UNTOUCHED")
        _number(row.get("observed_pad_uid"), "observed_pad_uid", -2147483648, 2147483647)
        preserved.add(position)
    if not existing_rows:
        raise BuildSequenceError("Existing rack snapshot must not be empty")

    items = []
    ids = set()
    positions = set()
    known_uids = set()
    for row in proposed:
        rack_id = str(row.get("rack_id", "")).strip()
        if not rack_id or rack_id in ids:
            raise BuildSequenceError(f"Duplicate/missing proposed rack_id {rack_id!r}")
        ids.add(rack_id)
        position = _position(row)
        if position in preserved:
            raise BuildSequenceError(f"Placement {rack_id} would overwrite an existing rack")
        if position in positions:
            raise BuildSequenceError("Duplicate proposed placement position")
        positions.add(position)
        if str(row.get("placement_state", "")).strip() != "PROPOSED_ONLY":
            raise BuildSequenceError("Only PROPOSED_ONLY placements are acceptable")
        if str(row.get("existing_rack_at_position", "")).strip().upper() != "NO":
            raise BuildSequenceError("Proposed placement must declare NO existing rack")
        if str(row.get("verification", "")).strip() != "NOT_TESTED_IN_GAME":
            raise BuildSequenceError("Do not assert in-game verification through this planner")

        uid = str(row.get("pad_uid", "")).strip()
        flag = str(row.get("requires_runtime_uid", "")).strip().upper()
        if flag not in ("YES", "NO"):
            raise BuildSequenceError("Missing/invalid requires_runtime_uid flag")
        if (flag == "YES") != (uid == ""):
            raise BuildSequenceError("UID evidence and requires_runtime_uid contradict each other")
        if uid:
            n = _number(uid, "pad_uid", -2147483648, 2147483647)
            if n in known_uids:
                raise BuildSequenceError("Duplicate known pad UID")
            known_uids.add(n)
        elif str(row.get("pad_uid_status", "")) != "PROJECTED_UID_UNKNOWN":
            raise BuildSequenceError("Unknown UID must be clearly labelled PROJECTED_UID_UNKNOWN")

        role = str(row.get("rack_class", "")).strip()
        if role == "COMPUTE":
            _number(row.get("server_count"), "server_count", 1, 15)
            _number(row.get("used_u"), "used_u", 1, 45)
        item = dict(row)
        item["zone"] = position[0]
        item["rack_class"] = role
        item["rack_id"] = rack_id
        item["phase"] = _phase(item)
        items.append(item)
    if not items:
        raise BuildSequenceError("No planned new racks")
    # A pilot candidate is only an entry in a checklist; never authorized for building.
    eligible_pilot = sorted((
        item for item in items if item["phase"] == "06_COMPUTE_F1"
        and item["requires_runtime_uid"] == "NO"
    ), key=lambda item: (item["rack_id"], float(item["x"]), float(item["z"])))
    pilot_id = eligible_pilot[0]["rack_id"] if eligible_pilot else None
    if pilot_id:
        for item in items:
            if item["rack_id"] == pilot_id:
                item["phase"] = "01_PILOT_CANDIDATE"
                break
    items.sort(key=lambda i: (PHASE_ORDER[i["phase"]], i["zone"],
                              str(i.get("family", "")), i["rack_id"]))

    sequence = []
    unknown = []
    for i, item in enumerate(items, start=1):
        reasons = ["BACKUP_NOT_VERIFIED", "LIVE_PAD_NOT_VERIFIED",
                   "GAME_NATIVE_PLACEMENT_NOT_VERIFIED", "CABLE_ROUTE_NOT_VERIFIED"]
        if str(item["requires_runtime_uid"]).upper() == "YES":
            reasons.append("PAD_UID_MISSING")
            unknown.append({"rack_id": item["rack_id"], "zone": item["zone"],
                            "x": item["x"], "y": item["y"], "z": item["z"],
                            "reason": "PAD_UID_MISSING", "phase": item["phase"]})
        sequence.append({
            **{name: item.get(name, "") for name in ORDER_FIELDS},
            "sequence": i, "phase": item["phase"],
            "in_game_pad_verified": "NO", "cable_route_verified": "NO",
            "backup_verified": "NO", "game_native_build_method_verified": "NO",
            "approved_for_build": "NO", "blocking_reasons": ";".join(reasons),
            "placement_state": "PROPOSED_ONLY",
        })
    checks = [
        ("G01", "Back up the active game-created save and metadata outside Steam sync", "ALL"),
        ("G02", "Inspect and inventory all existing racks (do not assume 0 servers means empty)", "ALL"),
        ("G03", "Verify live pad availability and historic UIDs against the current game", "ALL"),
        ("G04", "Validate compatible game-native placement API and one-rack save/reload", "PILOT"),
        ("G05", "Confirm rack/power/SFP and exact placement costs in game beta", "ALL"),
        ("G06", "Verify reach, switches, ports, cabling and routing", "NETWORK_COMPUTE"),
        ("G07", "Verify SAN FC zoning, ISLs, hardware ports and A/B connectivity", "SAN"),
        ("G08", "Collect genuine second-floor pad UIDs without inventing them", "F2"),
        ("G09", "Validate service-request completion and failure behavior in-game", "ACCEPTANCE"),
    ]
    gates = [{"gate_id": c, "description": desc, "status": "NOT_VERIFIED",
              "required_before": stage} for c, desc, stage in checks]
    phases = Counter(row["phase"] for row in sequence)
    summary = {
        "status": "UNEXECUTABLE OFFLINE BUILD ORDER / ALL GATES PENDING",
        "new_rack_roles": len(sequence),
        "existing_racks_reserved": len(preserved),
        "physical_total_if_all_new_added": len(sequence) + len(preserved),
        "phase_counts": {phase: phases.get(phase, 0) for phase in PHASE_ORDER},
        "uid_historically_known": len(sequence) - len(unknown),
        "uid_missing": len(unknown),
        "uid_missing_by_zone": dict(sorted(Counter(u["zone"] for u in unknown).items())),
        "pilot_candidate_rack_id": pilot_id,
        "racks_approved_for_placement": 0,
        "all_global_gates_verified": False,
        "no_game_saves_written": True,
        "inputs_unchanged": True,
        "limitations": [
            "No rack has been authorized, constructed or connected inside Data Center",
            "Known historic pad UID is not proof of currently free in-game mount",
            "F2 projected pad UIDs are unknown and must not be derived from coordinates",
            "Proposed order ignores current game unlocks, actual cabling reach and equipment fit",
            "32 observed existing racks remain reserved and require manual inventory",
            "MelonLoader IL2CPP metadata 108 compatibility remains unresolved",
        ],
    }
    return {"summary": summary, "sequence": sequence,
            "missing_uid": unknown, "gates": gates}


def export_build_sequence(result: dict, directory: str | Path) -> None:
    target = Path(directory)
    target.mkdir(parents=True, exist_ok=True)
    (target / "build_sequence_summary.json").write_text(
        json.dumps(result["summary"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    for name, rows, columns in (
        ("construction_order.csv", result["sequence"], ORDER_FIELDS),
        ("missing_pad_uids.csv", result["missing_uid"], BLOCKED_FIELDS),
        ("preflight_gates.csv", result["gates"], GATE_FIELDS),
    ):
        with (target / name).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
