"""Synthetic-only tests for zero-copy MelonLoader virtual overlay and .NET 6."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "compat" / "melonloader" / "audit_overlay_plan.py"
SPEC = importlib.util.spec_from_file_location("waseku_overlay_plan", SCRIPT)
audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit)


def setup(workspace: Path) -> str:
    for source in audit.SOURCE_ROOTS.values():
        (workspace / source).mkdir(parents=True, exist_ok=True)
    for name, wanted in audit.CORE.items():
        path = workspace / audit.SOURCE_ROOTS[wanted] / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if name.endswith(".runtimeconfig.json"):
            path.write_text(json.dumps({"runtimeOptions": {"tfm": "net6.0"}}))
        else:
            path.write_bytes(b"synthetic test binary")
    source = (
        'var managedDir = Path.Combine(LoaderConfig.Current.Loader.BaseDirectory, '
        '"MelonLoader", "net6");\n'
        'var config = Path.Combine(managedDir, "MelonLoader.runtimeconfig.json");\n'
        'var host = Path.Combine(managedDir, "MelonLoader.NativeHost.dll");\n'
        'InitializeDomain(runtimeConfigPath, nativeHostPath);\n'
    ).encode()
    file = workspace / audit.BOOTSTRAP_HANDLER
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(source)
    return audit.git_blob_id(source)


class VirtualOverlayTests(unittest.TestCase):
    def test_pinned_bootstrap_sources_and_core_layout(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            source_id = setup(root)
            output = audit.virtual_layout(root, source_blob=source_id)
            self.assertTrue(output["virtual_file_layout_consistent"])
            self.assertTrue(output["pinned_upstream_bootstrap_load_paths_verified"])
            self.assertFalse(output["native_host_separate_runtimeconfig_required"])
            self.assertEqual(output["melons_net6_runtimeconfig_framework"], "net6.0")
            self.assertFalse(output["installation_approved"])
            self.assertEqual(output["files_copied"], 0)
            self.assertEqual(output["go_no_go_for_game_install"], "NO_GO")

    def test_missing_native_host_blocks_virtual_layout(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            source_id = setup(root)
            (root / "native-candidate/MelonLoader/net6/MelonLoader.NativeHost.dll").unlink()
            report = audit.virtual_layout(root, source_blob=source_id)
            self.assertFalse(report["virtual_file_layout_consistent"])
            self.assertFalse(report["critical_layout_files"][
                "MelonLoader/net6/MelonLoader.NativeHost.dll"
            ]["present_at_expected_source"])

    def test_stage_native_conflict_is_reported_without_copying(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            source_id = setup(root)
            file = root / "native-candidate/MelonLoader/net6/MelonLoader.dll"
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(b"different test build")
            report = audit.virtual_layout(root, source_blob=source_id)
            self.assertFalse(report["virtual_file_layout_consistent"])
            self.assertEqual(report["same_path_different_file_count"], 1)
            self.assertIn("MelonLoader/net6/MelonLoader.dll",
                          report["conflicting_path_samples"])
            self.assertEqual(report["files_copied"], 0)

    def test_identical_duplicate_is_accepted_but_no_install_approval(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            source_id = setup(root)
            path = root / "native-candidate/MelonLoader/net6/MelonLoader.dll"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((root / "stage/MelonLoader/net6/MelonLoader.dll").read_bytes())
            result = audit.virtual_layout(root, source_blob=source_id)
            self.assertTrue(result["virtual_file_layout_consistent"])
            self.assertEqual(result["same_path_identical_file_count"], 1)
            self.assertFalse(result["installation_approved"])

    def test_non_pinned_source_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            setup(root)
            report = audit.virtual_layout(root, source_blob="0" * 40)
            self.assertFalse(report["virtual_file_layout_consistent"])
            self.assertFalse(report["pinned_upstream_bootstrap_load_paths_verified"])

    def test_older_dotnet6_runtime_detection_is_not_confused_by_dotnet10(self):
        self.assertTrue(audit.installed_dotnet6(
            "Microsoft.NETCore.App 6.0.36 [C:\\Program Files\\dotnet\\shared\\Microsoft.NETCore.App]\n"
            "Microsoft.NETCore.App 10.0.4 [C:\\Program Files\\dotnet\\shared\\Microsoft.NETCore.App]\n"
        ))
        self.assertFalse(audit.installed_dotnet6(
            "Microsoft.NETCore.App 10.0.4 [C:\\Program Files\\dotnet\\shared\\Microsoft.NETCore.App]\n"
        ))
        self.assertFalse(audit.installed_dotnet6("Microsoft.AspNetCore.App 6.0.36 [C:\\dotnet]\n"))

    def test_report_contains_no_user_files_or_absolute_workspace_paths(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            source_id = setup(root)
            secret = root / "stage" / "HiddenPrivateUser.txt"
            secret.write_text("C:/Users/Human/secret")
            before = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                      for p in root.rglob("*") if p.is_file()}
            report = audit.virtual_layout(root, source_blob=source_id)
            after = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in root.rglob("*") if p.is_file()}
            self.assertEqual(before, after)
            self.assertNotIn(str(root), json.dumps(report))
            self.assertNotIn("Human", json.dumps(report))
            self.assertNotIn("HiddenPrivateUser", json.dumps(report))
            self.assertFalse(report["wrote_to_workspace"])
            self.assertFalse(report["wrote_to_game"])

    def test_powershell_mode_audit_invokes_zero_copy_audit(self):
        build = (ROOT / "compat/melonloader/Build-Native.ps1").read_text(encoding="utf-8")
        self.assertIn('Join-Path $repoScriptDir "audit_overlay_plan.py"', build)
        branch = build.split('if ($Mode -eq "Audit") {', 1)[1].split(
            'Test-WasekuMSVC -Activate', 1
        )[0]
        self.assertIn('Invoke-Verified py @("-3", $overlayAudit, "--workspace", $Workspace',
                      branch)
        self.assertEqual(build.count('Invoke-Verified py @("-3", $overlayAudit'), 2)
        self.assertNotIn("Copy-Item", branch)


if __name__ == "__main__":
    unittest.main()
