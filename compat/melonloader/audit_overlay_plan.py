"""Read-only, zero-copy virtual distribution layout and .NET 6 preflight.

The pinned MelonLoader bootstrap loads MelonLoader.runtimeconfig.json AND
MelonLoader.NativeHost.dll from the SAME MelonLoader/net6 directory. The
NativeHost does not need its own runtimeconfig.json. Check the combined paths
without writing/copying/installing anything and without reading game files.

Source directories must be the previously compiled stage and native-candidate.
This is NOT a full dependency/native ABI test or permission to launch the game.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys


SOURCE_ROOTS = {
    "stage": Path("stage"),
    "native": Path("native-candidate"),
}
BOOTSTRAP_HANDLER = Path("MelonLoader/MelonLoader.Bootstrap/RuntimeHandlers/Dotnet/DotnetHandler.cs")
BOOTSTRAP_HANDLER_PIN = "e7cb023c4341da1e33d20b3d8bbd4e8783f43d63"
CORE = {
    "version.dll": "native",
    "MelonLoader/net6/MelonLoader.NativeHost.dll": "native",
    "MelonLoader/net6/MelonLoader.dll": "stage",
    "MelonLoader/net6/MelonLoader.runtimeconfig.json": "stage",
    "MelonLoader/Dependencies/Il2CppAssemblyGenerator/Il2CppAssemblyGenerator.dll": "stage",
    "MelonLoader/Dependencies/SupportModules/Il2Cpp.dll": "stage",
    "MelonLoader/Dependencies/Il2CppAssemblyGenerator/Cpp2IL/Cpp2IL.exe": "stage",
    "MelonLoader/Dependencies/Il2CppAssemblyGenerator/Cpp2IL/Plugins/Cpp2IL.Plugin.StrippedCodeRegSupport.dll": "stage",
}
MAX_FILES = 4000
MAX_FILE_BYTES = 256 * 1024 * 1024
MAX_SAMPLES = 12


def git_blob_id(data: bytes) -> str:
    return hashlib.sha1(f"blob {len(data)}\0".encode("ascii") + data).hexdigest()


def source_contract(workspace: Path, expected_blob: str) -> bool:
    """Check exact upstream loader locations from an unmodified pinned source."""
    file = workspace / BOOTSTRAP_HANDLER
    try:
        if file.is_symlink() or not file.is_file() or file.stat().st_size > 100_000:
            return False
        raw = file.read_bytes()
        if expected_blob not in (git_blob_id(raw), git_blob_id(raw.replace(b"\r\n", b"\n"))):
            return False
        src = raw.decode("utf-8-sig")
    except (OSError, UnicodeError):
        return False
    return all(token in src for token in (
        'Path.Combine(managedDir, "MelonLoader.runtimeconfig.json")',
        'Path.Combine(managedDir, "MelonLoader.NativeHost.dll")',
        'Path.Combine(LoaderConfig.Current.Loader.BaseDirectory, "MelonLoader", "net6")',
        'InitializeDomain(runtimeConfigPath, nativeHostPath)',
    ))


def inventory(root: Path) -> tuple[dict[str, tuple[str, Path, int]] | None, str | None]:
    """Inventory filenames only and reject links, unsafe names and collisions."""
    if root.is_symlink() or not root.is_dir():
        return None, "missing_or_symlink_root"
    result: dict[str, tuple[str, Path, int]] = {}
    seen = 0
    try:
        for path in root.rglob("*"):
            if path.is_symlink():
                return None, "symlink_in_build_output"
            if path.is_dir():
                continue
            if not path.is_file():
                return None, "unsupported_build_output_entry"
            seen += 1
            if seen > MAX_FILES:
                return None, "too_many_build_output_files"
            name = path.relative_to(root).as_posix()
            segments = name.split("/")
            if (not name or any(
                not segment or segment in (".", "..") or
                segment.rstrip(". ") != segment or ":" in segment
                for segment in segments
            ) or len(name) > 400):
                return None, "unsafe_relative_name"
            size = path.stat().st_size
            if size < 0 or size > MAX_FILE_BYTES:
                return None, "build_output_file_size_out_of_bounds"
            folded = name.casefold()
            if folded in result:
                return None, "case_insensitive_name_collision"
            result[folded] = (name, path, size)
    except OSError:
        return None, "unreadable_build_output_directory"
    return result, None


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def installed_dotnet6(stdout: str) -> bool:
    """Parse only runtime labels, not install paths. .NET 10 does not imply 6."""
    return bool(re.search(
        r"(?m)^\s*Microsoft\.NETCore\.App 6\.\d+\.\d+\s+\[",
        stdout,
    ))


def system_runtime() -> dict:
    try:
        run = subprocess.run(
            ["dotnet", "--list-runtimes"], capture_output=True,
            timeout=10, check=False,
        )
        if run.returncode != 0:
            return {"checked": False, "net6_available": None}
        output = run.stdout.decode("utf-8", errors="replace")
        return {"checked": True, "net6_available": installed_dotnet6(output)}
    except (OSError, subprocess.TimeoutExpired):
        return {"checked": False, "net6_available": None}


def virtual_layout(workspace: Path, *, source_blob: str = BOOTSTRAP_HANDLER_PIN,
                   probe_runtime: bool = False) -> dict:
    dirs = {}
    errors = {}
    for key, rel in SOURCE_ROOTS.items():
        listing, error = inventory(workspace / rel)
        dirs[key] = listing or {}
        errors[key] = error
    source_ok = source_contract(workspace, source_blob)
    configs = workspace / SOURCE_ROOTS["stage"] / "MelonLoader/net6/MelonLoader.runtimeconfig.json"
    try:
        if configs.is_symlink() or not configs.is_file() or configs.stat().st_size > 100_000:
            runtime_tfm = None
        else:
            config = json.loads(configs.read_text(encoding="utf-8-sig"))
            opts = config.get("runtimeOptions") if isinstance(config, dict) else None
            runtime_tfm = opts.get("tfm") if isinstance(opts, dict) else None
    except (OSError, ValueError, UnicodeError):
        runtime_tfm = None

    critical = {}
    for name, wanted in CORE.items():
        key = name.casefold()
        critical[name] = {
            "source": wanted,
            "present_at_expected_source": key in dirs[wanted],
        }
    overlaps = dirs["stage"].keys() & dirs["native"].keys()
    different = []
    identical = []
    for key in sorted(overlaps):
        stage = dirs["stage"][key]
        native = dirs["native"][key]
        try:
            same = stage[2] == native[2] and sha256(stage[1]) == sha256(native[1])
        except OSError:
            same = False
        # Public fixed paths only, no user-specific file names.
        safe_label = stage[0] if stage[0] in CORE or stage[0].startswith("MelonLoader/net6/") else "(other compiled file)"
        (identical if same else different).append(safe_label)

    all_present = all(item["present_at_expected_source"] for item in critical.values())
    virtual_ready = (
        not any(errors.values()) and all_present and source_ok and runtime_tfm == "net6.0"
        and not different
    )
    return {
        "audit_kind": "READ_ONLY_ZERO_COPY_VIRTUAL_DISTRIBUTION_PREFLIGHT",
        "source_directory_errors": errors,
        "source_file_counts": {k: len(v) for k, v in dirs.items()},
        "virtual_overlay_unique_file_count": len(dirs["stage"].keys() | dirs["native"].keys()),
        "same_path_identical_file_count": len(identical),
        "same_path_different_file_count": len(different),
        "conflicting_path_samples": different[:MAX_SAMPLES],
        "critical_layout_files": critical,
        "melons_net6_runtimeconfig_framework": runtime_tfm if runtime_tfm == "net6.0" else None,
        "pinned_upstream_bootstrap_load_paths_verified": source_ok,
        "native_host_separate_runtimeconfig_required": False if source_ok else None,
        "virtual_file_layout_consistent": virtual_ready,
        "system_dotnet_runtime": system_runtime() if probe_runtime
            else {"checked": False, "net6_available": None},
        "native_imports_and_proxy_forwarding_verified": False,
        "full_dependency_closure_verified": False,
        "unity_6000_runtime_abi_verified": False,
        "game_startup_verified": False,
        "metadata_108_processed_by_game_verified": False,
        "mod_loading_without_DS_InteropFix_verified": False,
        "files_copied": 0,
        "wrote_to_workspace": False,
        "wrote_to_game": False,
        "installation_approved": False,
        "go_no_go_for_game_install": "NO_GO",
        "notes": [
            "The two compiled output folders remain separate. The overlay is virtual only.",
            "A missing NativeHost.runtimeconfig.json is expected: upstream reads MelonLoader.runtimeconfig.json.",
            "Upstream bootstrap can download .NET 6 if no compatible hostfxr is found; avoid launching until the runtime path is confirmed.",
            "A passing file layout is NOT a complete or runtime-tested loader distribution.",
        ],
    }


def main() -> int:
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--workspace", type=Path, required=True)
    arg.add_argument("--check-system-runtime", action="store_true",
                     help="Run dotnet --list-runtimes read-only and report .NET 6 availability")
    options = arg.parse_args()
    if not options.workspace.is_dir():
        print("Virtual layout inspection refused: isolated workspace missing.", file=sys.stderr)
        return 2
    report = virtual_layout(options.workspace, probe_runtime=options.check_system_runtime)
    print(json.dumps(report, indent=2, sort_keys=True))
    # No approval to install or run the game, regardless of report success.
    return 0 if report["virtual_file_layout_consistent"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
