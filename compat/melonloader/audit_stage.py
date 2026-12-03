"""Read-only, offline audit of staged Waseku MelonLoader build artifacts.

Checks that the *compiled components* exist, have PE headers and that locally
packed Il2CppInterop packages include expected framework assemblies.
Does NOT assert the installation is deployable or compatible with Data Center.
No game directories, saves, registry, plugin folders or system settings touched.
Output contains fixed relative names / hashes, not user-specific absolute paths.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile


EXPECTED_PINS = {
    "MelonLoaderSource": "982ed9981ac5b0619648a2e79bcc02fd8861db33",
    "Il2CppInteropSource": "d4535df0840963916a6bd2df2d935453e035b9eb",
    "Cpp2ILSource": "b5ad444b82267cb1e4b88b8b373c008105bdea52",
}
VERSION = "1.6.0-waseku.1"
STAGED_PE = (
    "MelonLoader/net6/MelonLoader.dll",
    "MelonLoader/Dependencies/Il2CppAssemblyGenerator/Il2CppAssemblyGenerator.dll",
    "MelonLoader/Dependencies/SupportModules/Il2Cpp.dll",
    "MelonLoader/Dependencies/Il2CppAssemblyGenerator/Cpp2IL/Cpp2IL.exe",
    "MelonLoader/Dependencies/Il2CppAssemblyGenerator/Cpp2IL/Plugins/Cpp2IL.Plugin.StrippedCodeRegSupport.dll",
)
PACKAGES = (
    ("Il2CppInterop.Common", "netstandard2.0"),
    ("Il2CppInterop.Generator", "netstandard2.1"),
    ("Il2CppInterop.Runtime", "net6.0"),
    ("Il2CppInterop.HarmonySupport", "net6.0"),
)
MAX_CHECK_BYTES = 128 * 1024 * 1024


def _is_pe(path: Path) -> bool:
    """Check DOS+PE signature only; not a runtime/assembly verifier."""
    try:
        if path.stat().st_size < 128:
            return False
        with path.open("rb") as stream:
            header = stream.read(64)
            if header[:2] != b"MZ":
                return False
            pe_offset = struct.unpack_from("<I", header, 0x3C)[0]
            if pe_offset < 64 or pe_offset + 4 > min(path.stat().st_size, 1024 * 1024):
                return False
            stream.seek(pe_offset)
            return stream.read(4) == b"PE\x00\x00"
    except (OSError, struct.error):
        return False


def _digest(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        while part := stream.read(1024 * 1024):
            sha.update(part)
    return sha.hexdigest()


def _file_info(root: Path, relative: str, kind: str) -> dict:
    file = root / relative
    result = {"relative_path": relative.replace("\\", "/"),
              "kind": kind, "ok": False}
    if not file.is_file() or file.is_symlink():
        result["problem"] = "missing_or_symlink"
        return result
    try:
        size = file.stat().st_size
        if not (128 <= size <= MAX_CHECK_BYTES):
            result["problem"] = "unexpected_file_size"
            return result
        if kind == "pe" and not _is_pe(file):
            result["problem"] = "invalid_pe_signature"
            return result
        result.update({"ok": True, "size_bytes": size, "sha256": _digest(file)})
        return result
    except OSError:
        result["problem"] = "unreadable"
        return result


def _package_info(feed: Path, name: str, framework: str) -> dict:
    relative = f"{name}.{VERSION}.nupkg"
    info = {"relative_path": f"local-nuget/{relative}", "kind": "nuget",
            "expected_framework": framework, "ok": False}
    path = feed / relative
    if not path.is_file() or path.is_symlink():
        info["problem"] = "missing_or_symlink"
        return info
    try:
        size = path.stat().st_size
        if not (128 <= size <= MAX_CHECK_BYTES):
            info["problem"] = "unexpected_file_size"
            return info
        expected = f"lib/{framework}/{name}.dll".lower()
        with zipfile.ZipFile(path, "r") as pack:
            lib_paths = [s.lower().replace("\\", "/") for s in pack.namelist()
                         if s.lower().startswith("lib/") and s.lower().endswith(".dll")]
        if expected not in lib_paths:
            info["problem"] = "expected_framework_dll_missing"
            info["found_frameworks"] = sorted({
                p.split("/")[1] for p in lib_paths if len(p.split("/")) >= 3
            })
            return info
        info.update({"ok": True, "size_bytes": size, "sha256": _digest(path)})
    except (OSError, zipfile.BadZipFile, ValueError):
        info["problem"] = "invalid_or_unreadable_nupkg"
    return info


def _manifest_info(path: Path) -> dict:
    info = {"ok": False, "version_check": False, "source_pin_check": False,
            "safety_flags_check": False}
    try:
        if not path.is_file() or path.is_symlink() or path.stat().st_size > 100_000:
            return info
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return info
    if not isinstance(data, dict):
        return info
    info["version_check"] = (
        data.get("UnityExpected") == "6000.6.10f1"
        and data.get("MetadataExpected") == 108
        and data.get("Il2CppInteropPackage") == VERSION
    )
    info["source_pin_check"] = all(data.get(k) == v for k, v in EXPECTED_PINS.items())
    info["safety_flags_check"] = (
        data.get("DSInteropFixDependency") is False
        and data.get("GameFilesModified") is False
        and data.get("GameSavesWritten") is False
    )
    info["ok"] = all((
        info["version_check"], info["source_pin_check"],
        info["safety_flags_check"],
        data.get("Status") == "EXPERIMENTAL COMPILED SOURCE CANDIDATE - NOT RUNTIME VERIFIED",
    ))
    return info


def audit(workspace: Path) -> dict:
    """Read-only; return redacted hashes and go/no-go, no absolute paths."""
    stage = workspace / "stage"
    feed = workspace / "local-nuget"
    binaries = [_file_info(stage, rel, "pe") for rel in STAGED_PE]
    packages = [_package_info(feed, name, tfm) for name, tfm in PACKAGES]
    manifest = _manifest_info(stage / "waseku-build-manifest.json")
    suspicious = []
    if stage.is_dir():
        # File *names* only: no game or third-party source content scanned.
        suspicious = [
            p.name for p in stage.rglob("*")
            if p.is_file() and "ds-interopfix" in p.name.lower()
        ][:10]

    artifacts_verified = (
        all(item["ok"] for item in binaries + packages)
        and manifest["ok"]
        and not suspicious
    )
    return {
        "audit_kind": "OFFLINE_STAGED_BINARY_INVENTORY_ONLY",
        "compiled_component_artifacts_verified": artifacts_verified,
        "components": binaries, "packages": packages, "manifest": manifest,
        "forbidden_external_fix_filenames": suspicious,
        "native_bootstrap_packaging_verified": False,
        "complete_deployment_dependency_closure_verified": False,
        "metadata_108_processed_by_game_verified": False,
        "game_startup_verified": False,
        "mod_loading_without_DS_InteropFix_verified": False,
        "installation_approved": False,
        "go_no_go_for_game_install": "NO_GO",
        "auditor_wrote_to_game": False,
        "auditor_wrote_to_stage": False,
        "notes": [
            "PE signatures and NuGet contents establish inventory only, not runtime compatibility.",
            "The original Windows x64 release also includes a native version.dll bootstrap and NativeHost that this source-only build does not produce.",
            "Runtime Class::Init and Unity 6000.6 native structures remain unverified.",
            "Never replace DLLs in the live Steam installation or edit saves based on this report.",
        ],
    }


def main() -> int:
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--workspace", type=Path, required=True,
                     help="Only the isolated WasekuMelonLoaderCompat build workspace")
    opts = arg.parse_args()
    if not opts.workspace.is_dir():
        print("Audit refused: isolated build workspace is missing.", file=sys.stderr)
        return 2
    report = audit(opts.workspace)
    print(json.dumps(report, indent=2, sort_keys=True))
    # Code 0 = compiled artifact inventory passed; NOT approval to install.
    return 0 if report["compiled_component_artifacts_verified"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
