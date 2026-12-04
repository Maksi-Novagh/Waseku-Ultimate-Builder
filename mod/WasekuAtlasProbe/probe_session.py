"""Control the first WasekuAtlasProbe game session from PowerShell.

- request: after loading an in-game world, create a one-shot scan marker.
- report: inspect a bounded summary + a small redacted candidate sample.
- export: explicitly copy the private JSONL/summary to a user-chosen folder.

No save decoding, game-placement calls, loader changes, network or injection.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
import shutil
import sys

BACKUP = ".waseku-live-loader-backup"
PROBE = "WasekuAtlasProbe"
MARKER = "WASEKU_ATLAS_PROBE_V1"
MAX_SUMMARY = 64_000
MAX_CAPTURE = 3_000_000
MAX_CANDIDATES = 400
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
    if not isinstance(summary, dict) or summary.get("format") != MARKER or summary.get("version") != 1:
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


def report(directory: Path) -> dict:
    if not directory.is_dir():
        return {"category": "NO_PROBE_OUTPUT_DIR_YET", "likely_cause": "MOD_HAS_NOT_INITIALIZED"}
    marker_pending = (directory / "scan.request").exists()
    if not (directory / "summary.json").exists():
        return {"category": "SCAN_PENDING_OR_NOT_REQUESTED",
                "request_pending": marker_pending,
                "next_step": "Load a world, issue request, then check report"}
    summary, rows = load_capture(directory)
    chosen = sorted(rows, key=ranking, reverse=True)[:MAX_PREVIEW]
    preview: list[dict] = []
    for item in chosen:
        try:
            preview.append({
                "name": redact(item.get("name", "")),
                "scene": redact(item.get("scene", ""), 75),
                "x": round(float(item.get("x", 0)), 2),
                "y": round(float(item.get("y", 0)), 2),
                "z": round(float(item.get("z", 0)), 2),
                "native_components": [
                    redact(name, 70) for name in (item.get("native_components") or [])[:5]],
                "match_reason": redact(item.get("reason", ""), 24)
            })
        except (ValueError, TypeError):
            continue
    histogram = Counter()
    for item in rows:
        try:
            histogram[f"{round(float(item['y']))}"] += 1
        except (TypeError, KeyError, ValueError):
            pass
    return {
        "category": "READ_ONLY_SCENE_PROBE_CAPTURE",
        "scan_sequence": summary.get("sequence"),
        "scan_request_pending": marker_pending,
        "loaded_scenes": summary.get("loaded_scenes"),
        "objects_visited": summary.get("objects_visited"),
        "skipped_objects": summary.get("skipped_objects"),
        "candidate_objects": len(rows),
        "truncated_by_object_cap": not summary.get("queue_exhausted", False),
        "candidate_y_clusters_rounded": dict(sorted(histogram.items(), key=lambda p: -p[1])[:12]),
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("request", "report", "export"))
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
        else:
            if args.out is None:
                raise ProbeError("EXPORT_OUTPUT_DIRECTORY_REQUIRED")
            output("PASS", **export(directory, args.out, game))
        return 0
    except (ProbeError, OSError, UnicodeError) as exc:
        reason = str(exc) if isinstance(exc, ProbeError) else "FILE_OPERATION_FAILED"
        output("FAIL", reason=reason)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
