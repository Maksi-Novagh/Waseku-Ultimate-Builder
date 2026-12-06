"""WMR local development package sync, no Steam publication or manual DLL drag/drop.

Atomic managed-directory replacement with checksums and refusal to overwrite
folders not created by this tool. Does not approve or execute package code.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import uuid

from wmr_manager import read_package, WmrError
from wmr_launcher import LauncherError, get_wmr_dir

ID_PATTERN = re.compile(r"[1-9][0-9]{0,19}\Z")
STATE_NAME = "wmr.devstate.json"


class DevSyncError(ValueError):
    pass


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sync(game: Path, manifest_file: Path, payload_file: Path, item_id: str) -> dict:
    if not isinstance(item_id, str) or not ID_PATTERN.fullmatch(item_id):
        raise DevSyncError("INVALID_LOCAL_ITEM_ID")
    if manifest_file.is_symlink() or payload_file.is_symlink():
        raise DevSyncError("SYMLINK_SOURCE_REFUSED")
    if not manifest_file.is_file() or not payload_file.is_file():
        raise DevSyncError("SOURCE_FILE_NOT_FOUND")
    if manifest_file.stat().st_size > 16384 or payload_file.stat().st_size > 20 * 1024 * 1024:
        raise DevSyncError("SOURCE_TOO_LARGE")
    try:
        manifest = json.loads(manifest_file.read_text(encoding="utf-8-sig"))
    except (ValueError, UnicodeError) as exc:
        raise DevSyncError("INVALID_SOURCE_MANIFEST") from exc
    if not isinstance(manifest, dict):
        raise DevSyncError("INVALID_SOURCE_MANIFEST")
    key = "entry_assembly" if manifest.get("schema") == "wmr.mod.v1" else "entry_data"
    name = manifest.get(key)
    if not isinstance(name, str) or payload_file.name != name:
        raise DevSyncError("PAYLOAD_FILENAME_MUST_MATCH_MANIFEST")
    target_root = get_wmr_dir(game) / "DevMods"
    if target_root.is_symlink():
        raise DevSyncError("DEV_MODS_ROOT_SYMLINK_REFUSED")
    target_root.mkdir(parents=True, exist_ok=True)
    target = target_root / item_id
    temporary = target_root / ("." + item_id + ".wmr-stage-" + uuid.uuid4().hex)
    backup = target_root / ("." + item_id + ".wmr-backup-" + uuid.uuid4().hex)
    if target.is_symlink() or (target.exists() and not target.is_dir()):
        raise DevSyncError("UNSAFE_EXISTING_DEV_PACKAGE")

    manifest_bytes = manifest_file.read_bytes()
    payload_bytes = payload_file.read_bytes()
    prepared = {
        "schema": "wmr.local-dev-stage.v1",
        "manifest_sha256": _sha(manifest_bytes),
        "payload_file": name,
        "payload_sha256": _sha(payload_bytes),
    }
    if target.exists():
        state_file = target / STATE_NAME
        if state_file.is_symlink() or not state_file.is_file() or state_file.stat().st_size > 8192:
            raise DevSyncError("EXISTING_DEV_PACKAGE_NOT_OWNED_BY_WMR")
        try:
            old = json.loads(state_file.read_text(encoding="utf-8"))
        except (ValueError, UnicodeError) as exc:
            raise DevSyncError("INVALID_EXISTING_DEV_STAGE") from exc
        listed = {STATE_NAME, "wmr.mod.json", old.get("payload_file")}
        if (old.get("schema") != "wmr.local-dev-stage.v1"
            or not isinstance(old.get("payload_file"), str)
            or set(p.name for p in target.iterdir()) != listed
            or any(p.is_symlink() or not p.is_file() for p in target.iterdir())
            or _sha((target / "wmr.mod.json").read_bytes()) != old.get("manifest_sha256")
            or _sha((target / old["payload_file"]).read_bytes()) != old.get("payload_sha256")):
            raise DevSyncError("EXISTING_DEV_FILES_CHANGED_REFUSE_OVERWRITE")

    try:
        temporary.mkdir()
        (temporary / "wmr.mod.json").write_bytes(manifest_bytes)
        (temporary / name).write_bytes(payload_bytes)
        validated = read_package(temporary)
        if validated["sha256"] != prepared["payload_sha256"]:
            raise DevSyncError("STAGED_PACKAGE_HASH_MISMATCH")
        (temporary / STATE_NAME).write_text(
            json.dumps(prepared, indent=2) + "\n", encoding="utf-8")
        if target.exists():
            os.replace(target, backup)
        try:
            os.replace(temporary, target)
        except OSError:
            if backup.exists() and not target.exists():
                os.replace(backup, target)
            raise
        if backup.exists():
            shutil.rmtree(backup)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    return {
        "category": "WMR_LOCAL_DEV_PACKAGE_SYNCED",
        "item_id": item_id,
        "id": validated["id"],
        "kind": validated["kind"],
        "sha256": validated["sha256"],
        "source": "LOCAL_DEV_NOT_STEAM_WORKSHOP",
        "approved": False,
        "next_step": "Approve the package with WMR Launcher, then click Hot reload in WMR Hub.",
        "no_game_saves_changed": True,
        "no_code_executed": True,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="WMR: sync developer-built mod into DevMods")
    p.add_argument("--game-dir", type=Path, required=True)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--payload", type=Path, required=True)
    p.add_argument("--item-id", required=True)
    args = p.parse_args(argv)
    try:
        result = sync(args.game_dir, args.manifest, args.payload, args.item_id)
        print(json.dumps(result, indent=2))
        return 0
    except (DevSyncError, LauncherError, WmrError, OSError) as exc:
        msg = str(exc) if isinstance(exc, (DevSyncError, LauncherError, WmrError)) else "FILE_ERROR"
        print(json.dumps({"result": "FAIL", "reason": msg}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
