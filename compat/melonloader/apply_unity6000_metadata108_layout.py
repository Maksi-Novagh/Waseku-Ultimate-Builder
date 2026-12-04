"""Apply a pinned Unity 6000.6 metadata-v108 *struct layout* compatibility patch.

Data Center uses Unity 6000.6 / metadata 108. The legacy 2023 Il2CppClass
wrapper reads stale bits for System.Object and, crucially, cannot safely
construct new classes because Unity 6000.6 merged the interface tables.
Adopt the exact tested external Il2CppInterop layout patch by its Git blob
checksum, WITHOUT vendoring third-party code into Waseku's repository.

Provenance: itsRevela/Moon-Sweeper-Mahjong (LGPL-3.0 Il2CppInterop derivative),
patches/il2cppinterop-unity-6000.6.patch, pinned commit below.
Their separate Moon Sweepers game used Unity 6000.6.7f1 / metadata v108;
they report working IL2CPP injection. This is not yet a Waseku runtime pass.

Edits local pinned Il2CppInterop sources under --workspace only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
from urllib.request import Request, urlopen
from urllib.error import URLError

INTEROP_COMMIT = "d4535df0840963916a6bd2df2d935453e035b9eb"
UPSTREAM_COMMIT = "9693fee5b8c58880b312c48882c21469580a3ea2"
UPSTREAM_BLOB = "82c13e608fe237225fc51bc6b6d120a6841dee63"
UPSTREAM_PATH = "patches/il2cppinterop-unity-6000.6.patch"
UPSTREAM_URL = (
    "https://raw.githubusercontent.com/itsRevela/Moon-Sweeper-Mahjong/"
    + UPSTREAM_COMMIT + "/" + UPSTREAM_PATH
)
ALLOWED_PATHS = frozenset({
    "Il2CppInterop.Runtime/Injection/ClassInjector.cs",
    "Il2CppInterop.Runtime/Runtime/Il2CppStructs.cs",
    "Il2CppInterop.Runtime/Runtime/VersionSpecific/Assembly/Assembly_108_0.cs",
    "Il2CppInterop.Runtime/Runtime/VersionSpecific/Class/Class_108_0.cs",
    "Il2CppInterop.Runtime/Runtime/VersionSpecific/Class/Interfaces.cs",
})
OLD_VERSION = "<Il2CppInteropVersion>1.6.0-waseku.4</Il2CppInteropVersion>"
NEW_VERSION = "<Il2CppInteropVersion>1.6.0-waseku.5</Il2CppInteropVersion>"
PATCH_MAX_BYTES = 100_000
MAIN_ANCHOR = "            // Waseku: confirm real native System.Object class before injection."
GATE_MARKER = "Waseku metadata v108 native struct handler gate"
MAIN_GATE = """            // Waseku metadata v108 native struct handler gate.
            // Abort before *any* managed class injection if old 2023
            // wrappers were selected for Unity 6000.6 by mistake.
            if (InternalUtils.UnityInformationHandler.EngineVersion.Major == 6000
                && InternalUtils.UnityInformationHandler.EngineVersion.Minor == 6)
            {
                var layoutType = typeof(Il2CppInterop.Runtime.Runtime.UnityVersionHandler);
                var binding = BindingFlags.Static | BindingFlags.NonPublic;
                var classHandler = layoutType.GetField("classStructHandler", binding)?.GetValue(null)?.GetType().Name;
                var assemblyHandler = layoutType.GetField("assemblyStructHandler", binding)?.GetValue(null)?.GetType().Name;
                MelonLogger.Msg($"Waseku metadata108 handlers: class={classHandler}; assembly={assemblyHandler}");
                if (classHandler != "NativeClassStructHandler_108_0"
                    || assemblyHandler != "NativeAssemblyStructHandler_108_0")
                    throw new InvalidOperationException("Waseku: incorrect native metadata108 struct handlers; refusing injection.");
            }

