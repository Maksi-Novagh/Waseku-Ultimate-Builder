"""Synthetic fixtures only: no user game files or downloaded mod code."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "runtime" / "wmr_mod_security.py"
spec = importlib.util.spec_from_file_location("wmr_mod_security", SOURCE)
analyzer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(analyzer)


class ModSecurityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def test_indicators_are_not_permissions_or_proof(self):
        file = self.root / "example.dll"
        file.write_bytes(b"MZ" + b"\x00" * 50 + b"Process.Start" + b"HttpClient")
        report = analyzer.inspect(file)
        self.assertEqual(report["risk_verdict"], "UNKNOWN_REQUIRES_REVIEW")
        self.assertIsNone(report["safe_to_run"])
        self.assertFalse(report["code_executed"])
        categories = {finding["category"] for finding in report["findings"]}
        self.assertIn("network_access", categories)
        self.assertIn("process_execution", categories)
        self.assertTrue(all(f["confidence"] == "low" for f in report["findings"]))

    def test_no_hits_does_not_mark_safe(self):
        file = self.root / "clean.dll"
        file.write_bytes(b"MZ" + b"\x00" * 50)
        report = analyzer.inspect(file)
        self.assertEqual(report["findings"], [])
        self.assertEqual(report["risk_verdict"], "UNKNOWN_REQUIRES_REVIEW")

    def test_utf16_indicator(self):
        file = self.root / "unicode.dll"
        file.write_bytes(b"MZ" + "Assembly.Load".encode("utf-16le"))
        report = analyzer.inspect(file)
        self.assertIn("dynamic_code", {f["category"] for f in report["findings"]})

    def test_invalid_input_rejected(self):
        file = self.root / "invalid.dll"
        file.write_bytes(b"not a PE")
        with self.assertRaises(ValueError):
            analyzer.inspect(file)

    def test_other_extension_rejected(self):
        file = self.root / "invalid.exe"
        file.write_bytes(b"MZ")
        with self.assertRaises(ValueError):
            analyzer.inspect(file)


if __name__ == "__main__":
    unittest.main()
