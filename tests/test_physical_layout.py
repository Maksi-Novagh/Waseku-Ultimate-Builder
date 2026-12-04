"""Synthetic, game-independent tests for a conservative 2-floor rack map."""
from __future__ import annotations
import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from waseku_builder.physical_layout import (
    PhysicalPlanError, plan_physical_layout, export_physical_layout,
)
from waseku_builder.atlas import AtlasError


def pads():
    rows=[]
    for n in range(6):
        rows.append({"zone":"hall","uid":100+n,"x":10+n,"y":1,"z":1,
                     "aisleId":1,"line":0,"slot":n})
    for n in range(3):
        rows.append({"zone":"dmz","uid":300+n,"x":40+n,"y":1,"z":1,
                     "aisleId":9,"line":0,"slot":n})
    rows.append({"zone":"other","uid":999,"x":100,"y":1,"z":0})
    return rows


def installed():
    return [
       {"uid":100,"x":10,"y":1,"z":1},
       {"uid":700,"x":10,"y":6,"z":1},
       {"uid":300,"x":40,"y":1,"z":1},
    ]


def compute(n=4):
    return [{"id":f"CALC-{i+1:04d}","family": "System X" if i % 2 else "GPU",
             "server_count":15,"used_u":45,"reserved_u_for_switches":2} for i in range(n)]


class PhysicalLayoutTests(unittest.TestCase):
    def build(self, **kw):
        return plan_physical_layout(pads(),installed(),compute(),
               san_racks=2,distribution_racks=2,spine_racks=0,dmz_racks=2,**kw)

    def test_existing_are_never_reused(self):
        result=self.build()
        plan=result['placements']; obs=result['existing']
        self.assertEqual(len(plan),10)
        self.assertEqual(len(obs),3)
        self.assertEqual(result['summary']['physical_rack_count_if_all_new_added'],13)
        self.assertEqual(len(result['all_pads']),16)
        self.assertEqual(sum(r['occupancy_status']=='EXISTING_RESERVED' for r in result['all_pads']),3)
        seen={(r['zone'],r['x'],r['y'],r['z']) for r in obs}
        self.assertFalse(any((r['zone'],r['x'],r['y'],r['z']) in seen for r in plan))
        self.assertEqual(result['summary']['existing_racks_repurposed'],0)

    def test_f2_uid_is_not_guessed(self):
        result=self.build()
        f2=[r for r in result['placements'] if r['zone']=='F2']
        self.assertEqual(len(f2),4)
        self.assertTrue(all(r['pad_uid']=='' for r in f2))
        self.assertTrue(all(r['requires_runtime_uid']=='YES' for r in f2))
        self.assertTrue(all(r['pad_uid_status']=='PROJECTED_UID_UNKNOWN' for r in f2))
        self.assertEqual(result['summary']['unobserved_second_floor_pad_uids'],5)

    def test_dmz_and_other_not_reused(self):
        result=self.build()
        self.assertEqual(len([r for r in result['placements'] if r['zone']=='DMZ']),2)
        self.assertFalse(any(r['zone']=='OTHER' for r in result['placements']))
        self.assertEqual(len([r for r in result['all_pads'] if r['zone']=='OTHER']),1)
        special=[r for r in result['all_pads'] if r['zone']=='OTHER']
        self.assertEqual(special[0]['occupancy_status'], 'DESIGNER_ROOM_PROTECTED')
        self.assertEqual(result['summary']['designer_room_reference_points_protected'], 1)
        self.assertEqual(result['summary']['designer_room_placement_count'], 0)

    def test_insufficient_dmz_fails(self):
        with self.assertRaises(PhysicalPlanError):
            plan_physical_layout(pads(),installed(),compute(),
                                 san_racks=0,distribution_racks=0,spine_racks=0,dmz_racks=3)

    def test_invalid_compute_input_fails(self):
        a=compute()
        a[1]['id']=a[0]['id']
        with self.assertRaises(PhysicalPlanError):
            plan_physical_layout(pads(),installed(),a,
                                 san_racks=0,distribution_racks=0,spine_racks=0,dmz_racks=0)

    def test_disallows_observed_uid_mismatch(self):
        x=installed();x[0]['uid']=19999
        with self.assertRaises(AtlasError):
            plan_physical_layout(pads(),x,compute(),
                                 san_racks=0,distribution_racks=0,spine_racks=0,dmz_racks=0)

    def test_csv_export_is_only_proposed(self):
        result=self.build()
        with tempfile.TemporaryDirectory() as d:
            export_physical_layout(result,d)
            self.assertEqual({p.name for p in Path(d).iterdir()},
              {'physical_summary.json','physical_atlas.csv','new_rack_placements.csv','existing_racks_reserved.csv'})
            data=json.loads((Path(d)/'physical_summary.json').read_text(encoding='utf-8'))
            self.assertEqual(data['no_game_saves_written'],True)
            with (Path(d)/'new_rack_placements.csv').open(encoding='utf-8',newline='') as f:
                rows=list(csv.DictReader(f))
            self.assertEqual(len(rows),10)
            self.assertTrue(all(r['placement_state']=='PROPOSED_ONLY' for r in rows))


if __name__=='__main__': unittest.main()
