"""Read-only reconciliation of a LIVE Unity RackMount coordinate atlas with historic inputs.

Input rack_mount_atlas.csv comes from AtlasProbe's in-game scan. Source
reference_mounts_537.csv is a private, historical editor extract. Installed
observed_racks_v8.csv (optional) is a past player-save snapshot.

Coordinates may agree, but historical UIDs are NOT proven to be live pad
identifiers and snapshot presence does NOT prove current occupancy. This module
never writes game saves, invokes Unity APIs, or authorizes rack placement.
"""
from __future__ import annotations

from collections import Counter
import csv
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Iterable, Mapping

from .atlas import PROTECTED_NON_BUILD_ZONES


class LiveAtlasError(ValueError):
    """Untrusted, inconsistent or unsupported atlas evidence."""


LIVE_FIELDS = frozenset((
    "coordinate_preview_key", "scene", "floor_y_rounded", "x", "y", "z",
    "native_component_verified", "coordinate_ambiguous",
))
REFERENCE_FIELDS = frozenset(("zone", "uid", "x", "y", "z"))
OBSERVED_FIELDS = frozenset(("uid", "x", "y", "z"))
OUTPUT_FIELDS = (
    "coordinate_preview_key", "scene", "zone", "x", "y", "z",
    "reference_geometry_status", "historical_pad_uid_unverified",
    "historical_installed_rack_uid_unverified", "historical_snapshot_status",
    "current_occupancy", "current_pad_uid_verified", "automatic_placement_allowed",
)
MISSING_FIELDS = ("zone", "x", "y", "z", "historical_pad_uid_unverified")
MAX_FILE_BYTES = 3_000_000
MAX_ROWS = 3_000
EPSILON = 0.025  # purely geometric match tolerance in Unity scene units
FLOOR_ELEVATION = 5.0
EXPECTED_FORMAT = "WASEKU_COORDINATE_ATLAS_V1"
EXPECTED_CAPTURE = "WASEKU_ATLAS_PROBE_V2"


def read_limited_csv(path: str | Path, required: Iterable[str]) -> list[dict[str, str]]:
    file = Path(path)
    if file.is_symlink() or not file.is_file() or file.stat().st_size > MAX_FILE_BYTES:
        raise LiveAtlasError("CSV_MISSING_OR_TOO_LARGE")
    with file.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not set(required).issubset(reader.fieldnames):
            raise LiveAtlasError("CSV_COLUMNS_MISSING")
        rows: list[dict[str, str]] = []
        for row in reader:
            if len(rows) >= MAX_ROWS:
                raise LiveAtlasError("CSV_ROW_LIMIT_EXCEEDED")
            if None in row:
                raise LiveAtlasError("EXTRA_CSV_COLUMNS")
            rows.append(row)
    if not rows:
        raise LiveAtlasError("CSV_EMPTY")
    return rows


