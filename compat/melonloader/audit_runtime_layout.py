"""Read-only .NET runtime dependency and artifact layout diagnostic.

Inspects only known files in the local, pinned source-build workspace.
Does NOT run binaries, invoke the game, download/install anything, hash huge
directories, copy artifacts, edit saves, or certify deployment readiness.

The two build outputs are *not* merged into a game-ready distribution.
We report .deps.json package DLL candidates as on-disk evidence only; this
is NOT a full native/managed binding, .NET hosting or IL2CPP compatibility audit.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path, PurePosixPath
import re
import sys


DIRS = {
    "stage_net6": Path("stage/MelonLoader/net6"),
    "native_net6": Path("native-candidate/MelonLoader/net6"),
    "cpp2il": Path("stage/MelonLoader/Dependencies/Il2CppAssemblyGenerator/Cpp2IL"),
}
DEP_MANIFESTS = {
    "melonloader": ("stage_net6", "MelonLoader.deps.json"),
    "native_host": ("native_net6", "MelonLoader.NativeHost.deps.json"),
    "cpp2il": ("cpp2il", "Cpp2IL.deps.json"),
}
DOTNET_CONFIGS = {
    "cpp2il": ("cpp2il", "Cpp2IL.runtimeconfig.json"),
    "native_host": ("native_net6", "MelonLoader.NativeHost.runtimeconfig.json"),
    "melonloader": ("stage_net6", "MelonLoader.runtimeconfig.json"),
}
MAX_JSON_BYTES = 16 * 1024 * 1024
MAX_SNAPSHOT_FILES = 4000
MAX_REPORT_LIST = 20
SAFE_NAME = re.compile(r"[A-Za-z0-9._+\-]{1,150}\.dll$", re.ASCII)


def read_json(path: Path) -> dict | None:
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_JSON_BYTES:
            return None
        obj = json.loads(path.read_text(encoding="utf-8-sig"))
        return obj if isinstance(obj, dict) else None
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None


def local_files(folder: Path) -> set[str] | None:
    """Filename-only inventory of a fixed build output directory."""
    if folder.is_symlink() or not folder.is_dir():
        return None
    try:
        result = set()
        for i, path in enumerate(folder.iterdir()):
            if i >= MAX_SNAPSHOT_FILES:
                return None
            if path.is_file() and not path.is_symlink():
                result.add(path.name.lower())
        return result
    except OSError:
        return None


def package_assets(deps: dict) -> tuple[set[str], str | None]:
    """Get basename-only DLL assets for package/runtime libraries in deps.json."""
    targets = deps.get("targets")
    libraries = deps.get("libraries")
    runtime_target = deps.get("runtimeTarget")
    if not isinstance(targets, dict) or not isinstance(libraries, dict):
        return set(), "unexpected_deps_format"
    target = runtime_target.get("name") if isinstance(runtime_target, dict) else None
    if not isinstance(target, str) or target not in targets:
        if len(targets) != 1:
            return set(), "ambiguous_runtime_target"
        target = next(iter(targets))
    depset = targets[target]
    if not isinstance(depset, dict):
        return set(), "invalid_runtime_target"
    names: set[str] = set()
    for package_id, assets in depset.items():
        library = libraries.get(package_id)
        if not isinstance(library, dict) or library.get("type") != "package":
            continue
        if not isinstance(assets, dict):
            return set(), "malformed_package_assets"
        runtime = assets.get("runtime", {})
        runtime_targets = assets.get("runtimeTargets", {})
        if not isinstance(runtime, dict) or not isinstance(runtime_targets, dict):
            return set(), "malformed_runtime_assets"
        for raw in list(runtime) + list(runtime_targets):
            if (not isinstance(raw, str) or "\\" in raw or raw.startswith("/")
                    or any(piece in (".", "..") for piece in PurePosixPath(raw).parts)):
                return set(), "unexpected_asset_path"
            basename = PurePosixPath(raw).name
            if SAFE_NAME.fullmatch(basename):
                names.add(basename.lower())
    return names, None


def inspect(workspace: Path) -> dict:
    roots = {name: workspace / relative for name, relative in DIRS.items()}
    files = {name: local_files(folder) for name, folder in roots.items()}
    directories = {
        name: {"present": names is not None, "immediate_file_count": len(names or ())}
        for name, names in files.items()
    }
    package_checks: dict[str, dict] = {}
    missing_total = 0
    external_total = 0
    for label, (folder, filename) in DEP_MANIFESTS.items():
        path = roots[folder] / filename
        deps = read_json(path)
        outcome = {"relative_path": str(DIRS[folder] / filename).replace("\\", "/"),
                   "manifest_available": deps is not None}
        if deps is None:
            outcome.update({"check_complete": False, "error": "missing_or_unreadable_deps_json"})
        else:
            required, error = package_assets(deps)
            if error:
                outcome.update({"check_complete": False, "error": error})
            else:
                local = files.get(folder) or set()
                # Only allow the other net6 build directory as another future
                # packaging source. Cpp2IL is self-contained and isolated.
                alternate = (
                    files.get("native_net6" if folder == "stage_net6" else "stage_net6") or set()
                    if folder != "cpp2il" else set()
                )
                unresolved = sorted(required - local - alternate)
                present_only_in_other = sorted((required - local) & alternate)
                outcome.update({
                    "check_complete": True,
                    "package_dll_asset_count": len(required),
                    "unresolved_package_dll_count": len(unresolved),
                    "unresolved_package_dlls": unresolved[:MAX_REPORT_LIST],
                    "package_dlls_in_other_unmerged_net6_output_count": len(present_only_in_other),
                    "package_dlls_in_other_output_sample": present_only_in_other[:MAX_REPORT_LIST],
                })
                missing_total += len(unresolved)
                external_total += len(present_only_in_other)
        package_checks[label] = outcome

    configs = {}
    for label, (folder, filename) in DOTNET_CONFIGS.items():
        obj = read_json(roots[folder] / filename)
        runtime_opts = obj.get("runtimeOptions") if obj is not None else None
        tfm = runtime_opts.get("tfm") if isinstance(runtime_opts, dict) else None
        configs[label] = {
            "relative_path": str(DIRS[folder] / filename).replace("\\", "/"),
            "present": obj is not None,
            "declared_framework": tfm if isinstance(tfm, str) and len(tfm) < 60 else None,
        }

    all_parsed = all(x.get("check_complete", False) for x in package_checks.values())
    return {
        "audit_kind": "READ_ONLY_DOTNET_DEPS_LAYOUT_DIAGNOSTIC",
        "output_directories": directories,
        "package_runtime_manifests": package_checks,
        "dotnet_runtime_configs": configs,
        "package_dlls_not_found_in_known_output_directories": missing_total,
        "package_dlls_present_only_in_other_unmerged_output": external_total,
        "package_manifest_inspection_completed": all_parsed,
        "native_import_binding_verified": False,
        "native_bootstrap_and_managed_stage_assembled": False,
        "full_dependency_closure_verified": False,
        "game_startup_verified": False,
        "mod_loading_without_DS_InteropFix_verified": False,
        "installation_approved": False,
        "go_no_go_for_game_install": "NO_GO",
        "wrote_to_game": False,
        "wrote_to_workspace": False,
        "notes": [
            "The original stage and native-candidate folders remain separate on disk.",
            "Only package DLL asset names in readable deps.json files are inspected.",
            "Runtime framework libraries, Windows imports, native shims, binding behavior and startup are not validated.",
            "Missing framework/runtimeconfig entries are reported; no game copy or merge is performed.",
        ],
    }


def main() -> int:
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--workspace", type=Path, required=True)
    opt = arg.parse_args()
    if not opt.workspace.is_dir():
        print("Read-only layout inspection refused: workspace missing.", file=sys.stderr)
        return 2
    print(json.dumps(inspect(opt.workspace), sort_keys=True, indent=2))
    # Status code 0 = diagnostic completed; inspect report for missing assets.
    # This never permits deployment.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