"""


class FixError(Exception):
    pass


def git_blob_id(raw: bytes) -> str:
    return hashlib.sha1(f"blob {len(raw)}\0".encode("ascii") + raw).hexdigest()


def validate_patch(raw: bytes) -> None:
    if len(raw) > PATCH_MAX_BYTES or git_blob_id(raw) != UPSTREAM_BLOB:
        raise FixError("UPSTREAM_PATCH_BLOB_CHECK_FAILED")
    try:
        patch = raw.decode("utf-8")
    except UnicodeError as exc:
        raise FixError("UPSTREAM_PATCH_ENCODING_INVALID") from exc
    pairs = re.findall(r"^diff --git a/(\S+) b/(\S+)$", patch, flags=re.MULTILINE)
    if len(pairs) != len(ALLOWED_PATHS):
        raise FixError("UPSTREAM_PATCH_FILE_SET_CHANGED")
    if any(a != b for a, b in pairs) or {a for a, _ in pairs} != ALLOWED_PATHS:
        raise FixError("UPSTREAM_PATCH_PATHS_NOT_ALLOWED")
    if 'ApplicableToUnityVersionsSince("6000.6.0")' not in patch:
        raise FixError("UPSTREAM_PATCH_UNITY_VERSION_MISMATCH")
    if "SetupInterfaceDataTable" not in patch:
        raise FixError("UPSTREAM_PATCH_MISSING_INTERFACE_TABLE_FIX")


def fetch_patch() -> bytes:
    try:
        with urlopen(Request(UPSTREAM_URL, headers={
                "User-Agent": "Waseku-Builder-Il2CppInteropPatch/1.0"
             }), timeout=25) as response:
            raw = response.read(PATCH_MAX_BYTES + 1)
    except (OSError, URLError) as exc:
        raise FixError("UPSTREAM_PATCH_DOWNLOAD_UNAVAILABLE") from exc
    validate_patch(raw)
    return raw


def patch_support_main(source: str) -> tuple[str, bool]:
    normalized = source.replace("\r\n", "\n")
    if GATE_MARKER in normalized:
        if normalized.count(GATE_MARKER) != 1 or normalized.count("NativeClassStructHandler_108_0") != 1 or normalized.count("NativeAssemblyStructHandler_108_0") != 1:
            raise FixError("UNRECOGNIZED_LAYOUT_HANDLER_GUARD")
        return normalized, False
    if normalized.count(MAIN_ANCHOR) != 1:
        raise FixError("MISSING_WASEKU_NATIVE_IDENTITY_PROBE")
    return normalized.replace(MAIN_ANCHOR, MAIN_GATE + MAIN_ANCHOR, 1), True


def verify_checkout(checkout: Path) -> None:
    if not checkout.is_dir() or checkout.is_symlink() or not (checkout / ".git").exists():
        raise FixError("INTEROP_SOURCE_CHECKOUT_MISSING")
    try:
        p = subprocess.run(
            ["git", "-C", str(checkout), "rev-parse", "HEAD"],
            capture_output=True, check=True, timeout=10,
        )
        commit = p.stdout.decode("ascii").strip()
    except (OSError, UnicodeError, subprocess.SubprocessError) as exc:
        raise FixError("CANNOT_VALIDATE_SOURCE_PIN") from exc
    if commit != INTEROP_COMMIT:
        raise FixError("INTEROP_SOURCE_PIN_MISMATCH")


def git_apply(checkout: Path, patch_file: Path, args: list[str]) -> bool:
    try:
        p = subprocess.run(
            ["git", "-C", str(checkout), "apply", "--whitespace=nowarn", "--ignore-space-change", *args, str(patch_file)],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise FixError("GIT_APPLY_TOOL_UNAVAILABLE") from exc
    return p.returncode == 0


def patch_version(source: str) -> tuple[str, bool]:
    normalized = source.replace("\r\n", "\n")
    if normalized.count(NEW_VERSION) == 1 and OLD_VERSION not in normalized:
        return normalized, False
    if normalized.count(OLD_VERSION) != 1 or NEW_VERSION in normalized:
        raise FixError("UNEXPECTED_NUGET_VERSION_BEFORE_LAYOUT_FIX")
    return normalized.replace(OLD_VERSION, NEW_VERSION), True


def upgrade(workspace: Path, *, patch: bytes | None = None) -> dict:
    interop = workspace / "Il2CppInterop"
    melon = workspace / "MelonLoader"
    verify_checkout(interop)
    props_file = melon / "Directory.Build.props"
    main_file = melon / "Dependencies/SupportModules/Il2Cpp/Main.cs"
    if not main_file.is_file() or main_file.is_symlink():
        raise FixError("MELON_SOURCE_MAIN_MISSING")
    try:
        revised_main, main_needed = patch_support_main(main_file.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError) as exc:
        raise FixError("MELON_SOURCE_MAIN_UNREADABLE") from exc
    if not props_file.is_file() or props_file.is_symlink():
        raise FixError("MELON_SOURCE_PROPS_MISSING")
    try:
        revised_props, version_needed = patch_version(props_file.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError) as exc:
        raise FixError("NUGET_VERSION_FILE_UNREADABLE") from exc

    raw = fetch_patch() if patch is None else patch
    validate_patch(raw)

    for name in ALLOWED_PATHS:
        p = interop / name
        if p.is_symlink():
            raise FixError("INTEROP_PATCH_REFUSES_SYMLINKS")

    # The patch file is transient, outside the user's Steam game and repo.
    import tempfile
    with tempfile.TemporaryDirectory(prefix="waseku-layout-v108-") as tmp:
        tmp_patch = Path(tmp) / "interop.patch"
        tmp_patch.write_bytes(raw)
        already_applied = git_apply(interop, tmp_patch, ["--reverse", "--check"])
        if not already_applied:
            if not git_apply(interop, tmp_patch, ["--check"]):
                raise FixError("LAYOUT_PATCH_DOES_NOT_MATCH_PINNED_SOURCE")
            if not git_apply(interop, tmp_patch, []):
                raise FixError("LAYOUT_PATCH_APPLICATION_FAILED")
    try:
        if main_needed:
            main_file.write_text(revised_main, encoding="utf-8", newline="\n")
        if version_needed:
            props_file.write_text(revised_props, encoding="utf-8", newline="\n")
    except OSError as exc:
        raise FixError("NUGET_VERSION_UPDATE_FAILED") from exc

    return {
        "result": "PASS",
        "unity_6000_6_layout_patch": "already_applied" if already_applied else "applied",
        "class_108_handler_included": True,
        "assembly_108_handler_included": True,
        "merged_interface_table_builder_included": True,
        "metadata108_runtime_guard_added": main_needed,
        "interop_package_version": "1.6.0-waseku.5",
        "game_files_modified": False,
        "saves_accessed": False,
        "upstream_patch_git_blob": UPSTREAM_BLOB,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    opt = parser.parse_args()
    try:
        print(json.dumps(upgrade(opt.workspace), sort_keys=True, indent=2))
    except FixError as exc:
        print(json.dumps({"result": "FAIL", "reason": str(exc)}, sort_keys=True))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
