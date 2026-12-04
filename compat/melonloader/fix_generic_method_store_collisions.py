"""Idempotently fix colliding generic method-store metadata in pinned Il2CppInterop.

The upstream method signature mangler can assign the same friendly signature to
different overloads (in Data Center: Unity.Collections.HashSetExtensions).
This patch ONLY disambiguates generated private pointer fields and generic
store type names. It does not remove methods, types, or bypass validation.

Changes exclusively an existing pinned local source checkout under workspace.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

IL2CPP_INTEROP_PIN = "d4535df0840963916a6bd2df2d935453e035b9eb"
METHOD_CONTEXT_BLOB = "aab6be75b6b381f960d945088442f3edda34dc6a"
RELATIVE = Path("Il2CppInterop.Generator/Contexts/MethodRewriteContext.cs")
VERSIONS = {
    "1.6.0-waseku.1": "1.6.0-waseku.2",
    "1.6.0-waseku.2": "1.6.0-waseku.2",
}
MARKER = "Waseku: distinguish generated helper metadata names for distinct overloads"
ANCHOR = (
    "        UnmangledNameWithSignature = UnmangleMethodNameWithSignature();\n"
    "\n"
    "        NewMethod.Name = UnmangledName;"
)
REPLACEMENT = (
    "        UnmangledNameWithSignature = UnmangleMethodNameWithSignature();\n"
    "\n"
    "        // " + MARKER + ".\n"
    "        // Mangled parameter types can collapse distinct generic overloads\n"
    "        // to the same friendly signature. Keep all methods and give each\n"
    "        // generated pointer field / generic store its own metadata name.\n"
    "        var syntheticSignature = UnmangledNameWithSignature;\n"
    "        var syntheticCollisionIndex = 0;\n"
    "        while (DeclaringType.NewType.Fields.Any(field =>\n"
    '                   field.Name == "NativeMethodInfoPtr_" + syntheticSignature)\n'
    "               || (OriginalMethod.HasGenericParameters()\n"
    "                   && DeclaringType.NewType.NestedTypes.Any(nested =>\n"
    '                       nested.Name == "MethodInfoStoreGeneric_" + syntheticSignature\n'
    '                                      + "`" + OriginalMethod.GenericParameters.Count)))\n'
    "        {\n"
    "            syntheticCollisionIndex++;\n"
    "            syntheticSignature = UnmangledNameWithSignature +\n"
    '                                 "_WasekuOverload_" + syntheticCollisionIndex;\n'
    "        }\n"
    "        UnmangledNameWithSignature = syntheticSignature;\n"
    "\n"
    "        NewMethod.Name = UnmangledName;"
)
OLD_VERSION = "<Il2CppInteropVersion>1.6.0-waseku.1</Il2CppInteropVersion>"
NEW_VERSION = "<Il2CppInteropVersion>1.6.0-waseku.2</Il2CppInteropVersion>"


class FixError(Exception):
    pass


def blob_id(contents: bytes) -> str:
    return hashlib.sha1(f"blob {len(contents)}\0".encode() + contents).hexdigest()


def patch_context(source: str) -> tuple[str, bool]:
    normalized = source.replace("\r\n", "\n")
    if MARKER in normalized:
        if normalized.count(MARKER) != 1 or normalized.count("syntheticCollisionIndex++") != 1:
            raise FixError("EXISTING_COLLISION_PATCH_NOT_RECOGNIZED")
        return normalized, False
    if normalized.count(ANCHOR) != 1:
        raise FixError("UPSTREAM_METHOD_CONTEXT_PATTERN_CHANGED")
    return normalized.replace(ANCHOR, REPLACEMENT, 1), True


def patch_version(source: str) -> tuple[str, bool]:
    # Later Unity 6000 source fixes advance the local package to .3 / .4.
    # Never downgrade it when rerunning Build-Compat in the same workspace.
    for later in ("1.6.0-waseku.3", "1.6.0-waseku.4", "1.6.0-waseku.5"):
        if source.count(f"<Il2CppInteropVersion>{later}</Il2CppInteropVersion>") == 1 and OLD_VERSION not in source and NEW_VERSION not in source:
            return source, False
    if source.count(NEW_VERSION) == 1 and OLD_VERSION not in source:
        return source, False
    if source.count(OLD_VERSION) != 1 or NEW_VERSION in source:
        raise FixError("LOCAL_MELONLOADER_PACKAGE_VERSION_UNEXPECTED")
    return source.replace(OLD_VERSION, NEW_VERSION), True


def upgrade(workspace: Path) -> dict:
    upstream = workspace / "Il2CppInterop"
    melon = workspace / "MelonLoader"
    if not upstream.is_dir() or not (upstream / ".git").exists() or not (melon / ".git").exists():
        raise FixError("PINNED_LOCAL_SOURCE_CHECKOUTS_NOT_FOUND")
    try:
        rev = subprocess.run(
            ["git", "-C", str(upstream), "rev-parse", "HEAD"],
            capture_output=True, timeout=10, check=True,
        ).stdout.decode("ascii", errors="replace").strip()
    except (OSError, subprocess.SubprocessError):
        raise FixError("CANNOT_VERIFY_INTEROP_GIT_PIN")
    if rev != IL2CPP_INTEROP_PIN:
        raise FixError("INTEROP_SOURCE_COMMIT_MISMATCH")
    context_path = upstream / RELATIVE
    props_path = melon / "Directory.Build.props"
    try:
        if any(p.is_symlink() or not p.is_file() or p.stat().st_size > 250_000
               for p in (context_path, props_path)):
            raise FixError("UNSAFE_OR_MISSING_SOURCE_FILE")
        raw = context_path.read_bytes()
        source = raw.decode("utf-8-sig")
        props = props_path.read_text(encoding="utf-8-sig")
        new_context, changed = patch_context(source)
        new_props, props_changed = patch_version(props)
        if changed and not (
            blob_id(raw) == METHOD_CONTEXT_BLOB
            or blob_id(raw.replace(b"\r\n", b"\n")) == METHOD_CONTEXT_BLOB
        ):
            raise FixError("UPSTREAM_METHOD_CONTEXT_BLOB_MISMATCH")
        if changed:
            context_path.write_text(new_context, encoding="utf-8", newline="\n")
        if props_changed:
            props_path.write_text(new_props, encoding="utf-8", newline="\n")
    except (OSError, UnicodeError) as exc:
        raise FixError("LOCAL_SOURCE_READ_WRITE_ERROR") from exc
    return {
        "result": "PASS",
        "source_collision_patch_applied": changed,
        "package_version_upgraded": props_changed,
        "interop_package_version": "1.6.0-waseku.2",
        "game_files_modified": False,
        "game_saves_accessed": False,
    }


def main() -> int:
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--workspace", type=Path, required=True)
    opts = arg.parse_args()
    try:
        print(json.dumps(upgrade(opts.workspace), indent=2, sort_keys=True))
    except FixError as exc:
        print(json.dumps({"result": "FAIL", "reason": str(exc)}, sort_keys=True))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
