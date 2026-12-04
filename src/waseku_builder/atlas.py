"""Validated, offline mounting-pad atlas and role planner.

Never writes game saves, runs NRBF objects, or calls Unity.
F2 coordinates are a projection; unknown F2 pad UIDs remain None.
"""
from __future__ import annotations

import csv
import math
from collections import Counter
from pathlib import Path
from typing import Iterable, Mapping

ELEVATION = 5.0
EPSILON = 0.02
ZONES = {"hall": "F1", "dmz": "DMZ", "other": "OTHER"}
# Historical OTHER is the separate Designer Room (via engineer PC).
# Never include it in normal datacenter rack-role assignment.
PROTECTED_NON_BUILD_ZONES = frozenset({"OTHER"})

ROLE_ZONES = {
    "f1": "F1", "f2": "F2", "dmz": "DMZ",
    "étage 1": "F1", "etage 1": "F1",
    "étage 2": "F2", "etage 2": "F2",
}
FIELDS = [
    "zone", "x", "y", "z", "uid", "uid_status", "installed",
    "planned_rack_id", "role", "assigned", "source",
]


class AtlasError(ValueError):
    """Invalid or inconsistent input data."""


def load_csv(path: str | Path) -> list[dict[str, str]]:
    with Path(path).open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_csv(path: str | Path, rows: list[dict], columns: list[str] | None = None) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns or FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _number(value: object, field: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise AtlasError(f"Invalid coordinate {field}: {value!r}") from exc
    if not math.isfinite(number):
        raise AtlasError(f"Non-finite coordinate {field}: {value!r}")
    return number


def _uid(value: object, required: bool = True) -> int | None:
    if value is None or str(value).strip() == "":
        if required:
            raise AtlasError("Missing pad UID in input")
        return None
    try:
        return int(str(value).strip())
    except ValueError as exc:
        raise AtlasError(f"Invalid UID {value!r}") from exc


def _point(row: Mapping[str, object], *, zone: bool = False) -> dict:
    point = {
        axis: _number(row.get(axis), axis) for axis in ("x", "y", "z")
    }
    point["uid"] = _uid(row.get("uid"))
    if zone:
        raw = str(row.get("zone", "")).strip().lower()
        if raw not in ZONES:
            raise AtlasError(f"Unknown zone {raw!r}, expected hall/dmz/other")
        point["zone"] = raw
    return point


def _xyz(p: Mapping[str, object]) -> tuple[float, float, float]:
    return tuple(round(float(p[axis]), 2) for axis in ("x", "y", "z"))


def _xz(p: Mapping[str, object]) -> tuple[float, float]:
    return round(float(p["x"]), 2), round(float(p["z"]), 2)


def _ensure_unique(points: list[dict], what: str) -> None:
    for key in ("uid",):
        values = [p[key] for p in points]
        if len(values) != len(set(values)):
            raise AtlasError(f"Duplicate {key} among {what}")
    positions = [_xyz(p) for p in points]
    if len(positions) != len(set(positions)):
        raise AtlasError(f"Duplicate XYZ among {what}")


def build_atlas(
    reference: Iterable[Mapping[str, object]],
    observed: Iterable[Mapping[str, object]] = (),
    *,
    elevation: float = ELEVATION,
) -> tuple[list[dict], dict]:
    """Build F1/F2/DMZ/OTHER candidates from authorized reference CSV data.

    'reference' must contain zone, uid, x, y, z. For each 'hall'
    reference coordinate, F2 is projected at Y+elevation, never with
    a guessed UID. 'observed' contains racks recorded in a real save.
    """
    refs = [_point(r, zone=True) for r in reference]
    obs = [_point(r) for r in observed]
    if not refs:
        raise AtlasError("Reference CSV is empty")
    if not math.isfinite(elevation) or elevation <= 0:
        raise AtlasError("Elevation must be a positive finite number")
    _ensure_unique(refs, "reference pads")
    _ensure_unique(obs, "observed racks")

    by_ref_position = {_xyz(r): r for r in refs}
    by_ref_uid = {r["uid"]: r for r in refs}
    hall = [p for p in refs if p["zone"] == "hall"]
    by_hall_xz = {_xz(p): p for p in hall}
    if len(by_hall_xz) != len(hall):
        raise AtlasError("F1 hall pads must have distinct X/Z coordinates")
    by_observed_position = {_xyz(o): o for o in obs}
    classified = Counter()

    for item in obs:
        pos = _xyz(item)
        original = by_ref_position.get(pos)
        if original is not None:
            if original["uid"] != item["uid"]:
                raise AtlasError(f"Observed UID does not match reference at {pos}")
            classified[ZONES[original["zone"]]] += 1
            continue
        base = by_hall_xz.get(_xz(item))
        if base is None or abs(float(item["y"]) - (base["y"] + elevation)) > EPSILON:
            raise AtlasError(f"Observed rack is outside known F1/F2/DMZ positions: {pos}")
        if item["uid"] in by_ref_uid:
            raise AtlasError("An F2 UID collided with a historic pad UID")
        classified["F2"] += 1

    rows: list[dict] = []
    for pad in refs:
        pos = _xyz(pad)
        found = by_observed_position.get(pos)
        rows.append({
            "zone": ZONES[pad["zone"]],
            "x": pad["x"], "y": pad["y"], "z": pad["z"],
            "uid": pad["uid"], "uid_status": "KNOWN_REFERENCE",
            "installed": bool(found), "planned_rack_id": "",
            "role": "", "assigned": False, "source": "historic reference",
        })
        if pad["zone"] != "hall":
            continue
        future = {
            "x": pad["x"], "y": pad["y"] + elevation, "z": pad["z"],
        }
        seen = by_observed_position.get(_xyz(future))
        rows.append({
            "zone": "F2",
            "x": future["x"], "y": future["y"], "z": future["z"],
            "uid": seen["uid"] if seen is not None else None,
            "uid_status": "OBSERVED_SAVE" if seen is not None else "PROJECTED_UID_UNKNOWN",
            "installed": bool(seen), "planned_rack_id": "",
            "role": "", "assigned": False,
            "source": "F1 X/Z projected + elevation; game pad ID not inferred",
        })

    positions = [_xyz(r) for r in rows]
    if len(positions) != len(set(positions)):
        raise AtlasError("Projected atlas contains duplicate XYZ coordinates")
    summary = {
        "reference": dict(Counter(ZONES[r["zone"]] for r in refs)),
        "total_candidates": len(rows),
        "observed": dict(classified),
        "f2_confirmed_uid_count": classified["F2"],
        "f2_projected_uid_unknown_count": len(hall) - classified["F2"],
        "writes_game_saves": False,
    }
    return rows, summary


def assign_roles(atlas: list[dict], roles: Iterable[Mapping[str, object]]) -> list[dict]:
    """Prefer racks already installed and never overwrite their real equipment.

    Works with either zone=F1/F2/DMZ or zone_proposee=Étage 1/Étage 2/DMZ.
    Only marks a *proposed* role in the CSV, not in the game.
    """
    result = [dict(row) for row in atlas]
    grouped: dict[str, list[dict]] = {"F1": [], "F2": [], "DMZ": []}
    seen_ids: set[str] = set()
    for role in roles:
        raw_zone = str(role.get("zone", role.get("zone_proposee", ""))).strip()
        if raw_zone.lower() in ("other", "designer room", "designer_room", "designer-room"):
            raise AtlasError("DESIGNER_ROOM_PROTECTED_NO_PLACEMENT")
        zone = ROLE_ZONES.get(raw_zone.lower())
        if zone is None:
            raise AtlasError(f"Unknown planned zone: {raw_zone!r}")
        rid = str(role.get("rack_id", "")).strip()
        if not rid or rid in seen_ids:
            raise AtlasError(f"Duplicate or empty planned rack ID {rid!r}")
        seen_ids.add(rid)
        grouped[zone].append({"id": rid, "role": str(role.get("role", role.get("usage", "")))})
    for zone, plans in grouped.items():
        pads = sorted(
            (r for r in result if r["zone"] == zone),
            key=lambda r: (not r["installed"], r["x"], r["z"]),
        )
        if len(plans) > len(pads):
            raise AtlasError(f"Not enough candidate pads in {zone}: {len(plans)} > {len(pads)}")
        for plan, pad in zip(plans, pads):
            pad["planned_rack_id"] = plan["id"]
            pad["role"] = plan["role"]
            pad["assigned"] = True
    return result
