"""Execute the WMR bootstrap preflight in real PowerShell, on fake directories.

These regression cases never open Data Center, touch Steam, execute DLLs,
install the Host, or mutate real game saves. They are skipped when pwsh is
not available (e.g. on Linux). Windows CI/local tests exercise the script.
"""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "runtime" / "Test-WmrBootstrap.ps1"
PW = shutil.which("pwsh")


def touch(root: Path, relative: str, data: bytes = b"fixture only") -> None:
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)


def signature(root: Path) -> dict:
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in root.rglob("*")
        if path.is_file()
    }


@unittest.skipUnless(PW, "PowerShell 7 (pwsh) not installed")
class WindowsBootstrapPreflightTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.game = self.root / "Data Center"
        self.game.mkdir()
        touch(self.game, "Data Center.exe", b"synthetic harmless fixture")
        self.workspace = self.root / "WasekuMelonLoaderCompat"

    def run_preflight(self, game=None):
        game = game or self.game
        before = signature(self.root)
        result = subprocess.run(
            [
                PW, "-NoLogo", "-NoProfile", "-NonInteractive",
                "-File", str(SCRIPT),
                "-GameDir", str(game),
                "-Workspace", str(self.workspace),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
            check=False,
        )
        self.assertEqual(
            before, signature(self.root),
            "Read-only preflight unexpectedly modified fixture files",
        )
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            self.fail(
                f"PowerShell did not return JSON ({exc}); "
                f"stdout={result.stdout!r}; stderr={result.stderr!r}"
            )
        return result, payload

    def assert_success(self, result, payload):
        self.assertEqual(
            result.returncode, 0,
            f"Preflight failed: {payload!r}; stderr={result.stderr!r}",
        )
        self.assertNotEqual(payload.get("category"), "ERROR", payload)
        self.assertFalse(payload["game_files_changed"])
        self.assertFalse(payload["data_center_saves_read_or_written"])

    def test_absent_loader_returns_actionable_read_only_state(self):
        result, payload = self.run_preflight()
        self.assert_success(result, payload)
        self.assertEqual(
            payload["category"], "LOADER_ABSENT_BUILD_CANDIDATE_UNCONFIRMED"
        )
        self.assertFalse(payload["game_loader_dll_present"])
        self.assertEqual(payload["loader_state_phase"], "absent")
        self.assertFalse(payload["reversible_loader_ready"])
        self.assertFalse(payload["may_review_reversible_prepare"])
        self.assertFalse(payload["wmr_host_present"])

    def test_host_presence_does_not_assign_reserved_powershell_host(self):
        touch(self.game, "Mods/Wmr.Host/Wmr.Host.dll")
        result, payload = self.run_preflight()
        self.assert_success(result, payload)
        self.assertTrue(payload["wmr_host_present"])
        self.assertFalse(payload["may_review_reversible_prepare"])

    def test_candidate_files_are_detected_but_not_trusted(self):
        for relative in (
            "stage/MelonLoader/net6/MelonLoader.dll",
            "native-candidate/version.dll",
            "native-candidate/waseku-native-manifest.json",
            "stage/MelonLoader/Dependencies/Il2CppAssemblyGenerator/Cpp2IL/Cpp2IL.exe",
        ):
            touch(self.workspace, relative)
        result, payload = self.run_preflight()
        self.assert_success(result, payload)
        self.assertEqual(
            payload["category"], "LOADER_ABSENT_COMPILED_CANDIDATE_PRESENT"
        )
        self.assertTrue(payload["candidate_files_present_unverified"])
        # The real Data Center process may already be running during tests.
        # The smoke preflight intentionally blocks prepare in that case.
        self.assertEqual(
            payload["may_review_reversible_prepare"],
            not payload["game_running"],
        )
        self.assertFalse(payload["reversible_loader_ready"])

    def test_alternate_proxy_dlls_block_prepare_and_report_read_only_hashes(self):
        for name in ("winhttp.dll", "winmm.dll"):
            with self.subTest(proxy=name):
                payload_bytes = ("fake proxy fixture: " + name).encode("utf-8")
                touch(self.game, name, payload_bytes)
                result, payload = self.run_preflight()
                self.assert_success(result, payload)
                self.assertEqual(
                    payload["category"], "ALTERNATE_PROXY_PRESENT_REQUIRES_REVIEW"
                )
                self.assertTrue(payload["alternate_proxy_conflict"])
                self.assertEqual(payload["conflicting_proxy_names"], [name])
                self.assertFalse(payload["may_review_reversible_prepare"])
                details = payload["conflicting_proxy_files"]
                self.assertEqual(len(details), 1)
                self.assertEqual(details[0]["name"], name)
                self.assertEqual(details[0]["bytes"], len(payload_bytes))
                self.assertEqual(
                    details[0]["sha256"], hashlib.sha256(payload_bytes).hexdigest()
                )
                self.assertTrue(details[0]["signature_status"])
                self.assertEqual(details[0]["inspection"], "READ_ONLY_HASH_OK")
                (self.game / name).unlink()

    def test_existing_loader_backup_blocks_prepare_even_when_candidate_exists(self):
        touch(
            self.game, ".waseku-live-loader-backup/state.json",
            json.dumps(
                {
                    "schema": 1,
                    "phase": "preparing",
                    "original_names": ["Mods", "UserData"],
                }
            ).encode(),
        )
        result, payload = self.run_preflight()
        self.assert_success(result, payload)
        self.assertEqual(
            payload["category"],
            "INCOMPLETE_OR_CONFLICTING_LOADER_SESSION_REVIEW_MANUALLY",
        )
        self.assertEqual(payload["loader_state_phase"], "preparing")
        self.assertFalse(payload["may_review_reversible_prepare"])

    def test_reversible_loader_presence_is_reported_without_execution(self):
        for relative in (
            "MelonLoader/net6/MelonLoader.dll",
            "MelonLoader/net6/Il2CppInterop.Runtime.dll",
            "MelonLoader/Il2CppAssemblies/Il2Cppmscorlib.dll",
            "MelonLoader/Il2CppAssemblies/UnityEngine.CoreModule.dll",
            "MelonLoader/Il2CppAssemblies/UnityEngine.IMGUIModule.dll",
            "version.dll",
        ):
            touch(self.game, relative)
        touch(
            self.game, ".waseku-live-loader-backup/state.json",
            json.dumps(
                {"schema": 1, "phase": "installed", "original_names": []}
            ).encode(),
        )
        result, payload = self.run_preflight()
        self.assert_success(result, payload)
        self.assertEqual(payload["category"], "REVERSIBLE_LOADER_PRESENT")
        self.assertTrue(payload["reversible_loader_ready"])
        self.assertEqual(payload["loader_state_phase"], "installed")
        # This is only presence, not SHA/provenance or a runtime smoke test.
        self.assertFalse(payload["wmr_host_present"])

    def test_invalid_game_reports_safe_failure_phase(self):
        result, payload = self.run_preflight(self.root / "missing")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(payload["category"], "ERROR")
        self.assertEqual(payload["error_phase"], "RESOLVE_GAME")
        self.assertTrue(payload["exception_type"])
        self.assertGreaterEqual(payload["script_line"], 1)
        self.assertNotIn(str(self.root), json.dumps(payload))
        self.assertFalse(payload["game_files_changed"])


if __name__ == "__main__":
    unittest.main()
