"""Read-only static Windows PE import audit and pinned proxy forwarding SOURCE check.

No LoadLibrary, external tools, game access, copying, build or registry writes.
This is ONLY an import-name inventory plus source provenance. Forwarded-export
behaviour, Windows symbol resolution, DLL search order and runtime IL2CPP safety
CANNOT be inferred from these checks. Installation always remains NO_GO.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import sys


NATIVE_FILE = Path("native-candidate/version.dll")
PROXY_SOURCES = {
    "MelonLoader.Bootstrap/Proxy/ProxyResolver.cs":
        "d8a4010dcf879270188e6d8b2f440473e008706d",
    "MelonLoader.Bootstrap/Proxy/ProxyMap.cs":
        "c5de75d38a6c72d92954d309f23eb3086cf2bb5c",
    "MelonLoader.Bootstrap/Exports.cs":
        "bdbbf6877ff6a37a47a2b3c87934ce13ccc808e5",
}
MAX_NATIVE_BYTES = 128 * 1024 * 1024
MAX_IMPORT_MODULES = 256
MAX_NAME_BYTES = 128
MAX_REPORT_NAMES = 30
MODULE_NAME = re.compile(r"[A-Za-z0-9._+\-]{1,128}\.dll", re.ASCII | re.I)
SYSTEM_DLLS = {
    "advapi32.dll", "bcrypt.dll", "bcryptprimitives.dll",
    "combase.dll", "crypt32.dll", "dbghelp.dll", "gdi32.dll", "gdi32full.dll",
    "imm32.dll", "iphlpapi.dll", "kernel32.dll", "kernelbase.dll",
    "msvcrt.dll", "ncrypt.dll", "ntdll.dll", "ole32.dll", "oleaut32.dll",
    "rpcrt4.dll", "secur32.dll", "setupapi.dll", "shell32.dll",
    "shlwapi.dll", "user32.dll", "userenv.dll", "uxtheme.dll",
    "winhttp.dll", "ws2_32.dll", "normaliz.dll", "ucrtbase.dll",
    "vcruntime140.dll", "vcruntime140_1.dll", "msvcp140.dll",
}
# DbgHelp.dll (PE debugging) is documented by Microsoft and ships with
# Windows: https://learn.microsoft.com/en-us/windows/win32/debug/dbghelp-versions
# NCrypt.dll is the documented Windows CNG key-storage API:
# https://learn.microsoft.com/en-us/windows/win32/api/ncrypt/nf-ncrypt-ncryptisalgsupported
# IMPORTANT: This is ONLY a list of documented DLL *name candidates*.
# It is NOT a security trust list: DLL provenance, search order, exports,
# Authenticode and runtime binding are all UNVERIFIED by this offline tool.


class PEImportError(ValueError):
    pass


def git_blob_id(data: bytes) -> str:
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def source_contract(workspace: Path, pins: dict[str, str] = PROXY_SOURCES) -> bool:
    root = workspace / "MelonLoader"
    source: dict[str, str] = {}
    try:
        for relative, sha in pins.items():
            path = root / relative
            if (path.is_symlink() or not path.is_file()
                    or path.stat().st_size > 100_000):
                return False
            raw = path.read_bytes()
            if sha not in (git_blob_id(raw), git_blob_id(raw.replace(b"\r\n", b"\n"))):
                return False
            source[relative] = raw.decode("utf-8-sig")
    except (OSError, UnicodeError):
        return False

    resolver = source.get("MelonLoader.Bootstrap/Proxy/ProxyResolver.cs", "")
    mapping = source.get("MelonLoader.Bootstrap/Proxy/ProxyMap.cs", "")
    exports = source.get("MelonLoader.Bootstrap/Exports.cs", "")
    return all((
        "ProxyResolver.Init(hModule)" in exports,
        "FileName = \"version\"" in mapping,
        "ProxyFuncs = typeof(VersionExports)" in mapping,
        "LoadModuleFromLocalCopy(basePath, ourName, \"_original\"" in resolver,
        "LoadModuleFromSystemCopy(ourName" in resolver,
        "Environment.SpecialFolder.System" in resolver,
        "NativeFunc.TryGetExport(ourHandle, export" in resolver,
        "NativeFunc.TryGetExport(ogHandle, export" in resolver,
        "VirtualProtect(ourExport" in resolver,
        "AssembleJump(theirExport)" in resolver,
    ))


def pe_imports(data: bytes) -> dict[str, list[str]]:
    """Parse PE32+ import and delay-import descriptors, not the IAT calls."""
    def u16(at: int) -> int:
        if at < 0 or at + 2 > len(data):
            raise PEImportError("truncated_pe_header")
        return struct.unpack_from("<H", data, at)[0]

    def u32(at: int) -> int:
        if at < 0 or at + 4 > len(data):
            raise PEImportError("truncated_pe_header")
        return struct.unpack_from("<I", data, at)[0]

    if len(data) < 512 or data[:2] != b"MZ":
        raise PEImportError("invalid_dos_header")
    pe = u32(0x3C)
    if not 64 <= pe <= 4096 or data[pe:pe + 4] != b"PE\x00\x00":
        raise PEImportError("invalid_pe_signature")
    sections = u16(pe + 6)
    size_opt = u16(pe + 20)
    opt = pe + 24
    if (u16(pe + 4) != 0x8664 or not u16(pe + 22) & 0x2000
            or u16(opt) != 0x20B or not 1 <= sections <= 96):
        raise PEImportError("not_an_x64_windows_dll")
    if size_opt < 224 or u32(opt + 108) < 14:
        raise PEImportError("insufficient_pe_data_directories")
    hdr = opt + size_opt
    if hdr + sections * 40 > len(data):
        raise PEImportError("truncated_section_headers")
    mappings = []
    for i in range(sections):
        at = hdr + i * 40
        virtual_address, raw_size, file_address = (u32(at + k) for k in (12, 16, 20))
        if raw_size:
            mappings.append((virtual_address, raw_size, file_address))

    def off(rva: int, length: int) -> int:
        for base, size, file_at in mappings:
            delta = rva - base
            if (delta >= 0 and length >= 0 and delta + length <= size
                    and file_at + delta + length <= len(data)):
                return file_at + delta
        raise PEImportError("invalid_import_rva")

    def cstring(rva: int) -> str:
        start = off(rva, 1)
        end = data.find(b"\0", start, min(start + MAX_NAME_BYTES + 1, len(data)))
        if end <= start:
            raise PEImportError("invalid_import_module_name")
        try:
            name = data[start:end].decode("ascii").lower()
        except UnicodeDecodeError as exc:
            raise PEImportError("nonascii_import_module_name") from exc
        if not MODULE_NAME.fullmatch(name):
            raise PEImportError("unsafe_or_invalid_import_module_name")
        return name

    def descriptors(rva: int, size: int, *, delayed: bool) -> list[str]:
        if not rva and not size:
            return []
        width = 32 if delayed else 20
        if not rva or size < width or size > 65536:
            raise PEImportError("invalid_import_directory")
        start = off(rva, size)
        names: list[str] = []
        terminated = False
        for i in range(min(size // width, MAX_IMPORT_MODULES + 1)):
            at = start + i * width
            values = struct.unpack_from("<8I" if delayed else "<5I", data, at)
            if not any(values):
                terminated = True
                break
            if len(names) >= MAX_IMPORT_MODULES:
                raise PEImportError("excessive_import_descriptors")
            if delayed:
                # IMAGE_DELAYLOAD_DESCRIPTOR name is an RVA only if dlattrRva=1.
                if not values[0] & 1:
                    raise PEImportError("unsupported_va_based_delay_import")
                name_rva = values[1]
            else:
                name_rva = values[3]
            names.append(cstring(name_rva))
        if not terminated:
            raise PEImportError("unterminated_import_descriptors")
        return sorted(set(names))

    return {
        "ordinary": descriptors(u32(opt + 120), u32(opt + 124), delayed=False),
        "delayed": descriptors(u32(opt + 112 + 13*8), u32(opt + 116 + 13*8),
                               delayed=True),
    }


def is_system_name_candidate(name: str) -> bool:
    return name in SYSTEM_DLLS or name.startswith(("api-ms-win-", "ext-ms-win-"))


def audit(workspace: Path, *, source_pins: dict[str, str] = PROXY_SOURCES) -> dict:
    proxy_source_ok = source_contract(workspace, source_pins)
    file = workspace / NATIVE_FILE
    imported: dict[str, list[str]] = {"ordinary": [], "delayed": []}
    error = None
    try:
        if file.is_symlink() or not file.is_file():
            raise PEImportError("missing_native_bootstrap")
        size = file.stat().st_size
        if not 512 <= size <= MAX_NATIVE_BYTES:
            raise PEImportError("unexpected_native_binary_size")
        imported = pe_imports(file.read_bytes())
        if not imported["ordinary"]:
            raise PEImportError("no_native_import_descriptors")
    except OSError:
        error = "unreadable_native_binary"
    except PEImportError as exc:
        error = str(exc)

    combined = sorted(set(imported["ordinary"] + imported["delayed"]))
    other = sorted(name for name in combined if not is_system_name_candidate(name))
    self_import = "version.dll" in combined
    parsed = error is None
    return {
        "audit_kind": "READ_ONLY_WINDOWS_PE_IMPORT_NAMES_AND_PROXY_SOURCE",
        "x64_import_tables_parsed": parsed,
        "error": error,
        "ordinary_import_modules": imported["ordinary"][:MAX_REPORT_NAMES],
        "ordinary_import_module_count": len(imported["ordinary"]),
        "delay_import_modules": imported["delayed"][:MAX_REPORT_NAMES],
        "delay_import_module_count": len(imported["delayed"]),
        "non_allowlisted_import_module_candidates": other[:MAX_REPORT_NAMES],
        "non_allowlisted_import_module_count": len(other),
        "contains_version_dll_self_import": self_import,
        "pinned_upstream_proxy_forwarding_SOURCE_verified": proxy_source_ok,
        "import_name_inventory_requires_review": (
            not parsed or not proxy_source_ok or bool(other) or self_import
        ),
        "native_import_bindings_verified": False,
        "proxy_jump_forwarding_runtime_verified": False,
        "windows_dll_search_order_verified": False,
        "unity_6000_runtime_abi_verified": False,
        "metadata_108_processed_by_game_verified": False,
        "game_startup_verified": False,
        "installation_approved": False,
        "go_no_go_for_game_install": "NO_GO",
        "wrote_to_workspace": False,
        "wrote_to_game": False,
        "notes": [
            "The pinned upstream source intends to forward version.dll exports through ProxyResolver.",
            "Import module names are not proof that any function can be linked or resolved at runtime.",
            "An allowlisted DLL name is not a trusted signature or actual import resolution check.",
            "No real game, Windows DLLs, callbacks or native hooks are executed by this audit.",
        ],
    }


def main() -> int:
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--workspace", type=Path, required=True)
    opt = arg.parse_args()
    if not opt.workspace.is_dir():
        print("Static PE import inspection refused: workspace directory missing.", file=sys.stderr)
        return 2
    report = audit(opt.workspace)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if (report["x64_import_tables_parsed"] and
                 report["pinned_upstream_proxy_forwarding_SOURCE_verified"] and
                 not report["import_name_inventory_requires_review"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
