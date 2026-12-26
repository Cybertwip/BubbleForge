"""The 96-head interface, physical sites and schedule must identify the same channels."""
import csv
import json
from pathlib import Path
import re
import unittest
from collections import defaultdict

from tools.expansion_hardware import design

HW = Path(__file__).resolve().parents[1]/'hardware'/'expansion96'


def read(name):
    with (HW/(name+'.csv')).open(newline='') as f:
        return list(csv.DictReader(f))


class ExpansionHardwareTest(unittest.TestCase):
    def setUp(self):
        self.pin = {}
        self.by_port = {}
        self.net = defaultdict(list)
        for r in read('connections'):
            key = r['reference']+'.'+r['pin']
            self.assertNotIn(key, self.pin)
            self.pin[key] = r['net']
            self.by_port[r['reference'],r['function']] = r['net']
            self.net[r['net']].append(r)

    def test_bom(self):
        parts = [r['Reference'] for r in read('parts')]
        self.assertEqual(len(parts),811)
        self.assertCountEqual(parts, {key.split('.')[0] for key in self.pin})
        self.assertCountEqual(parts,[ref for r in read('BOM') for ref in r['References'].split()])
        for r in read('BOM'):
            self.assertEqual(int(r['Qty']),len(r['References'].split()))
        self.assertEqual(len(self.net),1397)
        for name, contacts in self.net.items():
            self.assertGreaterEqual(len(contacts),2,name)
            self.assertEqual(sum(r['type'] in ('power_out','output') for r in contacts),1,name)

    def test_schedule_and_harness(self):
        slots = read('schedule')
        self.assertCountEqual((r['cell'] for r in slots),[f'CELL{i+1}' for i in range(96)])
        for slot,r in enumerate(slots):
            lane, bank = slot//3+1, slot%3+1
            i = 32*(bank-1)+lane
            self.assertEqual(int(r['bank']), bank)
            self.assertEqual(int(r['channel']), lane)
            self.assertEqual(r['cell'],f'CELL{i}')
            self.assertAlmostEqual(float(r['offset_s']),slot/768.,11)
            for ref,port,net in [(f'SEQ{bank}',f'Q{lane}',r['fire']), (f'SEQ{bank}','SYNC','FRAME'),
                    (f'LIM{bank}','OUT',r['charge_rail']), (f'SEQ{bank}','GOOD',f'GOOD{bank}'),
                    (f'CHG{i}','BANK',r['charge_rail']), (f'CHG{i}','READY',r['ready']),
                    (r['reservoir'],'POS',f'RES{i}'), (r['driver'],'READY',r['ready']),
                    (r['driver'],'FIRE',r['fire']), (r['driver'],'IN',f'RES{i}'),
                    (f'COL{bank}',f'IN{lane}',r['rectified']), ('OR1',f'IN{bank}',f'RAW{bank}')]:
                self.assertEqual(self.by_port[ref,port],net)
        harness = read('harness')
        self.assertEqual(len(harness),768)
        self.assertEqual(len({(r['pod'],r['way']) for r in harness}),768)
        for r in harness:
            for end in ('carrier','remote'):
                self.assertEqual(self.pin[r[end]], r['net'])
                self.assertEqual(re.search(r'\d+',r[end])[0], r['pod'][4:])
        for site, tile in zip(read('receiver_sites'),read('tiles'),strict=True):
            self.assertEqual([site[k] for k in ('tile','shell','index')],list(tile.values())[:3])
            self.assertEqual(tile['positive'],self.by_port[tile['shell'],'AC'])

    def test_models_registered_in_rack_coordinates(self):
        board = (HW/'BubbleForge96.kicad_pcb').read_text()
        locations = {}
        for fp in board.split('(footprint "')[1:]:
            if not re.search('Expansion(Pod|Frame)[.]wrl',fp):
                continue
            x,y = map(float,re.search(r'\(at ([-.\d]+) ([-.\d]+)\)',fp).groups())
            ref = re.search(r'"Reference" "(\w+)"',fp)[1]
            dx,dy,z = map(float,re.search(r'Expansion(?:Pod|Frame).wrl" \(offset \(xyz ([^)]*)',fp)[1].split())
            locations[ref] = (x+dx,-y+dy,z)
        self.assertEqual(len(locations),97)
        for r in read('chambers'):
            offset = locations[r['cell']]
            for k,a,b in zip('xyz',offset,locations['J1']):
                self.assertAlmostEqual(a-b,float(r[k+'_mm']),5)

    def test_budget(self):
        d = json.loads((HW/'power.json').read_text())
        self.assertEqual(d,design())
        self.assertLess(d['total_drive_w'],d['bus_w'])
        self.assertLess(d['ideal_recharge_s'],d['frame_s'])
        self.assertLess(d['event_debit_j'],d['available_swing_j'])
        self.assertEqual(d['added_recovery_w'],0)
        self.assertAlmostEqual(d['receiver_ceiling_w']+d['irreversible_floor_w'],d['total_drive_w'])
        self.assertEqual(len(d['receiver_bounds']),6)
        self.assertTrue(all(b['receiver_fraction_max'] < .5 for b in d['receiver_bounds']))
