"""Synthetic regression tests for network planning and SAN audits."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from waseku_builder.fabric_planner import (
    plan_ethernet, audit_san, export_network, export_san_audit, FabricPlanError,
)


def rack_input(n):
    return [{"id": f"R-{i:03d}", "server_count": 15, "used_u": 45} for i in range(n)]


def sample_sr():
    return [{
        "sr_number": "1001", "required_tb": "64",
        "hba_cards_at_32tb_each": "2", "boxes": "1",
        "effective_tb_at_full_speed": "65",
    }]


def sample_boxes():
    return [{
        "box_id": "BOX-1", "storage_sr": "1001",
        "assigned_tb": "64", "nominal_effective_tb": "65",
        "uplinks_fc_A": "1", "uplinks_fc_B": "1",
        "uplinks_32g_required_for_assigned_capacity": "2",
    }]


class NetworkTests(unittest.TestCase):
    def test_430_rack_topology_and_ports(self):
        plan = plan_ethernet(rack_input(430))
        summary = plan["summary"]
        self.assertEqual(
            (summary["compute_racks"], summary["leaf_switches"],
             summary["aggregation_switches"], summary["spine_switches"]),
            (430, 860, 108, 8),
        )
        self.assertEqual(
            (summary["sfp10_packs_of_five"], summary["qsfp40_packs_of_five"]),
            (172, 87),
        )
        self.assertEqual(summary["estimated_non_leaf_network_equipment_cost"], 581900)
        self.assertTrue(all(s["used_ports"] <= s["ports"] for s in plan["switches"]))
        self.assertFalse(summary["game_saves_written"])
        for fabric in ("A", "B"):
            by_aggregation = {}
            for row in plan["spine_links"]:
                if row["fabric"] == fabric:
                    by_aggregation.setdefault(row["aggregation_switch"], set()).add(row["spine_switch"])
            self.assertTrue(all(len(spines) == 2 for spines in by_aggregation.values()))
            self.assertEqual(len(by_aggregation), 54)

    def test_short_rack_list(self):
        plan = plan_ethernet(rack_input(3), spine_count_per_fabric=2)
        self.assertEqual(plan["summary"]["aggregation_switches"], 2)
        self.assertEqual(plan["summary"]["aggregation_to_spine_links"], 4)

    def test_invalid_racks_rejected(self):
        with self.assertRaises(FabricPlanError):
            plan_ethernet(rack_input(1) + rack_input(1))
        with self.assertRaises(FabricPlanError):
            plan_ethernet([{"id": "R", "server_count": 16, "used_u": 45}])
        with self.assertRaises(FabricPlanError):
            plan_ethernet([{"id": "R", "server_count": 15, "used_u": 46}])
        with self.assertRaises(FabricPlanError):
            plan_ethernet(rack_input(100), spine_count_per_fabric=2, spine_ports=2)

    def test_export_network(self):
        with tempfile.TemporaryDirectory() as directory:
            export_network(plan_ethernet(rack_input(3)), directory)
            self.assertEqual(
                {p.name for p in Path(directory).iterdir()},
                {"network_summary.json", "leaf_to_aggregation.csv",
                 "aggregation_to_spine.csv", "network_switches.csv"},
            )


class SanTests(unittest.TestCase):
    def test_healthy_san(self):
        result = audit_san(sample_sr(), sample_boxes(), fc_switches_per_fabric=1)
        self.assertEqual(result["summary"]["single_fabric_box_count"], 0)
        self.assertTrue(result["summary"]["AB_storage_box_coverage_ok"])
        self.assertTrue(result["summary"]["requirements_and_capacity_checks_ok"])
        self.assertEqual(result["summary"]["fc_endpoints_A"], 3)

    def test_single_fabric_repair(self):
        box = sample_boxes()[0].copy()
        box["uplinks_fc_B"] = "0"
        box["uplinks_32g_required_for_assigned_capacity"] = "1"
        result = audit_san(sample_sr(), [box], fc_switches_per_fabric=1)
        self.assertEqual(result["summary"]["single_fabric_box_count"], 1)
        self.assertEqual(result["summary"]["minimum_additional_links_for_AB_coverage"]["B"], 1)
        self.assertTrue(result["summary"]["minimum_AB_repair_fits_port_budget"])
        self.assertFalse(result["summary"]["AB_storage_box_coverage_ok"])

    def test_hba_and_port_failures(self):
        sr = sample_sr()[0].copy()
        sr["hba_cards_at_32tb_each"] = "1"
        result = audit_san([sr], sample_boxes(), fc_switches_per_fabric=1)
        self.assertFalse(result["summary"]["requirements_and_capacity_checks_ok"])
        self.assertTrue(any("HBA" in error for error in result["capacity_errors"]))
        result = audit_san(
            sample_sr(), sample_boxes(), fc_switches_per_fabric=1,
            fc_physical_ports=3, isl_reserved_ports=2,
        )
        self.assertFalse(result["summary"]["requirements_and_capacity_checks_ok"])

    def test_invalid_sr_and_box(self):
        with self.assertRaises(FabricPlanError):
            audit_san(sample_sr() * 2, sample_boxes())
        with self.assertRaises(FabricPlanError):
            audit_san(sample_sr(), sample_boxes() * 2)
        with self.assertRaises(FabricPlanError):
            audit_san(sample_sr(), sample_boxes(), isl_reserved_ports=16)

    def test_export_san(self):
        with tempfile.TemporaryDirectory() as directory:
            export_san_audit(audit_san(sample_sr(), sample_boxes()), directory)
            self.assertTrue((Path(directory) / "san_audit.json").is_file())


if __name__ == "__main__":
    unittest.main()
