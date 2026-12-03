"""Synthetic tests for offline game-install inspection. No actual game files."""
import sys
import struct
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from waseku_builder.unity_install import GameLayoutError, inspect_install


class InstallProbeTests(unittest.TestCase):
    def test_il2cpp_install_and_unity_version(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "Data Center.exe").write_bytes(b"not executed")
            (root / "UnityPlayer.dll").write_bytes(b"test")
            (root / "GameAssembly.dll").write_bytes(b"test")
            data = root / "Data Center_Data"
            (data / "il2cpp_data" / "Metadata").mkdir(parents=True)
            (data / "il2cpp_data" / "Metadata" / "global-metadata.dat").write_bytes(b"fake")
            (data / "globalgamemanagers").write_bytes(b"header\x006000.4.12f1\x00tail")
            report = inspect_install(root)
            self.assertEqual(report["scripting_backend_candidate"], "IL2CPP")
            self.assertEqual(report["unity_version_candidate"], "6000.4.12f1")
            self.assertEqual(report["selected_data_folder"], "Data Center_Data")
            self.assertFalse(report["has_written_anything"])
            self.assertNotIn(str(root), str(report))

    def test_detects_new_metadata_108(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "GameAssembly.dll").write_bytes(b"test")
            data = root / "Data Center_Data"
            md_dir = data / "il2cpp_data" / "Metadata"
            md_dir.mkdir(parents=True)
            (md_dir / "global-metadata.dat").write_bytes(
                struct.pack("<II", 0xFAB11BAF, 108) + b"\x00" * 20
            )
            report = inspect_install(root)
            self.assertEqual(report["il2cpp_metadata_version_candidate"], 108)
            self.assertIn("maximum 106", " ".join(report["warnings"]))

    def test_unrecognized_metadata_header(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "GameAssembly.dll").write_bytes(b"test")
            md_dir = root / "Data Center_Data" / "il2cpp_data" / "Metadata"
            md_dir.mkdir(parents=True)
            (md_dir / "global-metadata.dat").write_bytes(b"invalid")
            report = inspect_install(root)
            self.assertIsNone(report["il2cpp_metadata_version_candidate"])
            self.assertIn("could not be recognized", " ".join(report["warnings"]))

    def test_mono_install(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            data = root / "My Game_Data"
            (data / "Managed").mkdir(parents=True)
            (data / "Managed" / "Assembly-CSharp.dll").write_bytes(b"fake")
            report = inspect_install(root)
            self.assertEqual(report["scripting_backend_candidate"], "Mono")
            self.assertIsNone(report["unity_version_candidate"])

    def test_incomplete_game_is_unknown(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "Empty_Data").mkdir()
            report = inspect_install(root)
            self.assertEqual(report["scripting_backend_candidate"], "unknown")
            self.assertTrue(report["warnings"])

    def test_missing_folder_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with self.assertRaises(GameLayoutError):
                inspect_install(root)
            with self.assertRaises(GameLayoutError):
                inspect_install(root / "not-here")

    def test_multiple_folder_selection(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "Alpha_Data").mkdir()
            (root / "Beta_Data").mkdir()
            (root / "Beta.exe").write_bytes(b"fake")
            report = inspect_install(root)
            self.assertEqual(report["selected_data_folder"], "Beta_Data")
            self.assertIn("Multiple Unity", " ".join(report["warnings"]))

if __name__ == "__main__":
    unittest.main()
