"""Synthetic tests: legacy Melon plugin/mod compatibility and WMR JSON mods.

No Steam process, DLL execution or game modification outside temporary fixtures.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runtime"))
import wmr_manager as manager
import wmr_legacy as legacy
import wmr_events as events


def workshop(temp: Path):
    root = temp / "steamapps/workshop/content/4170200"
    root.mkdir(parents=True)
    return root


def game(temp: Path):
    root = temp / "Data Center"
    root.mkdir()
    (root / "Data Center.exe").write_bytes(b"synthetic exe")
    for p in ("Mods", "Plugins", "UserData", ".waseku-live-loader-backup"):
        (root / p).mkdir()
    (root / ".waseku-live-loader-backup/state.json").write_text(
        json.dumps({"schema": 1, "phase": "installed"}))
    return root


def melon_metadata(name: str, kind: str) -> dict:
    return {"result": "PASS", "assembly_name": name,
            "classification": kind, "matched_type_names": ["Demo." + name],
            "referenced_assemblies": ["MelonLoader", "System.Runtime"],
            "code_executed": False, "metadata_only": True}


def make_melon(root: Path, number: str, kind: str):
    item = root / number
    item.mkdir()
    file = item / ("Plugin.dll" if kind == "plugin" else "Mod.dll")
    file.write_bytes(("synthetic-" + kind).encode())
    (item / "settings.json").write_text("{}")
    return item, file


def make_events(root: Path, number="12345"):
    item = root / number
    item.mkdir()
    manifest = {
        "schema": "wmr.events.v1", "id": "test.hello-events",
        "name": "Hello Events", "version": "0.1.0", "runtime_api": 1,
        "entry_data": "events.json", "capabilities":
        ["logging", "events.scene", "events.update"],
    }
    script = {
        "schema": "wmr.events.v1",
        "on_load": ["Bonjour de WMR !"],
        "on_scene_loaded": ["Scene chargée: {scene}"],
        "on_interval": ["Alive"], "interval_seconds": 30,
    }
    (item / "wmr.mod.json").write_text(json.dumps(manifest), encoding="utf-8")
    (item / "events.json").write_text(json.dumps(script), encoding="utf-8")
    return item, manifest, script


class WmrHybridTests(unittest.TestCase):
    def test_detects_melon_mod_and_plugin_without_running_them(self):
        with tempfile.TemporaryDirectory() as d:
            root = workshop(Path(d))
            mod, _ = make_melon(root, "1001", "mod")
            plugin, _ = make_melon(root, "1002", "plugin")
            def fake(path, _):
                return melon_metadata(path.stem, "plugin" if path.name == "Plugin.dll" else "mod")
            with mock.patch.object(legacy, "inspect", side_effect=fake):
                result = legacy.discover(root, Path("mock-inspector.dll"))
            self.assertEqual(result["legacy_mods"], 1)
            self.assertEqual(result["legacy_plugins"], 1)
            self.assertFalse(result["game_modified"])
            self.assertFalse(result["steam_subscription_verified"])
            self.assertEqual({x["type"] for x in result["packages"]},
                             {"melon_mod", "melon_plugin"})

    def test_plan_and_reversible_stage_separate_mod_plugin_directories(self):
        with tempfile.TemporaryDirectory() as d:
            root = workshop(Path(d))
            make_melon(root, "1001", "mod")
            make_melon(root, "1002", "plugin")
            gr = game(Path(d))
            def fake(path, _):
                return melon_metadata(path.stem, "plugin" if path.name == "Plugin.dll" else "mod")
            with mock.patch.object(legacy, "inspect", side_effect=fake):
                result = legacy.discover(root, Path("mock-inspector.dll"))
                intent = legacy.plan(result, ["1001", "1002"], gr)
                plan_file = Path(d) / "legacy-plan.json"
                plan_file.write_text(json.dumps(intent))
                with mock.patch.object(legacy, "_game_closed", return_value=True):
                    with self.assertRaisesRegex(legacy.LegacyError, "CONSENT"):
                        legacy.apply(plan_file, gr, Path("mock-inspector.dll"), consent=False)
                    status = legacy.apply(plan_file, gr, Path("mock-inspector.dll"), consent=True)
                    self.assertEqual(status["legacy_mods"], 1)
                    self.assertEqual(status["legacy_plugins"], 1)
                    self.assertTrue((gr / "Mods/WMRLegacy_1001/Mod.dll").is_file())
                    self.assertTrue((gr / "Mods/WMRLegacy_1001/manifest.json").is_file())
                    self.assertTrue((gr / "Plugins/WMRLegacy_1002/Plugin.dll").is_file())
                    self.assertFalse((gr / "Mods/WMRLegacy_1002").exists())
                    with self.assertRaisesRegex(legacy.LegacyError, "RESTORE_FIRST"):
                        legacy.apply(plan_file, gr, Path("mock-inspector.dll"), consent=True)
                    undone = legacy.restore(gr)
                    self.assertEqual(undone["removed_managed_folders"], 2)
                    self.assertFalse((gr / "Mods/WMRLegacy_1001").exists())
                    self.assertFalse((gr / "Plugins/WMRLegacy_1002").exists())
                    self.assertTrue((gr / "Data Center.exe").is_file())

    def test_restore_refuses_edited_staged_mod_files(self):
        with tempfile.TemporaryDirectory() as d:
            root = workshop(Path(d))
            make_melon(root, "1001", "mod")
            gr = game(Path(d))
            with mock.patch.object(legacy, "inspect",
                                   return_value=melon_metadata("Mod", "mod")), \
                 mock.patch.object(legacy, "_game_closed", return_value=True):
                intent = legacy.plan(legacy.discover(root, Path("mock")),
                                     ["1001"], gr)
                plan_file = Path(d) / "plan.json"
                plan_file.write_text(json.dumps(intent))
                legacy.apply(plan_file, gr, Path("mock"), consent=True)
                (gr / "Mods/WMRLegacy_1001/Mod.dll").write_bytes(b"changed by somebody")
                with self.assertRaisesRegex(legacy.LegacyError, "REFUSE_DELETION"):
                    legacy.restore(gr)
                self.assertTrue((gr / "Mods/WMRLegacy_1001/Mod.dll").is_file())

    def test_existing_local_melon_mods_plugins_are_detected_without_reloading(self):
        with tempfile.TemporaryDirectory() as d:
            gr = game(Path(d))
            (gr / "Plugins/ExistingPlugin.dll").write_bytes(b"synthetic plugin")
            (gr / "Mods/ExistingMod.dll").write_bytes(b"synthetic mod")
            def fake(path, _):
                return melon_metadata(path.stem, "plugin" if path.parent.name == "Plugins" else "mod")
            with mock.patch.object(legacy, "inspect", side_effect=fake):
                found = legacy.inspect_installed(gr, Path("mock"))
            self.assertEqual(found["plugins_detected"], 1)
            self.assertEqual(found["mods_detected"], 1)
            self.assertFalse(found["game_files_modified"])
            self.assertFalse(found["assemblies_executed"])
            self.assertTrue(all(row["folder_type_matches_metadata"] for row in found["installed"]))

    def test_existing_melon_assembly_collision_is_blocked(self):
        with tempfile.TemporaryDirectory() as d:
            root = workshop(Path(d))
            make_melon(root, "1001", "mod")
            gr = game(Path(d))
            (gr / "Mods/Mod.dll").write_bytes(b"already installed")
            with mock.patch.object(legacy, "inspect",
                                   return_value=melon_metadata("Mod", "mod")), \
                 mock.patch.object(legacy, "_game_closed", return_value=True):
                intent = legacy.plan(legacy.discover(root, Path("mock")),
                                     ["1001"], gr)
                path = Path(d) / "plan.json"
                path.write_text(json.dumps(intent))
                with self.assertRaisesRegex(legacy.LegacyError, "DUPLICATE_ASSEMBLY"):
                    legacy.apply(path, gr, Path("mock"), consent=True)

    def test_native_helper_dll_not_misclassified_as_second_melon(self):
        with tempfile.TemporaryDirectory() as d:
            root = workshop(Path(d))
            item, _ = make_melon(root, "1001", "mod")
            (item / "helper.dll").write_bytes(b"fake-native")
            def fake(path, _):
                if path.name == "helper.dll":
                    raise legacy.LegacyError("INVALID_MANAGED_ASSEMBLY_OR_METADATA")
                return melon_metadata("Mod", "mod")
            with mock.patch.object(legacy, "inspect", side_effect=fake):
                found = legacy.inspect_item(item, Path("mock"))
            self.assertEqual(found["type"], "melon_mod")
            self.assertTrue(found["dependencies_review_required"])

    def test_rejects_symlink_or_unexpected_package_contents(self):
        with tempfile.TemporaryDirectory() as d:
            root = workshop(Path(d))
            item, _ = make_melon(root, "1001", "mod")
            (item / "setup.exe").write_bytes(b"untrusted setup executable")
            with self.assertRaisesRegex(legacy.LegacyError, "UNSUPPORTED_OR_UNSAFE_PACKAGE_FILE"):
                legacy.package_files(item)

    def test_valid_no_compile_event_pack_discovered_and_approved(self):
        with tempfile.TemporaryDirectory() as d:
            root = workshop(Path(d))
            make_events(root)
            found = manager.discover(root)
            self.assertEqual(len(found["wmr_packages"]), 1)
            pkg = found["wmr_packages"][0]
            self.assertEqual(pkg["kind"], "events")
            self.assertEqual(pkg["entry_data"], "events.json")
            self.assertFalse(found["code_execution_enabled"])
            lock = manager.build_lock(found, ["12345"], True)
            self.assertEqual(lock["enabled"][0]["kind"], "events")
            self.assertEqual(lock["enabled"][0]["entry_data"], "events.json")
            self.assertEqual(lock["enabled"][0]["sha256"], hashlib.sha256(
                (root / "12345/events.json").read_bytes()).hexdigest())

    def test_event_pack_rejects_unsafe_actions_placeholders_and_spam(self):
        with tempfile.TemporaryDirectory() as d:
            root = workshop(Path(d))
            item, manifest, data = make_events(root)
            for key, value in (
                ("on_load", ["{eval:os.system('cmd')}"]),
                ("on_scene_loaded", ["{invalid}"]),
                ("interval_seconds", 1),
                ("on_interval", ["a" * 1000]),
            ):
                changed = dict(data)
                changed[key] = value
                (item / "events.json").write_text(json.dumps(changed))
                with self.subTest(key=key):
                    self.assertEqual(manager.discover(root)["wmr_packages"], [])
                    self.assertTrue(manager.discover(root)["rejected_wmr_packages"])
            # Restore correct data but remove required capability.
            (item / "events.json").write_text(json.dumps(data))
            manifest["capabilities"] = ["logging"]
            (item / "wmr.mod.json").write_text(json.dumps(manifest))
            self.assertEqual(manager.discover(root)["rejected_wmr_packages"][0]["reason"],
                             "EVENT_CAPABILITY_NOT_DECLARED")

    def test_legacy_inspector_is_static_pe_metadata_only(self):
        source = (ROOT / "runtime/Wmr.LegacyInspector/Program.cs").read_text(encoding="utf-8")
        self.assertIn("new PEReader(file)", source)
        self.assertIn("DerivesFrom(md, handle, \"MelonPlugin\")", source)
        self.assertIn("DerivesFrom(md, handle, \"MelonMod\")", source)
        self.assertNotIn("Assembly.LoadFrom", source)
        self.assertNotIn("Activator.CreateInstance", source)

    def test_host_can_debug_in_game_and_runs_no_code_for_data_packs(self):
        host = (ROOT / "runtime/Wmr.Host/Loader.cs").read_text(encoding="utf-8")
        events_host = (ROOT / "runtime/Wmr.Host/EventRuntime.cs").read_text(encoding="utf-8")
        overlay = (ROOT / "runtime/Wmr.Host/DebugOverlay.cs").read_text(encoding="utf-8")
        sdk = (ROOT / "runtime/Wmr.SDK/ModApi.cs").read_text(encoding="utf-8")
        self.assertIn('kind == "events"', host)
        self.assertIn("SHA256.HashData(bytes)", events_host)
        self.assertIn("CheckMessages(", events_host)
        self.assertIn("GUI.Button", overlay)
        self.assertIn("public override void OnGUI()", overlay)
        self.assertIn("void Debug(string label, object value)", sdk)
        self.assertNotIn("Assembly.Load", events_host)
        self.assertNotIn("SaveGame", events_host)


if __name__ == "__main__":
    unittest.main()
