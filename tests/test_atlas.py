"""Only synthetic fixtures; no user saves or editor data included."""
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from waseku_builder.atlas import AtlasError, build_atlas, assign_roles
from waseku_builder.save_header import SaveHeaderError, inspect_header

def reference():
    hall = [
        {"zone": "hall", "uid": i + 10, "x": i * 2.0, "y": 1.0, "z": 0.0}
        for i in range(4)
    ]
    dmz = [{"zone": "dmz", "uid": 99, "x": 20.0, "y": 1.0, "z": -5.0}]
    special = [{"zone": "other", "uid": 200, "x": 100.0, "y": 1.0, "z": -2.0}]
    return hall + dmz + special

def observed():
    return [
        {"uid": 10, "x": 0.0, "y": 1.0, "z": 0.0},
        {"uid": 501, "x": 0.0, "y": 6.0, "z": 0.0},
        {"uid": 99, "x": 20.0, "y": 1.0, "z": -5.0},
    ]

class AtlasTests(unittest.TestCase):
    def test_projection_is_explicitly_unverified(self):
        rows, stats = build_atlas(reference(), observed())
        self.assertEqual(len(rows), 10)
        self.assertEqual(stats["observed"]["F2"], 1)
        candidates = [r for r in rows if r["zone"] == "F2"]
        self.assertEqual(len(candidates), 4)
        self.assertEqual(sum(r["uid"] is None for r in candidates), 3)
        self.assertEqual({r["uid"] for r in candidates if r["uid"] is not None}, {501})
        self.assertEqual(stats["writes_game_saves"], False)

    def test_observed_uid_must_match_historic_reference(self):
        bad = [{"uid": 1234, "x": 0.0, "y": 1.0, "z": 0.0}]
        with self.assertRaises(AtlasError):
            build_atlas(reference(), bad)

    def test_projected_uid_must_not_collide(self):
        bad = [{"uid": 11, "x": 0.0, "y": 6.0, "z": 0.0}]
        with self.assertRaises(AtlasError):
            build_atlas(reference(), bad)

    def test_rejects_duplicate_xyz(self):
        bad_ref = reference() + [{"zone": "hall", "uid": 999, "x": 0, "y": 1, "z": 0}]
        with self.assertRaises(AtlasError):
            build_atlas(bad_ref)

    def test_rejects_unexpected_coordinate(self):
        with self.assertRaises(AtlasError):
            build_atlas(reference(), [{"uid": 500, "x": 999, "y": 6, "z": 0}])

    def test_assign_roles_prioritizes_installed(self):
        atlas, _ = build_atlas(reference(), observed())
        roles = [
            {"rack_id": "CORE-1", "zone": "F1", "role": "Core"},
            {"rack_id": "SAN-1", "zone": "F2", "role": "SAN"},
            {"rack_id": "DMZ-1", "zone": "DMZ", "role": "Firewall"},
        ]
        rows = assign_roles(atlas, roles)
        assigned = [r for r in rows if r["assigned"]]
        self.assertEqual(len(assigned), 3)
        self.assertTrue(all(r["installed"] for r in assigned))

    def test_designer_room_role_is_explicitly_forbidden(self):
        atlas, _ = build_atlas(reference())
        for name in ("OTHER", "other", "designer room", "designer_room"):
            with self.subTest(name=name):
                with self.assertRaisesRegex(AtlasError, "DESIGNER_ROOM_PROTECTED_NO_PLACEMENT"):
                    assign_roles(atlas, [{"rack_id": "FORBIDDEN-1", "zone": name}])

    def test_no_extra_roles_in_small_zone(self):
        atlas, _ = build_atlas(reference())
        with self.assertRaises(AtlasError):
            assign_roles(atlas, [
                {"rack_id": "D1", "zone": "DMZ"},
                {"rack_id": "D2", "zone": "DMZ"},
            ])

class HeaderTests(unittest.TestCase):
    def test_parses_only_header(self):
        data = bytes([0]) + struct.pack("<iiii", 11, -1, 1, 0) + b"\x0b"
        with tempfile.TemporaryDirectory() as td:
            path = Path(td, "synthetic.save")
            path.write_bytes(data)
            result = inspect_header(path)
            self.assertEqual(result["root_id"], 11)
            self.assertEqual(result["bytes"], len(data))

    def test_rejects_unknown_file(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td, "invalid.save")
            path.write_bytes(b"not NRBF")
            with self.assertRaises(SaveHeaderError):
                inspect_header(path)

if __name__ == "__main__":
    unittest.main()
