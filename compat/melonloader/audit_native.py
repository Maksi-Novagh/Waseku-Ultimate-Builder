"""Read-only inventory of a PINNED MelonLoader NativeHost + NativeAOT build.

Never imports or loads version.dll, runs the game, modifies installation or
mod directories, touches user saves, or grants deployment permission.
No absolute user paths appear in reports. This tests PE signatures and the
native PE32+ export directory (NOT the correctness of forwarded exports).
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys


NATIVE_RELATIVE_PATHS = (
    "version.dll",
    "MelonLoader/net6/MelonLoader.NativeHost.dll",
)
SOURCE_PIN = "982ed9981ac5b0619648a2e79bcc02fd8861db33"
MAX_FILE_BYTES = 128 * 1024 * 1024
MANIFEST = "waseku-native-manifest.json"


def inspect_pe(path: Path, require_native_x64_exports: bool = False) -> dict:
    info = {"ok": False}
    try:
        if path.is_symlink() or not path.is_file():
            info["problem"] = "missing_or_symlink"
            return info
        size = path.stat().st_size
        if not (256 <= size <= MAX_FILE_BYTES):
            info["problem"] = "size_out_of_bounds"
            return info
        with path.open("rb") as stream:
            dos = stream.read(64)
            if len(dos) < 64 or dos[:2] != b"MZ":
                info["problem"] = "invalid_dos_header"
                return info
            peoff = struct.unpack_from("<I", dos, 0x3C)[0]
            if not (64 <= peoff <= 4096 and peoff + 256 <= size):
                info["problem"] = "invalid_pe_offset"
                return info
            stream.seek(peoff)
            pe = stream.read(256)
            if pe[:4] != b"PE\x00\x00":
                info["problem"] = "invalid_pe_signature"
                return info
            machine = struct.unpack_from("<H", pe, 4)[0]
            optional_bytes = struct.unpack_from("<H", pe, 20)[0]
            optional_magic = struct.unpack_from("<H", pe, 24)[0]
            # Data directory starts 112 bytes after PE32+ optional header.
            # The native bootstrap must be an x64 PE32+ DLL with exports.
            if require_native_x64_exports:
                if machine != 0x8664 or optional_magic != 0x20B or optional_bytes < 120:
                    info["problem"] = "not_native_x64_pe32plus"
                    return info
                # File characteristics IMAGE_FILE_DLL = 0x2000.
                characteristics = struct.unpack_from("<H", pe, 22)[0]
                if not (characteristics & 0x2000):
                    info["problem"] = "not_a_dll"
                    return info
                num_dirs = struct.unpack_from("<I", pe, 24 + 108)[0]
                export_rva, export_size = struct.unpack_from("<II", pe, 24 + 112)
                if num_dirs < 1 or export_rva == 0 or export_size < 40:
                    info["problem"] = "missing_native_exports_directory"
                    return info
            else:
                if machine not in (0x14C, 0x8664) or optional_magic not in (0x10B, 0x20B):
                    info["problem"] = "unknown_managed_pe_format"
                    return info
        sha256 = hashlib.sha256()
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                sha256.update(chunk)
        info.update({"ok": True, "size_bytes": size, "sha256": sha256.hexdigest(),
                     "pe_machine": f"0x{machine:04x}"})
        if require_native_x64_exports:
            info["has_pe_export_directory"] = True
        return info
    except (OSError, struct.error):
        info["problem"] = "unreadable_or_truncated"
        return info


def _check_manifest(path: Path) -> dict:
    result = {"ok": False}
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 100_000:
            return result
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return result
    if not isinstance(raw, dict):
        return result
    result["ok"] = (
        raw.get("Status") == "NATIVE_BOOTSTRAP_COMPILED_NOT_TESTED"
        and raw.get("MelonLoaderSource") == SOURCE_PIN
        and raw.get("TargetArchitecture") == "win-x64"
        and raw.get("NativeHostFramework") == "net6"
        and raw.get("BootstrapFramework") == "net9"
        and raw.get("DSInteropFixDependency") is False
        and raw.get("GameFilesModified") is False
        and raw.get("GameSavesWritten") is False
        and raw.get("DeploymentApproved") is False
    )
    return result


def audit_native(workspace: Path) -> dict:
    """File checks only; even success is deliberately not permission to install."""
    candidate = workspace / "native-candidate"
    entries = []
    for rel in NATIVE_RELATIVE_PATHS:
        info = inspect_pe(candidate / rel,
                          require_native_x64_exports=(rel == "version.dll"))
        info["relative_path"] = "native-candidate/" + rel
        entries.append(info)
    manifest = _check_manifest(candidate / MANIFEST)
    forbidden = []
    if candidate.is_dir() and not candidate.is_symlink():
        forbidden = sorted({
            p.name for p in candidate.rglob("*")
            if p.is_file() and "ds-interopfix" in p.name.lower()
        })[:10]
    all_files_ok = all(entry["ok"] for entry in entries) and manifest["ok"] and not forbidden
    return {
        "audit_kind": "OFFLINE_NATIVE_CANDIDATE_PE_HEADER_CHECK_ONLY",
        "native_candidate_file_inventory_verified": all_files_ok,
        "components": entries,
        "manifest": manifest,
        "forbidden_external_fix_filenames": forbidden,
        "native_exports_correctness_verified": False,
        "complete_dependency_closure_verified": False,
        "generated_interop_valid_for_game_verified": False,
        "metadata_108_processed_by_game_verified": False,
        "game_launch_verified": False,
        "mod_loading_without_DS_InteropFix_verified": False,
        "installation_approved": False,
        "go_no_go_for_game_install": "NO_GO",
        "game_files_modified": False,
        "game_saves_written": False,
        "notes": [
            "The native PE export directory presence is NOT proof that proxy exports forward correctly.",
            "The NativeHost binary is not a complete or runtime-verified loader distribution.",
            "All real game installation, Unity 6000.6 Class::Init and save/reload gates remain pending.",
        ],
    }


def main() -> int:
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--workspace", type=Path, required=True)
    opt = arg.parse_args()
    if not opt.workspace.is_dir():
        print("Native audit refused: workspace directory missing.", file=sys.stderr)
        return 2
    report = audit_native(opt.workspace)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["native_candidate_file_inventory_verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
