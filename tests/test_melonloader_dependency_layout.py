"""Synthetic tests for offline .deps.json inspection (no game or real DLLs)."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

MODULE = Path(__file__).resolve().parents[1] / "compat" / "melonloader" / "audit_runtime_layout.py"
SPEC = importlib.util.spec_from_file_location("waseku_runtime_layout", MODULE)
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


def make_deps(name: str, package: str) -> dict:
    key = ".NETCoreApp,Version=v10.0/win-x64" if name == "cpp2il" else ".NETCoreApp,Version=v6.0/win-x64"
    return {
        "runtimeTarget": {"name": key},
        "targets": {
            key: {
                "Test.Lib/1.2.3": {"runtime": {f"lib/net6.0/{package}.dll": {}}},
                "Our.Project/1.0": {"runtime": {f"{name}.dll": {}}},
            }
        },
        "libraries": {"Test.Lib/1.2.3": {"type": "package"},
                      "Our.Project/1.0": {"type": "project"}},
    }


def setup(root: Path) -> None:
    for label, dirname in mod.DIRS.items():
        folder = root / dirname
        folder.mkdir(parents=True)
    for label, (folder, filename) in mod.DEP_MANIFESTS.items():
        base = root / mod.DIRS[folder]
        (base / filename).write_text(json.dumps(make_deps(label, "SharedTest")))
        (base / "SharedTest.dll").write_bytes(b"synthetic")
    (root / mod.DIRS["cpp2il"] / "Cpp2IL.runtimeconfig.json").write_text(
        json.dumps({"runtimeOptions": {"tfm": "net10.0"}})
    )


class RuntimeLayoutTests(unittest.TestCase):
    def test_layout_diagnostic_is_invoked_in_read_only_audit_mode(self):
        script = (MODULE.with_name("Build-Native.ps1")).read_text(encoding="utf-8")
        self.assertIn('Join-Path $repoScriptDir "audit_runtime_layout.py"', script)
        audit_branch = script.split('if ($Mode -eq "Audit") {', 1)[1].split(
            'Test-WasekuMSVC -Activate', 1
        )[0]
        self.assertIn('Invoke-Verified py @("-3", $layoutAudit, "--workspace", $Workspace)',
                      audit_branch)
        self.assertIn("exit 0", audit_branch)
        self.assertEqual(script.count('Invoke-Verified py @("-3", $layoutAudit'), 2)

    def test_synthetic_local_files_reported_but_never_installable(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            setup(root)
            output = mod.inspect(root)
            self.assertTrue(output["package_manifest_inspection_completed"])
            self.assertEqual(output["package_dlls_not_found_in_known_output_directories"], 0)
            self.assertFalse(output["full_dependency_closure_verified"])
            self.assertFalse(output["native_bootstrap_and_managed_stage_assembled"])
            self.assertEqual(output["go_no_go_for_game_install"], "NO_GO")
            self.assertEqual(output["dotnet_runtime_configs"]["cpp2il"]["declared_framework"], "net10.0")

    def test_missing_package_dll_is_reported_instead_of_assumed(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            setup(root)
            (root / mod.DIRS["cpp2il"] / "SharedTest.dll").unlink()
            result = mod.inspect(root)
            self.assertEqual(result["package_runtime_manifests"]["cpp2il"]["unresolved_package_dll_count"], 1)
            self.assertIn("sharedtest.dll", result["package_runtime_manifests"]["cpp2il"]["unresolved_package_dlls"])

    def test_separate_native_and_stage_do_not_count_as_merged(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            setup(root)
            (root / mod.DIRS["stage_net6"] / "SharedTest.dll").unlink()
            result = mod.inspect(root)
            self.assertEqual(result["package_runtime_manifests"]["melonloader"]["unresolved_package_dll_count"], 0)
            self.assertEqual(result["package_runtime_manifests"]["melonloader"]["package_dlls_in_other_unmerged_net6_output_count"], 1)
            self.assertFalse(result["native_bootstrap_and_managed_stage_assembled"])

    def test_missing_manifests_are_not_silently_complete(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            setup(root)
            (root / mod.DIRS["native_net6"] / "MelonLoader.NativeHost.deps.json").unlink()
            result = mod.inspect(root)
            self.assertFalse(result["package_manifest_inspection_completed"])
            self.assertFalse(result["package_runtime_manifests"]["native_host"]["check_complete"])

    def test_invalid_deps_target_or_traversal_is_rejected(self):
        invalid = {"runtimeTarget": {"name": "other"}, "targets": {"a": {}, "b": {}},
                   "libraries": {}}
        self.assertEqual(mod.package_assets(invalid)[1], "ambiguous_runtime_target")
        deps = make_deps("melonloader", "SharedTest")
        target = next(iter(deps["targets"].values()))
        target["Test.Lib/1.2.3"]["runtime"] = {"../private/Leak.dll": {}}
        self.assertEqual(mod.package_assets(deps)[1], "unexpected_asset_path")

    def test_read_only_and_no_private_path_in_report(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            setup(root)
            path = root / mod.DIRS["stage_net6"] / "user.json"
            path.write_text('{"private":"C:/Users/Human/secret"}')
            before = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                      for p in root.rglob("*") if p.is_file()}
            report = mod.inspect(root)
            after = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in root.rglob("*") if p.is_file()}
            self.assertEqual(before, after)
            self.assertNotIn("Human", json.dumps(report))
            self.assertNotIn(str(root), json.dumps(report))
            self.assertFalse(report["wrote_to_game"])
            self.assertFalse(report["wrote_to_workspace"])


if __name__ == "__main__":
    unittest.main()
