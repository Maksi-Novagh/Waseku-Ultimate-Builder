"""Synthetic, game-independent optimizer regression tests."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from waseku_builder.offline_optimizer import PlanError, export_plan, optimize


def sample():
    return {
        "rack": {"height_u": 47, "reserve_u": 2, "max_servers": 15, "rack_price": 1250, "leaf_pair_price": 500, "segregate_families": True},
        "models": [
            {"family": "System X", "model": "X3U", "height_u": 3, "iops": 5000, "price": 400},
            {"family": "System X", "model": "X7U", "height_u": 7, "iops": 12000, "price": 1100},
            {"family": "GPU", "model": "G3U", "height_u": 3, "iops": 5000, "price": 550},
        ],
        "applications": [
            {"id": "X:0", "family": "System X", "target_iops": 31000, "max_servers": 7},
            {"id": "G:0", "family": "GPU", "target_iops": 15000},
        ]
    }


class OptimizerTests(unittest.TestCase):
    def test_requirements_and_costs(self):
        plan = optimize(sample())
        self.assertEqual(len(plan.applications), 2)
        self.assertGreaterEqual(plan.summary["iops_installed"], plan.summary["iops_required"])
        self.assertEqual(plan.summary["compute_total_cost"], plan.summary["server_cost"] + plan.summary["rack_and_leaf_cost"])
        self.assertEqual(plan.summary["game_saves_written"], False)
        self.assertEqual({r["family"] for r in plan.racks}, {"System X", "GPU"})

    def test_rack_constraints(self):
        c = sample()
        c["applications"] = [{"id": "X:big", "family": "System X", "target_iops": 100000}]
        plan = optimize(c)
        self.assertTrue(all(r["used_u"] <= 45 and r["server_count"] <= 15 for r in plan.racks))
        for item in plan.servers:
            self.assertGreaterEqual(item["start_u"], 1)
            self.assertLessEqual(item["end_u"], 45)
        for rack in plan.racks:
            slots = set()
            for server in plan.servers:
                if server["rack_id"] == rack["id"]:
                    rng = set(range(server["start_u"], server["end_u"] + 1))
                    self.assertFalse(slots.intersection(rng))
                    slots.update(rng)

    def test_ip_limit_raises(self):
        c = sample()
        c["applications"] = [{"id": "X:hard", "family": "System X", "target_iops": 50000, "max_servers": 3}]
        with self.assertRaises(PlanError):
            optimize(c)

    def test_min_server_constraint(self):
        c = sample()
        c["applications"] = [{"id": "X:min", "family": "System X", "target_iops": 5000, "min_servers": 4}]
        plan = optimize(c)
        self.assertGreaterEqual(plan.applications[0]["server_count"], 4)

    def test_bad_input_rejected(self):
        c = sample()
        c["rack"]["reserve_u"] = 47
        with self.assertRaises(PlanError):
            optimize(c)
        c = sample()
        c["models"][0]["iops"] = -1
        with self.assertRaises(PlanError):
            optimize(c)
        c = sample()
        c["models"][0]["price"] = "1.5"
        with self.assertRaises(PlanError):
            optimize(c)

    def test_export_is_csv_only(self):
        plan = optimize(sample())
        with tempfile.TemporaryDirectory() as folder:
            export_plan(plan, folder)
            names = {p.name for p in Path(folder).iterdir()}
            self.assertEqual(names, {"summary.json", "applications.csv", "compute_racks.csv", "servers.csv"})
            self.assertEqual(json.loads((Path(folder) / "summary.json").read_text())["game_saves_written"], False)


if __name__ == "__main__":
    unittest.main()
