"""Synthetic tests for reversible live-loader smoke: never touch game files."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "compat/melonloader/live_loader_smoke.py"
sys.path.insert(0, str(SCRIPT.parent))
spec = importlib.util.spec_from_file_location("live_loader_smoke", SCRIPT)
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)


def fixture(base: Path, existing: bool = True):
    game = base / "Data Center"
    game.mkdir()
    stage = base / "stage/MelonLoader"
    native = base / "native"
    (stage / "net6").mkdir(parents=True)
    (native / "MelonLoader/net6").mkdir(parents=True)
    (stage / "net6/MelonLoader.dll").write_bytes(b"new loader")
    (native / "MelonLoader/net6/MelonLoader.NativeHost.dll").write_bytes(b"native host")
    (native / "version.dll").write_bytes(b"new proxy")
    if existing:
        (game / "version.dll").write_bytes(b"old proxy")
        (game / "MelonLoader").mkdir()
        (game / "MelonLoader/Latest.log").write_bytes(b"old log")
        (game / "Mods").mkdir()
        (game / "Mods/DS-InteropFix.dll").write_bytes(b"old mod")
        (game / "UserData").mkdir()
        (game / "UserData/player-config.json").write_text("saved preferences")
    return game, stage, native


class LiveSmokeTests(unittest.TestCase):
    def test_preflight_names_and_rejects_alternate_proxy_dlls(self):
        with tempfile.TemporaryDirectory() as d:
            game, stage, native = fixture(Path(d), existing=False)
            (game / "Data Center.exe").write_bytes(b"synthetic executable")
            with patch.object(smoke.smoke, "select_game_inputs",
                              return_value=(game / "Data Center.exe",
                                            game / "Data Center.exe",
                                            "Data Center.exe")):
                for name in ("winhttp.dll", "winmm.dll"):
                    with self.subTest(proxy=name):
                        (game / name).write_bytes(b"existing third party DLL; not executable")
                        self.assertEqual(smoke.conflicting_proxy_names(game), (name,))
                        with self.assertRaisesRegex(
                            smoke.SmokeError, "OTHER_PROXY_DLL_PRESENT_REQUIRES_REVIEW"
                        ):
                            smoke.verify_game(game)
                        (game / name).unlink()
                self.assertEqual(smoke.conflicting_proxy_names(game), ())

    def test_preflight_refuses_third_party_loader_remnants_without_proxy(self):
        with tempfile.TemporaryDirectory() as d:
            game, _, _ = fixture(Path(d), existing=False)
            (game / "Data Center.exe").write_bytes(b"synthetic executable")
            with patch.object(smoke.smoke, "select_game_inputs",
                              return_value=(game / "Data Center.exe",
                                            game / "Data Center.exe",
                                            "Data Center.exe")):
                for name in ("winmm.dllk", "OnlineFix64.dll",
                             "OnlineFix.ini", "dlllist.txt"):
                    with self.subTest(remnant=name):
                        path = game / name
                        path.write_text("synthetic marker, never executed")
                        self.assertEqual(smoke.conflicting_proxy_names(game), ())
                        self.assertEqual(smoke.third_party_loader_artifacts(game),
                                         (name,))
                        with self.assertRaisesRegex(
                            smoke.SmokeError,
                            "THIRD_PARTY_LOADER_ARTIFACTS_REQUIRE_REVIEW"
                        ):
                            smoke.verify_game(game)
                        self.assertEqual(path.read_text(),
                                         "synthetic marker, never executed")
                        path.unlink()
                self.assertEqual(smoke.third_party_loader_artifacts(game), ())

    def test_roundtrip_existing_game_loader(self):
        with tempfile.TemporaryDirectory() as d:
            game, stage, native = fixture(Path(d))
            smoke.prepare_payload(game, stage, native)
            self.assertEqual((game / "version.dll").read_bytes(), b"new proxy")
            self.assertFalse((game / "Mods/DS-InteropFix.dll").exists())
            self.assertTrue((game / "MelonLoader/net6/MelonLoader.NativeHost.dll").exists())
            self.assertEqual(smoke.load_state(game / smoke.BACKUP_NAME)["phase"], "installed")
            (game / "MelonLoader/Latest.log").write_text("[ERROR] Failed to load GameAssembly")
            self.assertIn("Failed to load GameAssembly", smoke.report(game)["recent_error_lines"][0])
            smoke.restore_payload(game)
            self.assertEqual((game / "version.dll").read_bytes(), b"old proxy")
            self.assertTrue((game / "Mods/DS-InteropFix.dll").exists())
            self.assertEqual((game / "UserData/player-config.json").read_text(), "saved preferences")
            self.assertEqual((game / "MelonLoader/Latest.log").read_bytes(), b"old log")
            self.assertFalse((game / smoke.BACKUP_NAME).exists())

    def test_roundtrip_fresh_game(self):
        with tempfile.TemporaryDirectory() as d:
            game, stage, native = fixture(Path(d), existing=False)
            smoke.prepare_payload(game, stage, native)
            smoke.restore_payload(game)
            self.assertFalse((game / "version.dll").exists())
            self.assertFalse((game / "MelonLoader").exists())
            self.assertFalse((game / "Mods").exists())

    def test_twice_refuses_to_overwrite_backup(self):
        with tempfile.TemporaryDirectory() as d:
            game, stage, native = fixture(Path(d))
            smoke.prepare_payload(game, stage, native)
            with self.assertRaisesRegex(smoke.SmokeError, "BACKUP_ALREADY_PRESENT"):
                smoke.prepare_payload(game, stage, native)
            smoke.restore_payload(game)

    def test_prepare_refuses_to_move_existing_wmr_host(self):
        with tempfile.TemporaryDirectory() as d:
            game, stage, native = fixture(Path(d))
            host = game / "Mods/Wmr.Host"
            host.mkdir()
            (host / "Wmr.Host.dll").write_bytes(b"existing approved Host")
            with self.assertRaisesRegex(smoke.SmokeError, "WMR_HOST_PRESENT"):
                smoke.prepare_payload(game, stage, native)
            self.assertEqual((host / "Wmr.Host.dll").read_bytes(),
                             b"existing approved Host")
            self.assertFalse((game / smoke.BACKUP_NAME).exists())

    def test_smoke_restore_refuses_to_delete_installed_wmr_host(self):
        with tempfile.TemporaryDirectory() as d:
            game, stage, native = fixture(Path(d))
            smoke.prepare_payload(game, stage, native)
            host = game / "Mods/Wmr.Host"
            host.mkdir()
            (host / "Wmr.Host.dll").write_bytes(b"do not delete")
            journal = game / "UserData/Wmr/host-install.json"
            journal.parent.mkdir()
            journal.write_text('{"schema":"wmr.host-stage.v1"}')
            with self.assertRaisesRegex(smoke.SmokeError, "WMR_HOST_PRESENT"):
                smoke.restore_payload(game)
            self.assertEqual((host / "Wmr.Host.dll").read_bytes(),
                             b"do not delete")
            self.assertTrue(journal.exists())
            self.assertTrue((game / smoke.BACKUP_NAME).exists())
            # Test fixture cleanup only: real users must use the WMR Host
            # installer's hash-checked Restore, not remove folders by hand.
            (host / "Wmr.Host.dll").unlink()
            host.rmdir()
            journal.unlink()
            journal.parent.rmdir()
            smoke.restore_payload(game)

    def test_smoke_restore_refuses_orphaned_host_journal(self):
        with tempfile.TemporaryDirectory() as d:
            game, stage, native = fixture(Path(d))
            smoke.prepare_payload(game, stage, native)
            journal = game / "UserData/Wmr/host-install.json"
            journal.parent.mkdir()
            journal.write_text('{"schema":"wmr.host-stage.v1"}')
            with self.assertRaisesRegex(smoke.SmokeError, "WMR_HOST_PRESENT"):
                smoke.restore_payload(game)
            self.assertTrue(journal.exists())
            journal.unlink()
            journal.parent.rmdir()
            smoke.restore_payload(game)

    def test_partial_prepare_restores_originals(self):
        with tempfile.TemporaryDirectory() as d:
            game, stage, native = fixture(Path(d))
            backup = game / smoke.BACKUP_NAME
            (backup / "original").mkdir(parents=True)
            smoke.save_state(backup, {"schema": 1, "phase": "preparing",
                                      "original_names": ["version.dll", "MelonLoader", "Mods", "UserData"]})
            (game / "version.dll").replace(backup / "original/version.dll")
            (game / "Mods").replace(backup / "original/Mods")
            smoke.restore_payload(game)
            self.assertEqual((game / "version.dll").read_bytes(), b"old proxy")
            self.assertTrue((game / "Mods/DS-InteropFix.dll").exists())
            self.assertEqual((game / "MelonLoader/Latest.log").read_bytes(), b"old log")

    def test_catches_copy_failure_and_restores_originals(self):
        with tempfile.TemporaryDirectory() as d:
            game, stage, native = fixture(Path(d))
            with patch.object(smoke.shutil, "copytree", side_effect=OSError("synthetic")):
                with self.assertRaisesRegex(smoke.SmokeError, "ORIGINALS_RESTORED"):
                    smoke.prepare_payload(game, stage, native)
            self.assertEqual((game / "version.dll").read_bytes(), b"old proxy")
            self.assertTrue((game / "Mods/DS-InteropFix.dll").exists())

    def test_symlink_refused(self):
        with tempfile.TemporaryDirectory() as d:
            game, stage, native = fixture(Path(d), existing=False)
            target = Path(d) / "target"
            target.write_bytes(b"keep")
            try:
                (game / "version.dll").symlink_to(target)
            except (OSError, NotImplementedError):
                self.skipTest("symlink creation unavailable")
            with self.assertRaisesRegex(smoke.SmokeError, "SYMLINK"):
                smoke.prepare_payload(game, stage, native)
            self.assertEqual(target.read_bytes(), b"keep")

    def test_logs_redact_private_values(self):
        with tempfile.TemporaryDirectory() as d:
            game = Path(d) / "Data Center"
            game.mkdir()
            raw = r"[ERROR] C:\Users\Alice\AppData\Private 12345678901234567 test@example.com"
            result = smoke.redact(raw, game)
            for private in ("Alice", "12345678901234567", "test@example.com"):
                self.assertNotIn(private, result)

    def test_debug_enables_configuration_without_touching_original_userdata(self):
        with tempfile.TemporaryDirectory() as d:
            game, stage, native = fixture(Path(d))
            smoke.prepare_payload(game, stage, native)
            config = game / "UserData/Loader.cfg"
            config.write_text(
                "# preferences\n[loader]\nforce_quit = false\ndebug_mode = false\n"
                "[console]\nhide_console = false\n", encoding="utf-8"
            )
            result = smoke.enable_debug(game)
            self.assertEqual(result["category"], "SMOKE_DEBUG_ENABLED")
            self.assertIn("debug_mode = true", config.read_text())
            self.assertIn("force_quit = false", config.read_text())
            self.assertIn("[console]\nhide_console = false", config.read_text())
            self.assertEqual(config.read_text().count("debug_mode = true"), 1)
            smoke.enable_debug(game)
            self.assertEqual(config.read_text().count("debug_mode = true"), 1)
            smoke.restore_payload(game)
            self.assertEqual((game / "UserData/player-config.json").read_text(),
                             "saved preferences")
            self.assertFalse((game / "UserData/Loader.cfg").exists())

    def test_debug_adds_loader_section_when_missing(self):
        with tempfile.TemporaryDirectory() as d:
            game, stage, native = fixture(Path(d), existing=False)
            smoke.prepare_payload(game, stage, native)
            cfg = game / "UserData/Loader.cfg"
            cfg.write_text("[console]\nhide_console = false\n", encoding="utf-8")
            smoke.enable_debug(game)
            self.assertIn("[loader]\ndebug_mode = true", cfg.read_text())
            self.assertIn("[console]\nhide_console = false", cfg.read_text())
            smoke.restore_payload(game)

    def test_debug_creates_config_and_restore_removes_it(self):
        with tempfile.TemporaryDirectory() as d:
            game, stage, native = fixture(Path(d), existing=False)
            smoke.prepare_payload(game, stage, native)
            smoke.enable_debug(game)
            self.assertEqual((game / "UserData/Loader.cfg").read_text(),
                             "[loader]\ndebug_mode = true\n")
            smoke.restore_payload(game)
            self.assertFalse((game / "UserData").exists())

    def test_debug_refuses_unsafe_or_unprepared_files(self):
        with tempfile.TemporaryDirectory() as d:
            game, stage, native = fixture(Path(d), existing=False)
            with self.assertRaisesRegex(smoke.SmokeError, "BACKUP_STATE_NOT_FOUND"):
                smoke.enable_debug(game)
            smoke.prepare_payload(game, stage, native)
            cfg = game / "UserData/Loader.cfg"
            cfg.write_text("[loader]\ndebug_mode = true\ndebug_mode = false\n",
                           encoding="utf-8")
            with self.assertRaisesRegex(smoke.SmokeError, "DUPLICATE_LOADER_DEBUG_SETTINGS"):
                smoke.enable_debug(game)
            smoke.restore_payload(game)

    def test_report_includes_exception_stack_after_debug_run(self):
        with tempfile.TemporaryDirectory() as d:
            game, stage, native = fixture(Path(d), existing=False)
            smoke.prepare_payload(game, stage, native)
            (game / "MelonLoader/Latest.log").write_text(
                "[ERROR] [DEBUG] Support Module [Il2Cpp.dll] threw an Exception: "
                "System.Reflection.TargetInvocationException\n"
                " ---> System.TypeLoadException: Unable to load game type\n"
                "   at MelonLoader.Support.Main.Initialize(...)\n"
                "[ERROR] No Support Module Loaded!\n", encoding="utf-8")
            data = smoke.report(game)
            self.assertTrue(data["support_module_exception_detected"])
            self.assertTrue(any("TypeLoadException" in line
                                for line in data["support_module_exception_context"]))
            self.assertTrue(any("No Support Module Loaded" in line
                                for line in data["support_module_exception_context"]))
            smoke.restore_payload(game)

    def test_report_before_prepare_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            game = Path(d) / "Data Center"
            game.mkdir()
            with self.assertRaisesRegex(smoke.SmokeError, "BACKUP_STATE_NOT_FOUND"):
                smoke.report(game)


if __name__ == "__main__":
    unittest.main()
