"""Synthetic tests for the Data Center Workshop Runtime foundation.

No Steam install, Unity process, executable DLL load or game file writes.
"""
from __future__ import annotations

import contextlib
import hashlib
from io import StringIO
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "runtime/wmr_manager.py"
spec = importlib.util.spec_from_file_location("wmr_manager_test", SCRIPT)
manager = importlib.util.module_from_spec(spec)
spec.loader.exec_module(manager)


def workshop(base: Path) -> Path:
    root = base / "steamapps/workshop/content/4170200"
    root.mkdir(parents=True)
    return root


def package(root: Path, item="12345", *, name="Demo", mod_id="demo.hello",
            caps=None, **changes) -> tuple[Path, dict]:
    folder = root / item
    folder.mkdir()
    manifest = {
        "schema": "wmr.mod.v1", "id": mod_id, "name": name,
        "version": "0.1.0", "runtime_api": 1,
        "entry_assembly": "Demo.dll", "entry_type": "Demo.HelloMod",
        "capabilities": ["logging", "events.scene"] if caps is None else caps,
    }
    manifest.update(changes)
    (folder / "wmr.mod.json").write_text(json.dumps(manifest), encoding="utf-8")
    (folder / "Demo.dll").write_bytes(b"synthetic: this is NOT executable")
    return folder, manifest


