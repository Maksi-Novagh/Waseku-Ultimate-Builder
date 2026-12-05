"""WMR Legacy Bridge: metadata-only inspect, consent-bound PRELAUNCH staging.

Pinned MelonLoader 0.7.3 loads Plugins before Mods from its own directories.
Those early plugin callbacks cannot be faithfully reproduced from OnUpdate
in Wmr.Host. So approved legacy Workshop packages get a *reversible* managed
overlay in Plugins/WMRLegacy_<item> or Mods/WMRLegacy_<item>, containing
manifest.json to enable pinned MelonFolderHandler subfolder discovery.

No game changes until explicit --apply; no code execution by this Python
tool; a staged DLL will execute with full user privileges at next game start.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

from wmr_manager import APP_ID, validate_root

MAX_ITEMS = 2000
MAX_FILES = 80
MAX_PACKAGE_BYTES = 90 * 1024 * 1024
MAX_PER_FILE_BYTES = 32 * 1024 * 1024
EXTENSIONS = frozenset((
    ".dll", ".json", ".txt", ".xml", ".cfg", ".ini", ".png", ".jpg",
    ".jpeg", ".ogg", ".wav", ".dat", ".asset", ".bundle", ".bytes",
))
JOURNAL_NAME = "legacy-stage.json"
PLAN_SCHEMA = "wmr.legacy-plan.v1"
JOURNAL_SCHEMA = "wmr.legacy-stage.v1"
ITEM_RE = re.compile(r"[1-9][0-9]{0,19}\Z")


class LegacyError(ValueError):
    pass


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while piece := stream.read(1024 * 1024):
            digest.update(piece)
    return digest.hexdigest()


def inspect(dll: Path, inspector: Path) -> dict:
    if (inspector.is_symlink() or not inspector.is_file() or
        inspector.name != "Wmr.LegacyInspector.dll"):
        raise LegacyError("INSPECTOR_NOT_BUILT_RUN_DOTNET_BUILD")
    if not shutil.which("dotnet"):
        raise LegacyError("DOTNET_NOT_AVAILABLE")
    try:
        p = subprocess.run(
            ["dotnet", str(inspector), str(dll)],
            capture_output=True, text=True, timeout=15, check=False,
        )
        if len(p.stdout) > 65536:
            raise LegacyError("INSPECTOR_OUTPUT_TOO_LARGE")
        info = json.loads(p.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        raise LegacyError("INSPECTOR_FAILED") from exc
    if p.returncode != 0 or info.get("result") != "PASS":
        raise LegacyError("INVALID_MANAGED_ASSEMBLY_OR_METADATA")
    if info.get("code_executed") is not False:
        raise LegacyError("INSPECTOR_DID_NOT_ATTEST_METADATA_ONLY")
    return info


def package_files(folder: Path) -> list[dict]:
    if folder.is_symlink() or not folder.is_dir():
        raise LegacyError("UNSAFE_WORKSHOP_ITEM_FOLDER")
    files, total = [], 0
    for parent, directories, filenames in os.walk(folder, followlinks=False):
        relative = Path(parent).relative_to(folder)
        if len(relative.parts) > 3 or len(files) > MAX_FILES:
            raise LegacyError("WORKSHOP_PACKAGE_LIMIT")
        for dirname in directories:
            if (Path(parent) / dirname).is_symlink():
                raise LegacyError("SYMLINK_IN_WORKSHOP_ITEM")
        for filename in filenames:
            p = Path(parent) / filename
            rel = p.relative_to(folder)
            if (len(rel.parts) > 4 or p.is_symlink() or not p.is_file()
                or p.suffix.lower() not in EXTENSIONS
                or any(part in (".", "..") for part in rel.parts)
                or len(files) >= MAX_FILES):
                raise LegacyError("UNSUPPORTED_OR_UNSAFE_PACKAGE_FILE")
            size = p.stat().st_size
            total += size
            if size > MAX_PER_FILE_BYTES or total > MAX_PACKAGE_BYTES:
                raise LegacyError("WORKSHOP_PACKAGE_TOO_LARGE")
            files.append({"path": rel.as_posix(), "sha256": sha(p), "size": size})
    if not files:
        raise LegacyError("EMPTY_PACKAGE")
    return sorted(files, key=lambda x: x["path"].casefold())


def inspect_item(folder: Path, inspector: Path) -> dict:
    files = package_files(folder)
    if any(p["path"].casefold() == "wmr.mod.json" for p in files):
        raise LegacyError("NATIVE_WMR_PACKAGE_USE_WMR_MANAGER")
    dlls = []
    for entry in files:
        if not entry["path"].lower().endswith(".dll"):
            continue
        try:
            data = inspect(folder / Path(entry["path"]), inspector)
        except LegacyError as exc:
            if str(exc) == "INVALID_MANAGED_ASSEMBLY_OR_METADATA":
                # Some legacy Melon packages bundle native helper DLLs.
                # They are not candidates for managed Melon attribution.
                continue
            raise
        if data.get("classification") in ("mod", "plugin"):
            dlls.append({"file": entry["path"], "info": data})
        elif data.get("classification") == "ambiguous":
            raise LegacyError("AMBIGUOUS_MELON_ASSEMBLY")
    if len(dlls) != 1:
        raise LegacyError("NEED_EXACTLY_ONE_MELON_MOD_OR_PLUGIN_DLL")
    main = dlls[0]
    return {
        "workshop_item_id": folder.name,
        "type": "melon_" + main["info"]["classification"],
        "assembly_name": main["info"]["assembly_name"],
        "main_dll": main["file"],
        "files": files,
        "dependencies_review_required": len([f for f in files if f["path"].lower().endswith(".dll")]) > 1,
        "metadata_only": True, "executes_in_game_after_explicit_stage": True,
    }


def discover(root: Path, inspector: Path) -> dict:
    workshop = validate_root(root)
    packages, rejected = [], []
    count = 0
    for p in sorted(workshop.iterdir(), key=lambda x: x.name):
        if not ITEM_RE.fullmatch(p.name):
            continue
        count += 1
        if count > MAX_ITEMS:
            raise LegacyError("TOO_MANY_WORKSHOP_ITEMS")
        try:
            packages.append(inspect_item(p, inspector))
        except (LegacyError, OSError) as exc:
            rejected.append({"workshop_item_id": p.name,
                             "reason": str(exc) if isinstance(exc, LegacyError) else "FILE_IO_ERROR"})
    names = [p["assembly_name"].lower() for p in packages]
    if len(set(names)) != len(names):
        raise LegacyError("DUPLICATE_WORKSHOP_ASSEMBLY_NAME")
    return {
        "schema": "wmr.legacy-discovery.v1", "workshop_root": str(workshop),
        "game_app_id": APP_ID, "inspected_workshop_items": count,
        "legacy_plugins": sum(p["type"] == "melon_plugin" for p in packages),
        "legacy_mods": sum(p["type"] == "melon_mod" for p in packages),
        "packages": packages, "rejected": rejected,
        "steam_subscription_verified": False, "game_modified": False,
        "warning": "Folder presence is not subscription proof. Legacy plugins must load BEFORE mods.",
    }


def inspect_installed(game: Path, inspector: Path) -> dict:
    """Inventory already-installed Melon DLLs in Plugins/Mods without executing them.

    Does not stage, delete, rename, update or register any installed mod.
    Metadata from MelonLoader itself is authoritative for runtime loaded
    state; this is just a static file-system inventory.
    """
    root = game.resolve()
    if game.is_symlink() or not (root / "Data Center.exe").is_file():
        raise LegacyError("INVALID_GAME_DIRECTORY")
    rows, rejected = [], []
    for category, foldername in (("plugin", "Plugins"), ("mod", "Mods")):
        folder = root / foldername
        if folder.is_symlink():
            raise LegacyError("SYMLINK_IN_EXISTING_MELON_DIR")
        if not folder.exists():
            continue
        if not folder.is_dir():
            raise LegacyError("MELON_DIRECTORY_NOT_FOLDER")
        for assembly in sorted(folder.rglob("*.dll"), key=str):
            if len(rows) + len(rejected) >= MAX_ITEMS:
                raise LegacyError("INSTALLED_ASSEMBLY_COUNT_LIMIT")
            if assembly.is_symlink() or not assembly.is_file():
                rejected.append({"file": assembly.name, "reason": "UNSAFE_INSTALLED_DLL"})
                continue
            try:
                meta = inspect(assembly, inspector)
                rows.append({
                    "file": assembly.name,
                    "category_from_folder": category,
                    "classification_from_metadata": meta.get("classification", "unknown"),
                    "assembly_name": meta.get("assembly_name", ""),
                    "folder_type_matches_metadata": meta.get("classification") == category,
                    "sha256": sha(assembly),
                    "already_installed": True,
                })
            except LegacyError:
                rejected.append({"file": assembly.name, "reason": "UNCLASSIFIED_OR_UNSUPPORTED_DLL"})
    return {
        "category": "EXISTING_MELON_ASSEMBLIES_STATIC_INVENTORY",
        "installed": rows, "unclassified": rejected,
        "plugins_detected": sum(p["classification_from_metadata"] == "plugin" for p in rows),
        "mods_detected": sum(p["classification_from_metadata"] == "mod" for p in rows),
        "game_files_modified": False, "assemblies_executed": False,
    }


def plan(discovery: dict, items: list[str], game: Path) -> dict:
    if not items or len(items) != len(set(items)):
        raise LegacyError("EMPTY_OR_DUPLICATE_SELECTION")
    if not (game / "Data Center.exe").is_file() or game.is_symlink():
        raise LegacyError("INVALID_DATA_CENTER_GAME_DIRECTORY")
    selected = []
    for item in items:
        matches = [p for p in discovery["packages"] if p["workshop_item_id"] == item]
        if len(matches) != 1:
            raise LegacyError("UNKNOWN_OR_REJECTED_WORKSHOP_ITEM")
        selected.append(matches[0])
    return {
        "schema": PLAN_SCHEMA, "workshop_root": discovery["workshop_root"],
        "game_dir": str(game.resolve()), "game_app_id": APP_ID,
        "approved_packages": selected, "hashes_verified_before_stage": True,
        "requires_explicit_full_trust_consent": True,
        "notes": [
            "Stage before game launch: Melon plugins use early load callbacks.",
            "Staging is reversible and does not change saves.",
            "One Melon entrypoint DLL per item; accompanying resources copied with hash checks.",
            "This is NOT a sandbox. Untrusted DLLs run with player privileges.",
        ],
    }


def _game_ready(game: Path) -> tuple[Path, Path]:
    root = game.resolve()
    if game.is_symlink() or not (root / "Data Center.exe").is_file():
        raise LegacyError("INVALID_GAME_DIRECTORY")
    backup = root / ".waseku-live-loader-backup/state.json"
    if backup.is_symlink() or not backup.is_file() or backup.stat().st_size > 65536:
        raise LegacyError("REVERSIBLE_MELONLOADER_SESSION_REQUIRED")
    try:
        state = json.loads(backup.read_text(encoding="utf-8"))
    except (ValueError, UnicodeError) as exc:
        raise LegacyError("INVALID_LOADER_SESSION") from exc
    if state.get("schema") != 1 or state.get("phase") != "installed":
        raise LegacyError("ACTIVE_LOADER_NOT_INSTALLED")
    for folder in ("Mods", "Plugins", "UserData"):
        directory = root / folder
        if directory.is_symlink() or not directory.is_dir():
            raise LegacyError("EXPECTED_LOADER_DIRECTORY_MISSING_OR_UNSAFE")
    return root, root / "UserData/Wmr"


def _game_closed() -> bool:
    # psutil is intentionally not required. Windows tasklist is advisory,
    # but a failed check must NOT be interpreted as "game closed".
    if os.name != "nt":
        return False
    p = subprocess.run(["tasklist", "/FI", "IMAGENAME eq Data Center.exe", "/FO", "CSV"],
                       capture_output=True, text=True, timeout=10)
    if p.returncode != 0:
        return False
    return '"Data Center.exe"' not in p.stdout


def _load_plan(path: Path) -> dict:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 512000:
        raise LegacyError("INVALID_LEGACY_PLAN")
    data = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or data.get("schema") != PLAN_SCHEMA
        or data.get("game_app_id") != APP_ID
        or not isinstance(data.get("approved_packages"), list)
        or not data["approved_packages"]
        or len(data["approved_packages"]) > 64):
        raise LegacyError("INVALID_LEGACY_PLAN")
    return data


def apply(plan_file: Path, game: Path, inspector: Path, *, consent: bool) -> dict:
    if not consent:
        raise LegacyError("EXPLICIT_FULL_TRUST_CONSENT_REQUIRED")
    if not _game_closed():
        raise LegacyError("GAME_RUNNING_OR_PROCESS_CHECK_UNAVAILABLE")
    root, userdata = _game_ready(game)
    lock = _load_plan(plan_file)
    if lock["game_dir"] != str(root):
        raise LegacyError("PLAN_FOR_DIFFERENT_GAME")
    workshop = validate_root(Path(lock["workshop_root"]))
    if userdata.is_symlink():
        raise LegacyError("WMR_USERDATA_SYMLINK_REFUSED")
    userdata.mkdir(parents=True, exist_ok=True)
    journal = userdata / JOURNAL_NAME
    if journal.exists() or journal.is_symlink():
        raise LegacyError("LEGACY_STAGE_ALREADY_PRESENT_RESTORE_FIRST")
    result = []
    for item in lock["approved_packages"]:
        number = item["workshop_item_id"]
        if not ITEM_RE.fullmatch(number):
            raise LegacyError("INVALID_ITEM_IN_PLAN")
        fresh = inspect_item(workshop / number, inspector)
        if fresh != item:
            raise LegacyError("WORKSHOP_CHANGED_SINCE_APPROVAL")
        target_kind = "Plugins" if item["type"] == "melon_plugin" else "Mods"
        target = root / target_kind / ("WMRLegacy_" + number)
        if target.exists() or target.is_symlink():
            raise LegacyError("LEGACY_STAGE_TARGET_ALREADY_EXISTS")
        result.append((item, target, target_kind))
    # Refuse duplicate assembly names already installed outside our overlay.
    planned_names = {item["assembly_name"].casefold() for item, _, _ in result}
    for zone in ("Mods", "Plugins"):
        for path in (root / zone).rglob("*.dll"):
            if path.is_symlink() or not path.is_file():
                raise LegacyError("SYMLINK_IN_EXISTING_MELON_DIR")
            try:
                meta = inspect(path, inspector)
                if meta["assembly_name"].casefold() in planned_names:
                    raise LegacyError("LEGACY_ALREADY_INSTALLED_DUPLICATE_ASSEMBLY")
            except LegacyError as exc:
                if str(exc) == "LEGACY_ALREADY_INSTALLED_DUPLICATE_ASSEMBLY":
                    raise
                # Non-managed DLL is not a Melon addon. Existing files are left untouched.
    prepared = []
    for item, target, target_kind in result:
        staged = target.with_name("." + target.name + ".wmr-stage")
        if staged.exists() or staged.is_symlink():
            raise LegacyError("OLD_INCOMPLETE_STAGE_REQUIRES_MANUAL_REVIEW")
        staged.mkdir()
        try:
            for entry in item["files"]:
                rel = Path(entry["path"])
                source = workshop / item["workshop_item_id"] / rel
                destination = staged / rel
                destination.parent.mkdir(parents=True, exist_ok=True)
                if source.is_symlink() or sha(source) != entry["sha256"]:
                    raise LegacyError("WORKSHOP_FILE_CHANGED_BEFORE_STAGE")
                shutil.copyfile(source, destination)
                if sha(destination) != entry["sha256"]:
                    raise LegacyError("STAGED_HASH_MISMATCH")
            manifest = staged / "manifest.json"
            if not manifest.exists():
                manifest.write_text('{"name":"WMR legacy bridge staging"}\n', encoding="utf-8")
            hashes = {p.relative_to(staged).as_posix(): sha(p)
                      for p in staged.rglob("*") if p.is_file()}
            prepared.append({"item_id": item["workshop_item_id"],
                             "target": str(target), "pending": str(staged),
                             "type": item["type"], "hashes": hashes})
        except Exception:
            # Leave temporary directory for deliberate inspection; no game code loaded.
            raise
    state = {"schema": JOURNAL_SCHEMA, "status": "prepared", "entries": prepared}
    tempjournal = journal.with_suffix(".tmp")
    tempjournal.write_text(json.dumps(state, indent=2), encoding="utf-8")
    os.replace(tempjournal, journal)
    for row in prepared:
        os.replace(row["pending"], row["target"])
    state["status"] = "installed"
    tempjournal.write_text(json.dumps(state, indent=2), encoding="utf-8")
    os.replace(tempjournal, journal)
    return {"category": "LEGACY_STAGE_INSTALLED_BEFORE_GAME_START",
            "legacy_plugins": sum(p["type"] == "melon_plugin" for p, _, _ in result),
            "legacy_mods": sum(p["type"] == "melon_mod" for p, _, _ in result),
            "game_saves_modified": False,
            "game_executable_modified": False,
            "requires_restart_for_legacy_plugin_callbacks": True,
            "note": "The staged .NET DLLs will execute with your privileges when Data Center starts."}


def restore(game: Path) -> dict:
    if not _game_closed():
        raise LegacyError("GAME_RUNNING_OR_PROCESS_CHECK_UNAVAILABLE")
    root, userdata = _game_ready(game)
    journal = userdata / JOURNAL_NAME
    if journal.is_symlink() or not journal.is_file():
        raise LegacyError("NO_LEGACY_STAGE_JOURNAL")
    state = json.loads(journal.read_text(encoding="utf-8"))
    if state.get("schema") != JOURNAL_SCHEMA or not isinstance(state.get("entries"), list):
        raise LegacyError("BAD_STAGE_JOURNAL")
    # Verify everything before removing anything.
    alltargets = []
    for row in state["entries"]:
        number = row.get("item_id")
        if not isinstance(number, str) or not ITEM_RE.fullmatch(number):
            raise LegacyError("INVALID_STAGE_JOURNAL_ITEM_ID")
        target = Path(row["target"])
        expected = [root / zone / ("WMRLegacy_" + number) for zone in ("Mods", "Plugins")]
        pending = target.with_name("." + target.name + ".wmr-stage")
        if (target not in expected or pending != Path(row["pending"])
            or not isinstance(row.get("hashes"), dict)):
            raise LegacyError("INVALID_STAGE_JOURNAL_PATH")
        # A previous application may have crashed after writing the
        # prepared journal but before renaming all staged folders.
        # Inspect both possible locations, removing neither unless
        # every byte still matches our journal.
        present = [folder for folder in (target, pending) if folder.exists() or folder.is_symlink()]
        if len(present) != 1 or present[0].is_symlink() or not present[0].is_dir():
            raise LegacyError("STAGED_DIRECTORY_MODIFIED_OR_MISSING")
        folder = present[0]
        if any(p.is_symlink() for p in folder.rglob("*")):
            raise LegacyError("STAGED_SYMLINK_REFUSE_DELETION")
        actual = {p.relative_to(folder).as_posix(): sha(p)
                  for p in folder.rglob("*") if p.is_file()}
        if actual != row["hashes"]:
            raise LegacyError("STAGED_FILES_CHANGED_REFUSE_DELETION")
        alltargets.append(folder)
    for target in alltargets:
        shutil.rmtree(target)
    journal.unlink()
    return {"category": "LEGACY_STAGE_RESTORED", "removed_managed_folders": len(alltargets),
            "user_existing_mods_untouched": True, "game_saves_modified": False}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="WMR: legacy Melon plugin/mod bridge")
    parser.add_argument("command", choices=("scan", "scan-installed", "plan", "apply", "restore"))
    parser.add_argument("--workshop-root", type=Path)
    parser.add_argument("--game-dir", type=Path)
    parser.add_argument("--inspector", type=Path,
        default=Path(__file__).parent / "Wmr.LegacyInspector/bin/Release/net6.0/Wmr.LegacyInspector.dll")
    parser.add_argument("--items", nargs="*", default=[])
    parser.add_argument("--plan-file", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--accept-code-risk", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.command == "restore":
            if not args.game_dir: raise LegacyError("GAME_DIRECTORY_REQUIRED")
            result = restore(args.game_dir)
        elif args.command == "scan-installed":
            if not args.game_dir: raise LegacyError("GAME_DIRECTORY_REQUIRED")
            result = inspect_installed(args.game_dir, args.inspector)
        elif args.command == "apply":
            if not args.game_dir or not args.plan_file: raise LegacyError("PLAN_AND_GAME_REQUIRED")
            result = apply(args.plan_file, args.game_dir, args.inspector,
                           consent=args.accept_code_risk)
        else:
            if not args.workshop_root: raise LegacyError("WORKSHOP_ROOT_REQUIRED")
            scanned = discover(args.workshop_root, args.inspector)
            if args.command == "scan":
                result = scanned
            else:
                if not args.game_dir: raise LegacyError("GAME_DIRECTORY_REQUIRED")
                result = plan(scanned, args.items, args.game_dir)
        if args.out:
            if args.out.exists() or args.out.is_symlink():
                raise LegacyError("OUTPUT_ALREADY_EXISTS_OR_UNSAFE")
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with args.out.open("x", encoding="utf-8") as file:
                json.dump(result, file, indent=2, ensure_ascii=False)
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    except (LegacyError, OSError, ValueError, subprocess.SubprocessError) as exc:
        reason = str(exc) if isinstance(exc, LegacyError) else type(exc).__name__
        print(json.dumps({"result": "FAIL", "reason": reason}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
