"""Conservative physical rack placement preview for the Data Center game.

Uses the historic, locally supplied pad atlas and observed game-created rack
coordinates. Existing racks are NEVER reclassified or used for new placements;
unknown second-floor UIDs remain unknown. No game saves or DLLs are written.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
from typing import Iterable, Mapping

from .atlas import AtlasError, build_atlas, PROTECTED_NON_BUILD_ZONES


class PhysicalPlanError(ValueError):
    """Invalid placement request or insufficient free pads."""


PLACEMENT_FIELDS = [
    "rack_id", "rack_class", "family", "zone", "x", "y", "z",
    "pad_uid", "pad_uid_status", "requires_runtime_uid", "server_count",
    "used_u", "placement_state", "existing_rack_at_position", "verification",
]
EXISTING_FIELDS = ["zone", "x", "y", "z", "observed_pad_uid", "status"]
ATLAS_FIELDS = [
    "zone", "x", "y", "z", "pad_uid", "pad_uid_status", "installed",
    "assigned_rack_id", "rack_class", "occupancy_status",
]


def _int(value: object, field: str, *, minimum: int = 0) -> int:
    if value is None or isinstance(value, bool):
        raise PhysicalPlanError(f"Invalid integer for {field}")
    raw = str(value).strip()
    try:
        val = int(raw)
    except (ValueError, TypeError) as exc:
        raise PhysicalPlanError(f"Invalid integer for {field}") from exc
    if str(val) != raw or val < minimum:
        raise PhysicalPlanError(f"Out-of-range integer for {field}")
    return val


def _sort_key(pad: Mapping[str, object], aisle_keys: Mapping[tuple, tuple]) -> tuple:
    zone = str(pad["zone"])
    x, y, z = (round(float(pad[axis]), 2) for axis in ("x", "y", "z"))
    ref_zone = "hall" if zone in ("F1", "F2") else "dmz"
    sort = aisle_keys.get((ref_zone, x, z), (999999, 999999, 999999))
    return (*sort, x, z, y)


def _reference_aisles(reference: Iterable[Mapping[str, object]]) -> dict[tuple, tuple]:
    result: dict[tuple, tuple] = {}
    for row in reference:
        zone = str(row.get("zone", "")).lower()
        if zone not in ("hall", "dmz"):
            continue
        try:
            key = (zone, round(float(row["x"]), 2), round(float(row["z"]), 2))
            value = tuple(
                int(row.get(field, 0) or 0) for field in ("aisleId", "line", "slot")
            )
        except (ValueError, TypeError, KeyError) as exc:
            raise PhysicalPlanError("Bad reference aisle/line/slot metadata") from exc
        if key in result:
            raise PhysicalPlanError("Reference pad X/Z is not unique")
        result[key] = value
    return result


def _validate_compute(compute: Iterable[Mapping[str, object]]) -> list[dict]:
    rows = []
    seen: set[str] = set()
    for n, row in enumerate(compute, start=1):
        rid = str(row.get("id", "")).strip()
        family = str(row.get("family", "")).strip()
        if not rid or rid in seen:
            raise PhysicalPlanError(f"Duplicate/empty compute rack id at row {n}")
        if not family:
            raise PhysicalPlanError(f"Missing compute family at row {n}")
        seen.add(rid)
        count = _int(row.get("server_count"), f"row {n} server_count", minimum=1)
        used = _int(row.get("used_u"), f"row {n} used_u", minimum=1)
        reserve = _int(row.get("reserved_u_for_switches", 2), f"row {n} reserved_u")
        if count > 15 or used + reserve > 47:
            raise PhysicalPlanError(f"Compute rack {rid} exceeds nominal 47U / 15 server limit")
        rows.append({"rack_id": rid, "rack_class": "COMPUTE", "family": family,
                     "server_count": count, "used_u": used})
    if not rows:
        raise PhysicalPlanError("No compute racks supplied")
    return sorted(rows, key=lambda r: (r["family"], r["rack_id"]))


def _auxiliary_roles(san_racks: int, distribution_racks: int,
                     spine_racks: int, dmz_racks: int) -> list[dict]:
    specs = [
        ("SAN", "SAN-AUX", san_racks, "F1", "F2"),
        ("NETWORK_DISTRIBUTION", "NET-DIST", distribution_racks, "F1", "F2"),
        ("NETWORK_SPINE", "NET-SPINE", spine_racks, "F1", "F2"),
        ("NETWORK_DMZ", "NET-DMZ", dmz_racks, "DMZ", "DMZ"),
    ]
    items: list[dict] = []
    for cls, prefix, count, a, b in specs:
        for number in range(count):
            items.append({
                "rack_id": f"{prefix}-{number + 1:03d}",
                "rack_class": cls,
                "family": "",
                "server_count": "",
                "used_u": "",
                "zone": a if number % 2 == 0 else b,
            })
    return items


def plan_physical_layout(
    reference: Iterable[Mapping[str, object]],
    observed: Iterable[Mapping[str, object]],
    compute_racks: Iterable[Mapping[str, object]],
    *,
    san_racks: int = 12,
    distribution_racks: int = 4,
    spine_racks: int = 2,
    dmz_racks: int = 2,
) -> dict:
    """Prepare placement coordinates; reserve ALL existing rack slots.

    This is a conservative ADDITIONAL-rack plan, not an assertion that the
    existing racks can be repurposed for these roles. When built, additional
    planned racks + existing installed racks count as distinct physical racks.
    """
    for key, value in {
        "san_racks": san_racks, "distribution_racks": distribution_racks,
        "spine_racks": spine_racks, "dmz_racks": dmz_racks,
    }.items():
        _int(value, key)
    refs = list(reference)
    obs = list(observed)
    pads, atlas_summary = build_atlas(refs, obs)
    aisle_keys = _reference_aisles(refs)
    compute = _validate_compute(compute_racks)
    aux = _auxiliary_roles(san_racks, distribution_racks, spine_racks, dmz_racks)

    available = {
        zone: sorted(
            [p for p in pads if p["zone"] == zone and not p["installed"]],
            key=lambda p: _sort_key(p, aisle_keys),
        )
        for zone in ("F1", "F2", "DMZ")
    }
    required_aux = Counter(role["zone"] for role in aux)
    caps = {
        zone: len(available[zone]) - required_aux[zone]
        for zone in ("F1", "F2")
    }
    if any(v < 0 for v in caps.values()) or len(available["DMZ"]) < required_aux["DMZ"]:
        raise PhysicalPlanError("Not enough empty pads to reserve the requested auxiliary racks")
    if len(compute) > sum(caps.values()):
        raise PhysicalPlanError("Not enough remaining F1/F2 pads for compute racks")

    # Balance physical compute rows across floors without exceeding available
    # slots after reserving the auxiliary equipment. Alternate family order.
    f1_target = min(caps["F1"], (len(compute) + 1) // 2)
    f1_target = max(f1_target, len(compute) - caps["F2"])
    compute_roles = []
    f1_count = 0
    for n, role in enumerate(compute):
        proposed = "F1" if n % 2 == 0 else "F2"
        if proposed == "F1" and f1_count >= f1_target:
            proposed = "F2"
        elif proposed == "F2" and (n - f1_count) >= len(compute) - f1_target:
            proposed = "F1"
        f1_count += int(proposed == "F1")
        compute_roles.append({**role, "zone": proposed})
    roles = compute_roles + aux
    by_zone: dict[str, list[dict]] = defaultdict(list)
    ids = set()
    for role in roles:
        if role["rack_id"] in ids:
            raise PhysicalPlanError("Duplicate planned rack ID across compute and auxiliary roles")
        ids.add(role["rack_id"])
        if role["zone"] in PROTECTED_NON_BUILD_ZONES or role["zone"] not in available:
            raise PhysicalPlanError("DESIGNER_ROOM_OR_UNKNOWN_ZONE_PLACEMENT_REFUSED")
        by_zone[role["zone"]].append(role)
    for zone, roles_here in by_zone.items():
        if len(roles_here) > len(available[zone]):
            raise PhysicalPlanError(f"Not enough free {zone} pads: {len(roles_here)} required")

    occupied = {
        (str(p["zone"]), round(float(p["x"]), 2),
         round(float(p["y"]), 2), round(float(p["z"]), 2)): bool(p["installed"])
        for p in pads
    }
    used_coordinates: set[tuple] = set()
    placements = []
    index_by_xyz = {}
    for zone in ("F1", "F2", "DMZ"):
        for role, pad in zip(by_zone.get(zone, []), available[zone]):
            coords = (zone, round(float(pad["x"]), 2),
                      round(float(pad["y"]), 2), round(float(pad["z"]), 2))
            if occupied[coords] or coords in used_coordinates:
                raise AssertionError("Existing or duplicate pad would be overwritten")
            used_coordinates.add(coords)
            pad_uid = pad.get("uid")
            placements.append({
                "rack_id": role["rack_id"], "rack_class": role["rack_class"],
                "family": role["family"], "zone": zone,
                "x": pad["x"], "y": pad["y"], "z": pad["z"],
                "pad_uid": pad_uid if pad_uid is not None else "",
                "pad_uid_status": pad["uid_status"],
                "requires_runtime_uid": "YES" if pad_uid is None else "NO",
                "server_count": role["server_count"], "used_u": role["used_u"],
                "placement_state": "PROPOSED_ONLY",
                "existing_rack_at_position": "NO",
                "verification": "NOT_TESTED_IN_GAME",
            })
            index_by_xyz[coords] = (role["rack_id"], role["rack_class"])

    existing = []
    all_pads = []
    for pad in pads:
        zone = pad["zone"]
        coords = (zone, round(float(pad["x"]), 2),
                  round(float(pad["y"]), 2), round(float(pad["z"]), 2))
        installed = bool(pad["installed"])
        rack_id, rack_class = index_by_xyz.get(coords, ("", ""))
        status = "DESIGNER_ROOM_PROTECTED" if zone in PROTECTED_NON_BUILD_ZONES else (
            "EXISTING_RESERVED" if installed else (
                "NEW_RACK_PROPOSED" if rack_id else "FREE_UNALLOCATED"
            )
        )
        all_pads.append({
            "zone": zone, "x": pad["x"], "y": pad["y"], "z": pad["z"],
            "pad_uid": pad["uid"] if pad.get("uid") is not None else "",
            "pad_uid_status": pad["uid_status"],
            "installed": "YES" if installed else "NO",
            "assigned_rack_id": rack_id, "rack_class": rack_class,
            "occupancy_status": status,
        })
        if installed:
            existing.append({
                "zone": zone, "x": pad["x"], "y": pad["y"], "z": pad["z"],
                "observed_pad_uid": pad["uid"], "status": "PRESERVE_UNTOUCHED",
            })
    if len(used_coordinates) != len(roles):
        raise AssertionError("Not all requested roles were assigned")
    if len(existing) != len(obs):
        raise AssertionError("Observed rack count did not survive planning")

    zone_plans = Counter(p["zone"] for p in placements)
    zone_existing = Counter(p["zone"] for p in existing)
    summary = {
        "status": "OFFLINE PHYSICAL PROJECTION, not a game construction plan",
        "rack_role_counts": dict(sorted(Counter(r["rack_class"] for r in roles).items())),
        "reference_pads": len(pads),
        "candidate_first_floor": sum(p["zone"] == "F1" for p in pads),
        "candidate_second_floor": sum(p["zone"] == "F2" for p in pads),
        "candidate_dmz": sum(p["zone"] == "DMZ" for p in pads),
        "designer_room_reference_points_protected": sum(p["zone"] in PROTECTED_NON_BUILD_ZONES for p in pads),
        "designer_room_placement_count": 0,
        "planned_new_racks": len(placements),
        "observed_existing_racks_reserved": len(existing),
        "physical_rack_count_if_all_new_added": len(placements) + len(existing),
        "planned_by_zone": dict(sorted(zone_plans.items())),
        "existing_by_zone": dict(sorted(zone_existing.items())),
        "known_pad_uid_in_new_placements": sum(p["requires_runtime_uid"] == "NO" for p in placements),
        "unknown_pad_uid_in_new_placements": sum(p["requires_runtime_uid"] == "YES" for p in placements),
        "unobserved_second_floor_pad_uids": atlas_summary["f2_projected_uid_unknown_count"],
        "existing_racks_repurposed": 0,
        "source_snapshot_may_be_stale": True,
        "no_game_saves_written": True,
        "cautions": [
            "Existing 32 racks are NOT counted as functional planned roles; treating them as reusable requires separate equipment reconciliation",
            "450 new roles + 32 existing reserved = 482 physical rack objects if all planned racks are actually placed",
            "F2 projected pads require their real game UID and in-game placement validation before building",
            "Mount point UID data are local and historically extracted; do not redistribute without permission",
            "Historical OTHER is the Designer Room accessed from the engineer computer: protected and excluded from datacenter rack placement",
            "Physical cable reach, aisle clearance, topology, price and in-game validity remain unverified",
        ],
    }
    return {"summary": summary, "placements": placements,
            "existing": existing, "all_pads": all_pads}


def export_physical_layout(result: dict, directory: str | Path) -> None:
    """Exports review-only CSV/JSON in the user-designated private folder."""
    target = Path(directory)
    target.mkdir(parents=True, exist_ok=True)
    (target / "physical_summary.json").write_text(
        json.dumps(result["summary"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    for filename, rows, columns in (
        ("new_rack_placements.csv", result["placements"], PLACEMENT_FIELDS),
        ("existing_racks_reserved.csv", result["existing"], EXISTING_FIELDS),
        ("physical_atlas.csv", result["all_pads"], ATLAS_FIELDS),
    ):
        with (target / filename).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
