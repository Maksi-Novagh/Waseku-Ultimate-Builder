"""Unity 6000 native enum classification after the verified value-type probe.

Real Data Center log: native System.Object valueType=False, while
ClassInjector still threw its shared 'value type' error. Its original
condition checks ValueType **OR EnumType**. Unity 6000 still reads EnumType
from obsolete Il2CppClass bitfields in the pinned 2023-era wrapper.

Preserve both checks; for Unity 6000+ use native il2cpp_class_is_enum.
Patch only pinned isolated source checkouts and increment NuGet to .4.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess

INTEROP_COMMIT = "d4535df0840963916a6bd2df2d935453e035b9eb"
MELON_COMMIT = "982ed9981ac5b0619648a2e79bcc02fd8861db33"
CLASS_PATH = Path("Il2CppInterop.Runtime/Runtime/VersionSpecific/Class/Class_29_2.cs")
MAIN_PATH = Path("Dependencies/SupportModules/Il2Cpp/Main.cs")
ENUM_MARKER = "Waseku: use game's native Unity 6000 enum classification"
MAIN_MARKER = "Waseku: confirm real native System.Object class before injection"
OLD_ENUM_GET = ("                get => this.CheckBit(_bitfield0offset, "
                "(int)Il2CppClass_29_2.Bitfield0.BIT_enumtype);")
NEW_ENUM_GET = (
    "                // " + ENUM_MARKER + ".\n"
    "                // The old layout can classify System.Object as an enum.\n"
    "                get => Il2CppInterop.Runtime.Startup.Il2CppInteropRuntime.Instance.UnityVersion.Major >= 6000\n"
    "                    ? Il2CppInterop.Runtime.IL2CPP.il2cpp_class_is_enum(Pointer)\n"
    "                    : this.CheckBit(_bitfield0offset, (int)Il2CppClass_29_2.Bitfield0.BIT_enumtype);"
)
OLD_MAIN = (
    "                var nativeValueType = Il2CppInterop.Runtime.IL2CPP.il2cpp_class_is_valuetype(objectClass);\n"
    '                MelonLogger.Msg($"Waseku native corlib: {classNamespace}.{className}; valueType={nativeValueType}");\n'
    '                if (className != "Object" || classNamespace != "System" || nativeValueType)'
)
NEW_MAIN = (
    "                var nativeValueType = Il2CppInterop.Runtime.IL2CPP.il2cpp_class_is_valuetype(objectClass);\n"
    "                var nativeEnumType = Il2CppInterop.Runtime.IL2CPP.il2cpp_class_is_enum(objectClass);\n"
    '                MelonLogger.Msg($"Waseku native corlib: {classNamespace}.{className}; valueType={nativeValueType}; enumType={nativeEnumType}");\n'
    '                if (className != "Object" || classNamespace != "System" || nativeValueType || nativeEnumType)'
)
OLD_VERSION = "<Il2CppInteropVersion>1.6.0-waseku.3</Il2CppInteropVersion>"
NEW_VERSION = "<Il2CppInteropVersion>1.6.0-waseku.4</Il2CppInteropVersion>"


class FixError(Exception):
    pass


def patch_once(source: str, old: str, new: str) -> tuple[str, bool]:
    normalized = source.replace("\r\n", "\n")
    if normalized.count(new) == 1 and normalized.count(old) == 0:
        return normalized, False
    if normalized.count(old) != 1 or new in normalized:
        raise FixError("UNEXPECTED_PINNED_SOURCE_OR_ALREADY_PATCHED")
    return normalized.replace(old, new, 1), True


def patch_enum(source: str) -> tuple[str, bool]:
    if "Waseku: native Unity 6000 class-value classification" not in source:
        raise FixError("VALUE_TYPE_FIX_MISSING")
    return patch_once(source, OLD_ENUM_GET, NEW_ENUM_GET)


def patch_main(source: str) -> tuple[str, bool]:
    if MAIN_MARKER not in source:
        raise FixError("NATIVE_OBJECT_IDENTITY_PROBE_MISSING")
    return patch_once(source, OLD_MAIN, NEW_MAIN)


def patch_version(source: str) -> tuple[str, bool]:
    # The full v108 layout patch advances to .5; rerunning the earlier
    # enum flag patch must never downgrade the newer package.
    normalized = source.replace("\r\n", "\n")
    later = "<Il2CppInteropVersion>1.6.0-waseku.5</Il2CppInteropVersion>"
    if normalized.count(later) == 1 and OLD_VERSION not in normalized and NEW_VERSION not in normalized:
        return normalized, False
    return patch_once(source, OLD_VERSION, NEW_VERSION)


def verify_checkout(path: Path, commit: str) -> None:
    if not (path / ".git").exists() or (path / ".git").is_symlink():
        raise FixError("PINNED_GIT_CHECKOUT_MISSING")
    try:
        result = subprocess.run(
            ["git", "-C", str(path), "rev-parse", "HEAD"],
            capture_output=True, check=True, timeout=10,
        )
        actual = result.stdout.decode("ascii").strip()
    except (OSError, UnicodeError, subprocess.SubprocessError) as exc:
        raise FixError("CANNOT_VERIFY_PINNED_SOURCE_REVISION") from exc
    if actual != commit:
        raise FixError("PINNED_SOURCE_REVISION_MISMATCH")


def upgrade(workspace: Path) -> dict:
    interop = workspace / "Il2CppInterop"
    melon = workspace / "MelonLoader"
    verify_checkout(interop, INTEROP_COMMIT)
    verify_checkout(melon, MELON_COMMIT)
    jobs = (
        (interop / CLASS_PATH, patch_enum),
        (melon / MAIN_PATH, patch_main),
        (melon / "Directory.Build.props", patch_version),
    )
    changes: list[tuple[Path, str, bool]] = []
    for path, patch in jobs:
        try:
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 250_000:
                raise FixError("SOURCE_FILE_NOT_SAFE")
            old = path.read_text(encoding="utf-8-sig")
            new, changed = patch(old)
            changes.append((path, new, changed))
        except (OSError, UnicodeError) as exc:
            raise FixError("SOURCE_NOT_READABLE") from exc

    for path, contents, changed in changes:
        try:
            if changed:
                path.write_text(contents, encoding="utf-8", newline="\n")
        except OSError as exc:
            raise FixError("LOCAL_SOURCE_WRITE_ERROR") from exc
    return {
        "result": "PASS",
        "native_unity6_enum_getter_fixed": changes[0][2],
        "native_object_enum_probe_added": changes[1][2],
        "version_upgraded": changes[2][2],
        "interop_package_version": "1.6.0-waseku.4",
        "game_files_modified": False,
        "saves_accessed": False,
    }


def main() -> int:
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--workspace", type=Path, required=True)
    opt = arg.parse_args()
    try:
        print(json.dumps(upgrade(opt.workspace), indent=2, sort_keys=True))
    except FixError as exc:
        print(json.dumps({"result": "FAIL", "reason": str(exc)}))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
