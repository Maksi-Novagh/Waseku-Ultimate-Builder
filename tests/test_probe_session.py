"""Synthetic tests for the first in-game read-only rack atlas probe.

They run without Unity, Steam, .NET or a real game installation.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "mod/WasekuAtlasProbe/probe_session.py"
spec = importlib.util.spec_from_file_location("waseku_probe_session", SCRIPT)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def game_fixture(root: Path) -> tuple[Path, Path]:
    game = root / "Data Center"
    game.mkdir()
    (game / "Data Center.exe").write_bytes(b"synthetic PE")
    backup = game / probe.BACKUP
    backup.mkdir()
    (backup / "state.json").write_text(json.dumps({"schema": 1, "phase": "installed"}))
    (game / "Mods").mkdir()
    (game / "Mods/WasekuAtlasProbe.dll").write_bytes(b"synthetic")
    out = game / "UserData/WasekuAtlasProbe"
    out.mkdir(parents=True)
    return game, out


def capture_fixture(directory: Path) -> None:
    records = [
        {"scene": "FirstFloor", "name": "RackMountPoint", "y": 1, "x": 2, "z": 3,
         "reason": "name_or_path", "native_components": ["Game.RackPad"]},
        {"scene": "SecondFloor", "name": "Floor", "y": 6, "x": 4, "z": 5,
         "reason": "native_component", "native_components": ["Game.FloorSlot"]},
    ]
    summary = {
        "format": probe.MARKER, "version": 1, "sequence": 1,
        "loaded_scenes": 2, "objects_visited": 1234,
        "skipped_objects": 0, "candidates": len(records),
        "queue_exhausted": True,
    }
    (directory / "summary.json").write_text(json.dumps(summary))
    (directory / "capture.jsonl").write_text(
        "".join(json.dumps(item) + "\n" for item in records))


class ProbeSessionTests(unittest.TestCase):
    def test_request_only_creates_one_file_in_temporary_userdata(self):
        with tempfile.TemporaryDirectory() as d:
            game, directory = game_fixture(Path(d))
            self.assertEqual(probe.validate_session(game), directory)
            self.assertEqual(probe.request(directory)["category"], "SCAN_REQUESTED")
            self.assertEqual((directory / "scan.request").read_text(), "SCAN_V1\n")
            self.assertEqual(probe.request(directory)["category"], "SCAN_ALREADY_REQUESTED")
            self.assertFalse((game / "Mods/WasekuAtlasProbe.dll").stat().st_size == 0)

    def test_synthetic_scene_capture_report(self):
        with tempfile.TemporaryDirectory() as d:
            _, directory = game_fixture(Path(d))
            capture_fixture(directory)
            result = probe.report(directory)
            self.assertEqual(result["candidate_objects"], 2)
            self.assertEqual(result["objects_visited"], 1234)
            self.assertEqual(result["candidate_y_clusters_rounded"], {"1": 1, "6": 1})
            self.assertTrue(result["ranked_candidate_preview"])
            self.assertEqual(result["source"], "LOCAL_GAME_SCENE_READ_ONLY")
            self.assertNotIn("unity_instance_id", result["ranked_candidate_preview"][0])

    def test_report_not_fabricated_while_pending(self):
        with tempfile.TemporaryDirectory() as d:
            _, directory = game_fixture(Path(d))
            probe.request(directory)
            status = probe.report(directory)
            self.assertEqual(status["category"], "SCAN_PENDING_OR_NOT_REQUESTED")
            self.assertTrue(status["request_pending"])

    def test_bad_metadata_summary_fail_closed(self):
        with tempfile.TemporaryDirectory() as d:
            _, directory = game_fixture(Path(d))
            capture_fixture(directory)
            (directory / "summary.json").write_text('{"format":"WRONG","version":1}')
            with self.assertRaises(probe.ProbeError):
                probe.load_capture(directory)

    def test_mismatched_counts_and_malformed_jsonl_refused(self):
        with tempfile.TemporaryDirectory() as d:
            _, directory = game_fixture(Path(d))
            capture_fixture(directory)
            (directory / "capture.jsonl").write_text("{}\n")
            with self.assertRaisesRegex(probe.ProbeError, "CAPTURE_COUNT_MISMATCH"):
                probe.load_capture(directory)
            (directory / "capture.jsonl").write_text("not-json\n")
            with self.assertRaisesRegex(probe.ProbeError, "INVALID_PROBE_CAPTURE"):
                probe.load_capture(directory)

    def test_unprotected_session_cannot_issue_request(self):
        with tempfile.TemporaryDirectory() as d:
            game, directory = game_fixture(Path(d))
            (game / probe.BACKUP / "state.json").unlink()
            with self.assertRaises(probe.ProbeError):
                probe.validate_session(game)

    def test_redact_personal_path_and_identifier_in_candidates(self):
        text = r"C:\Users\private\abc user@example.com 12345678901234567"
        sanitized = probe.redact(text)
        for word in ("private", "user@example.com", "12345678901234567"):
            self.assertNotIn(word, sanitized)

    def test_private_export_requires_explicit_outside_game_destination(self):
        with tempfile.TemporaryDirectory() as d:
            game, directory = game_fixture(Path(d))
            capture_fixture(directory)
            with self.assertRaisesRegex(probe.ProbeError, "INSIDE_GAME"):
                probe.export(directory, game / "UserData" / "new", game)
            destination = Path(d) / "personal_copy"
            result = probe.export(directory, destination, game)
            self.assertEqual(result["rows"], 2)
            self.assertTrue((destination / "capture.jsonl").exists())
            with self.assertRaisesRegex(probe.ProbeError, "ALREADY_EXIST"):
                probe.export(directory, destination, game)

    def test_csharp_only_scans_and_never_mutates_game_objects(self):
        source = (ROOT / "mod/WasekuAtlasProbe/Probe.cs").read_text(encoding="utf-8")
        self.assertIn("GetRootGameObjects", source)
        self.assertIn("GetComponents<Component>", source)
        self.assertIn("il2cpp_object_get_class", source)
        self.assertIn("MaxObjects = 6500", source)
        self.assertIn("MaxCandidates = 400", source)
        self.assertIn("scan.request", source)
        self.assertIn("GetInstanceID()", source)
        self.assertIn("not persistent rack", source.lower())
        for unsafe in (".AddComponent(", ".SetParent(", ".SetPosition(",
                       ".SetActive(", "GameObject.Instantiate(", "BinaryFormatter",
                       "File.Delete(\".save", ".PlaceRack(", "PatchAll("):
            self.assertNotIn(unsafe, source)

    def test_disable_nullable_metadata_with_generated_unity_refs(self):
        project = (ROOT / "mod/WasekuAtlasProbe/WasekuAtlasProbe.csproj").read_text(encoding="utf-8")
        source = (ROOT / "mod/WasekuAtlasProbe/Probe.cs").read_text(encoding="utf-8")
        self.assertIn("<Nullable>disable</Nullable>", project)
        self.assertNotIn("<Nullable>enable</Nullable>", project)
        self.assertIn("private static string Safe(string value)", source)
        self.assertNotIn("string? value", source)

    def test_compiler_can_resolve_il2cpp_base_class_and_component_pointer(self):
        project = (ROOT / "mod/WasekuAtlasProbe/WasekuAtlasProbe.csproj").read_text(encoding="utf-8")
        script = (ROOT / "mod/WasekuAtlasProbe/Build-Probe.ps1").read_text(encoding="utf-8")
        source = (ROOT / "mod/WasekuAtlasProbe/Probe.cs").read_text(encoding="utf-8")
        self.assertIn('<Reference Include="Il2Cppmscorlib">', project)
        self.assertIn(r'$(InteropDir)\Il2Cppmscorlib.dll', project)
        self.assertIn('MelonLoader/Il2CppAssemblies/Il2Cppmscorlib.dll', script)
        self.assertIn('@($exe, $melon, $interop, $corlib, $unity, $project)', script)
        self.assertIn('IL2CPP.Il2CppObjectBaseToPtr(component)', source)
        self.assertNotIn('component.Pointer', source)

    def test_build_only_uses_local_generated_game_references(self):
        project = (ROOT / "mod/WasekuAtlasProbe/WasekuAtlasProbe.csproj").read_text()
        script = (ROOT / "mod/WasekuAtlasProbe/Build-Probe.ps1").read_text()
        self.assertIn("net6.0", project)
        self.assertIn(r"$(GameDir)\MelonLoader\Il2CppAssemblies", project)
        self.assertIn("No" if False else "Install", script)
        self.assertIn(".waseku-live-loader-backup", script)
        self.assertIn("dotnet build", script)
        self.assertNotIn("dotnet publish", script)


if __name__ == "__main__":
    unittest.main()
