"""Synthetic tests for the WMR Launcher, integrated trainer and hot-loading.

Does not execute DLLs, launch Steam, open Unity, alter real game saves,
or require Windows/Tkinter during test collection.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runtime"))
import wmr_launcher
import wmr_manager
import wmr_dev


def game_fixture(base: Path) -> Path:
    game = base / "Data Center"
    game.mkdir()
    (game / "Data Center.exe").write_bytes(b"synthetic executable")
    (game / "UserData").mkdir()
    (game / "Mods").mkdir()
    return game


def workshop_fixture(base: Path) -> Path:
    workshop = base / "steamapps/workshop/content/4170200"
    workshop.mkdir(parents=True)
    return workshop


def managed_package(root: Path, num="123") -> Path:
    folder = root / num
    folder.mkdir()
    (folder / "Hello.dll").write_bytes(b"synthetic non-executable DLL")
    (folder / "wmr.mod.json").write_text(json.dumps({
        "schema": "wmr.mod.v1", "id": "sample.hello",
        "name": "Hello", "version": "0.1.0", "runtime_api": 1,
        "entry_assembly": "Hello.dll", "entry_type": "Demo.Hello",
        "capabilities": ["logging", "events.scene"]
    }), encoding="utf-8")
    return folder


class WmrLauncherTests(unittest.TestCase):
    def test_preflight_is_read_only_and_does_not_claim_subscription(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            game = game_fixture(base)
            workshop = workshop_fixture(base)
            managed_package(workshop)
            result = wmr_launcher.preflight(game, workshop)
            self.assertTrue(result["game_executable_found"])
            self.assertFalse(result["wmr_host_installed"])
            self.assertFalse(result["steam_subscription_verified"])
            self.assertFalse(result["can_boot_wmr"])
            self.assertEqual(result["workshop_wmr_candidates"], 1)
            self.assertFalse(result["game_save_changed"])
            self.assertFalse((game / "UserData/Wmr").exists())

    def test_approval_is_explicit_hash_bound_and_copies_no_dll(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            game = game_fixture(base)
            workshop = workshop_fixture(base)
            folder = managed_package(workshop)
            with self.assertRaisesRegex(wmr_launcher.LauncherError,
                                        "EXPLICIT_USER_APPROVAL_REQUIRED"):
                wmr_launcher.apply_approval(game, workshop, ["123"], False)
            state = wmr_launcher.apply_approval(game, workshop, ["123"], True)
            self.assertEqual(state["full_trust_dll_approvals"], 1)
            self.assertTrue(state["no_dlls_copied"])
            target = game / "UserData/Wmr/enabled.json"
            approval = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(approval["schema"], "wmr.enabled.v1")
            self.assertEqual(approval["enabled"][0]["sha256"], hashlib.sha256(
                (folder / "Hello.dll").read_bytes()).hexdigest())
            self.assertFalse((game / "Mods/Hello.dll").exists())
            (folder / "Hello.dll").write_bytes(b"updated DLL that is not executable")
            again = wmr_launcher.apply_approval(game, workshop, ["123"], True)
            self.assertEqual(again["full_trust_dll_approvals"], 1)
            self.assertNotEqual(json.loads(target.read_text())["enabled"][0]["sha256"],
                                approval["enabled"][0]["sha256"])
            backup = list((game / "UserData/Wmr").glob("enabled-before-*.json"))
            self.assertEqual(len(backup), 1)
            self.assertEqual(json.loads(backup[0].read_text())["enabled"],
                             approval["enabled"])

    def test_safe_mode_explicit_marker_only_and_reversible(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            game = game_fixture(base)
            result = wmr_launcher.set_safe_mode(game, True)
            self.assertTrue(result["safe_mode"])
            self.assertTrue(result["requires_game_restart"])
            marker = game / "UserData/Wmr/safe-mode.flag"
            self.assertEqual(marker.read_text(), "wmr.safe.v1\n")
            self.assertTrue(wmr_launcher.preflight(game)["safe_mode"])
            undone = wmr_launcher.set_safe_mode(game, False)
            self.assertFalse(undone["safe_mode"])
            self.assertFalse(marker.exists())
            self.assertTrue((game / "Data Center.exe").exists())

    def test_safe_mode_refuses_unrecognized_existing_marker(self):
        with tempfile.TemporaryDirectory() as d:
            game = game_fixture(Path(d))
            flag = game / "UserData/Wmr/safe-mode.flag"
            flag.parent.mkdir(parents=True)
            flag.write_text("NOT_OUR_MARKER", encoding="utf-8")
            with self.assertRaisesRegex(wmr_launcher.LauncherError,
                                        "UNKNOWN_SAFE_MODE_MARKER"):
                wmr_launcher.set_safe_mode(game, False)
            self.assertEqual(flag.read_text(), "NOT_OUR_MARKER")

    def test_never_targets_another_game_or_untrusted_workshop_id(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            wrong = base / "some-other-game"
            wrong.mkdir()
            (wrong / "Other.exe").write_bytes(b"synthetic")
            with self.assertRaisesRegex(wmr_launcher.LauncherError, "NOT_DATA_CENTER_GAME"):
                wmr_launcher.preflight(wrong)
            workshop = workshop_fixture(base)
            game = game_fixture(base)
            managed_package(workshop)
            with self.assertRaisesRegex(wmr_manager.WmrError, "WORKSHOP_PACKAGE_NOT_FOUND"):
                wmr_launcher.apply_approval(game, workshop, ["999"], True)

    def test_launcher_has_gui_and_steam_launch_explicitly_separate(self):
        source = (ROOT / "runtime/wmr_launcher.py").read_text(encoding="utf-8")
        self.assertIn("from tkinter import filedialog, messagebox, ttk", source)
        self.assertIn("steam://rungameid/", source)
        self.assertIn("def preflight(", source)
        self.assertIn("def apply_approval(", source)
        self.assertNotIn("GameAssembly.dll", source)
        self.assertNotIn("il2cpp_runtime_invoke(", source)


class WmrLocalDeveloperTests(unittest.TestCase):
    def test_hotload_developer_mod_without_publishing_to_workshop(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            game = game_fixture(base)
            source = base / "my-project"
            source.mkdir()
            manifest = {
                "schema": "wmr.mod.v1", "id": "sample.hello",
                "name": "Hello", "version": "0.1.0", "runtime_api": 1,
                "entry_assembly": "Hello.dll", "entry_type": "Demo.Hello",
                "capabilities": ["logging", "events.scene"]
            }
            manifest_file = source / "wmr.mod.json"
            payload_file = source / "Hello.dll"
            manifest_file.write_text(json.dumps(manifest), encoding="utf-8")
            payload_file.write_bytes(b"synthetic version one")
            result = wmr_dev.sync(game, manifest_file, payload_file, "999")
            self.assertFalse(result["approved"])
            dev_root = game / "UserData/Wmr/DevMods"
            discovered = wmr_manager.discover(dev_root)
            self.assertEqual(discovered["source_type"], "local-dev")
            self.assertFalse(discovered["steam_subscription_verified"])
            self.assertEqual(discovered["wmr_packages"][0]["id"], "sample.hello")
            wmr_launcher.apply_approval(game, dev_root, ["999"], True)
            lock_path = game / "UserData/Wmr/enabled.json"
            first_lock = json.loads(lock_path.read_text(encoding="utf-8"))
            self.assertEqual(first_lock["workshop_root"], str(dev_root))
            first_hash = first_lock["enabled"][0]["sha256"]
            payload_file.write_bytes(b"synthetic version two")
            updated = wmr_dev.sync(game, manifest_file, payload_file, "999")
            self.assertNotEqual(updated["sha256"], first_hash)
            # Original explicit approval remains hash-bound and does not
            # silently authorize the new DLL until user accepts it.
            self.assertEqual(json.loads(lock_path.read_text())["enabled"][0]["sha256"], first_hash)
            wmr_launcher.apply_approval(game, dev_root, ["999"], True)
            self.assertEqual(json.loads(lock_path.read_text())["enabled"][0]["sha256"],
                             updated["sha256"])
            self.assertFalse((game / "Mods/Hello.dll").exists())

    def test_dev_sync_refuses_to_replace_unowned_user_folder(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            game = game_fixture(base)
            source = base / "project"
            source.mkdir()
            manifest = source / "wmr.mod.json"
            manifest.write_text(json.dumps({
                "schema": "wmr.mod.v1", "id": "sample.hello",
                "name": "Hello", "version": "0.1.0", "runtime_api": 1,
                "entry_assembly": "Hello.dll", "entry_type": "Demo.Hello",
                "capabilities": ["logging"]
            }))
            payload = source / "Hello.dll"
            payload.write_bytes(b"not executable")
            target = game / "UserData/Wmr/DevMods/999"
            target.mkdir(parents=True)
            (target / "user-data.txt").write_text("preserve")
            with self.assertRaisesRegex(wmr_dev.DevSyncError, "NOT_OWNED_BY_WMR"):
                wmr_dev.sync(game, manifest, payload, "999")
            self.assertEqual((target / "user-data.txt").read_text(), "preserve")

    def test_dev_sync_requires_matching_validated_manifest_and_no_auto_approval(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            game = game_fixture(base)
            source = base / "project"
            source.mkdir()
            manifest = source / "wmr.mod.json"
            manifest.write_text(json.dumps({
                "schema": "wmr.mod.v1", "id": "sample.hello",
                "name": "Hello", "version": "0.1.0", "runtime_api": 1,
                "entry_assembly": "Actual.dll", "entry_type": "Demo.Hello",
                "capabilities": ["logging"]
            }))
            payload = source / "Hello.dll"
            payload.write_bytes(b"not executable")
            with self.assertRaisesRegex(wmr_dev.DevSyncError, "PAYLOAD_FILENAME"):
                wmr_dev.sync(game, manifest, payload, "101")
            self.assertFalse((game / "UserData/Wmr/enabled.json").exists())

class WmrHostHotReloadTests(unittest.TestCase):
    def test_sdk_has_optional_cleanup_and_sample_uses_it(self):
        sdk = (ROOT / "runtime/Wmr.SDK/ModApi.cs").read_text(encoding="utf-8")
        sample = (ROOT / "runtime/examples/HelloWorld/HelloMod.cs").read_text(
            encoding="utf-8")
        self.assertIn("interface IWmrHotReloadable", sdk)
        self.assertIn("void OnUnload();", sdk)
        self.assertIn("IWmrMod, IWmrHotReloadable", sample)
        self.assertIn("public void OnUnload()", sample)

    def test_managed_assemblies_are_collectible_and_approval_required(self):
        host = (ROOT / "runtime/Wmr.Host/Loader.cs").read_text(encoding="utf-8")
        reload = (ROOT / "runtime/Wmr.Host/ManagedHotReload.cs").read_text(
            encoding="utf-8")
        self.assertIn("new ModAssemblyContext(approved.ModId)", host)
        self.assertIn("isCollectible: true", reload)
        self.assertIn("TryUnloadManaged", reload)
        self.assertIn("Mod is not IWmrHotReloadable", reload)
        self.assertIn("ReadApprovedLock()", reload)
        self.assertIn("LoadApproved(root, approved);", reload)
        self.assertIn("WMR_DEPENDENCY_NOT_SUPPORTED", reload)
        self.assertIn("alc.Unload()", reload)
        self.assertNotIn("AssemblyLoadContext.Default.LoadFromStream", host)

    def test_no_code_event_packs_validate_before_atomic_reload(self):
        src = (ROOT / "runtime/Wmr.Host/EventRuntime.cs").read_text(encoding="utf-8")
        self.assertIn("ParseEvents(bytes)", src)
        self.assertIn("_eventPacks[existing] = entry", src)
        self.assertIn("ApprovalKey(approved)", src)
        self.assertIn("EVENT_PACK_HASH_CHANGED_REAPPROVAL_REQUIRED", src)
        self.assertIn("existing >= 0", src)

    def test_hub_has_mods_trainer_developer_and_reload_button(self):
        gui = (ROOT / "runtime/Wmr.Host/DebugOverlay.cs").read_text(
            encoding="utf-8")
        self.assertIn("RefreshApprovedMods()", gui)
        self.assertIn('"Trainer"', gui)
        self.assertIn('"Developer"', gui)
        self.assertIn("RenderTrainerPanel()", gui)
        self.assertIn("public override void OnGUI()", gui)
        self.assertIn("GUI.Button", gui)

    def test_trainer_resets_speed_and_avoids_unverified_save_modifications(self):
        trainer = (ROOT / "runtime/Wmr.Host/Trainer.cs").read_text(encoding="utf-8")
        host = (ROOT / "runtime/Wmr.Host/Loader.cs").read_text(encoding="utf-8")
        self.assertIn("Time.timeScale = speed;", trainer)
        self.assertIn("Time.timeScale = _trainerOriginalSpeed;", trainer)
        self.assertIn("TrainerOnSceneLoaded();", host)
        self.assertIn("public override void OnDeinitializeMelon()", trainer)
        self.assertIn("if (_wmrSafeMode || !_trainerSoloConfirmed", trainer)
        self.assertIn("Do NOT use speed tools in coop", trainer)
        self.assertNotIn("CheatInsertRack(", trainer)
        self.assertNotIn("SaveGame", trainer)

    def test_host_accepts_only_current_game_local_dev_mods(self):
        host = (ROOT / "runtime/Wmr.Host/Loader.cs").read_text(encoding="utf-8")
        self.assertIn('"DevMods"', host)
        self.assertIn('"Wmr", "DevMods"', host)
        self.assertIn("UNSAFE_LOCAL_DEV_PACKAGE_ROOT", host)

    def test_runtime_installer_defaults_to_preview_and_restores_only_owned_files(self):
        install = (ROOT / "runtime/Install-Wmr.ps1").read_text(encoding="utf-8")
        self.assertIn("[string]$Mode = 'Preview'", install)
        self.assertIn("[switch]$AcceptRisk", install)
        self.assertIn("EXPLICIT_ACCEPT_RISK_REQUIRED_FOR_INSTALL", install)
        self.assertIn(".waseku-live-loader-backup/state.json", install)
        self.assertIn("host-install.json", install)
        self.assertIn("WMR_HOST_FILE_CHANGED_REFUSE_DELETION", install)
        self.assertIn("Get-FileHash", install)
        self.assertIn("Wmr.SDK.dll", install)
        self.assertIn("manifest.json", install)
        self.assertIn("Data Center.exe", install)
        self.assertNotIn("GameAssembly.dll", install)
        self.assertNotIn("global-metadata.dat", install)

    def test_safemode_disables_both_wmr_loading_and_trainer(self):
        host = (ROOT / "runtime/Wmr.Host/Loader.cs").read_text(encoding="utf-8")
        reload = (ROOT / "runtime/Wmr.Host/ManagedHotReload.cs").read_text()
        trainer = (ROOT / "runtime/Wmr.Host/Trainer.cs").read_text()
        self.assertIn("safe-mode.flag", host)
        self.assertIn("if (_wmrSafeMode)", reload)
        self.assertIn("_wmrSafeMode || !_trainerSoloConfirmed", trainer)


if __name__ == "__main__":
    unittest.main()