class WmrWorkshopTests(unittest.TestCase):
    def test_scans_only_wmr_packages_for_data_center_app_id(self):
        with tempfile.TemporaryDirectory() as d:
            root = workshop(Path(d))
            package(root)
            legacy = root / "222"
            legacy.mkdir()
            (legacy / "OldMelonMod.dll").write_bytes(b"legacy")
            discovered = manager.discover(root)
            self.assertEqual(discovered["schema"], "wmr.discovery.v1")
            self.assertEqual(discovered["game_app_id"], "4170200")
            self.assertEqual(discovered["downloaded_item_folders_checked"], 2)
            self.assertEqual(len(discovered["wmr_packages"]), 1)
            self.assertFalse(discovered["steam_subscription_verified"])
            self.assertFalse(discovered["code_execution_enabled"])
            item = discovered["wmr_packages"][0]
            self.assertEqual(item["workshop_item_id"], "12345")
            self.assertEqual(item["id"], "demo.hello")
            self.assertEqual(item["sha256"],
                             hashlib.sha256(b"synthetic: this is NOT executable").hexdigest())

    def test_approval_is_explicit_and_never_automatically_executed(self):
        with tempfile.TemporaryDirectory() as d:
            root = workshop(Path(d))
            package(root)
            discovery = manager.discover(root)
            with self.assertRaisesRegex(manager.WmrError, "EXPLICIT_CODE_EXECUTION"):
                manager.build_lock(discovery, ["12345"], False)
            lock = manager.build_lock(discovery, ["12345"], True)
            self.assertEqual(lock["schema"], "wmr.enabled.v1")
            self.assertTrue(lock["hash_match_required"])
            self.assertEqual(lock["game_app_id"], "4170200")
            self.assertEqual(lock["workshop_root"], str(root))
            self.assertEqual(lock["enabled"][0]["entry_assembly"], "Demo.dll")
            self.assertEqual(lock["enabled"][0]["capabilities"], ["logging", "events.scene"])
            self.assertFalse(lock["steam_subscription_verified"])

    def test_non_game_workshop_root_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "steamapps/workshop/content/999"
            root.mkdir(parents=True)
            with self.assertRaisesRegex(manager.WmrError, "NOT_DATA_CENTER"):
                manager.discover(root)

    def test_manifest_path_traversal_refused(self):
        with tempfile.TemporaryDirectory() as d:
            root = workshop(Path(d))
            folder, data = package(root, entry_assembly="../evil.dll")
            with self.assertRaisesRegex(manager.WmrError, "INVALID_MOD_ENTRYPOINT"):
                manager.read_package(folder)
            data["entry_assembly"] = "D:\\malware.dll"
            (folder / "wmr.mod.json").write_text(json.dumps(data))
            with self.assertRaisesRegex(manager.WmrError, "INVALID_MOD_ENTRYPOINT"):
                manager.read_package(folder)

    def test_missing_dll_or_unexpected_capabilities_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root = workshop(Path(d))
            folder, data = package(root)
            data["capabilities"] = ["network.raw"]
            (folder / "wmr.mod.json").write_text(json.dumps(data))
            self.assertEqual(manager.discover(root)["rejected_wmr_packages"][0]["reason"],
                             "UNSUPPORTED_MOD_CAPABILITY")
            data["capabilities"] = []
            (folder / "wmr.mod.json").write_text(json.dumps(data))
            (folder / "Demo.dll").unlink()
            with self.assertRaisesRegex(manager.WmrError, "MISSING_OR_UNSAFE_MOD_DLL"):
                manager.read_package(folder)

    def test_duplicate_mod_id_is_not_trusted(self):
        with tempfile.TemporaryDirectory() as d:
            root = workshop(Path(d))
            package(root, "1234")
            package(root, "5678")
            discovered = manager.discover(root)
            self.assertEqual(len(discovered["wmr_packages"]), 1)
            self.assertEqual(len(discovered["rejected_wmr_packages"]), 1)
            self.assertEqual(discovered["rejected_wmr_packages"][0]["reason"],
                             "DUPLICATE_WMR_MOD_ID")

    def test_cli_writes_local_preview_only_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            root = workshop(Path(d))
            package(root)
            out = Path(d) / "approval-preview.json"
            captured = StringIO()
            args = ["plan-enable", "--workshop-root", str(root),
                    "--items", "12345", "--accept-code-risk", "--out", str(out)]
            with contextlib.redirect_stdout(captured):
                self.assertEqual(manager.main(args), 0)
            saved = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(saved["enabled"][0]["mod_id"], "demo.hello")
            self.assertNotIn("GameAssembly", captured.getvalue())
            with contextlib.redirect_stdout(captured):
                self.assertEqual(manager.main(args), 2)
            self.assertEqual(json.loads(captured.getvalue().split("\n")[-2])["result"], "FAIL")

    def test_rejects_broken_unknown_manifest_field(self):
        with tempfile.TemporaryDirectory() as d:
            root = workshop(Path(d))
            folder, data = package(root)
            data["magic_auto_enable"] = True
            (folder / "wmr.mod.json").write_text(json.dumps(data))
            with self.assertRaisesRegex(manager.WmrError, "UNSUPPORTED_MANIFEST_SCHEMA"):
                manager.read_package(folder)

    def test_no_game_files_touched_by_scanner_or_preview(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("steam_subscription_verified", source)
        self.assertIn("code_execution_enabled", source)
        self.assertIn("hashlib.sha256()", source)
        self.assertNotIn("Assembly.LoadFrom", source)
        self.assertNotIn("MelonLoader/Mods", source)
        self.assertNotIn("subprocess", source)

    def test_host_loads_only_explicitly_hash_pinned_workshop_dlls(self):
        host = (ROOT / "runtime/Wmr.Host/Loader.cs").read_text(encoding="utf-8")
        sdk = (ROOT / "runtime/Wmr.SDK/ModApi.cs").read_text(encoding="utf-8")
        build = (ROOT / "runtime/Build-Wmr.ps1").read_text(encoding="utf-8")
        self.assertIn('MelonProcess("Data Center.exe")', host)
        self.assertIn("loadContext.LoadFromStream(image)", host)
        self.assertIn("new ModAssemblyContext(approved.ModId)", host)
        self.assertIn("SHA256.HashData(bytes)", host)
        self.assertIn("MOD_UPDATED_REAPPROVAL_REQUIRED", host)
        self.assertIn("requiredSegments = new string[]", host)
        self.assertIn("WRONG_WORKSHOP_APP", host)
        self.assertIn("No Workshop DLL was executed", host)
        self.assertIn("IsReparse", host)
        self.assertIn("hash_match_required", host)
        self.assertIn("interface IWmrMod", sdk)
        self.assertIn("NO INSTALL", build)


if __name__ == "__main__":
    unittest.main()
