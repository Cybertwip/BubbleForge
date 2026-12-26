"""Regression checks for the 0.32 installation. No gain from idle branches."""
import unittest
from dataclasses import replace
from math import isclose
from electronics.distribution import FEEDER
from expando import (at_bus_load, direct_array, low_drive_case, low_loss_point,
                     high_return_point, low_drive_screen, BUS_LOADS_W)
from live_runtime import LiveSession


def snapshot(op, t):
    now = 0.
    sim = LiveSession(op, clock=lambda: now)
    now = t
    return sim.advance()


class PooledTests(unittest.TestCase):
    def test_shared_startup_is_fully_paid(self):
        pooled = low_loss_point()
        case = replace(low_drive_case(8,33,138),pulse_sigma_s=.45e-6,wall_impedance_pa_s_m=2200.)
        old = direct_array(case,pooled=False)
        self.assertEqual(old['receiver_raw_W'], pooled['receiver_raw_W'])
        self.assertEqual(old['controller_bus_W'], pooled['controller_bus_W'])
        self.assertEqual(snapshot(old,300.)['startup_status'],'blocked')
        self.assertEqual(pooled['microsystem']['pmic_count'],1)
        self.assertEqual(pooled['bubble_array']['bank_count'],7)
        self.assertAlmostEqual(pooled['startup']['total_reserve_J']*7,old['startup']['total_reserve_J'])
        self.assertAlmostEqual(pooled['microsystem']['frontend_esr_loss_W'],
                               old['microsystem']['frontend_esr_loss_W']*7,delta=1e-17)
        before = snapshot(pooled,pooled['startup']['delay_s']*.99)
        self.assertEqual(before['cumulative_useful_recovery_J'],0.)
        self.assertAlmostEqual(before['cumulative_startup_debit_J'],.99*pooled['startup']['total_reserve_J'])
        finer = direct_array(replace(case, steps_per_sigma=16))
        self.assertIsNone(low_drive_screen(finer))
        self.assertTrue(isclose(LiveSession._useful_recovery_rate(pooled),
                                LiveSession._useful_recovery_rate(finer),rel_tol=1e-5))

    def test_sub_milliwatt_requires_a_load_tradeoff(self):
        low = low_loss_point()
        for bus, expected in zip(BUS_LOADS_W,(.81796857,.30443693,.24202962)):
            op = at_bus_load(low,bus)
            s = snapshot(op,361.65)
            self.assertEqual(s['converter_output_W'],bus)
            self.assertEqual(s['steady_below_1mW'],bus!=72)
            self.assertAlmostEqual(-s['cumulative_net_balance_J'],expected,places=7)
            self.assertAlmostEqual(s['cumulative_useful_recovery_J'],.004718932,places=8)
            self.assertEqual(op['bubble_array']['total_event_rate_hz'],1792)
            self.assertAlmostEqual(op['main_load_W']+s['array_draw_W'],bus)
            self.assertAlmostEqual(s['energy_residual_J'],0.,delta=1e-9)
            fuse = replace(FEEDER,common_ohm=.0232).solve(watts=bus)
            self.assertEqual(fuse['loss_W']-s['array_net_W'] < .001,bus==4)
            self.assertFalse(snapshot(at_bus_load(high_return_point(),bus),361.65)['steady_below_1mW'])
        self.assertEqual(low['converter_output_W'],72)
        for bad in (None, True, 0, 8, 24.5, '24'):
            with self.assertRaises(ValueError):
                at_bus_load(low,bad)
