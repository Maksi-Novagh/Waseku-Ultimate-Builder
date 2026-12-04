"""Synthetic tests for live game geometry -> historic reference auditing.

Never loads user files, game saves, Steam binaries or third-party assets.
"""
from __future__ import annotations

import contextlib
import csv
import hashlib
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from waseku_builder.live_atlas_bridge import (
    LiveAtlasError, audit_live_atlas, export_live_atlas_audit,
    read_limited_csv, load_live_summary, LIVE_FIELDS, REFERENCE_FIELDS, _uid,
    inspect_live_atlas_discrepancy,
)
from waseku_builder.cli import main as cli_main


def reference():
    return [
        {"zone": "hall", "uid": 100, "x": 1.0, "y": 1.0, "z": 2.0},
        {"zone": "hall", "uid": 101, "x": 2.0, "y": 1.0, "z": 2.0},
        {"zone": "dmz", "uid": 300, "x": 12.0, "y": 1.0, "z": 3.0},
        {"zone": "other", "uid": 901, "x": 40.0, "y": 1.0, "z": -5.0},
    ]


def snapshot():
    return [
        {"uid": 100, "x": 1.0, "y": 1.0, "z": 2.0},
        {"uid": 800, "x": 2.0, "y": 6.0, "z": 2.0},
    ]


def live_row(x, y, z, *, scene="BaseScene"):
    identity = f"{scene}|{x:.3f}|{y:.3f}|{z:.3f}"
    return {
        "coordinate_preview_key": "coord-" + hashlib.sha256(identity.encode()).hexdigest()[:16],
        "scene": scene, "floor_y_rounded": str(round(y)),
        "x": f"{x:.3f}", "y": f"{y:.3f}", "z": f"{z:.3f}",
        "native_component_verified": "true", "coordinate_ambiguous": "false",
    }


def live():
    return [
        live_row(1, 1, 2), live_row(2, 1, 2),
        live_row(12, 1, 3), live_row(40, 1, -5),
        live_row(1, 6, 2), live_row(2, 6, 2),
    ]


def summary(rows=None):
    rows = rows if rows is not None else live()
    floors = {}
    for row in rows:
        key = row["floor_y_rounded"]
        floors[key] = floors.get(key, 0) + 1
    return {
        "format": "WASEKU_COORDINATE_ATLAS_V1",
        "source_capture": "WASEKU_ATLAS_PROBE_V2",
        "coordinate_keys_are_game_uids": False,
        "global_rack_mount_completeness_proven": False,
        "scan_incomplete": False,
        "mounts_in_atlas": len(rows),
        "native_verified_mounts": len(rows),
        "ambiguous_coordinate_rows": 0,
        "floors_by_rounded_y": floors,
    }


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


