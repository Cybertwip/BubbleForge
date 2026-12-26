import csv
import json
from math import exp, isclose
from pathlib import Path
import re
import shutil
import subprocess
import unittest

from tools.return5 import cycle, report

ROOT = Path(__file__).resolve().parents[1]


class ReturnTest(unittest.TestCase):
    def test_continuous_switch_against_numeric_charge_transfer(self):
        loops = report()['loops']
        self.assertEqual([s['ideal'] for s in loops], [True, False, False])
        for run, half_life in zip(loops, (None, 197, 21)):
            with self.subTest(model=run['name']):
                c = run['cycle']
                tank, load = c['tank_f'], c['load_f']
                self.assertEqual(c['diode_v'], 0.)
                self.assertEqual(run['reset_s'], .010)

                # Integrate dq/dt = i and L di/dt = V1 - V2 - Ri with RK4
                # for a unit initial voltage difference. The switch is linear,
                # so the same transferred charge per volt works both ways.
                def rate(q, i):
                    return (1 - q/tank - q/load - c['resistance_ohm']*i)/c['inductance_h']

                steps = 2048
                h = c['half_s']/steps
                q = i = heat = 0.
                for _ in range(steps):
                    k1 = rate(q, i)
                    i2 = i + h*k1/2
                    k2 = rate(q + h*i/2, i2)
                    i3 = i + h*k2/2
                    k3 = rate(q + h*i2/2, i3)
                    i4 = i + h*k3
                    k4 = rate(q + h*i3, i4)
                    q += h*(i + 2*i2 + 2*i3 + i4)/6
                    heat += h*c['resistance_ohm']*(i*i + 2*i2*i2 + 2*i3*i3 + i4*i4)/6
                    i += h*(k1 + 2*k2 + 2*k3 + k4)/6
                self.assertAlmostEqual(i, 0., delta=1e-11)

                conductance = 0. if run['ideal'] else 1/c['leakage_ohm']
                v = 5.
                first_half = None
                for shot in range(1, 1001):
                    trough = v - v*q/tank
                    a = trough*exp(-c['hold_s']*conductance/tank)
                    b = v*q/load*exp(-c['hold_s']*conductance/load)
                    back = q*(b-a)
                    final = a + back/tank
                    residual = b - back/load
                    # C2 is cleared through R1. Only C1 survives the reset.
                    next_v = final*exp(-run['reset_s']*conductance/tank)
                    if shot == 1:
                        self.assertAlmostEqual(heat*(v*v + (b-a)**2), c['conduction_j'], 14)
                        self.assertAlmostEqual(load*residual**2/2, c['reset_j'], 14)
                        self.assertAlmostEqual(tank*(v*v-trough**2)/2, c['sent_j'], 14)
                        self.assertAlmostEqual((next_v**2-trough**2)/(v*v-trough**2), run['fraction'], 10)
                    v = next_v
                    self.assertTrue(isclose((v/5.)**2, run['retention']**shot, rel_tol=1e-9))
                    if first_half is None and (v/5.)**2 <= .5:
                        first_half = shot
                self.assertEqual(first_half, half_life)
                self.assertAlmostEqual(run['retention']**1_000_000_000, 1. if run['ideal'] else 0., 14)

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

    def test_bench_voltage_accounting(self):
        from tools.return5_measure import assess
        flat = [(0,8),(6,8)]
        r = cycle()
        args = (flat,5.,next(v for t,v,_,i in r['trace'] if t==r['half_s']),r['tank_final_v'])
        m = assess(*args,.01,0)
        self.assertAlmostEqual(m['returned_uj'],1e6*r['returned_j'])
        self.assertTrue(m['above_target'])
        self.assertFalse(assess(*args,.01,20)['above_target'])
        self.assertFalse(assess(*args,.3,0)['above_target'])
        # dQ/dV = 8 - V. Stored energy at V = 3 is 4V² - V³/3.
        self.assertAlmostEqual(assess([(0,8),(2,6),(6,2)],3,0,2,0,0)['sent_uj'],27)
        for curve in ([(0,3),(0,2)], [(0,8),(4,6)], [(1,4),(6,5)]):
            with self.assertRaises(ValueError):
                assess(curve,5.,4.,4.8,.01,0)

    def test_no_recharge(self):
        from tools.return5_sequence import report as sequences
        data = sequences()
        self.assertEqual(data,json.loads((ROOT/'research/return5_sequence.json').read_text()))
        self.assertEqual([s['first_missed_target'] for s in data['cases']],[13,10,2,1])
        for run in data['cases']:
            balance = run['initial_j']
            for event in run['events']:
                self.assertAlmostEqual(balance,event['initial_j'],15)
                self.assertGreater(event['loss_j'],0.)
                self.assertAlmostEqual(event['net_regained_j']+event['loss_j'], event['sent_j'],15)
                pulse = event['cycle']
                self.assertEqual(pulse, cycle(start=event['initial_v'], hold=run['hold_s']))
                self.assertAlmostEqual(pulse['initial_j'], balance, 15)
                self.assertAlmostEqual(pulse['sent_j'], event['sent_j'], 15)
                reset_leakage = pulse['final_j'] - event['remaining_j']
                self.assertGreater(reset_leakage, 0.)
                self.assertAlmostEqual(pulse['loss_j'] + reset_leakage, event['loss_j'], 15)
                self.assertAlmostEqual(pulse['returned_j'] - reset_leakage, event['net_regained_j'], 15)
                balance -= event['loss_j']
                self.assertAlmostEqual(balance,event['remaining_j'],15)
            self.assertLessEqual(run['events'][-1]['net_regained_j'],0.)
            self.assertEqual(run['external_replenishment_j'],0.)
