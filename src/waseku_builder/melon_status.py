"""Read-only MelonLoader startup status, excluding private log contents.

This never launches the game or loads plugins. Reports only summary markers
from a bounded tail of the newest local MelonLoader log.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .unity_install import inspect_install

LOG_TAIL_LIMIT = 1024 * 1024
LOG_ENTRY_LIMIT = 100
VERSION = re.compile(rb"\bMelonLoader\s+(?:v|version\s+)?(\d+\.\d+\.\d+(?:[-+][\w.-]+)?)", re.I)
ERROR = re.compile(rb"\[(?:error|fatal)\]|\b(?:fatal exception|unhandled exception)\b", re.I)
WARNING = re.compile(rb"\[(?:warning|warn)\]", re.I)
PROXY_NAMES = ("version.dll", "winhttp.dll", "winmm.dll", "dinput8.dll", "dinput.dll")


def _logs(directory: Path) -> list[Path]:
    paths = [directory / "Latest.log", directory / "Logs" / "Latest.log"]
    logs = directory / "Logs"
    if logs.is_dir():
        paths.extend(p for p in logs.iterdir() if p.is_file() and p.suffix.lower() == ".log")
    return list({str(p): p for p in paths if p.is_file()}.values())


def inspect_loader(game_dir: str | Path) -> dict[str, Any]:
    """Return a privacy-preserving MelonLoader diagnostic for a local Unity game."""
    root = Path(game_dir)
    layout = inspect_install(root)
    melon = root / "MelonLoader"
    candidates = _logs(melon) if melon.is_dir() else []
    newest = max(candidates, key=lambda p: p.stat().st_mtime) if candidates else None
    summary = {
        "schema_version": 1,
        "mode": "read-only: no game launch, no code injection",
        "scripting_backend_candidate": layout["scripting_backend_candidate"],
        "unity_version_candidate": layout["unity_version_candidate"],
        "il2cpp_metadata_version_candidate": layout["il2cpp_metadata_version_candidate"],
        "melonloader_directory_present": melon.is_dir(),
        "proxy_dll_names_present": [name for name in PROXY_NAMES if (root / name).is_file()],
        "log_found": newest is not None,
        "log_bytes_read": 0,
        "log_mentions_melonloader": False,
        "log_mentions_il2cpp": False,
        "melonloader_version_candidate": None,
        "error_marker_count_in_log_tail": 0,
        "warning_marker_count_in_log_tail": 0,
        "fully_loaded_verified": False,
        "game_startup_verified": False,
        "game_save_modified": False,
        "warnings": [],
    }
    summary["warnings"].extend(
        msg for msg in layout["warnings"] if "Metadata version " in msg
    )
    if newest is None:
        summary["warnings"].append("No MelonLoader log found. Installation and startup are not confirmed.")
        return summary
    with newest.open("rb") as stream:
        length = newest.stat().st_size
        if length > LOG_TAIL_LIMIT:
            stream.seek(length - LOG_TAIL_LIMIT)
        content = stream.read(LOG_TAIL_LIMIT)
    summary["log_bytes_read"] = len(content)
    summary["log_mentions_melonloader"] = b"melonloader" in content.lower()
    summary["log_mentions_il2cpp"] = b"il2cpp" in content.lower()
    found = VERSION.search(content)
    if found:
        summary["melonloader_version_candidate"] = found.group(1).decode("ascii", errors="replace")
    lines = content.splitlines()[-LOG_ENTRY_LIMIT:]
    summary["error_marker_count_in_log_tail"] = sum(bool(ERROR.search(line)) for line in lines)
    summary["warning_marker_count_in_log_tail"] = sum(bool(WARNING.search(line)) for line in lines)
    if not summary["log_mentions_melonloader"]:
        summary["warnings"].append("The latest log does not mention MelonLoader; startup is unconfirmed.")
    if summary["error_marker_count_in_log_tail"]:
        summary["warnings"].append("Latest log tail contains error markers; inspect privately before continuing.")
    if length > LOG_TAIL_LIMIT:
        summary["warnings"].append("Log is large; only the last 1 MiB was inspected.")
    return summary
