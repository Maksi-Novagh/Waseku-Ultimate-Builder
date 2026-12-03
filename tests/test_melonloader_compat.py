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


    def test_build_script_has_no_ambiguous_colon_interpolation(self):
        # A plain "$Name: text" is a parser error in PowerShell, even when
        # the colon is intended as punctuation.
        import re
        script = PATCH.with_name("Build-Compat.ps1").read_text(encoding="utf-8")
        self.assertNotRegex(script, r"\$[A-Za-z_][A-Za-z_0-9]*:(?=\s)")
        self.assertIn('throw "${Name}: folder already exists', script)

    def test_build_script_parses_with_pwsh_when_installed(self):
        import shutil
        import subprocess
        pwsh = shutil.which("pwsh")
        if not pwsh:
            self.skipTest("PowerShell 7 not present on this test host")
        script_path = str(PATCH.with_name("Build-Compat.ps1")).replace("'", "''")
        command = (
            "$tokens = $null; $errors = $null; "
            f"[System.Management.Automation.Language.Parser]::ParseFile('{script_path}', "
            "[ref]$tokens, [ref]$errors) | Out-Null; "
            "if ($errors.Count -ne 0) { "
            "$errors | ForEach-Object { [Console]::Error.WriteLine($_.ToString()) }; exit 1 "
            "}; exit 0"
        )
        result = subprocess.run(
            [pwsh, "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)

    def test_melonloader_annotated_release_tag_pins_peeled_commit(self):
        # The GitHub annotated tag v0.7.3 object 5a3c... points to a
        # different *commit* object 982ed...; rev-parse HEAD returns the latter.
        script = PATCH.with_name("Build-Compat.ps1").read_text(encoding="utf-8")
        self.assertIn('Commit = "982ed9981ac5b0619648a2e79bcc02fd8861db33"', script)
        self.assertNotIn('Commit = "5a3c483896bceffc474b053f760b1ae6bb2102fb"', script)
        self.assertIn("if (-not (Test-Path -LiteralPath (Join-Path $Folder \".git\")))", script)

    def test_netcore_gate_keeps_modern_cpp2il_on_net_runtime(self):
        import importlib.util
        script = PATCH.with_name("fix_netcore_gate.py")
        spec = importlib.util.spec_from_file_location("fix_netcore_gate", script)
        fix = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fix)
        source = (
            'internal static SemVersion NetCoreMinVersion = SemVersion.Parse("2022.1.0-pre-release.18");\n'
            'Version = "2022.1.0-development.1743";\n'
        )
        patched, changed = fix.upgrade_text(source)
        self.assertTrue(changed)
        self.assertIn('NetCoreMinVersion = SemVersion.Parse("2022.1.0-development.0")', patched)
        self.assertEqual(fix.upgrade_text(patched), (patched, False))

    def test_netcore_gate_rejects_mismatched_upstream(self):
        import importlib.util
        script = PATCH.with_name("fix_netcore_gate.py")
        spec = importlib.util.spec_from_file_location("fix_netcore_gate_mismatch", script)
        fix = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fix)
        with self.assertRaises(fix.GateError):
            fix.upgrade_text('Version = "2022.1.0-pre-release.21";')
        with self.assertRaises(fix.GateError):
            fix.upgrade_text('Version = "2022.1.0-development.1743";')

    def test_prepare_invokes_idempotent_netcore_gate_patch(self):
        script = PATCH.with_name("Build-Compat.ps1").read_text(encoding="utf-8")
        self.assertIn('Join-Path $PSScriptRoot "fix_netcore_gate.py"', script)
        self.assertLess(script.index('"fix_netcore_gate.py"'), script.index('if ($Mode -eq "Prepare")'))

    def test_dotnet_pack_uses_msbuild_framework_not_unsupported_f_flag(self):
        script = PATCH.with_name("Build-Compat.ps1").read_text(encoding="utf-8")
        self.assertIn('"pack", $projectFile, "-c", "Release", "--no-build"', script)
        self.assertIn('"-p:TargetFramework=$($project.Framework)"', script)
        self.assertNotIn('$sharedArgs += "-p:TargetFrameworks=netstandard2.1"', script)
        self.assertNotIn('"-c", "Release", "-f", $project.Framework', script)
        self.assertIn('Invoke-Verified dotnet (@(', script)

    def test_explicit_build_precedes_pack_for_upstream_auto_pack_projects(self):
        # Upstream Il2CppInterop's Directory.Build.props sets
        # GeneratePackageOnBuild=true, which can suppress dotnet pack's
        # implicit build and cause NU5026 when the DLL does not exist.
        script = PATCH.with_name("Build-Compat.ps1").read_text(encoding="utf-8")
        loop = script.split("foreach ($project in $packageProjects) {", 1)[1]
        loop = loop.split('foreach ($name in @("Common"', 1)[0]
        self.assertIn('"-p:GeneratePackageOnBuild=false"', loop)
        self.assertIn('Invoke-Verified dotnet (@("build", $projectFile, "-c", "Release") + $sharedArgs)', loop)
        self.assertIn('"pack", $projectFile, "-c", "Release", "--no-build"', loop)
        self.assertIn('"-p:TargetFramework=$($project.Framework)"', loop)
        self.assertNotIn('"-p:TargetFrameworks=netstandard2.1"', loop)
        self.assertLess(loop.index('Invoke-Verified dotnet (@("build"'),
                        loop.index('Invoke-Verified dotnet (@(\n        "pack"'))
        self.assertIn('Test-Path -LiteralPath $expectedPackage', loop)

    def test_package_version_and_framework_are_shared_between_build_and_pack(self):
        script = PATCH.with_name("Build-Compat.ps1").read_text(encoding="utf-8")
        loop = script.split("foreach ($project in $packageProjects) {", 1)[1]
        loop = loop.split('foreach ($name in @("Common"', 1)[0]
        self.assertIn('"-p:Version=$PackageVersion"', loop)
        self.assertIn('"-p:PackageVersion=$PackageVersion"', loop)
        self.assertIn(') + $sharedArgs)', loop)
        self.assertEqual(loop.count(') + $sharedArgs)'), 2)
        self.assertNotIn('"pack", $projectFile, "-c", "Release", "-f"', loop)

    def test_generator_reference_does_not_inherit_multitarget_override(self):
        # A global -p:TargetFrameworks=netstandard2.1 flows to the
        # Il2CppInterop.Common ProjectReference (really netstandard2.0),
        # making its assets graph inconsistent: NETSDK1005.
        script = PATCH.with_name("Build-Compat.ps1").read_text(encoding="utf-8")
        loop = script.split("foreach ($project in $packageProjects) {", 1)[1]
        loop = loop.split('foreach ($name in @("Common"', 1)[0]
        self.assertIn('"-p:TargetFramework=$($project.Framework)"', loop)
        self.assertNotIn("-p:TargetFrameworks=netstandard2.1", loop)
        self.assertNotIn("--no-restore", loop)
        self.assertIn('Invoke-Verified dotnet (@("build", $projectFile, "-c", "Release") + $sharedArgs)', loop)

    def test_generator_project_retargets_only_netstandard21(self):
        import importlib.util
        helper = PATCH.with_name("fix_generator_target.py")
        spec = importlib.util.spec_from_file_location("waseku_generator_target", helper)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        source = "<Project><TargetFrameworks>netstandard2.1;net472</TargetFrameworks></Project>"
        changed, did_change = mod.change_target(source)
        self.assertTrue(did_change)
        self.assertIn("<TargetFramework>netstandard2.1</TargetFramework>", changed)
        self.assertNotIn("net472", changed)
        self.assertEqual(mod.change_target(changed), (changed, False))

    def test_generator_project_retargeing_refuses_upstream_drift(self):
        import importlib.util
        helper = PATCH.with_name("fix_generator_target.py")
        spec = importlib.util.spec_from_file_location("waseku_generator_target_drift", helper)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with self.assertRaises(mod.GeneratorTargetError):
            mod.change_target("<TargetFrameworks>net8.0;net472</TargetFrameworks>")
        with self.assertRaises(mod.GeneratorTargetError):
            mod.change_target("<Project />")

    def test_generator_project_patch_is_local_and_preserves_common(self):
        import importlib.util
        helper = PATCH.with_name("fix_generator_target.py")
        spec = importlib.util.spec_from_file_location("waseku_generator_checkout", helper)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            git = root / "Il2CppInterop" / ".git"
            git.mkdir(parents=True)
            gen = root / mod.PROJECT
            gen.parent.mkdir(parents=True)
            gen.write_text("<TargetFrameworks>netstandard2.1;net472</TargetFrameworks>")
            common = root / "Il2CppInterop" / "Il2CppInterop.Common" / "Il2CppInterop.Common.csproj"
            common.parent.mkdir(parents=True)
            common.write_text("<TargetFramework>netstandard2.0</TargetFramework>")
            before_common = common.read_bytes()
            result = mod.patch_checkout(root)
            self.assertTrue(result["source_patched"])
            self.assertFalse(result["game_files_modified"])
            self.assertFalse(result["game_saves_written"])
            self.assertEqual(common.read_bytes(), before_common)
            second = mod.patch_checkout(root)
            self.assertFalse(second["source_patched"])

    def test_build_applies_generator_patch_before_nuget_pack(self):
        script = PATCH.with_name("Build-Compat.ps1").read_text(encoding="utf-8")
        self.assertIn('Join-Path $PSScriptRoot "fix_generator_target.py"', script)
        self.assertLess(script.index('"fix_generator_target.py"'),
                        script.index("foreach ($project in $packageProjects) {"))
        self.assertNotIn('"-p:TargetFrameworks=netstandard2.1"', script)

    def test_build_pins_sdk10_in_isolated_checkouts(self):
        script = PATCH.with_name("Build-Compat.ps1").read_text(encoding="utf-8")
        self.assertIn("function Set-IsolatedSdkPin", script)
        self.assertIn('(Join-Path $Workspace "global.json")', script)
        self.assertIn('(Join-Path $io "global.json")', script)
        self.assertIn('(Join-Path $cpp "global.json")', script)
        self.assertIn('$json["sdk"]["version"] = "10.0.100"', script)
        self.assertIn('$json["sdk"]["rollForward"] = "latestFeature"', script)
        self.assertIn("Set-Location -LiteralPath $Workspace", script)
        self.assertIn('Write-Host "[SDK] Isolated build is using .NET SDK $selectedSdk"', script)

    def test_build_requires_sdk10_specifically_not_11_only(self):
        script = PATCH.with_name("Build-Compat.ps1").read_text(encoding="utf-8")
        self.assertIn('$sdk10Installed', script)
        self.assertNotIn('$sdkMajor', script)
        self.assertIn("SDK 10.x is required", script)

    def test_build_script_has_no_game_install_action(self):
        script = PATCH.with_name("Build-Compat.ps1").read_text(encoding="utf-8")
        self.assertIn('"Prepare", "Build"', script)
        self.assertIn("EXPERIMENTAL COMPILED SOURCE CANDIDATE", script)
        self.assertIn("GameFilesModified = $false", script)
        self.assertNotIn("Data Center.exe", script)
        self.assertNotIn("DS-InteropFix_v1.0.0.dll", script)


if __name__ == "__main__":
    unittest.main()
