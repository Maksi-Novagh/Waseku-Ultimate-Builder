"""Read-only rack snapshot diff for local Data Center save files.

Interpret changes as game behavior ONLY when the player confirms both input
files were saved by the game. This cannot prove their provenance. Never invokes
.NET BinaryFormatter, writes binary saves or exports personal account details.
"""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
from pathlib import Path
import csv
import json
import math
from typing import Any

from .nrbf_readonly import Parser, ParseError


class SaveCompareError(ValueError):
    """Invalid save data or inconsistent rack records."""


RACK_FIELDS = ["uid", "zone", "x", "y", "z"]
MOVE_FIELDS = [
    "uid", "before_zone", "before_x", "before_y", "before_z",
    "after_zone", "after_x", "after_y", "after_z",
]
NETWORK_TYPES = (
    "servers", "switches", "routers", "firewalls", "patchPanels",
    "cables", "sfpModules", "lacpGroups", "storageBoxes",
    "storageSwitches", "storageDisks", "hbaCards", "sanTrunks",
)


def _position(entry: Any) -> tuple[float, float, float]:
    if not isinstance(entry, dict):
        raise SaveCompareError("Rack has no position object")
    numbers = []
    for axis in ("x", "y", "z"):
        val = entry.get(axis)
        if isinstance(val, bool):
            raise SaveCompareError("Boolean rack coordinate")
        try:
            number = float(val)
        except (ValueError, TypeError) as exc:
            raise SaveCompareError(f"Invalid coordinate {axis}") from exc
        if not math.isfinite(number):
            raise SaveCompareError(f"Non-finite coordinate {axis}")
        numbers.append(round(number, 3))
    return tuple(numbers)


def _zone(x: float, y: float, z: float) -> str:
    # Based on observed beta 1.1.99 save coordinates, not a Unity scene query.
    if abs(y - 6) <= 0.1:
        return "F2"
    if abs(y - 1) <= 0.1:
        return "DMZ" if x > 20 else "F1"
    raise SaveCompareError(f"Unknown floor near Y={y}; update zone detection before comparing")


def _list_items(container: Any, label: str) -> list:
    if not isinstance(container, dict):
        raise SaveCompareError(f"Unexpected {label} structure")
    size = container.get("_size")
    items = container.get("_items")
    if isinstance(size, bool) or not isinstance(size, int) or size < 0 or size > 1_000_000:
        raise SaveCompareError(f"Invalid {label} count")
    if not isinstance(items, list) or size > len(items):
        raise SaveCompareError(f"Invalid {label} storage")
    return items[:size]


def inspect_save_racks(path: str | Path) -> dict:
    """Extract only UID, XYZ, inferred zone, counts and SHA256 from an NRBF save."""
    source = Path(path)
    try:
        parser = Parser(source).parse()
        root = parser.resolve({"$ref": parser.header["rootId"]})
    except (OSError, ParseError, UnicodeError, RecursionError, OverflowError,
            TypeError, KeyError, ValueError) as exc:
        raise SaveCompareError("Cannot parse supported Data Center NRBF save") from exc

    if not isinstance(root, dict) or "rackMountObjectData" not in root or "networkData" not in root:
        raise SaveCompareError("Missing expected rack/network sections")
    entries = _list_items(root["rackMountObjectData"], "rackMountObjectData")
    network = root["networkData"]
    if not isinstance(network, dict):
        raise SaveCompareError("Invalid network section")

    racks: dict[int, dict] = {}
    coords: set[tuple] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            raise SaveCompareError("Invalid rack record")
        uid = entry.get("uid")
        if isinstance(uid, bool) or not isinstance(uid, int) or not -2147483648 <= uid <= 2147483647:
            raise SaveCompareError("Rack UID is not a signed 32-bit integer")
        if uid in racks:
            raise SaveCompareError("Duplicate rack UID")
        x, y, z = _position(entry.get("position"))
        if (x, y, z) in coords:
            raise SaveCompareError("Multiple racks occupy the same recorded XYZ")
        coords.add((x, y, z))
        racks[uid] = {"uid": uid, "zone": _zone(x, y, z), "x": x, "y": y, "z": z}

    counts = {}
    for category in NETWORK_TYPES:
        if category in network:
            counts[category] = len(_list_items(network[category], "networkData." + category))
    return {
        "sha256": sha256(parser.data).hexdigest(),
        "bytes": len(parser.data),
        "nrbf_objects": len(parser.objs),
        "rack_count": len(racks),
        "by_zone": dict(sorted(Counter(r["zone"] for r in racks.values()).items())),
        "network_counts": counts,
        "racks": racks,
    }


def compare_saves(before: str | Path, after: str | Path) -> dict:
    old = inspect_save_racks(before)
    new = inspect_save_racks(after)
    before_ids, after_ids = set(old["racks"]), set(new["racks"])
    added = [new["racks"][uid] for uid in sorted(after_ids - before_ids)]
    removed = [old["racks"][uid] for uid in sorted(before_ids - after_ids)]

    moved = []
    for uid in sorted(before_ids & after_ids):
        prior, current = old["racks"][uid], new["racks"][uid]
        if any(prior[key] != current[key] for key in ("zone", "x", "y", "z")):
            moved.append({
                "uid": uid,
                "before_zone": prior["zone"], "before_x": prior["x"],
                "before_y": prior["y"], "before_z": prior["z"],
                "after_zone": current["zone"], "after_x": current["x"],
                "after_y": current["y"], "after_z": current["z"],
            })

    old_counts, new_counts = old["network_counts"], new["network_counts"]
    hardware_changes = {
        category: new_counts.get(category, 0) - old_counts.get(category, 0)
        for category in NETWORK_TYPES
        if new_counts.get(category, 0) != old_counts.get(category, 0)
    }
    one_new = len(added) == 1 and not removed and not moved
    summary = {
        "status": "READ-ONLY NRBF SNAPSHOT COMPARISON; not in-game verification",
        "before": {key: old[key] for key in ("sha256", "bytes", "rack_count", "by_zone", "network_counts")},
        "after": {key: new[key] for key in ("sha256", "bytes", "rack_count", "by_zone", "network_counts")},
        "added_rack_count": len(added),
        "removed_rack_count": len(removed),
        "moved_rack_count": len(moved),
        "hardware_count_deltas": hardware_changes,
        "single_added_rack_candidate": one_new,
        "new_rack_uid_candidate": added[0]["uid"] if one_new else None,
        "game_created_save_provenance_verified": False,
        "save_reload_stability_verified": False,
        "empty_second_floor_pad_uids_discovered": 0,
        "source_files_written": False,
        "game_saves_written": False,
        "important_limitations": [
            "Player must verify both inputs were saved normally by the game",
            "Extracted rack UID belongs to INSTALLED rack; IDs of empty pads are NOT recovered",
            "Shared UID at changed coordinates is marked moved; UID reuse is not distinguishable",
            "Successful in-game save/reload must be verified manually",
            "Report excludes game player name, IPs, cable endpoints and raw serialized objects",
        ],
    }
    return {"summary": summary, "added": added, "removed": removed, "moved": moved}


def export_save_comparison(result: dict, directory: str | Path) -> None:
    target = Path(directory)
    target.mkdir(parents=True, exist_ok=True)
    (target / "save_rack_comparison.json").write_text(
        json.dumps(result["summary"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    for filename, rows, columns in (
        ("added_racks.csv", result["added"], RACK_FIELDS),
        ("removed_racks.csv", result["removed"], RACK_FIELDS),
        ("moved_racks.csv", result["moved"], MOVE_FIELDS),
    ):
        with (target / filename).open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
