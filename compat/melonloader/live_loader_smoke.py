"""Opt-in Windows runtime smoke harness for the locally built MelonLoader.

Prepares a reversible, clean MelonLoader runtime test in the *real* Steam game
folder so Steam can launch the game normally. Moves existing loader/mod folders
into an on-volume rollback directory, copies only the pinned compiled runtime,
and puts version.dll in place LAST. Never edits saved games directly.

Run: prepare, launch Data Center normally from Steam, report, restore.
This is an experimental loader smoke test, NOT an automatic builder.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import shutil
import sys

import audit_overlay_plan as overlay
import smoke_cpp2il108 as smoke

# Only these game-root names are affected. All previous contents are backed up.
OWNED = ("version.dll", "MelonLoader", "Mods", "Plugins", "UserData", "UserLibs")
FOLDERS = OWNED[1:]
BACKUP_NAME = ".waseku-live-loader-backup"
STATE_NAME = "state.json"
MAX_TAIL = 256 * 1024


class SmokeError(Exception):
    """Fixed safe error code; do not print absolute paths or exception strings."""


def emit(result: str, **fields: object) -> None:
    print(json.dumps({"result": result, **fields}, sort_keys=True, indent=2))


def assert_game_not_running() -> None:
    if smoke.game_running("Data Center.exe"):
        raise SmokeError("GAME_IS_RUNNING_CLOSE_IT_FIRST")


def conflicting_proxy_names(game: Path) -> tuple[str, ...]:
    """Report known incompatible proxy names without opening or changing them."""
    names = ("winhttp.dll", "winmm.dll")
    return tuple(name for name in names
                 if (game / name).exists() or (game / name).is_symlink())


def third_party_loader_artifacts(game: Path) -> tuple[str, ...]:
    """Conservative filenames only; never infer that a dormant DLL is active.

    Online-Fix leftovers and a nonstandard winmm.dllk file indicate an
    unreviewed install, even when the expected winmm.dll trigger is absent.
    This is a hard stop for clean-install smoke, not a license verdict.
    """
    names = ("winmm.dllk", "OnlineFix64.dll", "OnlineFix.ini", "dlllist.txt")
    return tuple(name for name in names
                 if (game / name).exists() or (game / name).is_symlink())


def verify_game(game: Path) -> None:
    binary, metadata, exe = smoke.select_game_inputs(game)
    if exe.casefold() != "data center.exe":
        raise SmokeError("UNEXPECTED_GAME")
    if not (game / exe).is_file() or (game / exe).is_symlink():
        raise SmokeError("GAME_EXECUTABLE_INVALID")
    # Reject known alternate proxy triggers for this clean v0.7.3 smoke.
    if conflicting_proxy_names(game):
        raise SmokeError("OTHER_PROXY_DLL_PRESENT_REQUIRES_REVIEW")
    # A renamed proxy or adjacent third-party loader support file still
    # requires a separately clean Steam test installation, not an install.
    if third_party_loader_artifacts(game):
        raise SmokeError("THIRD_PARTY_LOADER_ARTIFACTS_REQUIRE_REVIEW")
    if not binary.is_file() or not metadata.is_file():
        raise SmokeError("GAME_FILES_MISSING")


def verify_candidate(workspace: Path) -> tuple[Path, Path]:
    # Pin the tested Cpp2IL executable, build provenance, and loader source.
    smoke.verify_candidate(workspace)
    layout = overlay.virtual_layout(workspace, probe_runtime=True)
    if not layout["virtual_file_layout_consistent"]:
        raise SmokeError("COMPILED_RUNTIME_LAYOUT_NOT_VERIFIED")
    if layout["system_dotnet_runtime"].get("net6_available") is not True:
        raise SmokeError("MICROSOFT_DOTNET_6_RUNTIME_NOT_FOUND")
    stage = workspace / "stage/MelonLoader"
    native = workspace / "native-candidate"
    native_manifest = native / "waseku-native-manifest.json"
    try:
        if native_manifest.is_symlink() or native_manifest.stat().st_size > 100_000:
            raise ValueError()
        manifest = json.loads(native_manifest.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError):
        raise SmokeError("NATIVE_BUILD_MANIFEST_INVALID")
    if not isinstance(manifest, dict) or not all((
        manifest.get("Status") == "NATIVE_BOOTSTRAP_COMPILED_NOT_TESTED",
        manifest.get("MelonLoaderSource") == smoke.SOURCE_PINS["MelonLoaderSource"],
        manifest.get("TargetArchitecture") == "win-x64",
        manifest.get("DSInteropFixDependency") is False,
        manifest.get("GameFilesModified") is False,
        manifest.get("GameSavesWritten") is False,
        manifest.get("DeploymentApproved") is False,
    )):
        raise SmokeError("NATIVE_BUILD_PROVENANCE_MISMATCH")
    return stage, native


def refuse_live_wmr_host(game: Path) -> None:
    """Never move/delete an installed Host or its hash-protected journal.

    The original loader smoke 'restore' removes the temporary Mods/UserData
    tree. WMR Host must be removed first using its OWN reversible installer,
    and we never guess that a partial install can be safely discarded.
    """
    for relative in ("Mods/Wmr.Host", "UserData/Wmr/host-install.json"):
        path = game / relative
        if path.exists() or path.is_symlink():
            raise SmokeError("WMR_HOST_PRESENT_USE_HOST_RESTORE_FIRST")


def assert_usable_game_paths(game: Path, backup: Path) -> None:
    if not game.is_dir() or game.is_symlink() or backup.is_symlink():
        raise SmokeError("UNSAFE_GAME_OR_BACKUP_DIRECTORY")
    if backup.exists():
        raise SmokeError("BACKUP_ALREADY_PRESENT_REVIEW_BEFORE_RETRY")
    for name in OWNED:
        entry = game / name
        if entry.is_symlink() or (entry.exists() and not (entry.is_file() or entry.is_dir())):
            raise SmokeError("SYMLINK_OR_SPECIAL_ENTRY_IN_GAME")
        if name == "version.dll" and entry.exists() and not entry.is_file():
            raise SmokeError("VERSION_DLL_NOT_A_FILE")
        if name in FOLDERS and entry.exists() and not entry.is_dir():
            raise SmokeError("GAME_LOADER_ENTRY_NOT_A_FOLDER")


def save_state(backup: Path, state: dict) -> None:
    temporary = backup / ".state.tmp"
    temporary.write_text(json.dumps(state, sort_keys=True), encoding="utf-8")
    temporary.replace(backup / STATE_NAME)


def load_state(backup: Path) -> dict:
    state_file = backup / STATE_NAME
    if not backup.is_dir() or backup.is_symlink() or not state_file.is_file() or state_file.is_symlink():
        raise SmokeError("BACKUP_STATE_NOT_FOUND")
    try:
        raw = state_file.read_text(encoding="utf-8")
        state = json.loads(raw)
    except (OSError, ValueError):
        raise SmokeError("BACKUP_STATE_INVALID")
    if not isinstance(state, dict) or state.get("schema") != 1:
        raise SmokeError("BACKUP_STATE_INVALID")
    original = state.get("original_names")
    if not isinstance(original, list) or not set(original).issubset(OWNED) or len(set(original)) != len(original):
        raise SmokeError("BACKUP_STATE_INVALID")
    return state


def prepare_payload(game: Path, stage: Path, native: Path) -> None:
    """Install tested output transactionally; caller already did real preflight."""
    backup = game / BACKUP_NAME
    refuse_live_wmr_host(game)
    assert_usable_game_paths(game, backup)
    stage_tree = stage / "MelonLoader" if stage.name != "MelonLoader" else stage
    native_tree = native / "MelonLoader"
    if not stage_tree.is_dir() or not native_tree.is_dir() or not (native / "version.dll").is_file():
        raise SmokeError("INCOMPLETE_COMPILED_OUTPUT")
    original = [name for name in OWNED if (game / name).exists()]
    backup.mkdir()
    (backup / "original").mkdir()
    state = {"schema": 1, "phase": "preparing", "original_names": original}
    save_state(backup, state)  # Durable journal BEFORE changing the game folder.
    try:
        for name in original:
            (game / name).replace(backup / "original" / name)
        # Never combine with the original Mods/Plugins or DS-InteropFix.
        shutil.copytree(stage_tree, game / "MelonLoader", symlinks=False)
        shutil.copytree(native_tree, game / "MelonLoader", dirs_exist_ok=True, symlinks=False)
        for name in ("Mods", "Plugins", "UserData", "UserLibs"):
            (game / name).mkdir(exist_ok=True)
        # The proxy is installed last; game cannot load a half-copied package.
        shutil.copy2(native / "version.dll", game / "version.dll")
        state["phase"] = "installed"
        save_state(backup, state)
    except (OSError, shutil.Error):
        # Restoration also handles interrupted 'preparing' sessions.
        try:
            restore_payload(game)
        except (OSError, SmokeError):
            raise SmokeError("INSTALL_PARTIAL_RUN_RESTORE_BEFORE_RETRY")
        raise SmokeError("INSTALL_FAILED_ORIGINALS_RESTORED")


def restore_payload(game: Path) -> None:
    refuse_live_wmr_host(game)
    backup = game / BACKUP_NAME
    state = load_state(backup)
    if state["phase"] not in ("preparing", "installed"):
        raise SmokeError("BACKUP_STATE_INVALID")
    original = set(state["original_names"])
    # In a partial preparation, a claimed original may not have moved yet.
    # Do NOT delete any original that isn't actually inside the backup.
    for name in OWNED:
        archived = backup / "original" / name
        current = game / name
        if archived.is_symlink() or current.is_symlink():
            raise SmokeError("RESTORE_REFUSES_SYMLINK")
        if name in original and not archived.exists() and not current.exists():
            raise SmokeError("ORIGINAL_MISSING_CANNOT_RESTORE")
    for name in OWNED:
        archived = backup / "original" / name
        current = game / name
        if name in original and not archived.exists():
            # Preparation crashed before moving this entry: leave untouched.
            continue
        if current.is_dir():
            shutil.rmtree(current)
        elif current.exists():
            current.unlink()
        if archived.exists():
            archived.replace(current)
    shutil.rmtree(backup)


def enable_debug(game: Path) -> dict:
    """Enable MelonLoader's normal debug flag only in an active smoke session.

    No native/managed rebuild, no Steam launch-options change. The original
    UserData is already held in the reversible backup and is never edited.
    """
    state = load_state(game / BACKUP_NAME)
    if state.get("phase") != "installed":
        raise SmokeError("LOADER_NOT_FULLY_DEPLOYED")
    directory = game / "UserData"
    if not directory.is_dir() or directory.is_symlink():
        raise SmokeError("SMOKE_USERDATA_DIRECTORY_INVALID")
    config = directory / "Loader.cfg"
    if config.is_symlink():
        raise SmokeError("LOADER_CONFIG_SYMLINK_REFUSED")
    if config.exists() and (not config.is_file() or config.stat().st_size > 65536):
        raise SmokeError("LOADER_CONFIG_INVALID_OR_TOO_LARGE")
    try:
        source = config.read_text(encoding="utf-8-sig") if config.exists() else ""
    except (OSError, UnicodeError):
        raise SmokeError("LOADER_CONFIG_UNREADABLE")

    # Preserve existing TOML sections and values; only override debug_mode.
    if not source.strip():
        revised = "[loader]\ndebug_mode = true\n"
    else:
        section = re.search(r"(?im)^[ \t]*\[loader\][ \t]*(?:#.*)?$", source)
        if section is None:
            # TOML without [loader] is valid; prepend the new section.
            revised = "[loader]\ndebug_mode = true\n\n" + source
        else:
            tail = re.search(r"(?m)^[ \t]*\[[^\]\r\n]+\]", source[section.end():])
            end = section.end() + tail.start() if tail else len(source)
            body = source[section.end():end]
            assignment = re.compile(r"(?im)^[ \t]*debug_mode[ \t]*=[ \t]*(?:true|false)[ \t]*(?:#.*)?$")
            matches = list(assignment.finditer(body))
            if len(matches) > 1:
                raise SmokeError("DUPLICATE_LOADER_DEBUG_SETTINGS")
            if matches:
                a = matches[0]
                body = body[:a.start()] + "debug_mode = true" + body[a.end():]
                revised = source[:section.end()] + body + source[end:]
            else:
                revised = source[:section.end()] + "\ndebug_mode = true" + source[section.end():]

    # Config is smoke-owned and restore removes it; atomic replacement
    # avoids a partial TOML file if the process is interrupted.
    temporary = directory / ".waseku-loader-debug.tmp"
    if temporary.exists() or temporary.is_symlink():
        raise SmokeError("TEMPORARY_DEBUG_CONFIG_ALREADY_EXISTS")
    try:
        temporary.write_text(revised, encoding="utf-8")
        temporary.replace(config)
    except OSError:
        raise SmokeError("FAILED_TO_UPDATE_TEMPORARY_LOADER_CONFIG")
    return {"category": "SMOKE_DEBUG_ENABLED",
            "next_step": "Launch Data Center again from Steam, close it, then report",
            "rebuild_required": False, "original_userdata_modified": False}


def redact(line: str, game: Path) -> str:
    home = str(Path.home())
    line = line.replace(str(game), "<GAME>")
    if home and home not in (".", "/"):
        line = re.sub(re.escape(home), "<HOME>", line, flags=re.IGNORECASE)
    line = re.sub(r"(?i)\b[A-Z]:[\\/](?:[^\\/\s\[\];,:\"']+[\\/])*[^\\/\s\[\];,:\"']+", "<PATH>", line)
    line = re.sub(r"\b\d{17}\b", "<STEAM_ID>", line)
    line = re.sub(r"(?i)\b[\w.+-]+@[\w.-]+\.[A-Z]{2,}\b", "<EMAIL>", line)
    return line[:450]


def report(game: Path) -> dict:
    state = load_state(game / BACKUP_NAME)
    if state.get("phase") != "installed":
        raise SmokeError("LOADER_NOT_FULLY_DEPLOYED")
    file = game / "MelonLoader/Latest.log"
    if file.is_symlink() or not file.is_file():
        return {"category": "NO_MELONLOADER_LOG", "log_found": False,
                "possible_next_check": "WINDOWS_APPLICATION_EVENT_OR_PROXY_LOAD_FAILURE"}
    with file.open("rb") as stream:
        stream.seek(0, os.SEEK_END)
        size = stream.tell()
        stream.seek(max(0, size - MAX_TAIL))
        data = stream.read(MAX_TAIL)
    lines = [redact(line, game) for line in data.decode("utf-8", errors="replace").splitlines()]
    failures = [line for line in lines if re.search(
        r"(?i)\b(error|exception|fatal|failed|plthook|crash|not found|abort)\b", line)]
    markers = {
        "loader_version_line": any("MelonLoader" in line and "v0." in line for line in lines),
        "interop_generation_successful": any("Assembly Generation Successful!" in line for line in lines),
        "support_module_loaded": any("Support Module Loaded:" in line for line in lines),
        "waseku_atlas_probe_initialized": any("[WASEKU] AtlasProbe " in line and " ready" in line for line in lines),
        "waseku_atlas_probe_capture_completed": any("[WASEKU] Capture finished" in line for line in lines),
        "native_corlib_probe_observed": any("Waseku native corlib:" in line for line in lines),
        "metadata108_layout_handler_selected": any("Waseku metadata108 handlers: class=NativeClassStructHandler_108_0; assembly=NativeAssemblyStructHandler_108_0" in line for line in lines),
        "cpp2il_mentioned": any("Cpp2IL" in line or "cpp2il" in line for line in lines),
        "il2cpp_mentioned": any("IL2CPP" in line.upper() for line in lines),
    }
    exception_index = next((i for i in range(len(lines) - 1, -1, -1)
                            if "Support Module [" in lines[i] and "Exception:" in lines[i]), None)
    exception_context = lines[exception_index:exception_index + 65] if exception_index is not None else []
    native_probe = next((line for line in reversed(lines) if "Waseku native corlib:" in line), None)
    layout_probe = next((line for line in reversed(lines) if "Waseku metadata108 handlers:" in line), None)
    return {"category": "MELONLOADER_LOG_PRESENT", "log_found": True,
            "native_corlib_probe": native_probe,
            "metadata108_layout_probe": layout_probe,
            "support_module_exception_detected": exception_index is not None,
            "support_module_exception_context": exception_context,
            "log_bytes": size, "markers": markers,
            "recent_error_lines": failures[-35:], "last_lines": lines[-25:],
            "note": "Redaction is best-effort; review these lines before sharing."}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("preflight", "prepare", "report", "restore", "debug"))
    parser.add_argument("--game-dir", type=Path, required=True)
    parser.add_argument("--workspace", type=Path,
                        default=Path(os.environ.get("LOCALAPPDATA", "")) / "WasekuMelonLoaderCompat")
    parser.add_argument("--live-test", action="store_true", help="Explicitly authorize temporary game-folder edits")
    args = parser.parse_args()
    if os.name != "nt":
        emit("NOT_RUN", reason="WINDOWS_ONLY")
        return 2
    try:
        game = args.game_dir.resolve(strict=True)
        if game.is_symlink() or not game.is_dir():
            raise SmokeError("GAME_DIRECTORY_INVALID")
        if args.mode == "preflight":
            # Strictly read-only, including checking the pinned build provenance.
            assert_game_not_running()
            verify_game(game)
            refuse_live_wmr_host(game)
            assert_usable_game_paths(game, game / BACKUP_NAME)
            workspace = args.workspace.resolve(strict=True)
            if game == workspace or game in workspace.parents or workspace in game.parents:
                raise SmokeError("GAME_AND_WORKSPACE_OVERLAP")
            verify_candidate(workspace)
            emit("PASS", category="PINNED_LOADER_CANDIDATE_VERIFIED_READ_ONLY",
                 ready_for_explicit_prepare=True,
                 game_files_changed=False, game_saves_changed=False,
                 warning="prepare --live-test is separate and moves loader/mod/userdata folders into a reversible backup")
        elif args.mode == "prepare":
            if not args.live_test:
                raise SmokeError("EXPLICIT_LIVE_TEST_FLAG_REQUIRED")
            assert_game_not_running()
            verify_game(game)
            workspace = args.workspace.resolve(strict=True)
            if game == workspace or game in workspace.parents or workspace in game.parents:
                raise SmokeError("GAME_AND_WORKSPACE_OVERLAP")
            stage, native = verify_candidate(workspace)
            prepare_payload(game, stage, native)
            emit("PASS", category="LOADER_INSTALLED_FOR_ONE_RUNTIME_SMOKE",
                 next_step="Launch Data Center normally from Steam, close it, then use report and restore",
                 actual_runtime_boot_verified=False, saves_intentionally_modified=False)
        elif args.mode == "report":
            emit("PASS", **report(game))
        elif args.mode == "debug":
            assert_game_not_running()
            emit("PASS", **enable_debug(game))
        else:
            assert_game_not_running()
            restore_payload(game)
            emit("PASS", category="PREVIOUS_GAME_LOADER_FILES_RESTORED")
        return 0
    except (SmokeError, smoke.SmokeRefusal) as exc:
        details = {}
        if args.mode == "preflight":
            details = {"game_files_changed": False, "game_saves_changed": False}
            if str(exc) == "OTHER_PROXY_DLL_PRESENT_REQUIRES_REVIEW":
                details["conflicting_proxy_names"] = list(
                    conflicting_proxy_names(args.game_dir))
                details["next_action"] = (
                    "Inspect these DLLs read-only; do not rename, delete "
                    "or bypass the proxy protection.")
            elif str(exc) == "THIRD_PARTY_LOADER_ARTIFACTS_REQUIRE_REVIEW":
                details["foreign_loader_artifacts"] = list(
                    third_party_loader_artifacts(args.game_dir))
                details["next_action"] = (
                    "Review these third-party loader remnants read-only; "
                    "do not rename, delete or reuse them as a bootstrap.")
        emit("FAIL", reason=str(exc), **details)
        return 1
    except (OSError, ValueError):
        emit("FAIL", reason="UNEXPECTED_FILESYSTEM_OR_INPUT_ERROR")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
