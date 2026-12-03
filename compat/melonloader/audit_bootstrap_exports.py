"""Read-only export-name audit for the pinned Windows x64 MelonLoader NativeAOT DLL.

This never runs or loads the DLL and never writes to the workspace/game. Export
names are NOT proof of correct forwarding, managed dependency closure or startup.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import sys

UPSTREAM_DEF_GIT_BLOB = "d4ca03b78e870523fdf1bc6b036bd639adedd80c"
UPSTREAM_EXPORT_COUNT = 497
# Pinned MelonLoader.Bootstrap.csproj (same upstream commit). The project links
# libnethost via AppHostPath, which exposes get_hostfxr_path in .NET hosting.
UPSTREAM_BOOTSTRAP_PROJECT_BLOB = "779890cae5f0791fb7b47b7eab10843a0a463e3b"
HOST_API_EXPORT = "get_hostfxr_path"
MELON_PIN = "982ed9981ac5b0619648a2e79bcc02fd8861db33"
DEF_PATH = Path("MelonLoader/MelonLoader.Bootstrap/Exports.def")
BOOTSTRAP_PROJECT_PATH = Path("MelonLoader/MelonLoader.Bootstrap/MelonLoader.Bootstrap.csproj")
DLL_PATH = Path("native-candidate/version.dll")
MANIFEST_PATH = Path("native-candidate/waseku-native-manifest.json")
MAX_DLL_BYTES = 128 * 1024 * 1024
MAX_EXPORTS = 4096
REQUIRED = {"DllMain", "NativeHookAttach", "NativeHookDetach", "GetFileVersionInfoW", "VerQueryValueW"}


class ExportAuditError(ValueError):
    pass


def git_blob_id(content: bytes) -> str:
    header = f"blob {len(content)}\0".encode("ascii")
    return hashlib.sha1(header + content).hexdigest()


def parse_definitions(content: bytes) -> set[str]:
    try:
        lines = content.decode("utf-8-sig").splitlines()
    except UnicodeError as exc:
        raise ExportAuditError("invalid_exports_definition_encoding") from exc
    entries: list[str] = []
    seen_header = False
    for line in lines:
        line = line.strip()
        if not line or line.startswith(";"):
            continue
        if line == "EXPORTS" and not seen_header:
            seen_header = True
            continue
        if not seen_header:
            raise ExportAuditError("missing_exports_header")
        match = re.fullmatch(
            r"([A-Za-z_][A-Za-z_0-9]*)(?:\s*=\s*[A-Za-z_][A-Za-z_0-9]*)?(?:\s+DATA)?",
            line,
        )
        if not match:
            raise ExportAuditError("unexpected_exports_definition_syntax")
        entries.append(match.group(1))
    if not seen_header or len(entries) != len(set(entries)):
        raise ExportAuditError("invalid_or_duplicate_export_definitions")
    return set(entries)


def pe_export_names(data: bytes) -> set[str]:
    """Parse PE32+ export name/ordinal tables without executing the binary."""
    def u16(at: int) -> int:
        if at < 0 or at + 2 > len(data):
            raise ExportAuditError("truncated_pe")
        return struct.unpack_from("<H", data, at)[0]

    def u32(at: int) -> int:
        if at < 0 or at + 4 > len(data):
            raise ExportAuditError("truncated_pe")
        return struct.unpack_from("<I", data, at)[0]

    if len(data) < 512 or data[:2] != b"MZ":
        raise ExportAuditError("invalid_dos_header")
    pe = u32(0x3C)
    if pe < 64 or pe > 4096 or data[pe:pe + 4] != b"PE\0\0":
        raise ExportAuditError("invalid_pe_signature")
    machine, sections, size_opt, flags = u16(pe + 4), u16(pe + 6), u16(pe + 20), u16(pe + 22)
    opt = pe + 24
    if machine != 0x8664 or not (flags & 0x2000) or size_opt < 120 or u16(opt) != 0x20B:
        raise ExportAuditError("not_windows_x64_dll")
    if not 1 <= sections <= 96 or u32(opt + 108) < 1:
        raise ExportAuditError("invalid_pe_sections_or_data_directories")
    export_rva, export_size = u32(opt + 112), u32(opt + 116)
    if not export_rva or export_size < 40:
        raise ExportAuditError("missing_pe_export_directory")
    section_start = opt + size_opt
    if section_start + sections * 40 > len(data):
        raise ExportAuditError("truncated_section_headers")
    mappings = []
    for i in range(sections):
        at = section_start + i * 40
        virtual_size, va, raw_size, raw_at = (u32(at + k) for k in (8, 12, 16, 20))
        if raw_size and virtual_size:
            mappings.append((va, raw_size, raw_at))

    def file_offset(rva: int, length: int) -> int:
        for base, raw_size, raw_at in mappings:
            delta = rva - base
            if 0 <= delta and 0 <= length <= raw_size - delta and raw_at + delta + length <= len(data):
                return raw_at + delta
        raise ExportAuditError("export_rva_outside_file_backed_section")

    export = file_offset(export_rva, 40)
    nfunc, nname = u32(export + 20), u32(export + 24)
    if not (1 <= nname <= nfunc <= MAX_EXPORTS):
        raise ExportAuditError("invalid_export_function_counts")
    funcs = file_offset(u32(export + 28), nfunc * 4)
    name_ptrs = file_offset(u32(export + 32), nname * 4)
    ordinals = file_offset(u32(export + 36), nname * 2)
    result: set[str] = set()
    for i in range(nname):
        ordinal_index = u16(ordinals + 2 * i)
        if ordinal_index >= nfunc or u32(funcs + ordinal_index * 4) == 0:
            raise ExportAuditError("invalid_export_ordinal_or_target")
        raw_name = u32(name_ptrs + i * 4)
        at = file_offset(raw_name, 1)
        limit = min(len(data), at + 256)
        end = data.find(b"\0", at, limit)
        if end <= at:
            raise ExportAuditError("invalid_export_name")
        try:
            name = data[at:end].decode("ascii")
        except UnicodeDecodeError as exc:
            raise ExportAuditError("invalid_export_name_encoding") from exc
        if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", name) or name in result:
            raise ExportAuditError("invalid_or_duplicate_export_name")
        result.add(name)
    return result


def _source_link_contract_ok(path: Path, expected_blob: str) -> bool:
    """Recognize only the upstream-pinned static libnethost link contract.

    A stray extra named get_hostfxr_path is NOT classified as explained unless
    this unchanged .csproj itself links the libnethost library. This check is
    source provenance, not runtime/export-forwarding verification.
    """
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 100_000:
            return False
        raw = path.read_bytes()
        hashes = {git_blob_id(raw), git_blob_id(raw.replace(b"\r\n", b"\n"))}
        if expected_blob not in hashes:
            return False
        text = raw.decode("utf-8-sig")
    except (OSError, UnicodeError):
        return False
    return all((
        "libnethost$(LibExt)" in text,
        '<NativeLibrary Include="$(AppHostPath)" />' in text,
        'Microsoft.NETCore.DotNetAppHost' in text,
    ))


def _manifest_ok(path: Path) -> bool:
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 100_000:
            return False
        item = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return False
    return isinstance(item, dict) and all((
        item.get("Status") == "NATIVE_BOOTSTRAP_COMPILED_NOT_TESTED",
        item.get("MelonLoaderSource") == MELON_PIN,
        item.get("TargetArchitecture") == "win-x64",
        item.get("DSInteropFixDependency") is False,
        item.get("GameFilesModified") is False,
        item.get("GameSavesWritten") is False,
        item.get("DeploymentApproved") is False,
    ))


def audit(workspace: Path, *, source_blob: str = UPSTREAM_DEF_GIT_BLOB,
          expected_count: int = UPSTREAM_EXPORT_COUNT,
          bootstrap_project_blob: str = UPSTREAM_BOOTSTRAP_PROJECT_BLOB) -> dict:
    def_file = workspace / DEF_PATH
    dll_file = workspace / DLL_PATH
    details = {"source_definition_pinned": False, "expected_exports": 0,
               "binary_exports": 0, "missing_count": 0, "extra_count": 0,
               "missing_names": [], "extra_names": [], "error": None,
               "static_nethost_source_link_verified": False,
               "documented_nethost_extra_export": False}
    try:
        if def_file.is_symlink() or not def_file.is_file() or def_file.stat().st_size > 100_000:
            raise ExportAuditError("missing_or_untrusted_source_exports_def")
        source = def_file.read_bytes()
        # Git may normalize checkout CRLF to LF depending on core.autocrlf.
        details["source_definition_pinned"] = source_blob in {
            git_blob_id(source), git_blob_id(source.replace(b"\r\n", b"\n"))
        }
        if not details["source_definition_pinned"]:
            raise ExportAuditError("source_exports_def_differs_from_pinned_git_blob")
        expected = parse_definitions(source)
        details["expected_exports"] = len(expected)
        if len(expected) != expected_count or not REQUIRED <= expected:
            raise ExportAuditError("unexpected_pinned_export_contract")
        if dll_file.is_symlink() or not dll_file.is_file() or not 512 <= dll_file.stat().st_size <= MAX_DLL_BYTES:
            raise ExportAuditError("missing_or_untrusted_native_dll")
        exported = pe_export_names(dll_file.read_bytes())
        details["binary_exports"] = len(exported)
        missing = sorted(expected - exported)
        extras = sorted(exported - expected)
        details.update({
            "missing_count": len(missing),
            "extra_count": len(extras),
            "missing_names": missing[:15],
            "extra_names": extras[:15],
        })
    except (OSError, ExportAuditError) as exc:
        details["error"] = str(exc) if isinstance(exc, ExportAuditError) else "unreadable_file"
    details["manifest_valid"] = _manifest_ok(workspace / MANIFEST_PATH)
    all_expected_present = (
        details["error"] is None
        and details["source_definition_pinned"]
        and details["expected_exports"] == expected_count
        and details["missing_count"] == 0
        and details["manifest_valid"]
    )
    # A strict identity check must reject extras, even if every required
    # export was found. Report them so a reviewer can assess (and, only
    # after review, explicitly account for) compiler-generated names.
    passed = all_expected_present and details["extra_count"] == 0
    details["static_nethost_source_link_verified"] = _source_link_contract_ok(
        workspace / BOOTSTRAP_PROJECT_PATH, bootstrap_project_blob
    )
    details["documented_nethost_extra_export"] = (
        all_expected_present
        and details["extra_count"] == 1
        and details["extra_names"] == [HOST_API_EXPORT]
        and details["static_nethost_source_link_verified"]
    )
    known_inventory = passed or details["documented_nethost_extra_export"]
    return {
        "audit_kind": "READ_ONLY_NATIVE_EXPORT_NAME_TABLE_AUDIT",
        "all_pinned_export_names_present": all_expected_present,
        "bootstrap_public_export_names_match_pinned_source": passed,
        "bootstrap_export_inventory_explained": known_inventory,
        "details": details,
        "forwarding_behavior_verified": False,
        "dependency_closure_verified": False,
        "game_startup_verified": False,
        "metadata_108_processed_by_game_verified": False,
        "installation_approved": False,
        "go_no_go_for_game_install": "NO_GO",
        "auditor_wrote_to_game": False,
        "auditor_wrote_to_workspace": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", required=True, type=Path)
    options = parser.parse_args()
    if not options.workspace.is_dir():
        print("Export audit refused: workspace directory missing.", file=sys.stderr)
        return 2
    result = audit(options.workspace)
    print(json.dumps(result, indent=2, sort_keys=True))
    # The pinned nethost extra is documented, but never converts the strict
    # 497-name identity check to true or grants permission to run the game.
    return 0 if result["bootstrap_export_inventory_explained"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
