import csv
import json
from math import isclose
from pathlib import Path
import re
import shutil
import subprocess
import unittest

from tools.return5 import cycle, report

ROOT = Path(__file__).resolve().parents[1]


class ReturnTest(unittest.TestCase):
    def test_asset_closure_and_sign(self):
        data = report()
        self.assertEqual(data, json.loads((ROOT/'assets/return5.json').read_text()))
        for r in data['cases'] + data['delay_sweep']:
            self.assertAlmostEqual(r['initial_j']-r['final_j'],r['loss_j'],15)
            self.assertAlmostEqual(r['sent_j']-r['returned_j'],r['loss_j'],15)
            self.assertGreater(r['loss_j'],0)
        ref = data['cases'][0]
        self.assertAlmostEqual(ref['fraction'],.7273,4)
        self.assertTrue(any(r['fraction']<.5 for r in data['cases']))
        self.assertGreater(ref['returned_j'],ref['loss_j'])
        for r in data['cases']:
            t,v1,v2,i = zip(*r['trace'])
            self.assertTrue(all(a<b for a,b in zip(t,t[1:])))
            self.assertLess(min(i),0)
            self.assertGreater(max(i),0)
            e = [r['tank_f']*a*a/2+r['load_f']*b*b/2+r['inductance_h']*c*c/2
                 for a,b,c in zip(v1,v2,i)]
            self.assertTrue(all(a+1e-16>=b for a,b in zip(e,e[1:])))
            self.assertAlmostEqual(e[-1]-r['reset_j'],r['final_j'],15)

    def test_limits(self):
        self.assertAlmostEqual(cycle(diode=0,resistance=0,hold=0)['fraction'],1.,12)
        self.assertLess(cycle(hold=2.)['fraction'],.5)
        self.assertLess(cycle(hold=10.)['returned_j'],0.)
        for case in (dict(resistance=-1.),dict(diode=5),dict(hold=float('nan')),
                     dict(inductance=0),dict(resistance=100)):
            with self.assertRaises(ValueError):
                cycle(**case)

    def test_actual_pin_polarity(self):
        with (ROOT/'hardware/return5/connections.csv').open() as csv_file:
            nets = {r['reference']+'.'+r['pin']:r['net'] for r in csv.DictReader(csv_file)}
        for ref,targets in {'C1':'TANK GND','C2':'LOAD GND','J1':'TANK GND',
                'J2':'SEND COM RECLAIM','J3':'LOAD RESET','L1':'TANK COM','D1':'LOAD SEND',
                'D2':'RECLAIM LOAD','R1':'RESET GND','TP1':'TANK','TP2':'LOAD','TP3':'GND'}.items():
            for n,net in enumerate(targets.split(),1):
                self.assertEqual(nets.pop(f'{ref}.{n}'),net)
        self.assertFalse(nets)

    @unittest.skipUnless(shutil.which('ngspice'),'ngspice unavailable')
    def test_exponential_diode(self):
        result = subprocess.run(['ngspice','-b',ROOT/'circuits/Return5.cir'],capture_output=True,
                                check=True,text=True)
        values = {k:float(v) for k,v in re.findall(r'^(\w+)\s+=\s+([-+e.\d]+)',result.stdout,re.M)}
        self.assertGreater(values['returned'],values['loss'])
        self.assertLess(values['cleared'],.001)
        self.assertLess(values['final'],values['before'])
        self.assertTrue(isclose(values['fraction'],cycle()['fraction'],abs_tol=.04))
