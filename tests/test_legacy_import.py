"""Synthetic legacy CSV import tests; no personal/game data."""
import csv
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from waseku_builder.legacy_import import convert_historical_applications
from waseku_builder.offline_optimizer import optimize, PlanError


def catalog():
    return {
        "rack": {"height_u": 47, "reserve_u": 2, "max_servers": 15, "rack_price": 1250, "leaf_pair_price": 500},
        "models": [
            {"family": "System X", "model": "X3U", "height_u": 3, "iops": 5000, "price": 400},
            {"family": "GPU", "model": "G3U", "height_u": 3, "iops": 5000, "price": 550},
        ],
    }

HEADER = ["client_id", "client", "app_index", "category", "subnet", "vlan", "target_iops", "ip_limit_safe", "min_servers_due_SR_or_SAN", "total_servers", "equipment_cost"]
FIRST = ["1", "private client name", "0", "System X", "10.20.30.0/27", "77", "15000", "29", "0", "3", "1200"]
SECOND = ["1", "private client name", "1", "GPU", "192.0.2.0/27", "33", "20000", "29", "4", "4", "2200"]


def write_rows(path, rows, header=HEADER):
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


class HistoricalImportTests(unittest.TestCase):
    def test_import_and_private_field_redaction(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "apps.csv"
            write_rows(path, [FIRST, SECOND])
            config, source = convert_historical_applications(path, catalog())
            self.assertEqual(source["application_count"], 2)
            self.assertEqual(source["client_count"], 1)
            self.assertEqual(source["iops_required"], 35000)
            self.assertEqual(source["baseline_server_count"], 7)
            self.assertEqual(source["baseline_server_equipment_cost"], 3400)
            self.assertEqual(config["applications"][0]["id"], "C01-A0")
            self.assertEqual(config["applications"][1]["min_servers"], 4)
            self.assertEqual(config["applications"][1]["max_servers"], 29)
            self.assertNotIn("private client name", str(config))
            self.assertNotIn("10.20.30", str(config))
            self.assertNotIn("192.0.2", str(config))
            plan = optimize(config)
            self.assertEqual(plan.summary["applications"], 2)
            self.assertGreaterEqual(plan.summary["iops_installed"], 35000)

    def test_duplicate_identity_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "apps.csv"
            write_rows(path, [FIRST, FIRST])
            with self.assertRaisesRegex(PlanError, "Duplicate"):
                convert_historical_applications(path, catalog())

    def test_missing_schema_columns_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "apps.csv"
            write_rows(path, [["1"]], ["client_id"])
            with self.assertRaisesRegex(PlanError, "lacks required columns"):
                convert_historical_applications(path, catalog())

    def test_ip_limit_smaller_than_service_minimum_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "apps.csv"
            bad = FIRST.copy()
            bad[7] = "2"
            bad[8] = "5"
            write_rows(path, [bad])
            with self.assertRaisesRegex(PlanError, "requires more servers"):
                convert_historical_applications(path, catalog())

    def test_unknown_server_family_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "apps.csv"
            bad = FIRST.copy()
            bad[3] = "Unsupported"
            write_rows(path, [bad])
            with self.assertRaisesRegex(PlanError, "No servers"):
                convert_historical_applications(path, catalog())

    def test_incomplete_legacy_baseline_optional(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "apps.csv"
            write_rows(path, [FIRST[:-2]], HEADER[:-2])
            _, source = convert_historical_applications(path, catalog())
            self.assertEqual(source["application_count"], 1)
            self.assertFalse(source["baseline_available"])
            self.assertIsNone(source["baseline_server_count"])


if __name__ == "__main__":
    unittest.main()
