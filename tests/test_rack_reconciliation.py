"""Synthetic tests: require explicit manual review before any rack role substitution."""
import copy
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from waseku_builder.rack_reconciliation import (
    ReconciliationError, prepare_rack_review, preview_rack_reconciliation,
    write_rack_review, export_reconciliation_preview,
)


def observed():
    rows = []
    for i, zone in enumerate(["Étage 1", "Étage 1", "Étage 2", "DMZ", "DMZ", "DMZ"]):
        rows.append({
            "index": str(i + 1), "zone": zone, "uid": str(900 + i),
            "x": str(20 + i), "y": "6" if zone == "Étage 2" else "1",
            "z": "-1", "numServers": "0",
        })
    return rows


def planned():
    rows = []
    zones = ["F1", "F1", "F1", "F2", "F2", "DMZ", "DMZ"]
    for i, zone in enumerate(zones):
        rows.append({
            "rack_id": f"ROLE-{i+1}", "rack_class": "COMPUTE" if zone != "DMZ" else "NETWORK_DMZ",
            "family": "System X" if zone != "DMZ" else "",
            "zone": zone, "x": str(50 + i), "y": "6" if zone == "F2" else "1",
            "z": "1", "pad_uid": "", "pad_uid_status": "PROJECTED_UID_UNKNOWN",
            "requires_runtime_uid": "YES" if zone == "F2" else "NO",
            "server_count": "15" if zone != "DMZ" else "",
            "used_u": "45" if zone != "DMZ" else "",
            "placement_state": "PROPOSED_ONLY", "existing_rack_at_position": "NO",
            "verification": "NOT_TESTED_IN_GAME",
        })
    return rows


def approve(rows, idx, status, target=""):
    rows[idx]["review_status"] = status
    rows[idx]["reviewed_in_game"] = "YES"
    rows[idx]["target_rack_id"] = target
    rows[idx]["evidence_note"] = "Verified visually in the game and recorded inventory"
    rows[idx]["current_equipment_notes"] = "Checked servers, switches, SAN equipment and cables"