class LiveAtlasBridgeTests(unittest.TestCase):
    def test_signed_int32_uids_match_existing_game_save_reader(self):
        for text, expected in (
            ("-2147483648", -2147483648),
            ("-0000042", -42),
            ("+00012", 12),
            ("0000", 0),
            ("2147483647", 2147483647),
            ("  -10  ", -10),
        ):
            with self.subTest(text=text):
                self.assertEqual(_uid(text), expected)
        for value in ("2147483648", "-2147483649", "1.0", "1e2",
                      "=1+2", "", "7.0", "1_000", None, True):
            with self.subTest(value=value):
                with self.assertRaises(LiveAtlasError):
                    _uid(value)

    def test_negative_or_zero_padded_historical_uid_is_retained_as_unverified(self):
        refs = reference()
        refs[0]["uid"] = "-00000042"
        refs[1]["uid"] = "+00101"
        old = snapshot()
        old[0]["uid"] = "-00000042"
        old[1]["uid"] = "-0000009"
        result = audit_live_atlas(live(), summary(), refs, old)
        self.assertTrue(result["summary"]["primary_datacenter_reference_positions_all_found"])
        self.assertEqual(result["summary"]["live_pad_uid_verified_count"], 0)
        self.assertEqual(result["summary"]["automatic_placement_permitted_count"], 0)
        pad = next(row for row in result["rows"] if row["zone"] == "F1" and row["x"] == "1.000")
        self.assertEqual(pad["historical_pad_uid_unverified"], "-42")
        self.assertEqual(pad["historical_installed_rack_uid_unverified"], "-42")
        self.assertEqual(pad["current_pad_uid_verified"], "NO")
        self.assertEqual(pad["current_occupancy"], "UNKNOWN")

    def test_invalid_uid_error_specifies_source_and_csv_line_not_private_value(self):
        refs = reference()
        refs[2]["uid"] = "not-a-uid-secret"
        with self.assertRaisesRegex(LiveAtlasError, "reference CSV line 4") as caught:
            audit_live_atlas(live(), summary(), refs)
        self.assertNotIn("not-a-uid-secret", str(caught.exception))
        old = snapshot()
        old[1]["uid"] = "bad-observed-secret"
        with self.assertRaisesRegex(LiveAtlasError, "observed CSV line 3") as caught:
            audit_live_atlas(live(), summary(), reference(), old)
        self.assertNotIn("bad-observed-secret", str(caught.exception))

    def test_single_special_point_delta_inspected_without_leaking_uid(self):
        actual = live()
        actual[3] = live_row(40.3, 1, -5)
        audit = audit_live_atlas(actual, summary(actual), reference(), snapshot())
        self.assertEqual(len(audit["unmatched_live"]), 1)
        self.assertEqual(len(audit["missing_historical"]), 1)
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "audited"
            export_live_atlas_audit(audit, folder)
            diagnostic = inspect_live_atlas_discrepancy(folder)
            self.assertEqual(diagnostic["diagnostic"],
                             "DESIGNER_ROOM_REFERENCE_PROTECTED")
            self.assertEqual(diagnostic["historical_zone"], "OTHER")
            self.assertTrue(diagnostic["designer_room_reference_out_of_scope"])
            self.assertTrue(diagnostic["unmatched_live_point_remains_unclassified"])
            self.assertFalse(diagnostic["designer_room_placement_allowed"])
            self.assertNotIn("live_minus_historical_xyz", diagnostic)
            self.assertNotIn("historical_xyz", diagnostic)
            self.assertFalse(diagnostic["automatic_match_or_uid_assignment"])
            self.assertFalse(diagnostic["private_uid_values_exposed"])
            self.assertNotIn("historical_pad_uid_unverified", diagnostic)
            self.assertNotIn("901", json.dumps(diagnostic))
            captured = StringIO()
            with contextlib.redirect_stdout(captured):
                status = cli_main([
                    "inspect-atlas-discrepancy",
                    "--audit-dir", str(folder),
                ])
            self.assertEqual(status, 0)
            self.assertEqual(json.loads(captured.getvalue()), diagnostic)

    def test_no_outliers_reported_without_mutation(self):
        rows = [r for r in live() if r["x"] != "40.000"]
        refs = [r for r in reference() if r["zone"] != "other"]
        audit = audit_live_atlas(rows, summary(rows), refs, snapshot())
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "audited"
            export_live_atlas_audit(audit, folder)
            result = inspect_live_atlas_discrepancy(folder)
            self.assertEqual(result["diagnostic"], "NO_GEOMETRY_MISMATCH")
            self.assertFalse(result["game_files_modified"])
            self.assertFalse(result["private_uid_values_exposed"])

    def test_discrepancy_refuses_inconsistent_summary(self):
        actual = live()
        actual[3] = live_row(40.3, 1, -5)
        audit = audit_live_atlas(actual, summary(actual), reference(), snapshot())
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "audited"
            export_live_atlas_audit(audit, folder)
            p = folder / "geometry_audit.json"
            meta = json.loads(p.read_text(encoding="utf-8"))
            meta["live_positions_not_in_history"] = 0
            p.write_text(json.dumps(meta), encoding="utf-8")
            with self.assertRaisesRegex(LiveAtlasError, "AUDIT_COUNTS_MISMATCH"):
                inspect_live_atlas_discrepancy(folder)

    def test_multiple_outliers_are_not_automatically_paired(self):
        actual = live()
        actual[3] = live_row(40.3, 1, -5)
        actual[5] = live_row(2.3, 6, 2)
        audit = audit_live_atlas(actual, summary(actual), reference(), snapshot())
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "audited"
            export_live_atlas_audit(audit, folder)
            diagnostic = inspect_live_atlas_discrepancy(folder)
            self.assertEqual(diagnostic["diagnostic"],
                             "MULTIPLE_UNMATCHED_POINTS_REQUIRE_MANUAL_REVIEW")
            self.assertNotIn("historical_xyz", diagnostic)
            self.assertFalse(diagnostic["automatic_match_or_uid_assignment"])

    def test_exact_live_geometry_reconciles_but_never_licenses_construction(self):
        plan = audit_live_atlas(live(), summary(), reference(), snapshot(), expect_live=6)
        stats = plan["summary"]
        self.assertEqual(stats["status"], "GEOMETRY_MISMATCH_REVIEW_ONLY")
        self.assertFalse(stats["geometry_fully_reconciled"])
        self.assertTrue(stats["primary_datacenter_reference_positions_all_found"])
        self.assertEqual(stats["designer_room_reference_points_protected"], 1)
        self.assertFalse(stats["designer_room_placement_allowed"])
        self.assertEqual(stats["primary_datacenter_reference_positions_matched"], 5)
        self.assertEqual(stats["live_game_mount_count"], 6)
        self.assertEqual(stats["reference_plus_projected_expected_count"], 6)
        self.assertEqual(stats["historical_racks_matched_by_coordinate"], 2)
        self.assertEqual(stats["live_mounts_by_reference_zone"],
                         {"DMZ": 1, "F1": 2, "F2": 2, "UNKNOWN": 1})
        self.assertEqual(stats["live_pad_uid_verified_count"], 0)
        self.assertEqual(stats["automatic_placement_permitted_count"], 0)
        for row in plan["rows"]:
            self.assertEqual(row["automatic_placement_allowed"], "NO")
            self.assertEqual(row["current_occupancy"], "UNKNOWN")
            self.assertEqual(row["current_pad_uid_verified"], "NO")
        projected = [r for r in plan["rows"] if r["zone"] == "F2"]
        self.assertEqual(len(projected), 2)
        self.assertTrue(all(not r["historical_pad_uid_unverified"] for r in projected))
        self.assertTrue(all(r["reference_geometry_status"] ==
                            "PROJECTED_FROM_HISTORICAL_F1" for r in projected))
        self.assertEqual(
            next(row["historical_installed_rack_uid_unverified"]
                 for row in projected if row["x"] == "2.000"), "800",
        )

    def test_scene_coordinate_match_tolerates_justifiable_float_rounding(self):
        r = live()
        r[0] = live_row(1.015, 1.0, 2.0)
        result = audit_live_atlas(r, summary(r), reference())
        self.assertTrue(result["summary"]["primary_datacenter_reference_positions_all_found"])
        self.assertFalse(result["summary"]["geometry_fully_reconciled"])

    def test_incomplete_or_unverified_live_evidence_refused(self):
        for key, changed in (
            ("scan_incomplete", True),
            ("coordinate_keys_are_game_uids", True),
            ("native_verified_mounts", 5),
            ("ambiguous_coordinate_rows", 1),
            ("global_rack_mount_completeness_proven", True),
            ("source_capture", "UNKNOWN"),
        ):
            with self.subTest(key=key):
                altered = summary()
                altered[key] = changed
                with self.assertRaisesRegex(LiveAtlasError, "ATLAS_EVIDENCE_INCOMPLETE"):
                    audit_live_atlas(live(), altered, reference())

    def test_modified_or_duplicate_preview_keys_refused(self):
        examples = live()
        examples[0]["coordinate_preview_key"] = "coord-deadbeefdeadbeef"
        with self.assertRaisesRegex(LiveAtlasError, "CORRUPT_COORDINATE"):
            audit_live_atlas(examples, summary(examples), reference())
        examples = live()
        examples.append(dict(examples[0]))
        with self.assertRaisesRegex(LiveAtlasError, "DUPLICATE_OR_UNVERIFIED"):
            audit_live_atlas(examples, summary(examples), reference())

    def test_missing_and_new_points_reported_without_claiming_reconciled(self):
        partial = live()[:-1]
        unmatched = live_row(25, 1, 1)
        partial.append(unmatched)
        result = audit_live_atlas(partial, summary(partial), reference())
        stats = result["summary"]
        self.assertEqual(stats["status"], "GEOMETRY_MISMATCH_REVIEW_ONLY")
        self.assertFalse(stats["geometry_fully_reconciled"])
        self.assertEqual(stats["live_positions_not_in_history"], 2)
        self.assertEqual(stats["historic_or_projected_positions_not_in_live_scene"], 2)
        self.assertEqual(result["unmatched_live"][0]["zone"], "UNKNOWN")

    def test_designer_room_never_matched_even_if_xyz_overlaps_basescene(self):
        plan = audit_live_atlas(live(), summary(), reference(), snapshot())
        self.assertEqual(plan["summary"]["designer_room_reference_points_protected"], 1)
        self.assertEqual(plan["summary"]["primary_datacenter_reference_positions_expected"], 5)
        self.assertTrue(plan["summary"]["primary_datacenter_reference_positions_all_found"])
        self.assertEqual(plan["summary"]["live_positions_not_in_history"], 1)
        self.assertEqual(plan["summary"]["historic_or_projected_positions_not_in_live_scene"], 1)
        self.assertTrue(any(row["zone"] == "OTHER" for row in plan["missing_historical"]))
        self.assertTrue(any(row["zone"] == "UNKNOWN" for row in plan["unmatched_live"]))
        self.assertNotIn("OTHER", {row["zone"] for row in plan["rows"]})
        self.assertTrue(all(row["automatic_placement_allowed"] == "NO" for row in plan["rows"]))

    def test_designer_room_can_share_xyz_with_main_scene_without_matching(self):
        refs = reference()
        refs[-1]["x"] = 1.0
        refs[-1]["y"] = 1.0
        refs[-1]["z"] = 2.0
        plan = audit_live_atlas(live(), summary(), refs, snapshot())
        self.assertTrue(plan["summary"]["primary_datacenter_reference_positions_all_found"])
        self.assertEqual(plan["summary"]["designer_room_reference_points_protected"], 1)
        self.assertTrue(any(row["zone"] == "OTHER" for row in plan["missing_historical"]))
        self.assertFalse(any(row["zone"] == "OTHER" for row in plan["rows"]))
        base_mount = next(row for row in plan["rows"]
                          if row["x"] == "1.000" and row["y"] == "1.000")
        self.assertEqual(base_mount["zone"], "F1")
        self.assertEqual(base_mount["current_pad_uid_verified"], "NO")

    def test_stale_historical_rack_snapshot_cannot_be_current_occupancy(self):
        old = snapshot() + [{"uid": 900, "x": 500, "y": 6, "z": 500}]
        result = audit_live_atlas(live(), summary(), reference(), old)
        stats = result["summary"]
        self.assertEqual(stats["historical_racks_missing_from_live_scene"], 1)
        self.assertFalse(stats["geometry_fully_reconciled"])
        self.assertEqual(stats["live_current_occupancy_verified_count"], 0)

    def test_ambiguous_historic_reference_match_fail_closed(self):
        references = reference()
        references.append({"zone": "hall", "uid": 999, "x": 1.01, "y": 1, "z": 2})
        with self.assertRaisesRegex(LiveAtlasError, "AMBIGUOUS_HISTORICAL_REFERENCE"):
            audit_live_atlas(live(), summary(), references)

    def test_multiple_live_positions_cannot_reuse_one_historical_pad(self):
        examples = live()
        examples[0] = live_row(1.001, 1, 2)
        examples.append(live_row(1.012, 1, 2))
        with self.assertRaisesRegex(LiveAtlasError, "MULTIPLE_LIVE_MOUNTS_MATCH"):
            audit_live_atlas(examples, summary(examples), reference())

    def test_duplicate_reference_uid_and_snapshot_placement_rejected(self):
        refs = reference()
        refs[-1]["uid"] = refs[0]["uid"]
        with self.assertRaisesRegex(LiveAtlasError, "DUPLICATE_HISTORICAL_PAD_UID"):
            audit_live_atlas(live(), summary(), refs)
        old = snapshot()
        old.append(dict(old[0]))
        with self.assertRaisesRegex(LiveAtlasError, "DUPLICATE_HISTORICAL_RACK"):
            audit_live_atlas(live(), summary(), reference(), old)

    def test_expected_number_fails_closed(self):
        with self.assertRaisesRegex(LiveAtlasError, "UNEXPECTED_LIVE_RACK_MOUNT_COUNT"):
            audit_live_atlas(live(), summary(), reference(), expect_live=1049)

    def test_review_only_csv_export_cannot_overwrite(self):
        data = audit_live_atlas(live(), summary(), reference(), snapshot())
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "new"
            export_live_atlas_audit(data, folder)
            self.assertEqual({p.name for p in folder.iterdir()}, {
                "geometry_audit.json", "live_verified_mount_review.csv",
                "unmatched_live_coordinates.csv", "missing_historical_coordinates.csv",
            })
            with (folder / "live_verified_mount_review.csv").open(newline="", encoding="utf-8") as file:
                rows = list(csv.DictReader(file))
            self.assertEqual(len(rows), 6)
            self.assertTrue(all(row["automatic_placement_allowed"] == "NO" for row in rows))
            with self.assertRaisesRegex(LiveAtlasError, "OUTPUT_DIRECTORY_ALREADY_EXISTS"):
                export_live_atlas_audit(data, folder)

    def test_cli_wires_source_files_and_outputs_without_leaking_private_paths(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            live_csv = root / "live.csv"
            ref_csv = root / "history.csv"
            obs_csv = root / "observed.csv"
            live_json = root / "atlas.json"
            dest = root / "result"
            write_csv(live_csv, live())
            write_csv(ref_csv, reference())
            write_csv(obs_csv, snapshot())
            live_json.write_text(json.dumps(summary()), encoding="utf-8")
            self.assertEqual(len(read_limited_csv(live_csv, LIVE_FIELDS)), 6)
            self.assertEqual(len(read_limited_csv(ref_csv, REFERENCE_FIELDS)), 4)
            self.assertEqual(load_live_summary(live_json)["mounts_in_atlas"], 6)
            captured = StringIO()
            with contextlib.redirect_stdout(captured):
                result = cli_main([
                    "audit-live-atlas",
                    "--live-atlas", str(live_csv),
                    "--live-summary", str(live_json),
                    "--reference", str(ref_csv),
                    "--observed", str(obs_csv),
                    "--out-dir", str(dest),
                    "--expect-live", "6",
                ])
            self.assertEqual(result, 0)
            payload = json.loads(captured.getvalue())
            self.assertEqual(payload["live_game_mount_count"], 6)
            self.assertFalse(payload["game_saves_read_or_written"])
            self.assertNotIn(str(root), captured.getvalue())
            with (dest / "live_verified_mount_review.csv").open(
                encoding="utf-8", newline=""
            ) as file:
                self.assertEqual(len(list(csv.DictReader(file))), 6)

    def test_live_output_must_not_claim_uid_or_occupancy(self):
        src = (Path(__file__).resolve().parents[1] /
               "src/waseku_builder/live_atlas_bridge.py").read_text(encoding="utf-8")
        self.assertIn('"automatic_placement_allowed": "NO"', src)
        self.assertIn('"current_occupancy": "UNKNOWN"', src)
        self.assertIn('"live_pad_uid_verified_count": 0', src)
        for unsafe in ("GameAssembly.dll", "global-metadata.dat", ".save", "il2cpp_runtime_invoke"):
            self.assertNotIn(unsafe, src)


if __name__ == "__main__":
    unittest.main()
