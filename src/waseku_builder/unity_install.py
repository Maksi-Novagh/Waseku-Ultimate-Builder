"""Read-only, standard-library diagnostics for a local Unity installation.

This module does NOT execute the game, load assemblies, deserialize saves,
inject mods, read Player.log or inspect Steam identity/account files.
Reports include only relative filenames, simple booleans and a possible
Unity version string found in globalgamemanagers.
"""
from __future__ import annotations

import re
import struct
from pathlib import Path
from typing import Any

VERSION_PATTERN = re.compile(rb"(?<![0-9])(?:20[0-9]{2}|6000)\.[0-9]+\.[0-9]+[abfp][0-9]+")
MAX_VERSION_SCAN_BYTES = 2 * 1024 * 1024


class GameLayoutError(ValueError):
    """The supplied directory does not look like a Unity game installation."""


def _check_file(path: Path) -> bool:
    return path.is_file()


def _read_metadata_version(path: Path) -> int | None:
    """Read only the 8-byte IL2CPP metadata header, never deserialize the file."""
    if not path.is_file():
        return None
    with path.open("rb") as stream:
        header = stream.read(8)
    if len(header) < 8:
        return None
    magic, version = struct.unpack("<II", header)
    if magic != 0xFAB11BAF or not 1 <= version <= 1000:
        return None
    return version


def _read_unity_version(path: Path) -> str | None:
    if not path.is_file():
        return None
    with path.open("rb") as stream:
        raw = stream.read(MAX_VERSION_SCAN_BYTES)
    found = VERSION_PATTERN.search(raw)
    return found.group().decode("ascii") if found is not None else None


def inspect_install(game_dir: str | Path) -> dict[str, Any]:
    """Inspect local game files without running or changing them.

    The output intentionally excludes absolute filesystem paths, executable
    file hashes, Steam account identifiers, save contents and personal logs.
    """
    directory = Path(game_dir)
    if not directory.is_dir():
        raise GameLayoutError("Game directory does not exist or is not a directory")

    data_dirs = sorted(
        (p for p in directory.iterdir() if p.is_dir() and p.name.lower().endswith("_data")),
        key=lambda p: p.name.lower(),
    )
    if not data_dirs:
        raise GameLayoutError("No Unity *_Data folder detected in this directory")

    exes = sorted(
        (p.name for p in directory.iterdir() if p.is_file() and p.suffix.lower() == ".exe"),
        key=str.lower,
    )
    matched = [
        p for p in data_dirs
        if any(exe[:-4].lower() + "_data" == p.name.lower() for exe in exes)
    ]
    chosen = matched[0] if matched else data_dirs[0]
    metadata = chosen / "il2cpp_data" / "Metadata" / "global-metadata.dat"
    game_assembly = directory / "GameAssembly.dll"
    managed_assembly = chosen / "Managed" / "Assembly-CSharp.dll"
    unity_player = directory / "UnityPlayer.dll"
    melon_dir = directory / "MelonLoader"

    has_il2cpp = _check_file(metadata) and _check_file(game_assembly)
    has_mono = _check_file(managed_assembly)
    if has_il2cpp:
        backend = "IL2CPP"
    elif has_mono:
        backend = "Mono"
    else:
        backend = "unknown"

    warnings: list[str] = []
    if len(data_dirs) > 1:
        warnings.append("Multiple Unity *_Data folders found; inspect selected_data_folder.")
    if backend == "unknown":
        warnings.append("Scripting backend not established; do not choose a mod loader yet.")
    if has_mono and has_il2cpp:
        warnings.append("Managed assembly is also present; IL2CPP evidence takes precedence.")
    version = _read_unity_version(chosen / "globalgamemanagers")
    if version is None:
        warnings.append("Unity version not found in the initial part of globalgamemanagers.")

    metadata_version = _read_metadata_version(metadata)
    if has_il2cpp and metadata_version is None:
        warnings.append("IL2CPP metadata header could not be recognized.")
    if metadata_version is not None and metadata_version > 106:
        warnings.append(
            f"Metadata version {metadata_version} exceeds the maximum 106 "
            "of bundled Cpp2IL 2022.1.0-pre-release.21; interop generation "
            "is known to fail with this tool version."
        )

    return {
        "schema_version": 1,
        "mode": "read-only, no execution",
        "game_directory_included": False,
        "executables": exes,
        "data_folders": [p.name for p in data_dirs],
        "selected_data_folder": chosen.name,
        "unity_version_candidate": version,
        "il2cpp_metadata_version_candidate": metadata_version,
        "scripting_backend_candidate": backend,
        "files_present": {
            "UnityPlayer.dll": _check_file(unity_player),
            "GameAssembly.dll": _check_file(game_assembly),
            "il2cpp_data/Metadata/global-metadata.dat": _check_file(metadata),
            "Managed/Assembly-CSharp.dll": has_mono,
            "globalgamemanagers": _check_file(chosen / "globalgamemanagers"),
        },
        "melonloader_directory_present": melon_dir.is_dir(),
        "mods_directory_present": (directory / "Mods").is_dir(),
        "warnings": warnings,
        "has_written_anything": False,
    }
