"""Synthetic, game-independent regression checks for A/B repair preview."""
import csv
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from waseku_builder.san_repair import preview_san_repair, export_san_repair_preview
from waseku_builder.fabric_planner import FabricPlanError


def sr():
    return [{
        "sr_number": "1001", "required_tb": "64",
        "hba_cards_at_32tb_each": "2", "boxes": "1",
        "effective_tb_at_full_speed": "65",
    }]


def box(a=1, b=1):
    return [{
        "box_id": "BOX-1", "storage_sr": "1001", "client": "SENSITIVE-CLIENT-NAME",
        "assigned_tb": "64", "nominal_effective_tb": "65",
        "uplinks_fc_A": str(a), "uplinks_fc_B": str(b),
        "uplinks_32g_required_for_assigned_capacity": "1",
    }]


class SanRepairTests(unittest.TestCase):
    def test_repairs_missing_b_without_mutating_sources(self):
        original = box(1, 0)
        report = preview_san_repair(sr(), original, fc_switches_per_fabric=1)
        self.assertEqual(len(report["actions"]), 1)
        self.assertEqual(report["actions"][0]["fabric_to_connect"], "B")
        self.assertEqual(report["summary"]["boxes_missing_AB_after_preview"], 0)
        self.assertEqual(report["summary"]["fc_endpoints_after_B"], 3)
        self.assertEqual(original[0]["uplinks_fc_B"], "0")
        self.assertTrue(report["summary"]["aggregate_port_budget_sufficient"])
        self.assertFalse(report["summary"]["changes_applied_in_game"])

    def test_repairs_missing_a(self):
        report = preview_san_repair(sr(), box(0, 1), fc_switches_per_fabric=1)
        self.assertEqual(report["summary"]["extra_links_A"], 1)
        self.assertEqual(report["actions"][0]["fabric_to_connect"], "A")

    def test_does_not_add_links_when_already_redundant(self):
        report = preview_san_repair(sr(), box(), fc_switches_per_fabric=1)
        self.assertEqual(report["actions"], [])
        self.assertEqual(report["summary"]["extra_links_A"], 0)
        self.assertEqual(report["summary"]["extra_links_B"], 0)
        self.assertTrue(report["summary"]["aggregate_port_budget_sufficient"])

    def test_exposes_lack_of_fc_switch_ports(self):
        report = preview_san_repair(
            sr(), box(1, 0), fc_switches_per_fabric=1,
            fc_physical_ports=3, isl_reserved_ports=2,
        )
        self.assertEqual(report["summary"]["extra_links_B"], 1)
        self.assertFalse(report["summary"]["aggregate_port_budget_sufficient"])
        self.assertLess(report["summary"]["fc_spare_ports_after_A"], 0)
        self.assertTrue(report["after_preview_capacity_errors"])

    def test_rejects_unrelated_san_capacity_error(self):
        bad = sr()
        bad[0]["hba_cards_at_32tb_each"] = "1"
        with self.assertRaises(FabricPlanError):
            preview_san_repair(bad, box(1, 0), fc_switches_per_fabric=1)

    def test_export_contains_no_private_client_data(self):
        report = preview_san_repair(sr(), box(1, 0), fc_switches_per_fabric=1)
        with tempfile.TemporaryDirectory() as d:
            export_san_repair_preview(report, d)
            names = {p.name for p in Path(d).iterdir()}
            self.assertEqual(names, {"san_repair_preview.json", "san_repair_actions.csv"})
            content = "\n".join(p.read_text(encoding="utf-8") for p in Path(d).iterdir())
            self.assertNotIn("SENSITIVE-CLIENT-NAME", content)
            self.assertIn("UNDETERMINED", content)
            with (Path(d) / "san_repair_actions.csv").open(encoding="utf-8", newline="") as f:
                self.assertEqual(len(list(csv.DictReader(f))), 1)


if __name__ == "__main__":
    unittest.main()
