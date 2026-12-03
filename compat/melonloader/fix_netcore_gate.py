"""Idempotently fix Cpp2IL's .NET-vs-Framework version gate in local source.

MelonLoader 0.7.3 compares the pre-release suffix using SemVersion:
"development.1743" sorts BELOW "pre-release.18", causing it to select
Cpp2IL_NetFramework despite a pinned, modern .NET 10 Cpp2IL binary.

Works on already prepared source checkouts and new ones; never touches
Data Center, existing game mods, the game save directory, or the GitHub repo.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


class GateError(ValueError):
    pass


OLD = 'NetCoreMinVersion = SemVersion.Parse("2022.1.0-pre-release.18")'
NEW = 'NetCoreMinVersion = SemVersion.Parse("2022.1.0-development.0")'
PINNED = 'Version = "2022.1.0-development.1743";'
SOURCE = Path("MelonLoader/Dependencies/Il2CppAssemblyGenerator/Packages/Cpp2IL.cs")


def upgrade_text(original: str) -> tuple[str, bool]:
    if PINNED not in original:
        raise GateError("Cpp2IL source is not our pinned already-prepared development build")
    if NEW in original and OLD not in original:
        return original, False
    if original.count(OLD) != 1 or NEW in original:
        raise GateError("Unexpected NetCoreMinVersion source; refusing speculative edit")
    return original.replace(OLD, NEW, 1), True


def upgrade(workspace: Path) -> dict:
    workspace = Path(workspace)
    source = workspace / SOURCE
    if not (workspace / "MelonLoader/.git").exists() or not source.is_file():
        raise GateError("Expected locally checked-out MelonLoader source is missing")
    original = source.read_text(encoding="utf-8-sig")
    revised, changed = upgrade_text(original)
    if changed:
        source.write_text(revised, encoding="utf-8", newline="\n")
    return {
        "source": str(SOURCE),
        "gate_corrected": changed,
        "mode": "modern .NET Cpp2IL instead of legacy .NET Framework",
        "game_files_modified": False,
        "game_saves_written": False,
    }


def main() -> int:
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--workspace", type=Path, required=True)
    opt = arg.parse_args()
    try:
        print(json.dumps(upgrade(opt.workspace), indent=2))
    except (OSError, GateError) as exc:
        print(f"NetCore gate patch refused: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
