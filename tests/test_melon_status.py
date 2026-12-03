"""Read-only loader diagnostic tests; synthetic files only, no game binaries."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from waseku_builder.melon_status import inspect_loader


class LoaderStatusTests(unittest.TestCase):
    def make_game(self, root):
        (root / "Data Center_Data").mkdir()

    def test_without_loader(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.make_game(root)
            result = inspect_loader(root)
            self.assertFalse(result["log_found"])
            self.assertFalse(result["fully_loaded_verified"])

    def test_fake_log_redacted(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.make_game(root)
            (root / "version.dll").write_bytes(b"synthetic")
            (root / "MelonLoader" / "Logs").mkdir(parents=True)
            (root / "MelonLoader" / "Logs" / "Latest.log").write_bytes(
                b"[Message] MelonLoader v0.7.3 - IL2CPP\n"
                b"[ERROR] C:\\Users\\PrivateExample\\sample.save"
            )
            result = inspect_loader(root)
            self.assertEqual(result["melonloader_version_candidate"], "0.7.3")
            self.assertEqual(result["error_marker_count_in_log_tail"], 1)
            self.assertNotIn("PrivateExample", str(result))
            self.assertFalse(result["fully_loaded_verified"])

    def test_empty_log(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.make_game(root)
            (root / "MelonLoader").mkdir()
            (root / "MelonLoader" / "Latest.log").write_bytes(b"")
            result = inspect_loader(root)
            self.assertTrue(result["log_found"])
            self.assertFalse(result["log_mentions_melonloader"])

    def test_logs_bound(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.make_game(root)
            (root / "MelonLoader").mkdir()
            (root / "MelonLoader" / "Latest.log").write_bytes(
                b"private-data\n" * 100000 + b"\n[Info] MelonLoader 0.7.3\n"
            )
            result = inspect_loader(root)
            self.assertTrue(result["log_mentions_melonloader"])
            self.assertLessEqual(result["log_bytes_read"], 1024 * 1024)


if __name__ == "__main__":
    unittest.main()