class ReconciliationTests(unittest.TestCase):
    def test_default_review_makes_no_reuse_assumptions(self):
        rows = prepare_rack_review(observed())
        self.assertEqual(len(rows), 6)
        self.assertTrue(all(r["review_status"] == "UNREVIEWED" for r in rows))
        self.assertTrue(all(r["reviewed_in_game"] == "NO" for r in rows))
        self.assertTrue(all(r["snapshot_servers"] == "0" for r in rows))
        report = preview_rack_reconciliation(observed(), rows, planned())
        self.assertEqual(report["summary"]["planned_functional_role_count"], 7)
        self.assertEqual(report["summary"]["new_racks_still_proposed"], 7)
        self.assertEqual(report["summary"]["physical_count_if_proposed_reuse_built_without_removal"], 13)
        self.assertEqual(report["summary"]["zone_preserving_maximum_reuse"], 5)
        self.assertEqual(report["summary"]["theoretical_min_physical_count_without_removals"], 8)
        self.assertFalse(report["summary"]["in_game_changes_applied"])
        self.assertEqual(report["summary"]["new_racks_needing_f2_uid"], 2)

    def test_verified_matches_and_removal_cannot_change_game(self):
        rows = prepare_rack_review(observed())
        f1 = next(i for i, r in enumerate(rows) if r["zone"] == "F1")
        f2 = next(i for i, r in enumerate(rows) if r["zone"] == "F2")
        dmz = [i for i, r in enumerate(rows) if r["zone"] == "DMZ"]
        approve(rows, f1, "REUSE_CONFIRMED", "ROLE-1")
        approve(rows, f2, "REUSE_CONFIRMED", "ROLE-4")
        approve(rows, dmz[0], "REUSE_CONFIRMED", "ROLE-6")
        approve(rows, dmz[1], "REUSE_CONFIRMED", "ROLE-7")
        approve(rows, dmz[2], "REMOVAL_CANDIDATE")
        original = copy.deepcopy(rows)
        report = preview_rack_reconciliation(observed(), rows, planned())
        self.assertEqual(rows, original)
        self.assertEqual(report["summary"]["reuse_matched_pending_action"], 4)
        self.assertEqual(report["summary"]["new_racks_still_proposed"], 3)
        self.assertEqual(report["summary"]["removal_candidates_pending_action"], 1)
        self.assertEqual(report["summary"]["physical_count_if_proposed_reuse_built_without_removal"], 9)
        self.assertEqual(report["summary"]["physical_count_if_optional_removals_also_completed"], 8)
        self.assertEqual(report["summary"]["new_racks_needing_f2_uid"], 1)
        self.assertTrue(all(r["physical_changes_applied"] == "NO" for r in report["reuse_matches"]))
        self.assertTrue(all(r["physical_changes_applied"] == "NO" for r in report["removal_candidates"]))

    def test_unverified_approval_is_rejected(self):
        rows = prepare_rack_review(observed())
        rows[0]["review_status"] = "REUSE_CONFIRMED"
        rows[0]["target_rack_id"] = "ROLE-1"
        with self.assertRaisesRegex(ReconciliationError, "manual in-game"):
            preview_rack_reconciliation(observed(), rows, planned())

    def test_cross_zone_reuse_is_rejected(self):
        rows = prepare_rack_review(observed())
        f1 = next(i for i, r in enumerate(rows) if r["zone"] == "F1")
        approve(rows, f1, "REUSE_CONFIRMED", "ROLE-4")
        with self.assertRaisesRegex(ReconciliationError, "cannot match"):
            preview_rack_reconciliation(observed(), rows, planned())

    def test_duplicate_role_target_is_rejected(self):
        rows = prepare_rack_review(observed())
        f1 = [i for i, r in enumerate(rows) if r["zone"] == "F1"]
        for i in f1:
            approve(rows, i, "REUSE_CONFIRMED", "ROLE-1")
        with self.assertRaisesRegex(ReconciliationError, "already matched"):
            preview_rack_reconciliation(observed(), rows, planned())

    def test_tampered_uid_coordinates_rejected(self):
        rows = prepare_rack_review(observed())
        rows[0]["x"] = 9999
        with self.assertRaisesRegex(ReconciliationError, "changes an observed"):
            preview_rack_reconciliation(observed(), rows, planned())

    def test_existing_role_overlap_rejected(self):
        rows = prepare_rack_review(observed())
        p = planned()
        p[0]["x"] = "20"
        p[0]["z"] = "-1"
        with self.assertRaisesRegex(ReconciliationError, "overlaps"):
            preview_rack_reconciliation(observed(), rows, p)

    def test_non_proposed_placement_rejected(self):
        rows = prepare_rack_review(observed())
        p = planned()
        p[0]["placement_state"] = "BUILT"
        with self.assertRaisesRegex(ReconciliationError, "proposed-only"):
            preview_rack_reconciliation(observed(), rows, p)

    def test_review_writing_does_not_overwrite(self):
        rows = prepare_rack_review(observed())
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "review.csv"
            write_rack_review(rows, path)
            before = path.read_bytes()
            with self.assertRaisesRegex(ReconciliationError, "refusing to overwrite"):
                write_rack_review(rows, path)
            self.assertEqual(path.read_bytes(), before)
            with path.open(encoding="utf-8-sig", newline="") as stream:
                self.assertEqual(len(list(csv.DictReader(stream))), 6)

    def test_export_is_preview_only(self):
        report = preview_rack_reconciliation(observed(), prepare_rack_review(observed()), planned())
        with tempfile.TemporaryDirectory() as d:
            export_reconciliation_preview(report, d)
            self.assertEqual(
                {p.name for p in Path(d).iterdir()},
                {"reconciliation_summary.json", "reuse_matches.csv",
                 "removal_candidates.csv", "new_racks_still_to_build.csv"},
            )
            summary = json.loads((Path(d) / "reconciliation_summary.json").read_text())
            self.assertEqual(summary["game_saves_written"], False)
            self.assertEqual(summary["observed_existing_rack_count"], 6)
            self.assertTrue((Path(d) / "reuse_matches.csv").read_text().startswith("existing_rack_uid"))


if __name__ == "__main__":
    unittest.main()
