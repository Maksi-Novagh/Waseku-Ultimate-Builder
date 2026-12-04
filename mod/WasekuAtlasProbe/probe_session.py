"""Control the first WasekuAtlasProbe game session from PowerShell.

- request: after loading an in-game world, create a one-shot scan marker.
- report: inspect a bounded summary + a small redacted candidate sample.
- export: explicitly copy the private JSONL/summary to a user-chosen folder.

No save decoding, game-placement calls, loader changes, network or injection.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import sys

BACKUP = ".waseku-live-loader-backup"
PROBE = "WasekuAtlasProbe"
MARKER = "WASEKU_ATLAS_PROBE_V1"  # Legacy reader for the first successful scan
MARKER_V2 = "WASEKU_ATLAS_PROBE_V2"
MAX_SUMMARY = 64_000
MAX_CAPTURE = 12_000_000
MAX_CANDIDATES = 2600  # 2,200 RackMounts + 160 other candidates; spare headroom
MAX_PREVIEW = 16


class ProbeError(Exception):
    pass


def output(result: str, **fields: object) -> None:
    print(json.dumps({"result": result, **fields}, sort_keys=True, indent=2, ensure_ascii=False))


def read_json(path: Path, limit: int) -> object:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ProbeError("MISSING_OR_UNSAFE_REPORT")
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise ProbeError("INVALID_REPORT_JSON") from exc


def validate_session(game: Path) -> Path:
    if game.is_symlink() or not game.is_dir() or not (game / "Data Center.exe").is_file():
        raise ProbeError("INVALID_DATA_CENTER_INSTALLATION")
    state = read_json(game / BACKUP / "state.json", 8_000)
    if not isinstance(state, dict) or state.get("phase") != "installed" or state.get("schema") != 1:
        raise ProbeError("NO_ACTIVE_REVERSIBLE_LOADER_SESSION")
    mod = game / "Mods" / (PROBE + ".dll")
    if mod.is_symlink() or not mod.is_file() or mod.stat().st_size > 2_000_000:
        raise ProbeError("PROBE_MOD_NOT_INSTALLED")
    directory = game / "UserData" / PROBE
    if directory.is_symlink():
        raise ProbeError("UNSAFE_PROBE_OUTPUT_DIRECTORY")
    return directory


def request(directory: Path) -> dict:
    if not directory.is_dir():
        raise ProbeError("PROBE_NOT_INITIALIZED_CHECK_MOD_LOADING")
    progress = directory / "scan.inprogress"
    if progress.is_symlink():
        raise ProbeError("SCAN_PROGRESS_SYMLINK_REFUSED")
    if progress.exists():
        return {"category": "SCAN_IN_PROGRESS",
                "next_step": "The game is scanning; do not create a second request"}
    marker = directory / "scan.request"
    if marker.is_symlink():
        raise ProbeError("SCAN_REQUEST_SYMLINK_REFUSED")
    if marker.exists():
        return {"category": "SCAN_ALREADY_REQUESTED", "next_step": "Return to game and run report after scan completes"}
    try:
        # Atomic new-file creation prevents accidental clobbering.
        with marker.open("x", encoding="utf-8") as file:
            file.write("SCAN_V1\n")
    except (OSError, FileExistsError) as exc:
        raise ProbeError("CANNOT_CREATE_SCAN_REQUEST") from exc
    return {"category": "SCAN_REQUESTED",
            "next_step": "Keep the world loaded; wait for [WASEKU] Capture finished in MelonLoader, then run report"}


def redact(value: object, max_len: int = 100) -> str:
    text = str(value if value is not None else "").replace("\n", " ").replace("\r", " ").replace("\t", " ")
    text = re.sub(r"(?i)\b[A-Z]:[\\/][^\s\"']+", "<PATH>", text)
    text = re.sub(r"(?i)\b[\w.+-]+@[\w.-]+\.[A-Z]{2,}\b", "<EMAIL>", text)
    text = re.sub(r"\b\d{15,20}\b", "<ID>", text)
    return text[:max_len]


def load_capture(directory: Path) -> tuple[dict, list[dict]]:
    summary = read_json(directory / "summary.json", MAX_SUMMARY)
    valid_version = isinstance(summary, dict) and (
        (summary.get("format") == MARKER and summary.get("version") == 1) or
        (summary.get("format") == MARKER_V2 and summary.get("version") == 2)
    )
    if not valid_version:
        raise ProbeError("INVALID_PROBE_SUMMARY_VERSION")
    capture = directory / "capture.jsonl"
    if capture.is_symlink() or not capture.is_file() or capture.stat().st_size > MAX_CAPTURE:
        raise ProbeError("INVALID_OR_MISSING_PROBE_CAPTURE")
    rows: list[dict] = []
    try:
        with capture.open(encoding="utf-8-sig") as file:
            for index, line in enumerate(file):
                if index >= MAX_CANDIDATES:
                    raise ProbeError("CAPTURE_ROWS_ABOVE_LIMIT")
                item = json.loads(line)
                if not isinstance(item, dict):
                    raise ProbeError("NON_OBJECT_CAPTURE_ROW")
                rows.append(item)
    except (OSError, UnicodeError, ValueError) as exc:
        raise ProbeError("INVALID_PROBE_CAPTURE") from exc
    if summary.get("candidates") != len(rows):
        raise ProbeError("CAPTURE_COUNT_MISMATCH")
    if summary["version"] == 2:
        if any(row.get("kind") not in ("rack_mount", "other") for row in rows):
            raise ProbeError("INVALID_V2_CANDIDATE_KIND")
        rack_rows = sum(row["kind"] == "rack_mount" for row in rows)
        other_rows = len(rows) - rack_rows
        if (rack_rows != summary.get("rack_mounts_captured")
                or other_rows != summary.get("other_candidates_captured")
                or not isinstance(summary.get("rack_mounts_seen"), int)
                or summary["rack_mounts_seen"] < rack_rows):
            raise ProbeError("V2_RACK_MOUNT_COUNTS_INCONSISTENT")
    return summary, rows


def ranking(item: dict) -> int:
    text = redact(item.get("name", "")).lower()
    components = " ".join(redact(t) for t in (item.get("native_components") or [])[:12]).lower()
    score = 0
    for term, weight in (("rackmount", 6), ("rack", 5), ("mount", 5),
                         ("pad", 5), ("slot", 4), ("placement", 4),
                         ("cabinet", 3), ("dmz", 3), ("switch", 2),
                         ("server", 1)):
        if term in text:
            score += weight
        if term in components:
            score += weight
    return score


def is_rack_mount(item: dict) -> bool:
    if item.get("kind") == "rack_mount":
        return True
    if item.get("kind") == "other":
        return False
    name = str(item.get("name", "")).lower()
    types = (item.get("native_components") or [])
    return name == "rackmount" or any(
        str(t).split(".")[-1] == "RackMount" for t in types)


def cluster(items: list[dict]) -> dict[str, int]:
    histogram: Counter[str] = Counter()
    for item in items:
        try:
            histogram[str(round(float(item["y"])))] += 1
        except (TypeError, KeyError, ValueError, OverflowError):
            pass
    return dict(sorted(histogram.items(), key=lambda p: (-p[1], p[0]))[:12])


def diverse_preview(mounts: list[dict], others: list[dict]) -> list[dict]:
    # Round-robin across heights so second-floor mounts are visible instead
    # of the first 16 rows all showing floor 1.
    buckets: dict[int, list[dict]] = {}
    for item in mounts:
        try:
            height = round(float(item.get("y", 0)))
        except (TypeError, ValueError, OverflowError):
            height = -999
        buckets.setdefault(height, []).append(item)
    selected: list[dict] = []
    heights = sorted(buckets)
    while len(selected) < MAX_PREVIEW and any(buckets.values()):
        for height in heights:
            if len(selected) >= MAX_PREVIEW:
                break
            if buckets[height]:
                selected.append(buckets[height].pop(0))
    if len(selected) < MAX_PREVIEW:
        selected.extend(sorted(others, key=ranking, reverse=True)[:MAX_PREVIEW - len(selected)])
    return selected


def report(directory: Path) -> dict:
    if not directory.is_dir():
        return {"category": "NO_PROBE_OUTPUT_DIR_YET", "likely_cause": "MOD_HAS_NOT_INITIALIZED"}
    progress = directory / "scan.inprogress"
    if progress.is_symlink():
        raise ProbeError("SCAN_PROGRESS_SYMLINK_REFUSED")
    if progress.exists():
        return {"category": "SCAN_IN_PROGRESS",
                "request_pending": False,
                "next_step": "Scan is running inside Unity; check report again after [WASEKU] Capture finished"}
    marker_pending = (directory / "scan.request").exists()
    if marker_pending and (directory / "summary.json").exists():
        return {"category": "SCAN_REQUEST_QUEUED",
                "request_pending": True,
                "next_step": "A new scan is pending; do not mistake the old capture for the new run"}
    if not (directory / "summary.json").exists():
        return {"category": "SCAN_PENDING_OR_NOT_REQUESTED",
                "request_pending": marker_pending,
                "next_step": "Load a world, issue request, then check report"}
    summary, rows = load_capture(directory)
    mounts = [row for row in rows if is_rack_mount(row)]
    others = [row for row in rows if not is_rack_mount(row)]
    preview: list[dict] = []
    for item in diverse_preview(mounts, others):
        try:
            preview.append({
                "kind": redact(item.get("kind", "legacy"), 24),
                "name": redact(item.get("name", "")),
                "scene": redact(item.get("scene", ""), 75),
                "x": round(float(item.get("x", 0)), 2),
                "y": round(float(item.get("y", 0)), 2),
                "z": round(float(item.get("z", 0)), 2),
                "native_components": [
                    redact(name, 70) for name in (item.get("native_components") or [])[:5]],
                "match_reason": redact(item.get("reason", ""), 24)
            })
        except (ValueError, TypeError, OverflowError):
            continue
    metadata = summary.get("rack_mount_field_schema") or []
    if not isinstance(metadata, list):
        raise ProbeError("INVALID_RACK_FIELD_SCHEMA")
    fields = [{
        "name": redact(item.get("name", ""), 100),
        "type": redact(item.get("type", ""), 120)
    } for item in metadata[:64] if isinstance(item, dict)]
    payload_fields = summary.get("instantiate_rack_parameter_field_schema") or []
    if not isinstance(payload_fields, list):
        raise ProbeError("INVALID_INSTANTIATE_RACK_PAYLOAD_SCHEMA")
    payload_preview = [{
        "name": redact(item.get("name", ""), 100),
        "type": redact(item.get("type", ""), 120)
    } for item in payload_fields[:64] if isinstance(item, dict)]
    methods = summary.get("rack_mount_method_schema") or []
    if not isinstance(methods, list):
        raise ProbeError("INVALID_RACK_METHOD_SCHEMA")
    interesting = ("rack", "place", "build", "create", "spawn", "instantiate",
                   "save", "load", "template", "mount", "destroy", "remove", "occup")
    method_preview = [{
        "name": redact(item.get("name", ""), 100),
        "returns": redact(item.get("returns", ""), 100),
        "parameters": [redact(p, 95) for p in (item.get("parameters") or [])[:8]]
    } for item in methods if isinstance(item, dict)
      and any(word in str(item.get("name", "")).lower() for word in interesting)][:40]
    v2 = summary["version"] == 2
    return {
        "category": "READ_ONLY_SCENE_PROBE_CAPTURE",
        "capture_format": summary["format"],
        "scan_sequence": summary.get("sequence"),
        "scan_request_pending": marker_pending,
        "loaded_scenes": summary.get("loaded_scenes"),
        "objects_visited": summary.get("objects_visited"),
        "skipped_objects": summary.get("skipped_objects"),
        "candidate_objects": len(rows),
        "rack_mounts_captured": len(mounts),
        "rack_mounts_detected": summary.get("rack_mounts_seen") if v2 else None,
        "rack_mounts_native_confirmed": summary.get("native_rack_mounts_seen") if v2 else None,
        "suffixed_rack_mount_names_seen": summary.get("suffixed_rack_mount_names_seen") if v2 else None,
        "suffixed_rack_mount_names_native_confirmed": summary.get("suffixed_rack_mount_names_native_confirmed") if v2 else None,
        "named_rack_mounts_without_native_component": summary.get("named_rack_mounts_without_native_component") if v2 else None,
        "rack_mounts_dropped": summary.get("rack_mounts_dropped") if v2 else None,
        "other_candidates_dropped": summary.get("other_candidates_dropped") if v2 else None,
        "complete_rack_mount_census": summary.get("complete_rack_mount_census") is True if v2 else False,
        "loaded_scene_traversal_complete": summary.get("queue_exhausted") is True,
        "rack_detection_scope_note": (
            "All loaded-scene objects traversed when complete, but only RackMount-named objects "
            "and selected other objects have their native components inspected; "
            "cannot prove a global class census."),
        "truncated_by_object_cap": not summary.get("queue_exhausted", False),
        "pending_nodes_at_finish": summary.get("pending_nodes_at_finish") if v2 else None,
        "traversal_children_skipped": (
            sum(int(summary.get(key, 0)) for key in (
                "children_skipped_per_node_limit", "nodes_skipped_queue_limit",
                "children_skipped_depth_limit")) if v2 else None),
        "rack_mount_y_clusters_rounded": cluster(mounts),
        "candidate_y_clusters_rounded": cluster(rows),
        "rack_mount_native_field_schema": fields,
        "instantiate_rack_parameter_type": redact(summary.get("instantiate_rack_parameter_type", ""), 100),
        "instantiate_rack_parameter_field_schema": payload_preview,
        "rack_mount_method_count_sampled": len(methods),
        "rack_mount_relevant_method_schema": method_preview,
        "census_scope": summary.get("census_scope") if v2 else None,
        "ranked_candidate_preview": preview,
        "warning": "Unity instance IDs and object names are not persistent rack mount UIDs; no placement performed.",
        "source": "LOCAL_GAME_SCENE_READ_ONLY"
    }


def export(directory: Path, destination: Path, game: Path) -> dict:
    summary, rows = load_capture(directory)
    out = destination.expanduser().resolve()
    if out == game or game in out.parents or out == directory or directory in out.parents:
        raise ProbeError("EXPORT_DESTINATION_INSIDE_GAME_REFUSED")
    if out.is_symlink():
        raise ProbeError("EXPORT_DESTINATION_SYMLINK_REFUSED")
    if out.exists() and any((out / name).exists() for name in ("summary.json", "capture.jsonl")):
        raise ProbeError("EXPORT_FILES_ALREADY_EXIST")
    out.mkdir(parents=True, exist_ok=True)
    for name in ("summary.json", "capture.jsonl"):
        shutil.copy2(directory / name, out / name)
    return {"category": "PRIVATE_SCENE_CAPTURE_EXPORTED",
            "rows": len(rows), "scan_sequence": summary.get("sequence"),
            "note": "Files remain local, contain scene object names, and are not published or uploaded."}


def atlas(directory: Path, destination: Path, game: Path) -> dict:
    """Export a coordinate-based, read-only planning atlas (NOT game pad UIDs)."""
    if (directory / "scan.inprogress").exists() or (directory / "scan.request").exists():
        raise ProbeError("ATLAS_SCAN_STILL_RUNNING_OR_QUEUED")
    summary, rows = load_capture(directory)
    if summary.get("version") != 2:
        raise ProbeError("ATLAS_REQUIRES_V2_CAPTURE")
    game = game.resolve()
    out = destination.expanduser().resolve()
    if out == game or game in out.parents or out == directory or directory in out.parents:
        raise ProbeError("ATLAS_DESTINATION_INSIDE_GAME_REFUSED")
    if out.is_symlink() or any((out / n).exists() for n in ("rack_mount_atlas.csv", "atlas_summary.json")):
        raise ProbeError("ATLAS_OUTPUT_ALREADY_EXISTS_OR_UNSAFE")
    mounts = [row for row in rows if is_rack_mount(row)]
    prepared = []
    coordinate_counts = Counter()
    for item in mounts:
        try:
            scene = str(item["scene"])
            # CSV cells must never become formulas when opened in Excel.
            if scene and scene[0] in ("=", "+", "-", "@"):
                raise ValueError()
            x, y, z = (float(item[name]) for name in ("x", "y", "z"))
            if not scene or len(scene) > 180 or not all(math.isfinite(v) for v in (x, y, z)):
                raise ValueError()
        except (KeyError, ValueError, TypeError, OverflowError) as exc:
            raise ProbeError("ATLAS_INVALID_COORDINATE_OR_SCENE") from exc
        identity = f"{scene}|{x:.3f}|{y:.3f}|{z:.3f}"
        coordinate_counts[identity] += 1
        native_confirmed = any(str(t).split(".")[-1] == "RackMount"
                               for t in (item.get("native_components") or []))
        prepared.append({
            "coordinate_preview_key": "coord-" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16],
            "scene": scene,
            "floor_y_rounded": round(y),
            "x": f"{x:.3f}",
            "y": f"{y:.3f}",
            "z": f"{z:.3f}",
            "native_component_verified": "true" if native_confirmed else "false",
            "coordinate_ambiguous": "true" if coordinate_counts[identity] > 1 else "false",
        })
    # Mark ALL duplicate rows, including the first occurrence.
    for row in prepared:
        key = f'{row["scene"]}|{row["x"]}|{row["y"]}|{row["z"]}'
        row["coordinate_ambiguous"] = "true" if coordinate_counts[key] > 1 else "false"
    prepared.sort(key=lambda row: (row["scene"], row["floor_y_rounded"],
                                   float(row["z"]), float(row["x"])))
    floor_counts = Counter(str(row["floor_y_rounded"]) for row in prepared)
    incomplete = summary.get("complete_rack_mount_census") is not True
    stats = {
        "format": "WASEKU_COORDINATE_ATLAS_V1",
        "source_capture": summary["format"],
        "source_scan_sequence": summary.get("sequence"),
        "coordinate_keys_are_game_uids": False,
        "global_rack_mount_completeness_proven": False,
        "mounts_in_atlas": len(prepared),
        "native_verified_mounts": sum(r["native_component_verified"] == "true" for r in prepared),
        "ambiguous_coordinate_rows": sum(r["coordinate_ambiguous"] == "true" for r in prepared),
        "floors_by_rounded_y": dict(sorted(floor_counts.items())),
        "scan_incomplete": incomplete,
        "pending_nodes_at_finish": summary.get("pending_nodes_at_finish"),
        "rack_mounts_dropped": summary.get("rack_mounts_dropped"),
        "note": "Geometric planning coordinates only; not persistent pad IDs or occupancy status. Scene-name-based detection, not a global native class census. No placement."
    }
    out.mkdir(parents=True, exist_ok=True)
    csv_path = out / "rack_mount_atlas.csv"
    json_path = out / "atlas_summary.json"
    if not prepared:
        raise ProbeError("ATLAS_NO_RACK_MOUNTS")
    try:
        # Filenames and serialized fields are controlled and stable.
        with csv_path.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(prepared[0]))
            writer.writeheader()
            writer.writerows(prepared)
        json_path.write_text(json.dumps(stats, indent=2, sort_keys=True), encoding="utf-8")
    except (OSError, ValueError) as exc:
        raise ProbeError("ATLAS_EXPORT_FAILED") from exc
    return {"category": "READ_ONLY_COORDINATE_ATLAS_EXPORTED",
            **stats, "output_files": ["rack_mount_atlas.csv", "atlas_summary.json"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("request", "report", "export", "atlas"))
    parser.add_argument("--game-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, help="Local output directory for explicit private export")
    args = parser.parse_args()
    try:
        game = args.game_dir.expanduser().resolve(strict=True)
        directory = validate_session(game)
        if args.mode == "request":
            output("PASS", **request(directory))
        elif args.mode == "report":
            output("PASS", **report(directory))
        elif args.mode == "export":
            if args.out is None:
                raise ProbeError("EXPORT_OUTPUT_DIRECTORY_REQUIRED")
            output("PASS", **export(directory, args.out, game))
        else:
            if args.out is None:
                raise ProbeError("ATLAS_OUTPUT_DIRECTORY_REQUIRED")
            output("PASS", **atlas(directory, args.out, game))
        return 0
    except (ProbeError, OSError, UnicodeError) as exc:
        reason = str(exc) if isinstance(exc, ProbeError) else "FILE_OPERATION_FAILED"
        output("FAIL", reason=reason)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