def load_live_summary(path: str | Path) -> dict:
    file = Path(path)
    if file.is_symlink() or not file.is_file() or file.stat().st_size > 64_000:
        raise LiveAtlasError("LIVE_SUMMARY_MISSING_OR_TOO_LARGE")
    try:
        summary = json.loads(file.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise LiveAtlasError("INVALID_LIVE_SUMMARY") from exc
    if not isinstance(summary, dict) or summary.get("format") != EXPECTED_FORMAT:
        raise LiveAtlasError("WRONG_LIVE_ATLAS_FORMAT")
    return summary


def _coordinate(row: Mapping[str, object]) -> tuple[float, float, float]:
    try:
        xyz = tuple(float(row[k]) for k in ("x", "y", "z"))
    except (KeyError, ValueError, TypeError) as exc:
        raise LiveAtlasError("INVALID_XYZ") from exc
    if not all(math.isfinite(v) and abs(v) <= 100_000 for v in xyz):
        raise LiveAtlasError("NONFINITE_OR_IMPLAUSIBLE_XYZ")
    return xyz


def _uid(value: object, *, source: str = "historical", csv_line: int | None = None) -> int:
    """Parse signed Int32 UIDs, as used by the existing NRBF save reader.

    The first live-atlas bridge mistakenly allowed only nonnegative,
    no-leading-zero decimal strings. The older project reader used int(),
    and actual Unity/NRBF rack UIDs are signed Int32. Accept optional +/- and
    leading zeroes, never floating-point, expressions, formulas or out-of-range
    values. Diagnostic context identifies the CSV line, not the private UID.
    """
    context = f" in {source} CSV line {csv_line}" if csv_line is not None else ""
    if isinstance(value, bool) or value is None:
        raise LiveAtlasError("INVALID_HISTORICAL_UID" + context + " (expected signed Int32)")
    text = str(value).strip()
    if len(text) > 16 or not re.fullmatch(r"[+-]?[0-9]+", text):
        raise LiveAtlasError("INVALID_HISTORICAL_UID" + context + " (expected signed Int32)")
    number = int(text, 10)
    if not -2_147_483_648 <= number <= 2_147_483_647:
        raise LiveAtlasError("HISTORICAL_UID_OUTSIDE_INT32" + context)
    return number


def _near(a: tuple[float, float, float], b: tuple[float, float, float]) -> bool:
    return all(abs(x-y) <= EPSILON for x, y in zip(a, b))


def _position_key(xyz: tuple[float, float, float]) -> tuple[float, float, float]:
    return tuple(round(n, 3) for n in xyz)


def _unique_match(
    xyz: tuple[float, float, float], candidates: list[dict],
    what: str,
) -> dict | None:
    matching = [candidate for candidate in candidates if _near(xyz, candidate["xyz"])]
    if len(matching) > 1:
        raise LiveAtlasError("AMBIGUOUS_" + what + "_COORDINATE_MATCH")
    return matching[0] if matching else None


def audit_live_atlas(
    live_rows: Iterable[Mapping[str, object]],
    live_summary: Mapping[str, object],
    reference_rows: Iterable[Mapping[str, object]],
    observed_rows: Iterable[Mapping[str, object]] = (),
    *,
    expect_live: int | None = None,
) -> dict:
    """Compare game-observed geometry against historic references and save snapshot.

    Always export non-actionable review statuses. No historical UID is
    promoted into a verified current-game pad UID.
    """
    live = list(live_rows)
    refs = list(reference_rows)
    observed = list(observed_rows)
    if not live or not refs or len(live) > MAX_ROWS or len(refs) > MAX_ROWS or len(observed) > MAX_ROWS:
        raise LiveAtlasError("BAD_INPUT_COUNTS")
    if expect_live is not None and (isinstance(expect_live, bool) or expect_live <= 0 or len(live) != expect_live):
        raise LiveAtlasError("UNEXPECTED_LIVE_RACK_MOUNT_COUNT")
    summary = dict(live_summary)
    if (summary.get("format") != EXPECTED_FORMAT
        or summary.get("source_capture") != EXPECTED_CAPTURE
        or summary.get("coordinate_keys_are_game_uids") is not False
        or summary.get("global_rack_mount_completeness_proven") is not False
        or summary.get("scan_incomplete") is not False
        or summary.get("mounts_in_atlas") != len(live)
        or summary.get("native_verified_mounts") != len(live)
        or summary.get("ambiguous_coordinate_rows") != 0):
        raise LiveAtlasError("ATLAS_EVIDENCE_INCOMPLETE_OR_INCONSISTENT")

    floor_counts = Counter()
    seen_keys: set[str] = set()
    seen_positions: set[tuple[float, float, float]] = set()
    actual: list[dict] = []
    for row in live:
        if not LIVE_FIELDS.issubset(row):
            raise LiveAtlasError("MISSING_LIVE_COLUMNS")
        xyz = _coordinate(row)
        key = str(row["coordinate_preview_key"])
        scene = str(row["scene"])
        if not re.fullmatch(r"coord-[0-9a-f]{16}", key) or not scene or len(scene) > 180:
            raise LiveAtlasError("INVALID_LIVE_IDENTITY")
        if scene[0] in ("=", "+", "-", "@", "\t", "\r", "\n"):
            raise LiveAtlasError("UNSAFE_CSV_SCENE")
        expected_key = "coord-" + hashlib.sha256(
            (f"{scene}|{xyz[0]:.3f}|{xyz[1]:.3f}|{xyz[2]:.3f}").encode("utf-8")
        ).hexdigest()[:16]
        if key != expected_key:
            raise LiveAtlasError("CORRUPT_COORDINATE_PREVIEW_KEY")
        if (key in seen_keys or _position_key(xyz) in seen_positions
            or row["native_component_verified"] != "true"
            or row["coordinate_ambiguous"] != "false"
            or str(row["floor_y_rounded"]) != str(round(xyz[1]))):
            raise LiveAtlasError("DUPLICATE_OR_UNVERIFIED_LIVE_MOUNT")
        seen_keys.add(key)
        seen_positions.add(_position_key(xyz))
        floor_counts[str(round(xyz[1]))] += 1
        actual.append({"xyz": xyz, "scene": scene, "key": key})
    if dict(floor_counts) != summary.get("floors_by_rounded_y"):
        raise LiveAtlasError("LIVE_FLOOR_COUNTS_MISMATCH")

    historical: list[dict] = []
    seen_historical_uids: set[int] = set()
    for csv_line, row in enumerate(refs, start=2):
        if not REFERENCE_FIELDS.issubset(row):
            raise LiveAtlasError("MISSING_HISTORICAL_REFERENCE_COLUMNS")
        zone = str(row["zone"]).strip().lower()
        if zone not in ("hall", "dmz", "other"):
            raise LiveAtlasError("UNKNOWN_HISTORICAL_ZONE")
        xyz = _coordinate(row)
        uid = _uid(row["uid"], source="reference", csv_line=csv_line)
        if uid in seen_historical_uids:
            raise LiveAtlasError("DUPLICATE_HISTORICAL_PAD_UID")
        seen_historical_uids.add(uid)
        historical.append({
            "xyz": xyz, "zone": {"hall": "F1", "dmz": "DMZ", "other": "OTHER"}[zone],
            "uid": uid, "reference_kind": "HISTORICAL_POINT",
        })
        if zone == "hall":
            historical.append({
                "xyz": (xyz[0], xyz[1] + FLOOR_ELEVATION, xyz[2]),
                "zone": "F2", "uid": None,
                "reference_kind": "PROJECTED_FROM_HISTORICAL_F1",
            })
    if len(historical) > MAX_ROWS:
        raise LiveAtlasError("PROJECTED_REFERENCE_TOO_LARGE")
    # Separate Designer Room and BaseScene may use the SAME local XYZ.
    # Position uniqueness is valid only *within* each spatial scope, never
    # across unrelated Unity scenes.
    unique_historical_positions = {
        ("DESIGNER_ROOM" if p["zone"] in PROTECTED_NON_BUILD_ZONES else "MAIN", _position_key(p["xyz"]))
        for p in historical
    }
    if len(unique_historical_positions) != len(historical):
        raise LiveAtlasError("DUPLICATE_REFERENCE_OR_PROJECTED_POSITION")

    snapshot: list[dict] = []
    seen_rack_uids: set[int] = set()
    seen_rack_positions: set[tuple[float, float, float]] = set()
    for csv_line, row in enumerate(observed, start=2):
        if not OBSERVED_FIELDS.issubset(row):
            raise LiveAtlasError("MISSING_HISTORICAL_RACK_COLUMNS")
        pos = _coordinate(row)
        uid = _uid(row["uid"], source="observed", csv_line=csv_line)
        if uid in seen_rack_uids or _position_key(pos) in seen_rack_positions:
            raise LiveAtlasError("DUPLICATE_HISTORICAL_RACK")
        seen_rack_uids.add(uid)
        seen_rack_positions.add(_position_key(pos))
        snapshot.append({"xyz": pos, "uid": uid})

    # The historic OTHER location belongs to Designer Room, a separate
    # engineer-computer-accessed area. Do not equate any BaseScene object
    # with it merely because X/Y/Z happen to coincide. This protected
    # reference is preserved for optional *future* read-only mapping.
    primary_historical = [
        item for item in historical if item["zone"] not in PROTECTED_NON_BUILD_ZONES
    ]
    protected_designer_references = [
        item for item in historical if item["zone"] in PROTECTED_NON_BUILD_ZONES
    ]
    rows: list[dict] = []
    matched_historical_ids: set[int] = set()
    matched_snapshot_ids: set[int] = set()
    by_zone: Counter[str] = Counter()
    for mount in actual:
        xyz = mount["xyz"]
        hist = _unique_match(xyz, primary_historical, "HISTORICAL_REFERENCE")
        rack = _unique_match(xyz, snapshot, "HISTORICAL_RACK")
        if hist is not None:
            if id(hist) in matched_historical_ids:
                raise LiveAtlasError("MULTIPLE_LIVE_MOUNTS_MATCH_SAME_HISTORIC_PAD")
            matched_historical_ids.add(id(hist))
        if rack is not None:
            if rack["uid"] in matched_snapshot_ids:
                raise LiveAtlasError("MULTIPLE_LIVE_MOUNTS_MATCH_SAME_HISTORIC_RACK")
            matched_snapshot_ids.add(rack["uid"])
        zone = hist["zone"] if hist is not None else "UNKNOWN"
        by_zone[zone] += 1
        rows.append({
            "coordinate_preview_key": mount["key"],
            "scene": mount["scene"], "zone": zone,
            "x": f"{xyz[0]:.3f}", "y": f"{xyz[1]:.3f}", "z": f"{xyz[2]:.3f}",
            "reference_geometry_status": hist["reference_kind"] if hist else "NO_HISTORICAL_GEOMETRY_MATCH",
            "historical_pad_uid_unverified": str(hist["uid"]) if hist and hist["uid"] is not None else "",
            "historical_installed_rack_uid_unverified": str(rack["uid"]) if rack else "",
            "historical_snapshot_status": "RACK_PRESENT_IN_OLDER_SAVE" if rack else "NO_RACK_IN_OLDER_SAVE",
            "current_occupancy": "UNKNOWN",
            "current_pad_uid_verified": "NO",
            "automatic_placement_allowed": "NO",
        })

    missing = []
    for item in historical:
        if id(item) in matched_historical_ids:
            continue
        x, y, z = item["xyz"]
        missing.append({
            "zone": item["zone"],
            "x": f"{x:.3f}", "y": f"{y:.3f}", "z": f"{z:.3f}",
            "historical_pad_uid_unverified": str(item["uid"]) if item["uid"] is not None else "",
        })
    unmatched = [r for r in rows if r["zone"] == "UNKNOWN"]
    snapshot_unmatched = len(snapshot) - len(matched_snapshot_ids)
    reconciled = not missing and not unmatched and snapshot_unmatched == 0
    known_primary_positions_all_matched = all(
        id(item) in matched_historical_ids for item in primary_historical
    )
    stats = {
        "status": "GEOMETRY_RECONCILED_REVIEW_ONLY" if reconciled else "GEOMETRY_MISMATCH_REVIEW_ONLY",
        "source": "LIVE_GAME_NATIVE_SCENE_AND_PRIVATE_HISTORICAL_REFERENCE",
        "live_game_mount_count": len(live),
        "native_verified_live_mounts": len(live),
        "historical_reference_count": len(refs),
        "designer_room_reference_points_protected": len(protected_designer_references),
        "designer_room_placement_allowed": False,
        "designer_room_automatically_paired_to_base_scene": False,
        "primary_datacenter_reference_positions_expected": len(primary_historical),
        "primary_datacenter_reference_positions_matched": sum(
            id(item) in matched_historical_ids for item in primary_historical
        ),
        "primary_datacenter_reference_positions_all_found": known_primary_positions_all_matched,
        "reference_plus_projected_expected_count": len(historical),
        "historical_rack_snapshot_count": len(snapshot),
        "historical_racks_matched_by_coordinate": len(matched_snapshot_ids),
        "historical_racks_missing_from_live_scene": snapshot_unmatched,
        "live_positions_matching_history": len(live) - len(unmatched),
        "live_positions_not_in_history": len(unmatched),
        "historic_or_projected_positions_not_in_live_scene": len(missing),
        "live_mounts_by_reference_zone": dict(sorted(by_zone.items())),
        "geometry_fully_reconciled": reconciled,
        "coordinate_match_tolerance": EPSILON,
        "first_to_second_floor_projection_used_for_comparison_only": FLOOR_ELEVATION,
        "live_current_occupancy_verified_count": 0,
        "live_pad_uid_verified_count": 0,
        "automatic_placement_permitted_count": 0,
        "global_native_class_census_proven": False,
        "historic_snapshot_may_be_stale": True,
        "game_saves_read_or_written": False,
        "warnings": [
            "Historical OTHER is the separate Designer Room: never place, alter, or automatically match it to a BaseScene mount.",
            "Unmatched live scene points remain UNKNOWN; do not assume they are Designer Room.",
            "Historical pad UIDs are unverified against the live game's placement API.",
            "F2 geometric projections are not proof of F2 pad UIDs.",
            "Past rack-save UIDs are installed-rack IDs, not evidence of empty pad identifiers.",
            "Live occupancy is unknown; never treat an old empty location as currently free.",
            "Even an exact geometry match is an audit result, not a construction authorization.",
        ],
    }
    return {"summary": stats, "rows": rows, "missing_historical": missing,
            "unmatched_live": unmatched}


def export_live_atlas_audit(result: dict, directory: str | Path) -> None:
    """Write review-only exports, refusing to replace prior results."""
    folder = Path(directory)
    if folder.is_symlink() or folder.exists():
        raise LiveAtlasError("OUTPUT_DIRECTORY_ALREADY_EXISTS_OR_SYMLINK")
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "geometry_audit.json").write_text(
        json.dumps(result["summary"], indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for filename, rows, columns in (
        ("live_verified_mount_review.csv", result["rows"], OUTPUT_FIELDS),
        ("unmatched_live_coordinates.csv", result["unmatched_live"], OUTPUT_FIELDS),
        ("missing_historical_coordinates.csv", result["missing_historical"], MISSING_FIELDS),
    ):
        with (folder / filename).open("x", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=columns, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)



def _read_audit_result_csv(path: Path, fields: Iterable[str]) -> list[dict[str, str]]:
    """Read our own bounded audit CSV, including empty-but-valid files."""
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
        raise LiveAtlasError("AUDIT_CSV_MISSING_OR_UNSAFE")
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            if not reader.fieldnames or not set(fields).issubset(reader.fieldnames):
                raise LiveAtlasError("AUDIT_CSV_COLUMNS_MISSING")
            result = []
            for row in reader:
                if len(result) >= MAX_ROWS:
                    raise LiveAtlasError("AUDIT_CSV_ROW_LIMIT")
                if None in row:
                    raise LiveAtlasError("AUDIT_CSV_EXTRA_COLUMNS")
                result.append(row)
            return result
    except (OSError, UnicodeError, csv.Error) as exc:
        raise LiveAtlasError("AUDIT_CSV_UNREADABLE") from exc


def inspect_live_atlas_discrepancy(audit_dir: str | Path) -> dict:
    """Summarize exactly one mismatched live/historical pair; never reinterpret it.

    Reads only geometry_audit.json and the two mismatch CSVs produced by
    audit-live-atlas. No historical UID or full coordinates are uploaded.
    Does not write any files or change geometry tolerance.
    """
    folder = Path(audit_dir)
    if folder.is_symlink() or not folder.is_dir():
        raise LiveAtlasError("AUDIT_DIRECTORY_MISSING_OR_UNSAFE")
    summary_path = folder / "geometry_audit.json"
    if (summary_path.is_symlink() or not summary_path.is_file()
        or summary_path.stat().st_size > 64_000):
        raise LiveAtlasError("AUDIT_SUMMARY_MISSING_OR_UNSAFE")
    try:
        metadata = json.loads(summary_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise LiveAtlasError("AUDIT_SUMMARY_INVALID_JSON") from exc
    if (not isinstance(metadata, dict)
        or metadata.get("source") != "LIVE_GAME_NATIVE_SCENE_AND_PRIVATE_HISTORICAL_REFERENCE"
        or metadata.get("status") not in (
            "GEOMETRY_MISMATCH_REVIEW_ONLY", "GEOMETRY_RECONCILED_REVIEW_ONLY")):
        raise LiveAtlasError("UNSUPPORTED_AUDIT_SUMMARY")
    unmatched = _read_audit_result_csv(
        folder / "unmatched_live_coordinates.csv", OUTPUT_FIELDS,
    )
    missing = _read_audit_result_csv(
        folder / "missing_historical_coordinates.csv", MISSING_FIELDS,
    )
    if (metadata.get("live_positions_not_in_history") != len(unmatched)
        or metadata.get("historic_or_projected_positions_not_in_live_scene") != len(missing)):
        raise LiveAtlasError("AUDIT_COUNTS_MISMATCH")
    base = {
        "source": "LOCAL_READ_ONLY_GEOMETRY_AUDIT",
        "unmatched_live_positions": len(unmatched),
        "missing_historical_positions": len(missing),
        "coordinate_match_tolerance_per_axis": EPSILON,
        "private_uid_values_exposed": False,
        "automatic_match_or_uid_assignment": False,
        "game_files_modified": False,
    }
    if len(unmatched) == len(missing) == 0:
        if metadata["status"] != "GEOMETRY_RECONCILED_REVIEW_ONLY":
            raise LiveAtlasError("AUDIT_STATUS_COUNTS_CONTRADICT")
        return {"diagnostic": "NO_GEOMETRY_MISMATCH", **base}
    if metadata["status"] != "GEOMETRY_MISMATCH_REVIEW_ONLY":
        raise LiveAtlasError("AUDIT_STATUS_COUNTS_CONTRADICT")
    if len(unmatched) != 1 or len(missing) != 1:
        return {
            "diagnostic": "MULTIPLE_UNMATCHED_POINTS_REQUIRE_MANUAL_REVIEW",
            **base,
            "note": "No arbitrary pairing or automatic tolerance expansion is performed.",
        }
    zone = str(missing[0].get("zone", ""))
    if zone == "OTHER":
        # Explicit user clarification: this one historical point belongs to
        # Designer Room, not to the normal BaseScene datacenter floor.
        # Neither infer an identity with the unknown live object nor emit a
        # misleading displacement vector between unrelated scene spaces.
        return {
            "diagnostic": "DESIGNER_ROOM_REFERENCE_PROTECTED",
            **base,
            "historical_zone": "OTHER",
            "designer_room_access": "ENGINEER_COMPUTER",
            "designer_room_reference_out_of_scope": True,
            "unmatched_live_point_remains_unclassified": True,
            "designer_room_placement_allowed": False,
            "do_not_pair_coordinates": True,
            "future_mapping": "READ_ONLY_SEPARATE_SCENE_ONLY_ON_EXPLICIT_REQUEST",
            "warning": "Designer Room must not be changed. Do not treat the other unmatched live mount as the same object.",
        }
    live_xyz = _coordinate(unmatched[0])
    historic_xyz = _coordinate(missing[0])
    if zone not in ("F1", "F2", "DMZ", "OTHER"):
        raise LiveAtlasError("UNKNOWN_HISTORICAL_DISCREPANCY_ZONE")
    delta = tuple(live_xyz[i] - historic_xyz[i] for i in range(3))
    if _near(live_xyz, historic_xyz):
        raise LiveAtlasError("AUDIT_UNMATCHED_PAIR_INSIDE_MATCH_TOLERANCE")
    distance = math.sqrt(sum(d*d for d in delta))
    return {
        "diagnostic": "SINGLE_UNMATCHED_PAIR_FOR_MANUAL_REVIEW",
        **base,
        "historical_zone": zone,
        "historical_point_may_be_special_other": zone == "OTHER",
        "live_scene": str(unmatched[0].get("scene", ""))[:180],
        "live_xyz": [round(v, 4) for v in live_xyz],
        "historical_xyz": [round(v, 4) for v in historic_xyz],
        "live_minus_historical_xyz": [round(v, 4) for v in delta],
        "distance_in_unity_units": round(distance, 4),
        "warning": "A single outlier pair is NOT evidence the two objects are identical. Verify in the game before changing historical geometry.",
    }
