"""Synthetic MS-NRBF fixtures only: no user saves or game assemblies."""
from __future__ import annotations

import csv
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from waseku_builder.save_comparison import (
    SaveCompareError, compare_saves, export_save_comparison, inspect_save_racks,
)


def _string(value):
    raw = value.encode("utf-8")
    n, prefix = len(raw), bytearray()
    while n >= 128:
        prefix.append((n & 127) | 128)
        n >>= 7
    prefix.append(n)
    return bytes(prefix) + raw


def fake_save(racks=(), servers=0, secret="not-for-export"):
    """Build minimal synthetic NRBF class/array records for safe testing."""
    data = bytearray(b"\x00" + struct.pack("<iiii", 1, -1, 1, 0))
    next_id = 1

    def uid():
        nonlocal next_id
        n = next_id
        next_id += 1
        return n

    def klass(name, fields):
        data.append(5)  # ClassWithMembersAndTypes
        data.extend(struct.pack("<i", uid()))
        data.extend(_string(name) + struct.pack("<i", len(fields)))
        for key, _bt, _pt in fields:
            data.extend(_string(key))
        for _key, bt, _pt in fields:
            data.append(bt)
        for _key, bt, pt in fields:
            if bt == 0:
                data.append(pt)
        data.extend(struct.pack("<i", 1))  # Library ID

    klass("SaveRoot", [
        ("rackMountObjectData", 2, None),
        ("networkData", 2, None), ("playerName", 2, None),
    ])
    klass("RackList", [("_size", 0, 8), ("_items", 2, None)])
    data.extend(struct.pack("<i", len(racks)))
    data.append(16)  # ArraySingleObject
    data.extend(struct.pack("<ii", uid(), len(racks)))
    for rack_uid, xyz in racks:
        klass("InteractObjectData", [("uid", 0, 8), ("position", 2, None)])
        data.extend(struct.pack("<i", rack_uid))
        klass("UnityEngine.Vector3", [
            ("x", 0, 11), ("y", 0, 11), ("z", 0, 11),
        ])
        data.extend(struct.pack("<fff", *xyz))
    klass("Network", [("servers", 2, None)])
    klass("ListOfServers", [("_size", 0, 8), ("_items", 2, None)])
    data.extend(struct.pack("<i", servers))
    data.append(16)
    data.extend(struct.pack("<ii", uid(), servers))
    for _ in range(servers):
        data.append(10)  # ObjectNull placeholder
    data.append(6)  # BinaryObjectString
    data.extend(struct.pack("<i", uid()) + _string(secret))
    data.append(11)  # MessageEnd
    return bytes(data)


class SaveComparisonTests(unittest.TestCase):
    def files(self, directory, before, after):
        a, b = Path(directory) / "before.save", Path(directory) / "after.save"
        a.write_bytes(before)
        b.write_bytes(after)
        return a, b

    def test_one_rack_added_only(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = self.files(d, fake_save(), fake_save([(901, (12, 1, 7))]))
            report = compare_saves(a, b)
            self.assertTrue(report["summary"]["single_added_rack_candidate"])
            self.assertEqual(report["summary"]["new_rack_uid_candidate"], 901)
            self.assertEqual(report["added"][0]["zone"], "F1")
            self.assertEqual(report["summary"]["empty_second_floor_pad_uids_discovered"], 0)

    def test_rack_f2_and_dmz(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "sample.save"
            p.write_bytes(fake_save([(-9, (11, 6, 8)), (18, (25, 1, -3))]))
            result = inspect_save_racks(p)
            self.assertEqual(result["by_zone"], {"DMZ": 1, "F2": 1})
            self.assertEqual(result["racks"][-9]["zone"], "F2")

    def test_equipment_count_change_not_rack_change(self):
        with tempfile.TemporaryDirectory() as d:
            racks = [(2, (9, 1, 3))]
            a, b = self.files(d, fake_save(racks), fake_save(racks, servers=2))
            result = compare_saves(a, b)
            self.assertFalse(result["summary"]["single_added_rack_candidate"])
            self.assertEqual(result["summary"]["hardware_count_deltas"]["servers"], 2)
            self.assertEqual(result["summary"]["added_rack_count"], 0)

    def test_removed_and_moved_reported_separately(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = self.files(
                d, fake_save([(2, (4, 1, 3)), (3, (5, 1, 3))]),
                fake_save([(2, (6, 1, 3))]),
            )
            result = compare_saves(a, b)
            self.assertEqual((len(result["removed"]), len(result["moved"])), (1, 1))
            self.assertFalse(result["summary"]["single_added_rack_candidate"])

    def test_input_save_bytes_remain_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = self.files(d, fake_save(), fake_save([(2, (12, 1, 7))]))
            original = a.read_bytes(), b.read_bytes()
            export_save_comparison(compare_saves(a, b), Path(d) / "reports")
            self.assertEqual((a.read_bytes(), b.read_bytes()), original)
            self.assertEqual(
                {p.name for p in (Path(d) / "reports").iterdir()},
                {"save_rack_comparison.json", "added_racks.csv",
                 "removed_racks.csv", "moved_racks.csv"},
            )

    def test_export_omits_player_name_and_ip(self):
        with tempfile.TemporaryDirectory() as d:
            secret = "Private Person 192.0.2.10"
            a, b = self.files(
                d, fake_save(secret=secret),
                fake_save([(2, (1, 1, 1))], secret=secret),
            )
            export_save_comparison(compare_saves(a, b), Path(d) / "reports")
            content = "\n".join(p.read_text() for p in (Path(d) / "reports").iterdir())
            self.assertNotIn(secret, content)
            self.assertNotIn("192.0.2", content)

    def test_duplicate_uid_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "bad.save"
            p.write_bytes(fake_save([(5, (1, 1, 1)), (5, (2, 1, 2))]))
            with self.assertRaisesRegex(SaveCompareError, "Duplicate rack UID"):
                inspect_save_racks(p)

    def test_bad_nrbf_header_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "bad.save"
            p.write_bytes(b"Not a NRBF save")
            with self.assertRaises(SaveCompareError):
                inspect_save_racks(p)

    def test_nonfinite_position_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "nan.save"
            p.write_bytes(fake_save([(5, (float("nan"), 1, 1))]))
            with self.assertRaisesRegex(SaveCompareError, "Non-finite"):
                inspect_save_racks(p)

    def test_large_file_rejected_before_read(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "oversized.save"
            with p.open("wb") as stream:
                stream.truncate(32 * 1024 * 1024 + 1)
            with self.assertRaises(SaveCompareError):
                inspect_save_racks(p)


if __name__ == "__main__":
    unittest.main()
