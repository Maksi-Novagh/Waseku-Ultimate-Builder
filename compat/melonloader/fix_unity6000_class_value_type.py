"""Pin-preserving Unity 6000.6 native corlib/value-type compatibility fix.

Real Data Center log: interop assembly generation completed, then
MonoEnumeratorWrapper.Register() failed because Il2CppInterop's older
Il2CppClass byval/this_arg bitfield heuristic reported System.Object as a
value type. The IL2CPP native export knows its own runtime layout. Read it
instead of guessing from the 2023-era struct for Unity 6000.x.

Patch only the two pinned LOCAL source checkouts and increment the local
NuGet package version. Never patch generated DLLs or Steam game binaries.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess

INTEROP_COMMIT = "d4535df0840963916a6bd2df2d935453e035b9eb"
MELON_COMMIT = "982ed9981ac5b0619648a2e79bcc02fd8861db33"
CLASS_BLOB = "68d97a4c82570209f12f7e867c712739bc1060e1"
MAIN_BLOB = "1dbeee12f5bd941418a33b4071ff5895234749d0"
CLASS_PATH = Path("Il2CppInterop.Runtime/Runtime/VersionSpecific/Class/Class_29_2.cs")
MAIN_PATH = Path("Dependencies/SupportModules/Il2Cpp/Main.cs")
CLASS_MARKER = "Waseku: native Unity 6000 class-value classification"
MAIN_MARKER = "Waseku: confirm real native System.Object class before injection"
OLD_VERSION = "<Il2CppInteropVersion>1.6.0-waseku.2</Il2CppInteropVersion>"
NEW_VERSION = "<Il2CppInteropVersion>1.6.0-waseku.3</Il2CppInteropVersion>"
OLD_CLASS = """            public bool ValueType
            {
                get => ByValArg.ValueType && ThisArg.ValueType;
                set { }
            }"""
NEW_CLASS = """            public bool ValueType
            {
                // Waseku: native Unity 6000 class-value classification.
                // New Unity 6 IL2CPP layouts may differ from the 2023 bitfield
                // heuristic. The game's own export is authoritative here.
                // No exception swallowing: if unavailable, fail rather than
                // silently treating an unsafe base class as valid.
                get => Il2CppInterop.Runtime.Startup.Il2CppInteropRuntime.Instance.UnityVersion.Major >= 6000
                    ? Il2CppInterop.Runtime.IL2CPP.il2cpp_class_is_valuetype(Pointer)
                    : ByValArg.ValueType && ThisArg.ValueType;
                set { }
            }"""
OLD_MAIN = "            MonoEnumeratorWrapper.Register();"
NEW_MAIN = """            // Waseku: confirm real native System.Object class before injection.
            // Helps distinguish an incorrect managed class pointer from a
            // changed native Il2CppClass bitfield layout.
            if (InternalUtils.UnityInformationHandler.EngineVersion.Major >= 6000)
            {
                var objectClass = Il2CppInterop.Runtime.Il2CppClassPointerStore<Il2CppSystem.Object>.NativeClassPtr;
                if (objectClass == IntPtr.Zero)
                    throw new InvalidOperationException("Waseku: System.Object native class pointer is null.");
                var className = Il2CppInterop.Runtime.IL2CPP.il2cpp_class_get_name_(objectClass);
                var classNamespace = Il2CppInterop.Runtime.IL2CPP.il2cpp_class_get_namespace_(objectClass);
                var nativeValueType = Il2CppInterop.Runtime.IL2CPP.il2cpp_class_is_valuetype(objectClass);
                MelonLogger.Msg($"Waseku native corlib: {classNamespace}.{className}; valueType={nativeValueType}");
                if (className != "Object" || classNamespace != "System" || nativeValueType)
                    throw new InvalidOperationException("Waseku: System.Object native class identity is inconsistent; refusing class injection.");
            }

            MonoEnumeratorWrapper.Register();"""


class FixError(Exception):
    pass


def blob_id(data: bytes) -> str:
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()


def patch_single(source: str, original: str, changed: str, marker: str) -> tuple[str, bool]:
    normalized = source.replace("\r\n", "\n")
    if marker in normalized:
        if normalized.count(marker) != 1 or normalized.count(changed) != 1:
            raise FixError("UNRECOGNIZED_PREVIOUS_PATCH")
        return normalized, False
    if normalized.count(original) != 1:
        raise FixError("UPSTREAM_SOURCE_ANCHOR_CHANGED")
    return normalized.replace(original, changed, 1), True


def patch_class(source: str) -> tuple[str, bool]:
    return patch_single(source, OLD_CLASS, NEW_CLASS, CLASS_MARKER)


def patch_main(source: str) -> tuple[str, bool]:
    # The follow-up enum patch extends this probe; preserve its stricter
    # native checks instead of rejecting an already upgraded workspace.
    normalized = source.replace("\r\n", "\n")
    upgraded = "var nativeEnumType = Il2CppInterop.Runtime.IL2CPP.il2cpp_class_is_enum(objectClass);"
    strict_guard = 'if (className != "Object" || classNamespace != "System" || nativeValueType || nativeEnumType)'
    if upgraded in normalized:
        if normalized.count(MAIN_MARKER) != 1 or normalized.count(upgraded) != 1 or normalized.count(strict_guard) != 1:
            raise FixError("UNRECOGNIZED_PREVIOUS_PATCH")
        return normalized, False
    return patch_single(source, OLD_MAIN, NEW_MAIN, MAIN_MARKER)


def patch_version(source: str) -> tuple[str, bool]:
    # The enum-type patch advances the package to .4; do not downgrade it
    # when Build-Compat is rerun in an already patched workspace.
    for later_version in ("1.6.0-waseku.4", "1.6.0-waseku.5"):
        later = f"<Il2CppInteropVersion>{later_version}</Il2CppInteropVersion>"
        if source.count(later) == 1 and OLD_VERSION not in source and NEW_VERSION not in source:
            return source, False
    if source.count(NEW_VERSION) == 1 and OLD_VERSION not in source:
        return source, False
    if source.count(OLD_VERSION) != 1 or NEW_VERSION in source:
        raise FixError("UNRECOGNIZED_LOCAL_PACKAGE_VERSION")
    return source.replace(OLD_VERSION, NEW_VERSION), True


def verify_commit(checkout: Path, expected: str) -> None:
    if not checkout.is_dir() or not (checkout / ".git").exists():
        raise FixError("PINNED_SOURCE_CHECKOUT_MISSING")
    try:
        actual = subprocess.run(
            ["git", "-C", str(checkout), "rev-parse", "HEAD"],
            capture_output=True, check=True, timeout=12,
        ).stdout.decode("ascii").strip()
    except (OSError, UnicodeError, subprocess.SubprocessError) as exc:
        raise FixError("CANNOT_VERIFY_PINNED_COMMIT") from exc
    if actual != expected:
        raise FixError("PINNED_SOURCE_COMMIT_MISMATCH")


def upgrade(workspace: Path) -> dict:
    interop = workspace / "Il2CppInterop"
    melon = workspace / "MelonLoader"
    verify_commit(interop, INTEROP_COMMIT)
    verify_commit(melon, MELON_COMMIT)

    targets = [
        (interop / CLASS_PATH, CLASS_BLOB, patch_class),
        (melon / MAIN_PATH, MAIN_BLOB, patch_main),
        (melon / "Directory.Build.props", None, patch_version),
    ]
    outputs: list[tuple[Path, str, bool]] = []
    for path, sha, apply in targets:
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 250_000:
                raise FixError("UNSAFE_OR_MISSING_SOURCE_FILE")
            original = path.read_bytes()
            new, changed = apply(original.decode("utf-8-sig"))
            if sha is not None and changed and (
                sha not in (blob_id(original), blob_id(original.replace(b"\r\n", b"\n")))
            ):
                raise FixError("UPSTREAM_BLOB_MISMATCH")
            outputs.append((path, new, changed))
        except (OSError, UnicodeError) as exc:
            raise FixError("SOURCE_READ_FAILED") from exc

    # Check every target before any write, to avoid half-applied fixes.
    try:
        for path, revised, changed in outputs:
            if changed:
                path.write_text(revised, encoding="utf-8", newline="\n")
    except OSError as exc:
        raise FixError("LOCAL_SOURCE_WRITE_FAILED") from exc
    return {
        "result": "PASS",
        "native_value_type_fix_applied": outputs[0][2],
        "native_object_probe_added": outputs[1][2],
        "package_version_upgraded": outputs[2][2],
        "interop_package_version": "1.6.0-waseku.3",
        "steam_game_modified": False,
        "saves_accessed": False,
    }


def main() -> int:
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--workspace", type=Path, required=True)
    opt = arg.parse_args()
    try:
        print(json.dumps(upgrade(opt.workspace), sort_keys=True, indent=2))
    except FixError as exc:
        print(json.dumps({"result": "FAIL", "reason": str(exc)}, sort_keys=True))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
