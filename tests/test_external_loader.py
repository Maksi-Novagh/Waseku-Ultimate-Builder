"""Offline synthetic tests: never use the user's actual game or proxy."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "runtime" / "external_loader.py"
spec = importlib.util.spec_from_file_location("external_loader", SOURCE)
loader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(loader)


class ExternalLoaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.game = Path(self.temp.name)
        (self.game / "Data Center.exe").write_bytes(b"fixture")

    def test_clean_folder_is_read_only(self):
        report = loader.inspect(self.game)
        self.assertFalse(report["can_install"])
        self.assertFalse(report["can_chainload"])
        self.assertEqual(report["integration_status"], "NOT_IMPLEMENTED")
        self.assertFalse(report["dlllist_present"])
        self.assertEqual(sorted(p.name for p in self.game.iterdir()), ["Data Center.exe"])

    def test_detects_alternate_proxy_and_list(self):
        (self.game / "winmm.dll").write_bytes(b"proxy")
        (self.game / "OnlineFix64.dll").write_bytes(b"placeholder")
        (self.game / "dlllist.txt").write_text("OnlineFix64.dll\n", encoding="utf-8")
        report = loader.inspect(self.game)
        self.assertIn("ALTERNATE_PROXY_REQUIRES_REVIEW", report["issues"])
        self.assertTrue(report["dlllist_entries"][0]["regular_file"])
        self.assertEqual((self.game / "dlllist.txt").read_text(), "OnlineFix64.dll\n")

    def test_refuses_path_escape_and_missing_dll(self):
        (self.game / "dlllist.txt").write_text("../outside.dll\nmissing.dll\n")
        report = loader.inspect(self.game)
        self.assertIn("UNSAFE_DLLLIST_ENTRY", report["issues"])
        self.assertIn("LISTED_DLL_MISSING_OR_UNSAFE", report["issues"])

    def test_detects_existing_backup(self):
        (self.game / ".waseku-live-loader-backup").mkdir()
        report = loader.inspect(self.game)
        self.assertIn("EXISTING_LOADER_BACKUP_REQUIRES_REVIEW", report["issues"])

    def test_game_executable_required(self):
        (self.game / "Data Center.exe").unlink()
        with self.assertRaises(ValueError):
            loader.inspect(self.game)


if __name__ == "__main__":
    unittest.main()
