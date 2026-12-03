"""Synthetic read-only deployment sequencing tests."""
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from waseku_builder.build_sequence import BuildSequenceError, plan_build_sequence, export_build_sequence


def source():
    rows = []
    for n, (cls, zone, uid) in enumerate([
        ('COMPUTE', 'F1', '101'), ('COMPUTE', 'F2', ''),
        ('SAN', 'F1', '103'), ('NETWORK_SPINE', 'F2', ''),
        ('NETWORK_DISTRIBUTION', 'F1', '105'), ('NETWORK_DMZ', 'DMZ', '106'),
    ], start=1):
        rows.append({
            'rack_id': f'R-{n:03d}', 'rack_class': cls, 'family': 'GPU' if cls == 'COMPUTE' else '',
            'zone': zone, 'x': str(2 * n), 'y': '6' if zone == 'F2' else '1', 'z': '1',
            'pad_uid': uid, 'pad_uid_status': 'PROJECTED_UID_UNKNOWN' if not uid else 'KNOWN_REFERENCE',
            'requires_runtime_uid': 'YES' if not uid else 'NO',
            'server_count': '10' if cls == 'COMPUTE' else '',
            'used_u': '30' if cls == 'COMPUTE' else '',
            'placement_state': 'PROPOSED_ONLY', 'existing_rack_at_position': 'NO',
            'verification': 'NOT_TESTED_IN_GAME',
        })
    return rows


def installed():
    return [
        {'zone': 'F1', 'x': 21, 'y': 1, 'z': 1,
         'observed_pad_uid': 900, 'status': 'PRESERVE_UNTOUCHED'},
        {'zone': 'DMZ', 'x': 22, 'y': 1, 'z': 1,
         'observed_pad_uid': 901, 'status': 'PRESERVE_UNTOUCHED'},
    ]


class SequenceTests(unittest.TestCase):
    def test_orders_all_roles_without_authorizing_placement(self):
        data = plan_build_sequence(source(), installed())
        summary = data['summary']
        self.assertEqual(summary['new_rack_roles'], 6)
        self.assertEqual(summary['existing_racks_reserved'], 2)
        self.assertEqual(summary['physical_total_if_all_new_added'], 8)
        self.assertEqual(summary['racks_approved_for_placement'], 0)
        self.assertEqual(summary['uid_missing'], 2)
        self.assertEqual(summary['pilot_candidate_rack_id'], 'R-001')
        self.assertEqual(data['sequence'][0]['phase'], '01_PILOT_CANDIDATE')
        self.assertTrue(all(x['approved_for_build'] == 'NO' for x in data['sequence']))
        self.assertTrue(all(x['placement_state'] == 'PROPOSED_ONLY' for x in data['sequence']))
        self.assertEqual(summary['uid_missing_by_zone'], {'F2': 2})

    def test_rejects_duplicate_role(self):
        v = source()
        v[1]['rack_id'] = v[0]['rack_id']
        with self.assertRaises(BuildSequenceError):
            plan_build_sequence(v, installed())

    def test_refuses_overlap_with_existing(self):
        v = source()
        v[0]['x'] = '21'
        with self.assertRaisesRegex(BuildSequenceError, 'overwrite'):
            plan_build_sequence(v, installed())

    def test_unknown_uid_must_be_truthfully_labeled(self):
        v = source()
        v[1]['requires_runtime_uid'] = 'NO'
        with self.assertRaisesRegex(BuildSequenceError, 'contradict'):
            plan_build_sequence(v, installed())
        v = source()
        v[1]['pad_uid_status'] = 'KNOWN_REFERENCE'
        with self.assertRaisesRegex(BuildSequenceError, 'clearly labelled'):
            plan_build_sequence(v, installed())

    def test_rejects_claims_of_live_verification(self):
        v = source()
        v[0]['verification'] = 'VERIFIED_IN_GAME'
        with self.assertRaisesRegex(BuildSequenceError, 'verification'):
            plan_build_sequence(v, installed())

    def test_rejects_incorrect_zone_roles(self):
        v = source()
        v[-1]['zone'] = 'F1'
        with self.assertRaisesRegex(BuildSequenceError, 'DMZ'):
            plan_build_sequence(v, installed())

    def test_rejects_incorrect_capacity(self):
        v = source()
        v[0]['server_count'] = '16'
        with self.assertRaises(BuildSequenceError):
            plan_build_sequence(v, installed())

    def test_export_is_json_and_csv_only(self):
        data = plan_build_sequence(source(), installed())
        with tempfile.TemporaryDirectory() as d:
            export_build_sequence(data, d)
            self.assertEqual({p.name for p in Path(d).iterdir()},
                {'build_sequence_summary.json', 'construction_order.csv',
                 'missing_pad_uids.csv', 'preflight_gates.csv'})
            with open(Path(d)/'construction_order.csv', encoding='utf-8', newline='') as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), 6)
            self.assertTrue(all(row['approved_for_build'] == 'NO' for row in rows))
            self.assertEqual(json.loads((Path(d)/'build_sequence_summary.json').read_text())['no_game_saves_written'], True)


if __name__ == '__main__':
    unittest.main()
