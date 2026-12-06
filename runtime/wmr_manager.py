"""WMR: fail-closed Data Center Workshop package discovery.

Workshop folders may be downloaded without being currently subscribed.
This tool never copies DLLs, changes the game, or executes code. An approval
preview is not a security sandbox; executable .NET mods are full-trust.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re

try:
    from wmr_events import EventError, read_event_file, required_capabilities
except ModuleNotFoundError:
    # unittest's importlib.spec_from_file_location does not automatically add
    # the runtime source directory to sys.path. Load our local sibling file
    # without fetching dependencies or importing unrelated modules.
    import importlib.util
    _event_path = Path(__file__).with_name("wmr_events.py")
    _event_spec = importlib.util.spec_from_file_location("wmr_events", _event_path)
    _event_module = importlib.util.module_from_spec(_event_spec)
    _event_spec.loader.exec_module(_event_module)
    EventError = _event_module.EventError
    read_event_file = _event_module.read_event_file
    required_capabilities = _event_module.required_capabilities

APP_ID = "4170200"
PACKAGE_SCHEMA = "wmr.mod.v1"
EVENT_PACKAGE_SCHEMA = "wmr.events.v1"
LOCK_SCHEMA = "wmr.enabled.v1"
MAX_MANIFEST_BYTES = 16384
MAX_ASSEMBLY_BYTES = 20 * 1024 * 1024
CAPABILITIES = frozenset(("logging", "events.scene", "events.update"))
MOD_ID_RE = re.compile(r"[a-z][a-z0-9]*(?:[.-][a-z0-9]+){1,12}\Z")
ASSEMBLY_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}\.dll\Z")
TYPE_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_.+]{1,200}\Z")
VERSION_RE = re.compile(r"(?:0|[1-9]\d*)(?:\.(?:0|[1-9]\d*)){2}(?:-[a-zA-Z0-9.-]+)?\Z")
KEYS = {"schema", "id", "name", "version", "runtime_api",
        "entry_assembly", "entry_type", "capabilities"}
EVENT_KEYS = {"schema", "id", "name", "version", "runtime_api",
              "entry_data", "capabilities"}


class WmrError(ValueError):
    pass


def validate_root(path: Path) -> Path:
    if path.is_symlink() or not path.is_dir():
        raise WmrError("UNSAFE_OR_MISSING_WORKSHOP_ROOT")
    root = path.resolve(strict=True)
    steam = (root.name == APP_ID and root.parent.name == "content"
             and root.parent.parent.name == "workshop"
             and root.parent.parent.parent.name == "steamapps")
    dev = (root.name == "DevMods" and root.parent.name == "Wmr"
           and root.parent.parent.name == "UserData"
           and (root.parent.parent.parent / "Data Center.exe").is_file())
    if not (steam or dev):
        raise WmrError("NOT_DATA_CENTER_WORKSHOP_ROOT_OR_DEV_FOLDER")
    checked = (root, root.parent, root.parent.parent, root.parent.parent.parent)
    if any(p.is_symlink() for p in checked):
        raise WmrError("SYMLINK_IN_PACKAGE_ROOT")
    return root


def read_package(folder: Path) -> dict:
    if folder.is_symlink() or not folder.is_dir():
        raise WmrError("UNSAFE_ITEM_FOLDER")
    manifest = folder / "wmr.mod.json"
    if (manifest.is_symlink() or not manifest.is_file()
            or manifest.stat().st_size > MAX_MANIFEST_BYTES):
        raise WmrError("MISSING_OR_UNSAFE_MANIFEST")
    try:
        data = json.loads(manifest.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise WmrError("INVALID_MOD_MANIFEST_JSON") from exc
    if not isinstance(data, dict) or not (
        (set(data) == KEYS and data.get("schema") == PACKAGE_SCHEMA)
        or (set(data) == EVENT_KEYS and data.get("schema") == EVENT_PACKAGE_SCHEMA)
    ):
        raise WmrError("UNSUPPORTED_MANIFEST_SCHEMA")
    if (not isinstance(data["id"], str) or not MOD_ID_RE.fullmatch(data["id"])
            or not isinstance(data["name"], str) or not 1 <= len(data["name"]) <= 80
            or any(ord(char) < 32 for char in data["name"])
            or not isinstance(data["version"], str) or not VERSION_RE.fullmatch(data["version"])
            or type(data["runtime_api"]) is not int or data["runtime_api"] != 1):
        raise WmrError("INVALID_MOD_METADATA")
    kind = "events" if data["schema"] == EVENT_PACKAGE_SCHEMA else "managed"
    caps = data["capabilities"]
    if (not isinstance(caps, list) or len(caps) > len(CAPABILITIES)
            or any(not isinstance(c, str) or c not in CAPABILITIES for c in caps)
            or len(caps) != len(set(caps))):
        raise WmrError("UNSUPPORTED_MOD_CAPABILITY")
    if kind == "managed":
        dll, entry = data["entry_assembly"], data["entry_type"]
        if (not isinstance(dll, str) or not ASSEMBLY_RE.fullmatch(dll)
                or not isinstance(entry, str) or not TYPE_RE.fullmatch(entry)):
            raise WmrError("INVALID_MOD_ENTRYPOINT")
        payload_file = dll
    else:
        payload_file = data["entry_data"]
        try:
            events = read_event_file(folder, payload_file)
        except EventError as exc:
            raise WmrError(str(exc)) from exc
        if not required_capabilities(events).issubset(caps):
            raise WmrError("EVENT_CAPABILITY_NOT_DECLARED")
    payload = folder / payload_file
    if (payload.is_symlink() or not payload.is_file()
            or not 0 < payload.stat().st_size <= MAX_ASSEMBLY_BYTES
            or payload.resolve() != (folder.resolve() / payload_file)):
        raise WmrError("MISSING_OR_UNSAFE_MOD_DLL" if kind == "managed" else "MISSING_OR_UNSAFE_EVENT_DATA")
    sha = hashlib.sha256()
    with payload.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            sha.update(chunk)
    result = {
        "workshop_item_id": folder.name, "id": data["id"],
        "name": data["name"], "version": data["version"],
        "runtime_api": 1, "kind": kind, "capabilities": caps,
        "sha256": sha.hexdigest(),
    }
    if kind == "managed":
        result.update({"entry_assembly": data["entry_assembly"],
                       "entry_type": data["entry_type"]})
    else:
        result.update({"entry_data": data["entry_data"]})
    return result


def discover(path: Path) -> dict:
    root = validate_root(path)
    candidates, rejected, count, ids = [], [], 0, set()
    for folder in sorted(root.iterdir(), key=lambda p: p.name):
        if not re.fullmatch(r"[1-9][0-9]{0,19}", folder.name):
            continue
        count += 1
        if count > 10000:
            raise WmrError("WORKSHOP_ITEM_COUNT_LIMIT")
        if folder.is_symlink() or not folder.is_dir():
            rejected.append({"workshop_item_id": folder.name, "reason": "UNSAFE_ITEM_FOLDER"})
            continue
        if not (folder / "wmr.mod.json").exists():
            continue  # legacy DLLs are never auto-imported
        try:
            mod = read_package(folder)
            if mod["id"] in ids:
                raise WmrError("DUPLICATE_WMR_MOD_ID")
            ids.add(mod["id"])
            candidates.append(mod)
        except (WmrError, OSError) as exc:
            code = str(exc) if isinstance(exc, WmrError) else "FILE_ERROR"
            rejected.append({"workshop_item_id": folder.name, "reason": code})
    return {
        "schema": "wmr.discovery.v1", "game_app_id": APP_ID,
        "workshop_root": str(root),
        "source_type": "local-dev" if root.name == "DevMods" else "steam-workshop-folder",
        "downloaded_item_folders_checked": count,
        "wmr_packages": candidates, "rejected_wmr_packages": rejected,
        "steam_subscription_verified": False, "code_execution_enabled": False,
        "note": "Steam folders do not prove subscription. Local DevMods are never Steam subscriptions. No package loaded.",
    }


def build_lock(discovery: dict, ids: list[str], consent: bool) -> dict:
    if not consent:
        raise WmrError("EXPLICIT_CODE_EXECUTION_CONSENT_REQUIRED")
    if len(ids) != len(set(ids)) or not ids:
        raise WmrError("EMPTY_OR_DUPLICATE_APPROVAL_LIST")
    entries = []
    for item in ids:
        matches = [p for p in discovery["wmr_packages"] if p["workshop_item_id"] == item]
        if len(matches) != 1:
            raise WmrError("WORKSHOP_PACKAGE_NOT_FOUND")
        p = matches[0]
        entry = {
            "workshop_item_id": p["workshop_item_id"], "mod_id": p["id"],
            "version": p["version"], "kind": p["kind"],
            "capabilities": p["capabilities"], "sha256": p["sha256"],
        }
        if p["kind"] == "managed":
            entry.update({"entry_assembly": p["entry_assembly"],
                          "entry_type": p["entry_type"]})
        else:
            entry["entry_data"] = p["entry_data"]
        entries.append(entry)
    return {
        "schema": LOCK_SCHEMA, "game_app_id": APP_ID,
        "workshop_root": discovery["workshop_root"], "enabled": entries,
        "hash_match_required": True, "steam_subscription_verified": False,
        "warning": "Managed DLLs are full-trust code; JSON event packs have a constrained event schema. Reapprove changed payload hashes.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="WMR: offline Steam Workshop package inspector")
    parser.add_argument("command", choices=("scan", "plan-enable"))
    parser.add_argument("--workshop-root", type=Path, required=True)
    parser.add_argument("--items", nargs="*", default=[])
    parser.add_argument("--accept-code-risk", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    try:
        data = discover(args.workshop_root)
        result = (data if args.command == "scan"
                  else build_lock(data, args.items, args.accept_code_risk))
        if args.out:
            output = args.out.expanduser()
            if output.is_symlink() or output.exists():
                raise WmrError("OUTPUT_ALREADY_EXISTS_OR_SYMLINK")
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("x", encoding="utf-8") as file:
                json.dump(result, file, indent=2, ensure_ascii=False)
                file.write("\n")
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    except (WmrError, OSError) as exc:
        reason = str(exc) if isinstance(exc, WmrError) else "FILE_OPERATION_FAILED"
        print(json.dumps({"result": "FAIL", "reason": reason}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
