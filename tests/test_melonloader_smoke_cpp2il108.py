"""Synthetic tests for actual-game Cpp2IL v108 parse smoke; never run game."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "compat" / "melonloader" / "smoke_cpp2il108.py"
spec = importlib.util.spec_from_file_location("waseku_smoke_cpp2il108", SCRIPT)
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)


def fake_environment(directory: Path):
    workspace = directory / "WasekuMelonLoaderCompat"
    cpp = workspace / smoke.CPP_REL
    cpp.parent.mkdir(parents=True)
    cpp.write_bytes(b"synthetic executable not meant for launch")
    manifest = workspace / smoke.MANIFEST_REL
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(json.dumps({
        **smoke.SOURCE_PINS, "UnityExpected": smoke.UNITY_VERSION,
        "MetadataExpected": smoke.META_VERSION,
        "DSInteropFixDependency": False, "GameFilesModified": False,
        "GameSavesWritten": False,
    }), encoding="utf-8")
    game = directory / "Data Center"
    game.mkdir()
    (game / "Data Center.exe").write_bytes(b"DO NOT RUN")
    (game / "GameAssembly.dll").write_bytes(b"GameAssembly synthetic bytes")
    data = game / "Data Center_Data"
    meta = data / "il2cpp_data/Metadata/global-metadata.dat"
    meta.parent.mkdir(parents=True)
    meta.write_bytes(struct.pack("<II", smoke.META_MAGIC, smoke.META_VERSION) + b"synthetic")
    (data / "globalgamemanagers").write_bytes(b"\0" * 256 + b"6000.6.10f1" + b"\0" * 256)
    return workspace, cpp, game, meta


class RealMetadataSmokeTests(unittest.TestCase):
    def test_pinned_game_metadata_108_and_unity_version_are_only_read(self):
        with tempfile.TemporaryDirectory() as d:
            workspace, cpp, game, meta = fake_environment(Path(d))
            before = {p.relative_to(game).as_posix(): p.read_bytes()
                      for p in game.rglob("*") if p.is_file()}
            binary, metadata, exe = smoke.select_game_inputs(game)
            self.assertEqual(exe, "Data Center.exe")
            self.assertEqual(metadata, meta)
            self.assertEqual(binary.name, "GameAssembly.dll")
            self.assertEqual(before, {p.relative_to(game).as_posix(): p.read_bytes()
                                     for p in game.rglob("*") if p.is_file()})

    def test_refuses_wrong_metadata_version(self):
        with tempfile.TemporaryDirectory() as d:
            workspace, cpp, game, meta = fake_environment(Path(d))
            meta.write_bytes(struct.pack("<II", smoke.META_MAGIC, 106))
            with self.assertRaisesRegex(smoke.SmokeRefusal,
                                        "GAME_METADATA_IS_NOT_VERSION_108"):
                smoke.select_game_inputs(game)

    def test_refuses_unrecognized_unity_version_or_other_game(self):
        with tempfile.TemporaryDirectory() as d:
            workspace, cpp, game, meta = fake_environment(Path(d))
            manager = game / "Data Center_Data/globalgamemanagers"
            manager.write_bytes(b"6000.5.0f1")
            with self.assertRaisesRegex(smoke.SmokeRefusal,
                                        "GAME_UNITY_VERSION_MISMATCH"):
                smoke.select_game_inputs(game)
            manager.write_bytes(b"6000.6.10f1")
            (game / "Data Center.exe").rename(game / "Unrelated Game.exe")
            with self.assertRaises(smoke.SmokeRefusal):
                smoke.select_game_inputs(game)

    def test_checks_local_cpp_executable_hash_and_source_pins(self):
        with tempfile.TemporaryDirectory() as d:
            workspace, cpp, game, meta = fake_environment(Path(d))
            hash_expected = hashlib.sha256(cpp.read_bytes()).hexdigest()
            self.assertEqual(smoke.verify_candidate(workspace, hash_expected), cpp)
            with self.assertRaisesRegex(smoke.SmokeRefusal, "CPP2IL_SHA256_MISMATCH"):
                smoke.verify_candidate(workspace, "0" * 64)
            data = json.loads((workspace / smoke.MANIFEST_REL).read_text())
            data["Cpp2ILSource"] = "0" * 40
            (workspace / smoke.MANIFEST_REL).write_text(json.dumps(data))
            with self.assertRaisesRegex(smoke.SmokeRefusal,
                                        "PINNED_BUILD_SOURCE_MISMATCH"):
                smoke.verify_candidate(workspace, hash_expected)

    def test_command_has_only_forced_read_paths_and_no_output_format(self):
        base = Path("C:/dummy")
        command = smoke.make_cpp_args(
            base / "Cpp2IL.exe", base / "GameAssembly.dll",
            base / "global-metadata.dat", base / "isolated"
        )
        self.assertIn("--low-memory-mode", command)
        self.assertTrue(any(x.startswith("--force-binary-path=") for x in command))
        self.assertTrue(any(x.startswith("--force-metadata-path=") for x in command))
        self.assertTrue(any(x.startswith("--force-unity-version=") for x in command))
        self.assertTrue(any(x.startswith("--output-to=") for x in command))
        self.assertFalse(any("--output-as" in x or "--game-path" in x
                             or "--use-processor" in x for x in command))

    def test_results_require_success_exit_and_finished_without_output(self):
        text = b"No output format requested, so not outputting anything.\nDone. Total execution time: 12ms"
        self.assertEqual(smoke.categorize(text, 0),
                         (True, "CPP2IL_108_INITIALIZED_WITHOUT_OUTPUT"))
        self.assertFalse(smoke.categorize(text, 1)[0])
        self.assertFalse(smoke.categorize(b"Done. Total execution time: 12ms", 0)[0])
        self.assertEqual(smoke.categorize(b"Unsupported metadata version found!", -1)[1],
                         "UNSUPPORTED_METADATA_VERSION")

    def test_fake_child_success_still_never_claims_game_launched(self):
        with tempfile.TemporaryDirectory() as d:
            workspace, cpp, game, meta = fake_environment(Path(d))
            output = (b"INFO: lib initialized.\n"
                      b"No output format requested, so not outputting anything.\n"
                      b"Done. Total execution time: 12ms\n")
            fake = subprocess.CompletedProcess(args=[], returncode=0, stdout=output)
            with patch.object(smoke, "verify_candidate", return_value=cpp), \
                 patch.object(smoke, "game_running", return_value=False), \
                 patch.object(smoke.subprocess, "run", return_value=fake) as run:
                result = smoke.run_smoke(workspace, game)
            self.assertEqual(result["result"], "PASS")
            self.assertTrue(result["cpp2il_initialized_real_metadata_108"])
            self.assertFalse(result["game_executable_launched"])
            self.assertFalse(result["runtime_loader_game_startup_verified"])
            self.assertFalse(result["installation_approved"])
            self.assertTrue(result["scratch_output_directory_empty"])
            self.assertEqual(result["go_no_go_for_game_install"], "NO_GO")
            arguments = run.call_args.args[0]
            self.assertTrue(any("--force-metadata-path=" in x for x in arguments))
            self.assertNotIn("--output-as", " ".join(arguments))

    def test_fake_child_timeout_is_bounded_and_no_raw_paths_leak(self):
        with tempfile.TemporaryDirectory() as d:
            workspace, cpp, game, meta = fake_environment(Path(d))
            with patch.object(smoke, "verify_candidate", return_value=cpp), \
                 patch.object(smoke, "game_running", return_value=False), \
                 patch.object(smoke.subprocess, "run",
                              side_effect=subprocess.TimeoutExpired("private", 15)):
                output = smoke.run_smoke(workspace, game)
            self.assertEqual(output["result"], "FAIL")
            self.assertEqual(output["safe_result_category"], "CPP2IL_TEST_TIMED_OUT_AND_STOPPED")
            self.assertNotIn(str(game), json.dumps(output))
            self.assertFalse(output["cpp2il_initialized_real_metadata_108"])

    def test_refuses_overlapping_game_and_workspace(self):
        with tempfile.TemporaryDirectory() as d:
            workspace, cpp, game, meta = fake_environment(Path(d))
            output = smoke.run_smoke(workspace, workspace)
            self.assertEqual(output["result"], "NOT_RUN")
            self.assertEqual(output["safe_result_category"], "GAME_AND_WORKSPACE_OVERLAP")
            self.assertFalse(output["save_files_accessed"])


if __name__ == "__main__":
    unittest.main()
