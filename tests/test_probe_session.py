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

    def test_v2_full_rack_mount_census_and_multi_floor_preview(self):
        with tempfile.TemporaryDirectory() as d:
            _, directory = game_fixture(Path(d))
            rows = [
                {"scene": "BaseScene", "kind": "rack_mount", "name": "RackMount",
                 "native_components": ["RackMount"], "x": index, "y": y, "z": 0,
                 "reason": "native_RackMount"}
                for index, y in enumerate([1, 1, 1, 6, 6, 6])
            ]
            rows += [{"scene": "BaseScene", "kind": "other", "name": "Server",
                      "native_components": [], "x": 0, "y": 2, "z": 0}]
            (directory / "capture.jsonl").write_text(
                "".join(json.dumps(item) + "\n" for item in rows), encoding="utf-8")
            (directory / "summary.json").write_text(json.dumps({
                "format": probe.MARKER_V2, "version": 2,
                "sequence": 2, "loaded_scenes": 1, "objects_visited": 20000,
                "skipped_objects": 0, "candidates": len(rows),
                "rack_mounts_seen": 6, "native_rack_mounts_seen": 6,
                "rack_mounts_captured": 6, "rack_mounts_dropped": 0,
                "other_candidates_captured": 1, "other_candidates_dropped": 0,
                "rack_mount_field_schema": [
                    {"name": "UID", "type": "System.Int32"},
                    {"name": "isOccupied", "type": "System.Boolean"}],
                "queue_exhausted": True, "complete_rack_mount_census": True,
                "pending_nodes_at_finish": 0,
                "children_skipped_per_node_limit": 0,
                "nodes_skipped_queue_limit": 0,
                "children_skipped_depth_limit": 0,
            }), encoding="utf-8")
            result = probe.report(directory)
            self.assertEqual(result["capture_format"], probe.MARKER_V2)
            self.assertEqual(result["candidate_objects"], 7)
            self.assertEqual(result["rack_mounts_captured"], 6)
            self.assertEqual(result["rack_mounts_detected"], 6)
            self.assertTrue(result["complete_rack_mount_census"])
            self.assertEqual(result["rack_mount_y_clusters_rounded"], {"1": 3, "6": 3})
            self.assertEqual(len(result["rack_mount_native_field_schema"]), 2)
            y = [row["y"] for row in result["ranked_candidate_preview"][:4]]
            self.assertEqual(y, [1.0, 6.0, 1.0, 6.0])
            self.assertFalse(result["truncated_by_object_cap"])

    def test_active_scan_cannot_enqueue_a_second_request_or_show_stale_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            _, directory = game_fixture(Path(d))
            capture_fixture(directory)
            (directory / "scan.inprogress").write_text("SCANNING_V2")
            self.assertEqual(probe.request(directory)["category"], "SCAN_IN_PROGRESS")
            self.assertEqual(probe.report(directory)["category"], "SCAN_IN_PROGRESS")
            self.assertFalse((directory / "scan.request").exists())

    def test_new_request_does_not_show_old_capture_as_new(self):
        with tempfile.TemporaryDirectory() as d:
            _, directory = game_fixture(Path(d))
            capture_fixture(directory)
            probe.request(directory)
            result = probe.report(directory)
            self.assertEqual(result["category"], "SCAN_REQUEST_QUEUED")
            self.assertTrue(result["request_pending"])

    def test_v2_bad_mount_counts_and_kinds_refused(self):
        with tempfile.TemporaryDirectory() as d:
            _, directory = game_fixture(Path(d))
            rows = [{"kind": "rack_mount", "name": "RackMount", "y": 1}]
            (directory / "capture.jsonl").write_text(
                json.dumps(rows[0]) + "\n", encoding="utf-8")
            summary = {
                "format": probe.MARKER_V2, "version": 2, "candidates": 1,
                "rack_mounts_seen": 1, "rack_mounts_captured": 1,
                "other_candidates_captured": 0,
            }
            (directory / "summary.json").write_text(json.dumps(summary))
            self.assertEqual(probe.load_capture(directory)[1], rows)
            summary["rack_mounts_captured"] = 0
            (directory / "summary.json").write_text(json.dumps(summary))
            with self.assertRaisesRegex(probe.ProbeError, "V2_RACK_MOUNT_COUNTS_INCONSISTENT"):
                probe.load_capture(directory)
            summary["rack_mounts_captured"] = 1
            (directory / "summary.json").write_text(json.dumps(summary))
            (directory / "capture.jsonl").write_text(
                json.dumps({"kind": "undefined", "name": "RackMount"}) + "\n")
            with self.assertRaisesRegex(probe.ProbeError, "INVALID_V2_CANDIDATE_KIND"):
                probe.load_capture(directory)

    def test_instantiaterack_parameter_metadata_is_reported_without_invocation(self):
        with tempfile.TemporaryDirectory() as d:
            _, directory = game_fixture(Path(d))
            rows = [{"scene": "BaseScene", "kind": "rack_mount",
                     "name": "RackMount (1)", "native_components": ["RackMount"],
                     "x": 1, "y": 1, "z": 2}]
            (directory / "capture.jsonl").write_text(
                json.dumps(rows[0]) + "\n", encoding="utf-8")
            (directory / "summary.json").write_text(json.dumps({
                "format": probe.MARKER_V2, "version": 2, "candidates": 1,
                "rack_mounts_seen": 1, "rack_mounts_captured": 1,
                "other_candidates_captured": 0, "queue_exhausted": True,
                "instantiate_rack_parameter_type": "InteractObjectData",
                "instantiate_rack_parameter_field_schema": [
                    {"name": "exampleId", "type": "System.Int32"}
                ]
            }), encoding="utf-8")
            report = probe.report(directory)
            self.assertEqual(report["instantiate_rack_parameter_type"], "InteractObjectData")
            self.assertEqual(report["instantiate_rack_parameter_field_schema"], [
                {"name": "exampleId", "type": "System.Int32"}])
            src = (ROOT / "mod/WasekuAtlasProbe/Probe.cs").read_text(encoding="utf-8")
            self.assertIn('methodName == "InstantiateRack"', src)
            self.assertIn("il2cpp_class_from_il2cpp_type(parameterType)", src)
            self.assertIn("il2cpp_class_get_fields(klass, ref iter)", src)
            self.assertNotIn("il2cpp_field_get_value(", src)
            self.assertNotIn("il2cpp_runtime_invoke(", src)

    def test_regression_unity_suffixed_rack_names_survive_scenery_quota(self):
        # Actual Data Center objects are named "RackMount (1)", not "RackMount(1)".
        # Prior v0.3 checked the latter and then stopped inspecting relevant
        # component types after 160 non-rack rows. That masked 416 per floor.
        source = (ROOT / "mod/WasekuAtlasProbe/Probe.cs").read_text(encoding="utf-8")
        self.assertIn('name.StartsWith("RackMount (", StringComparison.OrdinalIgnoreCase)', source)
        self.assertIn('name.StartsWith("RackMount(", StringComparison.OrdinalIgnoreCase)', source)
        start = source.index("if (nameLooksLikeMount || _seen <= 1000 ||")
        end = source.index("componentTypes = GetNativeComponentNames(obj);", start)
        self.assertIn("(candidateByName && _candidates.Count < MaxOtherCandidates)",
                      source[start:end])
        self.assertNotIn("nameLooksLikeMount && _candidates.Count", source[start:end])
        self.assertIn("suffixed_rack_mount_names_native_confirmed", source)
        self.assertIn("named_rack_mounts_without_native_component", source)

    def test_report_exposes_suffixed_name_and_coverage_diagnostics(self):
        with tempfile.TemporaryDirectory() as d:
            _, directory = game_fixture(Path(d))
            rows = [
                {"scene": "BaseScene", "kind": "rack_mount", "name": "RackMount (1)",
                 "native_components": ["RackMount"], "x": 1, "y": 1, "z": 2}
            ]
            (directory / "capture.jsonl").write_text(
                json.dumps(rows[0]) + "\n", encoding="utf-8")
            (directory / "summary.json").write_text(json.dumps({
                "format": probe.MARKER_V2, "version": 2, "sequence": 7,
                "candidates": 1, "rack_mounts_seen": 1,
                "rack_mounts_captured": 1, "native_rack_mounts_seen": 1,
                "other_candidates_captured": 0, "queue_exhausted": True,
                "complete_rack_mount_census": True,
                "suffixed_rack_mount_names_seen": 1,
                "suffixed_rack_mount_names_native_confirmed": 1,
                "named_rack_mounts_without_native_component": 0,
            }), encoding="utf-8")
            report = probe.report(directory)
            self.assertEqual(report["suffixed_rack_mount_names_seen"], 1)
            self.assertEqual(report["suffixed_rack_mount_names_native_confirmed"], 1)
            self.assertEqual(report["named_rack_mounts_without_native_component"], 0)
            self.assertTrue(report["loaded_scene_traversal_complete"])
            self.assertIn("cannot prove a global class census",
                          report["rack_detection_scope_note"].lower())

    def test_new_census_limits_and_metadata_only_field_discovery(self):
        source = (ROOT / "mod/WasekuAtlasProbe/Probe.cs").read_text(encoding="utf-8")
        self.assertIn("MaxRackMounts = 2200", source)
        self.assertIn("MaxOtherCandidates = 160", source)
        self.assertIn("MaxObjects = 150000", source)
        self.assertIn("MaxChildrenPerNode = 2048", source)
        self.assertIn("WASEKU_ATLAS_PROBE_V2", source)
        self.assertIn("kind = isMount ? \"rack_mount\" : \"other\"", source)
        self.assertIn("il2cpp_class_get_fields(klass, ref iter)", source)
        self.assertIn("il2cpp_field_get_name_", source)
        self.assertIn("il2cpp_type_get_name_", source)
        self.assertIn("il2cpp_class_get_methods(klass, ref methodIter)", source)
        self.assertIn("il2cpp_method_get_name_", source)
        self.assertNotIn("il2cpp_field_get_value(", source)
        self.assertIn("complete_rack_mount_census", source)
        self.assertIn("scan.inprogress", source)

    def test_v03_csv_atlas_and_method_discovery_schema(self):
        with tempfile.TemporaryDirectory() as d:
            game, directory = game_fixture(Path(d))
            rows = [
                {"scene": "BaseScene", "kind": "rack_mount", "name": "RackMount",
                 "native_components": ["RackMount"], "x": x, "y": y, "z": z,
                 "reason": "native_RackMount"}
                for x, y, z in ((3.2, 1, -8), (3.2, 6, -8), (4.0, 6, -8))
            ]
            (directory / "capture.jsonl").write_text(
                "".join(json.dumps(item) + "\n" for item in rows), encoding="utf-8")
            (directory / "summary.json").write_text(json.dumps({
                "format": probe.MARKER_V2, "version": 2, "sequence": 3,
                "candidates": 3, "rack_mounts_seen": 3,
                "rack_mounts_captured": 3, "other_candidates_captured": 0,
                "rack_mounts_dropped": 0, "queue_exhausted": True,
                "complete_rack_mount_census": True,
                "pending_nodes_at_finish": 0,
                "rack_mount_field_schema": [{"name": "rackTemplateId", "type": "System.String"}],
                "rack_mount_method_schema": [
                    {"name": "InstantiateRack", "returns": "System.Void",
                     "parameters": ["System.String"]},
                    {"name": ".ctor", "returns": "System.Void", "parameters": []}
                ],
            }), encoding="utf-8")
            view = probe.report(directory)
            self.assertEqual(view["rack_mount_method_count_sampled"], 2)
            self.assertEqual(view["rack_mount_relevant_method_schema"][0]["name"], "InstantiateRack")
            self.assertEqual(len(view["rack_mount_relevant_method_schema"]), 1)

            dst = Path(d) / "atlas"
            result = probe.atlas(directory, dst, game)
            self.assertEqual(result["mounts_in_atlas"], 3)
            self.assertEqual(result["floors_by_rounded_y"], {"1": 1, "6": 2})
            self.assertFalse(result["coordinate_keys_are_game_uids"])
            self.assertEqual(result["ambiguous_coordinate_rows"], 0)
            self.assertFalse(result["scan_incomplete"])
            import csv
            with (dst / "rack_mount_atlas.csv").open(newline="", encoding="utf-8") as file:
                inventory = list(csv.DictReader(file))
            self.assertEqual(len(inventory), 3)
            self.assertTrue(all(row["coordinate_preview_key"].startswith("coord-") for row in inventory))
            self.assertTrue(all(row["native_component_verified"] == "true" for row in inventory))
            self.assertTrue((dst / "atlas_summary.json").is_file())
            with self.assertRaisesRegex(probe.ProbeError, "ALREADY_EXISTS"):
                probe.atlas(directory, dst, game)

    def test_atlas_duplicate_coordinates_and_invalid_coordinate_handling(self):
        with tempfile.TemporaryDirectory() as d:
            game, directory = game_fixture(Path(d))
            rows = [
                {"scene": "BaseScene", "kind": "rack_mount", "name": "RackMount",
                 "native_components": ["RackMount"], "x": 1, "y": 1, "z": 2},
                {"scene": "BaseScene", "kind": "rack_mount", "name": "RackMount",
                 "native_components": ["RackMount"], "x": 1, "y": 1, "z": 2},
            ]
            (directory / "capture.jsonl").write_text(
                "".join(json.dumps(item) + "\n" for item in rows), encoding="utf-8")
            (directory / "summary.json").write_text(json.dumps({
                "format": probe.MARKER_V2, "version": 2, "sequence": 4,
                "candidates": 2, "rack_mounts_seen": 2,
                "rack_mounts_captured": 2, "other_candidates_captured": 0,
                "rack_mounts_dropped": 0, "queue_exhausted": False,
                "complete_rack_mount_census": False, "pending_nodes_at_finish": 20,
            }), encoding="utf-8")
            result = probe.atlas(directory, Path(d) / "partial", game)
            self.assertEqual(result["ambiguous_coordinate_rows"], 2)
            self.assertTrue(result["scan_incomplete"])
            self.assertEqual(result["pending_nodes_at_finish"], 20)
            rows[1]["x"] = "not-a-number"
            (directory / "capture.jsonl").write_text(
                "".join(json.dumps(item) + "\n" for item in rows), encoding="utf-8")
            with self.assertRaisesRegex(probe.ProbeError, "ATLAS_INVALID_COORDINATE"):
                probe.atlas(directory, Path(d) / "invalid", game)

    def test_atlas_rejects_pending_scan_and_spreadsheet_formula_scene(self):
        with tempfile.TemporaryDirectory() as d:
            game, directory = game_fixture(Path(d))
            rows = [{"scene": "=HYPERLINK()", "kind": "rack_mount",
                     "name": "RackMount", "native_components": ["RackMount"],
                     "x": 1, "y": 1, "z": 2}]
            (directory / "capture.jsonl").write_text(
                json.dumps(rows[0]) + "\n", encoding="utf-8")
            (directory / "summary.json").write_text(json.dumps({
                "format": probe.MARKER_V2, "version": 2, "candidates": 1,
                "rack_mounts_seen": 1, "rack_mounts_captured": 1,
                "other_candidates_captured": 0, "queue_exhausted": True,
                "complete_rack_mount_census": True
            }), encoding="utf-8")
            (directory / "scan.inprogress").write_text("SCANNING_V2")
            with self.assertRaisesRegex(probe.ProbeError, "ATLAS_SCAN_STILL_RUNNING"):
                probe.atlas(directory, Path(d) / "pending", game)
            (directory / "scan.inprogress").unlink()
            with self.assertRaisesRegex(probe.ProbeError, "ATLAS_INVALID_COORDINATE_OR_SCENE"):
                probe.atlas(directory, Path(d) / "badscene", game)

    def test_atlas_never_writes_inside_game(self):
        with tempfile.TemporaryDirectory() as d:
            game, directory = game_fixture(Path(d))
            capture_fixture(directory)
            with self.assertRaises(probe.ProbeError):
                probe.atlas(directory, game / "UserData" / "atlas", game)

    def test_csharp_only_scans_and_never_mutates_game_objects(self):
        source = (ROOT / "mod/WasekuAtlasProbe/Probe.cs").read_text(encoding="utf-8")
        self.assertIn("GetRootGameObjects", source)
        self.assertIn("GetComponents<Component>", source)
        self.assertIn("il2cpp_object_get_class", source)
        self.assertIn("MaxObjects = 150000", source)
        self.assertIn("MaxRackMounts = 2200", source)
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
