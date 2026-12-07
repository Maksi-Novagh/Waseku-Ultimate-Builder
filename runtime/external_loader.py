"""Read-only external loader inventory for Data Center.

This command does NOT load DLLs, install WMR, alter the game, edit dlllist.txt,
or waive existing MelonLoader proxy-conflict gates. It deliberately does not
attempt to integrate with a third-party loader's authentication behavior.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import stat

PROXIES = ("winhttp.dll", "winmm.dll", "version.dll")
MAX_LIST_BYTES = 65536
MAX_DLL_BYTES = 128 * 1024 * 1024


def regular_file(path: Path) -> bool:
    try:
        return not path.is_symlink() and stat.S_ISREG(path.lstat().st_mode)
    except FileNotFoundError:
        return False


def file_info(path: Path) -> dict:
    item = {"name": path.name, "present": path.exists() or path.is_symlink(),
            "regular_file": regular_file(path), "sha256": None, "bytes": None}
    if not item["regular_file"]:
        return item
    size = path.stat().st_size
    item["bytes"] = size
    if size > MAX_DLL_BYTES:
        item["warning"] = "OVERSIZED_FILE_NOT_HASHED"
        return item
    h = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                h.update(chunk)
        item["sha256"] = h.hexdigest()
    except OSError:
        item["warning"] = "FILE_COULD_NOT_BE_READ"
    return item


def inspect(game: Path, workspace: Path | None = None) -> dict:
    if game.is_symlink() or not game.is_dir() or not regular_file(game / "Data Center.exe"):
        raise ValueError("INVALID_GAME_DIRECTORY")
    proxies = [file_info(game / name) for name in PROXIES]
    list_file = game / "dlllist.txt"
    entries: list[dict] = []
    issues: list[str] = []
    list_present = list_file.exists() or list_file.is_symlink()
    if list_present:
        if not regular_file(list_file) or list_file.stat().st_size > MAX_LIST_BYTES:
            issues.append("UNSAFE_OR_OVERSIZED_DLLLIST")
        else:
            try:
                raw = list_file.read_text(encoding="utf-8-sig")
            except (UnicodeError, OSError):
                issues.append("DLLLIST_NOT_READABLE_AS_UTF8")
            else:
                for value in raw.splitlines():
                    value = value.strip()
                    if not value or value.startswith(("#", ";")):
                        continue
                    # An absolute or relative path could escape the game directory.
                    if (len(value) > 255 or "/" in value or "\\" in value
                            or ":" in value or value in {".", ".."}
                            or not value.lower().endswith(".dll")):
                        issues.append("UNSAFE_DLLLIST_ENTRY")
                        entries.append({"name": value[:255], "valid_name": False})
                        continue
                    item = file_info(game / value)
                    item["valid_name"] = True
                    entries.append(item)
                    if not item["regular_file"]:
                        issues.append("LISTED_DLL_MISSING_OR_UNSAFE")
    present_alternates = [p["name"] for p in proxies if p["present"] and p["name"] != "version.dll"]
    if present_alternates:
        issues.append("ALTERNATE_PROXY_REQUIRES_REVIEW")
    if any(p["present"] and not p["regular_file"] for p in proxies):
        issues.append("PROXY_IS_NOT_REGULAR_FILE")
    if (game / ".waseku-live-loader-backup").exists():
        issues.append("EXISTING_LOADER_BACKUP_REQUIRES_REVIEW")
    if (game / "UserData/Wmr/host-install.json").exists():
        issues.append("EXISTING_WMR_HOST_JOURNAL_REQUIRES_REVIEW")
    if any(e.get("name", "").lower() in PROXIES for e in entries):
        issues.append("RECURSIVE_PROXY_LISTING_REQUIRES_REVIEW")
    candidate = None
    if workspace is not None:
        candidate = file_info(workspace / "native-candidate/version.dll")
    return {
        "schema": "wmr.external-loader.inventory.v1",
        "mode": "read_only",
        "game_executable": "Data Center.exe",
        "proxies": proxies,
        "dlllist_present": list_present,
        "dlllist_entries": entries,
        "native_bootstrap_candidate": candidate,
        "issues": sorted(set(issues)),
        "integration_status": "NOT_IMPLEMENTED",
        "can_install": False,
        "can_chainload": False,
        "game_files_changed": False,
        "game_saves_read_or_written": False,
        "next_step": "Review loader behavior and bootstrap entrypoints independently; do not modify dlllist.txt or bypass existing preflight",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["inspect"])
    parser.add_argument("--game-dir", type=Path, required=True)
    parser.add_argument("--workspace", type=Path)
    args = parser.parse_args()
    try:
        result = inspect(args.game_dir, args.workspace)
    except (ValueError, OSError):
        result = {"schema": "wmr.external-loader.inventory.v1",
                  "result": "FAIL", "reason": "INVALID_OR_UNREADABLE_GAME",
                  "game_files_changed": False}
        print(json.dumps(result, indent=2))
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
