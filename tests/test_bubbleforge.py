"""Physical state, wiring, numerical convergence and independent SPICE checks."""
import csv
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from tools.bubbleforge import board_parameters, energy, pulse, simulate, sweep

ROOT = Path(__file__).resolve().parents[1]
HW = ROOT / 'hardware'


class BoardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = board_parameters()
        cls.doc = simulate(cls.p)
        cls.events = cls.doc['events']

    def test_asset_matches_board(self):
        self.assertEqual(self.doc, json.loads((ROOT / 'assets/bubbleforge.json').read_text()))
        self.assertEqual(self.doc['model'], 'Bubble Forge Rev B')
        self.assertFalse(self.doc['hardware_validated'])
        self.assertEqual(self.doc['external_replenishment_j'], 0.)
        self.assertEqual(self.p.set_ohm, 365000)
        self.assertAlmostEqual(self.p.half_s * 1e6, 29.2)
        self.assertAlmostEqual(self.p.ctrl_f * 1e6, 1.2)
        self.assertAlmostEqual(self.p.tank_f * 1e6, 8.)
        self.assertAlmostEqual(self.doc['initial_j'] * 1e6, 115.)
        self.assertEqual(len(self.events), 79)
        self.assertAlmostEqual(self.events[0]['cycle']['fraction'], .963269, places=6)

    def test_project_files_share_the_same_identity(self):
        stem = 'Bubble Forge'
        for kind in ('pro', 'sch', 'pcb', 'sym'):
            path = HW / f'{stem}.kicad_{kind}'
            self.assertEqual(list(HW.rglob(f'*.kicad_{kind}')), [path])
        project = json.loads((HW / f'{stem}.kicad_pro').read_text())
        self.assertEqual(project['meta']['filename'], f'{stem}.kicad_pro')
        sheet = (HW / f'{stem}.kicad_sch').read_text()
        self.assertIn(f'(uuid "{project["sheets"][0][0]}")', sheet)
        self.assertIn(f'(project "{stem}"', sheet)
        pcb = (HW / f'{stem}.kicad_pcb').read_text()
        self.assertIn(f'(sheetfile "{stem}.kicad_sch")', pcb)
        self.assertIn(f'"{stem.upper()}"', pcb)
        self.assertIn(f'/{stem}.kicad_sym', (HW / 'sym-lib-table').read_text())

    def test_pin_map_and_substitution_guards(self):
        with (HW / 'connections.csv').open(newline='') as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 56)
        self.assertEqual(len({r['net'] for r in rows}), 11)
        self.assertEqual(len({r['reference'] for r in rows}), 27)
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            for name in ['BOM.csv', 'connections.csv']:
                shutil.copyfile(HW / name, work / name)
            for name, before, after in [('connections.csv', 'passive,FRET', 'passive,GND'),
                                         ('BOM.csv', 'AO3400A', 'uncharacterized')]:
                original = (HW / name).read_text()
                (work / name).write_text(original.replace(before, after))
                with self.assertRaises(ValueError):
                    board_parameters(work)
                (work / name).write_text(original)

    def test_continuity_and_balance_including_control(self):
        p = self.p
        last = [p.precharge_v, 0., 0., p.precharge_v]
        previous = self.doc['initial_j']
        for event in self.events:
            c = event['cycle']
            self.assertEqual([*c['trace'][0][1:], event['control_v'][0]], last)
            self.assertEqual(c['reset_j'], 0.)
            self.assertGreater(event['load_j'], 0.)
            self.assertEqual(len(c['trace']), len(event['control_v']))
            t0 = -1.
            start = previous
            for (t, v1, v2, i), vctrl in zip(c['trace'], event['control_v']):
                self.assertGreater(t, t0)
                self.assertGreater(vctrl, p.cutoff_v)
                stored = (energy(p.tank_f, v1) + energy(p.load_f, v2)
                          + energy(p.inductance_h, i) + energy(p.ctrl_f, vctrl))
                self.assertLessEqual(stored, previous + 1e-16)
                t0, previous = t, stored
            last = [v1, v2, i, vctrl]
            self.assertEqual(i, 0.)
            self.assertAlmostEqual(t, 4*p.half_s, places=15)
            self.assertAlmostEqual(previous, event['remaining_j'], places=15)
            self.assertAlmostEqual(start - previous, event['loss_j'], delta=1e-14)
            self.assertAlmostEqual(c['sent_j'] - c['returned_j'], c['initial_j'] - c['final_j'], places=15)
            measured = [event['control_loss_j'], event['clamp_j'], event['switching_j'],
                        c['conduction_j'], c['hold_loss_j']]
            self.assertTrue(all(x > 0. for x in measured))
            self.assertAlmostEqual(event['loss_j'], sum(measured), places=15)
        self.assertAlmostEqual(sum(e['loss_j'] for e in self.events) + previous,
                               self.doc['initial_j'], delta=1e-13)
        self.assertLess(self.doc['next_control_v'], p.cutoff_v)
        self.assertGreater(self.events[-1]['control_v'][-1], p.cutoff_v)

    def test_convergence_and_gate_delays(self):
        p = self.p
        for event in self.events[::13]:
            c = event['cycle']
            state = (*c['trace'][0][1:3], event['control_v'][0])
            fine, _ = pulse(p, state, step_s=0.025e-6)
            self.assertAlmostEqual(event['loss_j'], fine['loss_j'], delta=1e-14)
            self.assertAlmostEqual(c['fraction'], fine['cycle']['fraction'], delta=1e-8)
        self.assertGreater(self.events[0]['conduction_s'][0], p.half_s)
        self.assertLess(self.events[-1]['conduction_s'][0], p.half_s)
        self.assertGreater(self.events[-1]['cycle']['resistance_ohm'],
                           self.events[0]['cycle']['resistance_ohm'])

    def test_inductor_and_capacitance_sweep(self):
        with (ROOT / 'research/bubbleforge_corners.csv').open(newline='') as f:
            rows = list(csv.reader(f))[1:]
        self.assertEqual(rows, [[str(x) for x in row] for row in sweep(self.p)])
        actual = [float(r[3]) for r in rows if r[2] == '365']
        self.assertEqual(len(actual), 9)
        self.assertLess(min(actual), 82.)
        self.assertLess(max(actual), 97.)

    @unittest.skipUnless(shutil.which('ngspice'), 'ngspice unavailable')
    def test_independent_switched_simulation(self):
        run = subprocess.run(['ngspice', '-b', ROOT / 'circuits/BubbleForge.cir'],
                             capture_output=True, check=True, text=True)
        values = {k: float(v) for k, v in re.findall(r'^(\w+)\s+=\s+([-+e.\d]+)', run.stdout, re.M)}
        first = self.events[0]
        c = first['cycle']
        self.assertAlmostEqual(values['fraction'], c['fraction'], delta=.002)
        self.assertAlmostEqual(values['loss'], first['loss_j'], delta=.03e-6)
        self.assertAlmostEqual(values['peak'], c['peak_a'], delta=.002)
        self.assertAlmostEqual(values['control'], first['control_v'][-1], delta=.005)
        self.assertAlmostEqual(values['residual'], c['trace'][-1][2], delta=.01)

