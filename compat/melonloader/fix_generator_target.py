"""Pin Generator's packaging target in an ISOLATED Il2CppInterop source checkout.

Upstream Generator targets netstandard2.1 AND net472. Our build intentionally
compiles only netstandard2.1, so a later dotnet pack --no-build fails NU5026
if the csproj still advertises an unbuilt net472 target. Passing a global
TargetFrameworks MSBuild property is NOT safe: it propagates to the
Il2CppInterop.Common ProjectReference and causes NETSDK1005.

This source-only local patch is idempotent and fails closed on upstream drift.
It never accesses Data Center, installed MelonLoader, mods or game saves.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


class GeneratorTargetError(ValueError):
    """Unexpected checkout or Generator project shape."""


PROJECT = Path("Il2CppInterop/Il2CppInterop.Generator/Il2CppInterop.Generator.csproj")
ORIGINAL = "<TargetFrameworks>netstandard2.1;net472</TargetFrameworks>"
PATCHED = "<TargetFramework>netstandard2.1</TargetFramework>"


def change_target(content: str) -> tuple[str, bool]:
    """Retarget only this csproj; leave all referenced projects unchanged."""
    if content.count(PATCHED) == 1 and ORIGINAL not in content:
        return content, False
    if content.count(ORIGINAL) != 1 or PATCHED in content:
        raise GeneratorTargetError(
            "Generator framework definition differs from pinned upstream source"
        )
    return content.replace(ORIGINAL, PATCHED, 1), True


def patch_checkout(workspace: Path) -> dict:
    workspace = Path(workspace)
    path = workspace / PROJECT
    if not (workspace / "Il2CppInterop" / ".git").exists() or not path.is_file():
        raise GeneratorTargetError("Missing pinned local Il2CppInterop checkout")
    original = path.read_text(encoding="utf-8-sig")
    revised, changed = change_target(original)
    if changed:
        path.write_text(revised, encoding="utf-8", newline="\n")
    return {
        "source": str(PROJECT),
        "generator_framework": "netstandard2.1",
        "generator_net472_pack_requirement_removed": True,
        "source_patched": changed,
        "referenced_common_csproj_untouched": True,
        "game_files_modified": False,
        "game_saves_written": False,
    }


def main() -> int:
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--workspace", type=Path, required=True)
    opt = arg.parse_args()
    try:
        print(json.dumps(patch_checkout(opt.workspace), indent=2))
    except (OSError, GeneratorTargetError) as exc:
        print(f"Generator target patch refused: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
