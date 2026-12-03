"""Synthetic tests for the pinned, source-only MelonLoader metadata108 patch kit."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import unittest

PATCH = Path(__file__).resolve().parents[1] / "compat" / "melonloader" / "patch_source.py"
SPEC = importlib.util.spec_from_file_location("waseku_melon_patch_source", PATCH)
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class MelonSourcePatchTests(unittest.TestCase):
    def test_pins_compatible_dependency_versions(self):
        source = "<AsmResolverVersion>6.0.0-beta.5</AsmResolverVersion>\n" \
                 "<Il2CppInteropVersion>1.5.1-ci.845</Il2CppInteropVersion>"
        patched = mod.patch_versions(source)
        self.assertIn("6.0.1", patched)
        self.assertIn("1.6.0-waseku.1", patched)
        self.assertNotIn("6.0.0-beta.5", patched)

    def test_pins_cpp2il_without_downgrade(self):
        source = (
            "            Version = LoaderConfig.Current.UnityEngine.ForceIl2CppDumperVersion;\n"
            "            VersionSem = SemVersion.Parse(Version);\n"
            "        internal override bool ShouldSetup()\n"
            "        {\n"
            "            return true;\n"
            "        }\n\n"
            "        internal override void Cleanup() { }\n"
        )
        patched = mod.patch_cpp2il(source)
        self.assertIn("2022.1.0-development.1743", patched)
        self.assertIn("FileNotFoundException", patched)
        self.assertIn("return false;", patched)
        self.assertIn("internal override void Cleanup() { }", patched)

    def test_replaces_asmresolver5_module_loader(self):
        source = (
            "            var resolver = new InteropResolver();\n"
            "            var inputAssemblies = Directory.GetFiles(Core.cpp2il.OutputFolder)\n"
            '                .Where(f => f.EndsWith(".dll"))\n'
            "                .Select(f => ModuleDefinition.FromFile(f, new ModuleReaderParameters() { ModuleResolver = resolver }))\n"
            "                .Select(f => { resolver.Add(f); return f; })\n"
            "                .Select(f => f.Assembly)\n"
            "                .ToList();\n"
            "\n    internal class InteropResolver : INetModuleResolver\n"
            "    {\n"
            "    }\n"
            "}\n"
        )
        patched = mod.patch_generator(source)
        self.assertIn("AssemblyDefinition.FromFile(f, createRuntimeContext: false)", patched)
        self.assertNotIn("INetModuleResolver", patched.split("// AsmResolver 6:")[0])
        self.assertTrue(patched.endswith("}\n"))

    def test_requires_locally_built_cpp_plugin(self):
        source = (
            "        internal override bool ShouldSetup()\n"
            "        {\n"
            "            return true;\n"
            "        }\n\n"
            "        internal override bool Setup()\n"
            "        {\n"
            "            return true;\n"
            "        }\n"
        )
        patched = mod.patch_cpp2il_plugin(source)
        self.assertIn("FileNotFoundException", patched)
        self.assertIn("return false;", patched)
        self.assertIn("internal override bool Setup()", patched)

    def test_unstrip_guard_is_before_promotion(self):
        source = (
            "using System.IO;\n"
            "            string CurrentGameAssemblyHash;\n"
            "            OldFiles_Cleanup();\n"
            "            Config.Values.GameAssemblyHash = CurrentGameAssemblyHash;\n"
        )
        patched = mod.patch_core(source)
        self.assertLess(
            patched.index("AssemblyIntegrityChecker.ValidateDirectory"),
            patched.index("OldFiles_Cleanup()"),
        )
        self.assertIn("InteropVersion = il2cppinterop.Version", patched)
        self.assertIn("AssemblyGenerationNeeded = true", patched)

    def test_config_version_forces_regeneration(self):
        patched = mod.patch_config('            public string DumperVersion = "0.0.0.0";')
        self.assertIn('public string InteropVersion = "";', patched)
        self.assertIn("latestMajor", mod.patch_sdk('{"rollForward":"latestFeature"}'))

    def test_refuses_silent_source_drift(self):
        with self.assertRaises(mod.PatchError):
            mod.patch_versions("<AsmResolverVersion>changed</AsmResolverVersion>")
        with self.assertRaises(mod.PatchError):
            mod.patch_generator("no known upstream generator")
        with self.assertRaises(mod.PatchError):
            mod.patch_cpp2il("unexpected Cpp2IL")

    def test_only_local_source_checkouts_allowed(self):
        with tempfile.TemporaryDirectory() as d:
            workspace = Path(d)
            with self.assertRaises(mod.PatchError):
                mod.apply(workspace, PATCH.with_name("AssemblyIntegrityChecker.cs"))

    def test_checker_detects_orphan_and_duplicate_types(self):
        checker = PATCH.with_name("AssemblyIntegrityChecker.cs").read_text(encoding="utf-8")
        self.assertIn("GetDeclaringType().IsNil", checker)
        self.assertIn("names.Add(fullName)", checker)
        self.assertIn("PEReader", checker)
        self.assertNotIn("File.WriteAllBytes", checker)

    def test_build_script_has_no_game_install_action(self):
        script = PATCH.with_name("Build-Compat.ps1").read_text(encoding="utf-8")
        self.assertIn('"Prepare", "Build"', script)
        self.assertIn("EXPERIMENTAL COMPILED SOURCE CANDIDATE", script)
        self.assertIn("GameFilesModified = $false", script)
        self.assertNotIn("Data Center.exe", script)
        self.assertNotIn("DS-InteropFix_v1.0.0.dll", script)


if __name__ == "__main__":
    unittest.main()
