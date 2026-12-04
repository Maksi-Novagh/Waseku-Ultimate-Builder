"""Patch a PINNED local MelonLoader v0.7.3 source checkout for Unity metadata 108.

This script modifies only *cloned source files inside --workspace*. It never
reads/changes the installed game, user saves, or MelonLoader Plugins folder.
No third-party source is vendored into the public Waseku repository.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import shutil
import sys


class PatchError(RuntimeError):
    pass


CPP2IL_VERSION = "2022.1.0-development.1743"
INTEROP_VERSION = "1.6.0-waseku.2"


def exactly(source: str, old: str, replacement: str, label: str) -> str:
    n = source.count(old)
    if n != 1:
        raise PatchError(f"{label}: expected exactly one matching upstream fragment, found {n}")
    return source.replace(old, replacement, 1)


def apply_text(path: Path, transform) -> None:
    if not path.is_file():
        raise PatchError(f"Missing upstream file: {path.name}")
    original = path.read_text(encoding="utf-8-sig")
    revised = transform(original)
    if revised == original:
        raise PatchError(f"Expected source change absent: {path.name}")
    path.write_text(revised, encoding="utf-8", newline="\n")


def patch_versions(text: str) -> str:
    text = exactly(text, "<AsmResolverVersion>6.0.0-beta.5</AsmResolverVersion>",
                   "<AsmResolverVersion>6.0.1</AsmResolverVersion>", "AsmResolver")
    return exactly(text, "<Il2CppInteropVersion>1.5.1-ci.845</Il2CppInteropVersion>",
                   f"<Il2CppInteropVersion>{INTEROP_VERSION}</Il2CppInteropVersion>",
                   "Il2CppInterop package version")


def patch_generator(text: str) -> str:
    old = (
        "            var resolver = new InteropResolver();\n"
        "            var inputAssemblies = Directory.GetFiles(Core.cpp2il.OutputFolder)\n"
        '                .Where(f => f.EndsWith(".dll"))\n'
        "                .Select(f => ModuleDefinition.FromFile(f, new ModuleReaderParameters() { ModuleResolver = resolver }))\n"
        "                .Select(f => { resolver.Add(f); return f; })\n"
        "                .Select(f => f.Assembly)\n"
        "                .ToList();"
    )
    new = (
        '            var inputAssemblies = Directory.GetFiles(Core.cpp2il.OutputFolder, "*.dll")\n'
        "                .Select(f => AssemblyDefinition.FromFile(f, createRuntimeContext: false))\n"
        "                .ToList();"
    )
    text = exactly(text, old, new, "AsmResolver 6 source assembly loading")
    old_tail = "\n    internal class InteropResolver : INetModuleResolver\n"
    text = exactly(text, old_tail, "\n    // AsmResolver 6: generator manages its own shared RuntimeContext.\n"
                   "    // The obsolete INetModuleResolver implementation has been removed.\n"
                   "    /* REMOVED_OLD_RESOLVER_BEGIN */\n", "old resolver anchor")
    marker = "    /* REMOVED_OLD_RESOLVER_BEGIN */\n"
    if not text.endswith("    }\n}\n"):
        raise PatchError("Generator layout changed; refusing to cut unexpected tail")
    start = text.index(marker)
    # Delete the entire old nested resolver type and preserve the namespace close.
    text = text[:start] + "}\n"
    return text


def patch_cpp2il(text: str) -> str:
    start = "            Version = LoaderConfig.Current.UnityEngine.ForceIl2CppDumperVersion;"
    end = "            VersionSem = SemVersion.Parse(Version);"
    if text.count(start) != 1 or text.count(end) != 1:
        raise PatchError("Cpp2IL version selection pattern changed")
    a = text.index(start)
    b = text.index(end, a) + len(end)
    text = text[:a] + (
        f'            Version = "{CPP2IL_VERSION}";\n'
        "            VersionSem = SemVersion.Parse(Version);"
    ) + text[b:]
    pattern = r"        internal override bool ShouldSetup\(\)\n        \{.*?\n        \}\n\n        internal override void Cleanup\(\)"
    replacement = (
        "        internal override bool ShouldSetup()\n"
        "        {\n"
        '            if (!File.Exists(ExeFilePath))\n'
        '                throw new FileNotFoundException("Waseku: local pinned Cpp2IL is missing; '
        'build the compatibility pack before launching.", ExeFilePath);\n'
        "            // No remote download or package auto-downgrade.\n"
        "            return false;\n"
        "        }\n\n"
        "        internal override void Cleanup()"
    )
    text, count = re.subn(pattern, lambda _: replacement, text, count=1, flags=re.DOTALL)
    if count != 1:
        raise PatchError("Cpp2IL ShouldSetup pattern changed")
    return text


def patch_cpp2il_plugin(text: str) -> str:
    pattern = r"        internal override bool ShouldSetup\(\)\n        \{.*?\n        \}\n\n        internal override bool Setup\(\)"
    replacement = (
        "        internal override bool ShouldSetup()\n"
        "        {\n"
        '            if (!File.Exists(Destination))\n'
        '                throw new FileNotFoundException("Waseku: local Cpp2IL stripped '
        'code plugin is missing.", Destination);\n'
        "            return false;\n"
        "        }\n\n"
        "        internal override bool Setup()"
    )
    revised, count = re.subn(pattern, lambda _: replacement, text, count=1, flags=re.DOTALL)
    if count != 1:
        raise PatchError("Cpp2IL plugin ShouldSetup pattern changed")
    return revised


def patch_config(text: str) -> str:
    return exactly(text, "            public string DumperVersion = \"0.0.0.0\";",
                   '            public string DumperVersion = "0.0.0.0";\n'
                   '            public string InteropVersion = "";',
                   "InteropVersion stored for regeneration")


def patch_core(text: str) -> str:
    text = exactly(text, "using System.IO;", "using System;\nusing System.IO;", "Core using System")
    text = exactly(
        text, "            string CurrentGameAssemblyHash;",
        "            if (!string.Equals(Config.Values.InteropVersion, il2cppinterop.Version, StringComparison.Ordinal))\n"
        "            {\n"
        "                AssemblyGenerationNeeded = true;\n"
        '                Logger.Msg("Waseku: IL2CPP generator changed; regeneration required.");\n'
        "            }\n\n"
        "            string CurrentGameAssemblyHash;",
        "Interop version regeneration",
    )
    text = exactly(
        text, "            OldFiles_Cleanup();",
        "            // Generator #266 fixes Unity 6 duplicate <>O at source; fail closed if\n"
        "            // malformed assemblies remain, BEFORE promoting them for mod loading.\n"
        "            if (!AssemblyIntegrityChecker.ValidateDirectory(il2cppinterop.OutputFolder))\n"
        "            {\n"
        '                Logger.Error("Waseku: generated interop assemblies are invalid; refusing to activate.");\n'
        "                return 1;\n"
        "            }\n\n"
        "            OldFiles_Cleanup();",
        "Assembly metadata validator",
    )
    return exactly(text, "            Config.Values.GameAssemblyHash = CurrentGameAssemblyHash;",
                   "            Config.Values.GameAssemblyHash = CurrentGameAssemblyHash;\n"
                   "            Config.Values.InteropVersion = il2cppinterop.Version;",
                   "save interop version")


def patch_sdk(text: str) -> str:
    if '"latestFeature"' not in text:
        raise PatchError("Il2CppInterop global.json layout changed")
    return exactly(text, '"latestFeature"', '"latestMajor"', "SDK roll-forward for local build only")


def apply(workspace: Path, source: Path) -> dict:
    ml = workspace / "MelonLoader"
    il2cppinterop = workspace / "Il2CppInterop"
    cpp = workspace / "Cpp2IL"
    if not (ml / ".git").exists() or not (il2cppinterop / ".git").exists() or not (cpp / ".git").exists():
        raise PatchError("Expected three local upstream Git checkouts inside workspace")

    paths = [
        (ml / "Directory.Build.props", patch_versions),
        (ml / "Dependencies/Il2CppAssemblyGenerator/Packages/Il2CppInterop.cs", patch_generator),
        (ml / "Dependencies/Il2CppAssemblyGenerator/Packages/Cpp2IL.cs", patch_cpp2il),
        (ml / "Dependencies/Il2CppAssemblyGenerator/Packages/Cpp2IL_StrippedCodeRegSupport.cs", patch_cpp2il_plugin),
        (ml / "Dependencies/Il2CppAssemblyGenerator/Core.cs", patch_core),
        (ml / "Dependencies/Il2CppAssemblyGenerator/Config.cs", patch_config),
        (il2cppinterop / "global.json", patch_sdk),
    ]
    # Dry-run every patch first. Never leave a half-patched workspace on
    # upstream drift or an unexpected file layout.
    staged = []
    for path, transform in paths:
        original = path.read_text(encoding="utf-8-sig")
        new = transform(original)
        if new == original:
            raise PatchError(f"No change in {path}")
        staged.append((path, new))
    checker_target = ml / "Dependencies/Il2CppAssemblyGenerator/AssemblyIntegrityChecker.cs"
    if checker_target.exists():
        raise PatchError("Integrity checker target already exists; refusing overwrite")
    if not source.is_file():
        raise PatchError("Missing versioned AssemblyIntegrityChecker.cs source")
    for path, new in staged:
        path.write_text(new, encoding="utf-8", newline="\n")
    shutil.copyfile(source, checker_target)
    return {
        "status": "PINNED SOURCES PATCHED LOCALLY; no compilation or runtime test",
        "melonsource_patched": str(ml),
        "cpp2il_version_intended": CPP2IL_VERSION,
        "interop_version_intended": INTEROP_VERSION,
        "sources_changed": len(staged) + 1,
        "dependency_on_DS_InteropFix": False,
        "game_files_modified": False,
        "game_saves_written": False,
    }


def main() -> int:
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--workspace", type=Path, required=True)
    arg.add_argument("--checker-source", type=Path,
                     default=Path(__file__).with_name("AssemblyIntegrityChecker.cs"))
    options = arg.parse_args()
    try:
        print(json.dumps(apply(options.workspace, options.checker_source), indent=2))
    except (OSError, PatchError) as exc:
        print(f"Patch refused: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
