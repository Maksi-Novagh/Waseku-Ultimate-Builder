"""First genuine Data Center IL2CPP metadata 108 smoke test (not a game launch).

Executes the PINNED compiled Cpp2IL against the actual game assembly and
metadata in read-only input mode. No --output-as, no generation of managed
assemblies, no MelonLoader installation, no game executable launch, no save
access, no game copying. Only a separate, bounded LOCALAPPDATA working folder
is created. Console output is classified, never printed verbatim (private
paths/Steam IDs in tool exceptions are not shared).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys

META_MAGIC = 0xFAB11BAF
META_VERSION = 108
UNITY_VERSION = "6000.6.10f1"
CPP2IL_EXE_SHA256 = "6b095dd603239e155d40a43753bd175f4b61f6734510a4cd809ca919283ba652"
CPP_REL = Path("stage/MelonLoader/Dependencies/Il2CppAssemblyGenerator/Cpp2IL/Cpp2IL.exe")
MANIFEST_REL = Path("stage/waseku-build-manifest.json")
SOURCE_PINS = {
    "MelonLoaderSource": "982ed9981ac5b0619648a2e79bcc02fd8861db33",
    "Il2CppInteropSource": "d4535df0840963916a6bd2df2d935453e035b9eb",
    "Cpp2ILSource": "b5ad444b82267cb1e4b88b8b373c008105bdea52",
}
MAX_LOG_BYTES = 2 * 1024 * 1024
MIN_SCRATCH_FREE_BYTES = 512 * 1024 * 1024


class SmokeRefusal(Exception):
    """Report a bounded, privacy-safe refusal code, never a private path."""


def sha256_file(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            sha.update(chunk)
    return sha.hexdigest()


def metadata_version(path: Path) -> int | None:
    try:
        if path.is_symlink() or not path.is_file():
            return None
        with path.open("rb") as stream:
            raw = stream.read(8)
        if len(raw) != 8:
            return None
        magic, version = struct.unpack("<II", raw)
        return version if magic == META_MAGIC else None
    except OSError:
        return None


def select_game_inputs(game: Path) -> tuple[Path, Path, str]:
    """Only discover filenames, metadata version and Unity version; no save I/O."""
    if not game.is_dir():
        raise SmokeRefusal("GAME_DIRECTORY_NOT_FOUND")
    assembly = game / "GameAssembly.dll"
    if not assembly.is_file() or assembly.is_symlink():
        raise SmokeRefusal("GAME_ASSEMBLY_MISSING")
    matched = []
    try:
        for directory in game.iterdir():
            if not directory.is_dir() or not directory.name.lower().endswith("_data"):
                continue
            exe = game / (directory.name[:-5] + ".exe")
            metadata = directory / "il2cpp_data/Metadata/global-metadata.dat"
            ggm = directory / "globalgamemanagers"
            if exe.is_file() and metadata.is_file() and ggm.is_file():
                matched.append((exe, metadata, ggm))
    except OSError:
        raise SmokeRefusal("GAME_DIRECTORY_NOT_READABLE")
    if len(matched) != 1:
        raise SmokeRefusal("EXPECTED_ONE_UNAMBIGUOUS_IL2CPP_GAME")
    exe, metadata, ggm = matched[0]
    if exe.name.lower() != "data center.exe":
        raise SmokeRefusal("EXPECTED_DATA_CENTER_EXECUTABLE")
    if metadata_version(metadata) != META_VERSION:
        raise SmokeRefusal("GAME_METADATA_IS_NOT_VERSION_108")
    try:
        with ggm.open("rb") as stream:
            detected = stream.read(2 * 1024 * 1024)
        if UNITY_VERSION.encode("ascii") not in detected:
            raise SmokeRefusal("GAME_UNITY_VERSION_MISMATCH")
    except OSError:
        raise SmokeRefusal("CANNOT_READ_GAME_UNITY_VERSION")
    return assembly, metadata, exe.name


def verify_candidate(workspace: Path, expected_digest: str = CPP2IL_EXE_SHA256) -> Path:
    executable = workspace / CPP_REL
    manifest_file = workspace / MANIFEST_REL
    if executable.is_symlink() or not executable.is_file():
        raise SmokeRefusal("PINNED_CPP2IL_EXECUTABLE_MISSING")
    if executable.stat().st_size > 128 * 1024 * 1024:
        raise SmokeRefusal("UNEXPECTED_CPP2IL_SIZE")
    if sha256_file(executable) != expected_digest:
        raise SmokeRefusal("CPP2IL_SHA256_MISMATCH")
    try:
        if manifest_file.is_symlink() or manifest_file.stat().st_size > 100_000:
            raise ValueError()
        manifest = json.loads(manifest_file.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, ValueError):
        raise SmokeRefusal("PINNED_BUILD_MANIFEST_MISSING")
    if not isinstance(manifest, dict) or not all(
        manifest.get(k) == v for k, v in SOURCE_PINS.items()
    ):
        raise SmokeRefusal("PINNED_BUILD_SOURCE_MISMATCH")
    if not all((
        manifest.get("UnityExpected") == UNITY_VERSION,
        manifest.get("MetadataExpected") == META_VERSION,
        manifest.get("DSInteropFixDependency") is False,
        manifest.get("GameFilesModified") is False,
        manifest.get("GameSavesWritten") is False,
    )):
        raise SmokeRefusal("PINNED_BUILD_SAFETY_FLAGS_INVALID")
    return executable


def game_running(exe_name: str) -> bool:
    """Fail closed if we cannot determine whether Data Center is running."""
    try:
        result = subprocess.run(
            ["tasklist", "/fo", "csv", "/nh"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=15, check=False,
        )
        if result.returncode:
            raise SmokeRefusal("CANNOT_CONFIRM_GAME_IS_CLOSED")
        output = result.stdout.decode("utf-8", errors="replace")
        return any(row and row[0].strip().casefold() == exe_name.casefold()
                   for row in csv.reader(output.splitlines()))
    except (OSError, subprocess.TimeoutExpired, csv.Error):
        raise SmokeRefusal("CANNOT_CONFIRM_GAME_IS_CLOSED")


def make_cpp_args(cpp: Path, binary: Path, metadata: Path,
                  scratch: Path) -> list[str]:
    # No --game-path, --output-as, processor, or output of managed DLLs.
    # Upstream Cpp2IL Program.cs skips ALL format output when not specified.
    return [
        str(cpp),
        "--force-binary-path=" + str(binary),
        "--force-metadata-path=" + str(metadata),
        "--force-unity-version=" + UNITY_VERSION,
        "--low-memory-mode",
        "--output-to=" + str(scratch),
    ]


def categorize(output: bytes, code: int) -> tuple[bool, str]:
    limited = output[:MAX_LOG_BYTES].decode("utf-8", errors="replace")
    done = ("No output format requested" in limited
            and "Done. Total execution time" in limited)
    if code == 0 and done:
        return True, "CPP2IL_108_INITIALIZED_WITHOUT_OUTPUT"
    if "Unsupported metadata version" in limited:
        return False, "UNSUPPORTED_METADATA_VERSION"
    if "LibCpp2ILInitializationException" in limited:
        return False, "LIBCPP2IL_INITIALIZATION_EXCEPTION"
    if "Failed to parse command line arguments" in limited:
        return False, "CPP2IL_COMMANDLINE_REJECTED"
    return False, "CPP2IL_EXIT_OR_COMPLETION_MARKER_FAILED"


def read_stat(path: Path) -> tuple[int, int]:
    s = path.stat()
    return s.st_size, s.st_mtime_ns


def run_smoke(workspace: Path, game: Path, *, timeout: int = 180) -> dict:
    report = {
        "test_kind": "REAL_GAME_CPP2IL_METADATA108_NO_OUTPUT",
        "result": "NOT_RUN",
        "cpp2il_initialized_real_metadata_108": False,
        "runtime_loader_game_startup_verified": False,
        "unity_il2cpp_native_abi_verified": False,
        "melonloader_mods_without_DS_InteropFix_verified": False,
        "game_executable_launched": False,
        "save_files_accessed": False,
        "managed_dll_output_requested": False,
        "game_copy_created": False,
        "private_paths_in_report": False,
        "installation_approved": False,
        "go_no_go_for_game_install": "NO_GO",
    }
    try:
        if not 30 <= timeout <= 600:
            raise SmokeRefusal("INVALID_TIMEOUT")
        workspace = workspace.resolve(strict=True)
        game = game.resolve(strict=True)
        if workspace == game or workspace in game.parents or game in workspace.parents:
            raise SmokeRefusal("GAME_AND_WORKSPACE_OVERLAP")
        cpp = verify_candidate(workspace)
        binary, metadata, exe_name = select_game_inputs(game)
        if game_running(exe_name):
            raise SmokeRefusal("GAME_IS_CURRENTLY_RUNNING")
        scratch = workspace / "smoke-cpp2il108"
        if scratch.is_symlink():
            raise SmokeRefusal("TEST_WORKDIR_IS_A_SYMLINK")
        scratch.mkdir(parents=True, exist_ok=True)
        if any(scratch.iterdir()):
            raise SmokeRefusal("TEST_WORKDIR_MUST_BE_EMPTY")
        if shutil.disk_usage(scratch).free < MIN_SCRATCH_FREE_BYTES:
            raise SmokeRefusal("INSUFFICIENT_FREE_SPACE_FOR_SAFE_TEST")
        before = (read_stat(binary), read_stat(metadata))
        args = make_cpp_args(cpp, binary, metadata, scratch)
        env = os.environ.copy()
        env["DOTNET_CLI_TELEMETRY_OPTOUT"] = "1"
        env["DOTNET_SKIP_FIRST_TIME_EXPERIENCE"] = "1"
        env["NO_COLOR"] = "1"
        try:
            completed = subprocess.run(
                args, cwd=scratch, env=env,
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, timeout=timeout, check=False,
            )
            parsed, category = categorize(completed.stdout, completed.returncode)
        except subprocess.TimeoutExpired:
            parsed, category = False, "CPP2IL_TEST_TIMED_OUT_AND_STOPPED"
        except OSError:
            parsed, category = False, "CPP2IL_PROCESS_START_FAILED"

        unchanged = before == (read_stat(binary), read_stat(metadata))
        scratch_items = list(scratch.iterdir())
        no_outputs = not scratch_items
        report.update({
            "result": "PASS" if (parsed and unchanged and no_outputs) else "FAIL",
            "cpp2il_initialized_real_metadata_108": parsed,
            "safe_result_category": category,
            "game_assembly_and_metadata_file_stats_unchanged": unchanged,
            "scratch_output_directory_empty": no_outputs,
            "test_completed_without_game_save_access": True,
        })
    except (SmokeRefusal, FileNotFoundError) as exc:
        report["safe_result_category"] = (
            exc.args[0] if isinstance(exc, SmokeRefusal)
            else "GAME_OR_WORKSPACE_PATH_NOT_FOUND"
        )
    except OSError:
        report["safe_result_category"] = "UNEXPECTED_FILE_ACCESS_ERROR"
    return report


def main() -> int:
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--game-dir", type=Path, required=True)
    arg.add_argument("--timeout-seconds", type=int, default=180)
    opts = arg.parse_args()
    if os.name != "nt":
        result = {"result": "NOT_RUN", "reason": "WINDOWS_ONLY",
                  "installation_approved": False}
        print(json.dumps(result, indent=2))
        return 2
    root = os.environ.get("LOCALAPPDATA")
    if not root:
        print(json.dumps({"result": "NOT_RUN", "reason": "LOCALAPPDATA_NOT_FOUND",
                          "installation_approved": False}))
        return 2
    report = run_smoke(Path(root) / "WasekuMelonLoaderCompat",
                       opts.game_dir, timeout=opts.timeout_seconds)
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["result"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
