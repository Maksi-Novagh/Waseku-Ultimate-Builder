"""Synthetic tests: no game files, installation, or runtime launches."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "compat/melonloader/verify_smoke_report.py"
spec = importlib.util.spec_from_file_location("verify_smoke_report", SCRIPT)
verifier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verifier)


def valid():
    result = {
        "test_kind": "REAL_GAME_CPP2IL_METADATA108_NO_OUTPUT",
        "result": "PASS",
        "safe_result_category": "CPP2IL_108_INITIALIZED_WITHOUT_OUTPUT",
        "go_no_go_for_game_install": "NO_GO",
    }
    result.update({k: True for k in verifier.REQUIRED_TRUE})
    result.update({k: False for k in verifier.REQUIRED_FALSE})
    return result


class SmokeReportVerificationTests(unittest.TestCase):
    def test_accepts_complete_genuine_shape_without_approving_install(self):
        verdict = verifier.verify_report(valid())
        self.assertEqual(verdict["result"], "PASS")
        self.assertTrue(verdict["metadata108_parse_evidence_accepted"])
        self.assertFalse(verdict["game_installation_approved"])
        self.assertFalse(verdict["runtime_loader_startup_verified"])

    def test_fails_closed_for_missing_or_wrong_flags(self):
        for key in (*verifier.REQUIRED_TRUE, *verifier.REQUIRED_FALSE):
            with self.subTest(key=key):
                report = valid()
                del report[key]
                self.assertEqual(verifier.verify_report(report)["result"], "FAIL")

    def test_cannot_override_no_go_or_claim_runtime_success(self):
        for key, value in (
            ("go_no_go_for_game_install", "GO"),
            ("installation_approved", True),
            ("runtime_loader_game_startup_verified", True),
            ("game_executable_launched", True),
        ):
            with self.subTest(key=key):
                report = valid()
                report[key] = value
                self.assertEqual(verifier.verify_report(report)["result"], "FAIL")

    def test_never_echoes_unknown_private_fields(self):
        report = valid()
        report["private_path"] = "C:/Users/Example/private/save.save"
        verdict = verifier.verify_report(report)
        self.assertEqual(verdict["result"], "PASS")
        self.assertNotIn("Example", json.dumps(verdict))
        self.assertNotIn("private_path", json.dumps(verdict))

    def test_bad_json_and_oversized_file_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "report.json"
            p.write_text("{ broken", encoding="utf-8")
            self.assertEqual(verifier.verify_file(p)["result"], "FAIL")
            p.write_bytes(b" " * (verifier.MAX_REPORT_BYTES + 1))
            self.assertEqual(verifier.verify_file(p)["result"], "FAIL")

    def test_symlink_refused(self):
        with tempfile.TemporaryDirectory() as d:
            target = Path(d) / "target.json"
            target.write_text(json.dumps(valid()), encoding="utf-8")
            link = Path(d) / "link.json"
            try:
                link.symlink_to(target)
            except (OSError, NotImplementedError):
                self.skipTest("symlinks unavailable")
            self.assertEqual(verifier.verify_file(link)["result"], "FAIL")


if __name__ == "__main__":
    unittest.main()
