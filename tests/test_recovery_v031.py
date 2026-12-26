"""Exercise the cold-start boundary, saturation, and desktop model contract."""
from dataclasses import replace
import json
from pathlib import Path
import unittest

from electronics.microsystem import DEFAULT_MICROSYSTEM
from expando import (ARRAY_CASE, EXPANDO_COMPRESSION, DirectFeed,
                     design_expando_operating_point, direct_array, optimize_expando,
                     low_loss_point, high_return_point, screen_low_drive, STARTUP_MARGIN)
from live_runtime import LiveSession

ROOT = Path(__file__).resolve().parents[1]


def run(op, times):
    now = 0.
    session = LiveSession(op, clock=lambda: now)
    for now in times:
        result = session.advance()
    return result


class RecoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.op = design_expando_operating_point()

    def test_cold_start_needs_voltage_and_power(self):
        old = direct_array(replace(EXPANDO_COMPRESSION, repetition_hz=8),pooled=False)
        weak = direct_array(ARRAY_CASE, microsystem=replace(
            DEFAULT_MICROSYSTEM, harvester_dc_voltage_assumed_v=.5))
        for op in (old, weak):
            with self.subTest(startup=op['startup']):
                s = run(op, [3600.])
                self.assertEqual(s['startup_status'], 'blocked')
                self.assertIsNone(s['startup_remaining_s'])
                self.assertEqual(s['current_steady_useful_recovery_W'], 0.)
                self.assertGreater(s['cumulative_blocked_harvest_J'], 0.)
                self.assertEqual(s['cumulative_useful_recovery_J'], 0.)
                self.assertAlmostEqual(s['energy_residual_J'], 0., delta=1e-9)

    def test_cold_start_no_credit_until_funded(self):
        op = self.op
        start = op['startup']
        s = run(op, [start['delay_s'] / 2])
        self.assertEqual(s['startup_status'], 'charging')
        self.assertAlmostEqual(s['cumulative_startup_debit_J'], start['total_reserve_J']/2, places=13)
        self.assertEqual(s['current_storage_or_aux_delivery_W'], 0.)
        self.assertEqual(s['cumulative_useful_recovery_J'], 0.)
        self.assertEqual(s['current_managed_recovery_W'], 0.)
        self.assertEqual(s['battery_delta_J'], 0.)

    def test_split_steps_and_disjoint_losses(self):
        single = run(self.op, [20.])
        split = run(self.op, [0., 3., 5.7, 5.8, 5.9, 6., 9., 20.])
        for key in ('buffer_energy_J','battery_delta_J','cumulative_buffer_sense_loss_J',
                    'cumulative_charger_loss_J','cumulative_startup_debit_J',
                    'cumulative_useful_recovery_J','cumulative_buffer_leak_J'):
            self.assertAlmostEqual(single[key], split[key], delta=1e-12)
            self.assertGreater(single[key], 0.)
        raw = sum(single[k] for k in (
            'cumulative_startup_debit_J', 'cumulative_micro_frontend_esr_loss_J',
            'cumulative_micro_pmic_conversion_loss_J', 'cumulative_micro_pmic_bias_J',
            'cumulative_micro_trigger_energy_J', 'cumulative_managed_recovery_energy_J'))
        self.assertAlmostEqual(single['cumulative_receiver_raw_energy_J'], raw, delta=1e-15)
        self.assertAlmostEqual(single['cumulative_useful_recovery_J'],
                               single['battery_delta_J'] + single['buffer_energy_J'], places=14)
        self.assertAlmostEqual(single['energy_residual_J'], 0., delta=1e-10)

    def test_tuned_profile_and_desktop_parity(self):
        profiles = json.loads((ROOT/'assets/profiles.json').read_text())['profiles']
        for rate in (8, 256):
            result = optimize_expando(rate)
            op = result['operating']
            self.assertEqual(high_return_point(rate)['compression'], op['compression'])
            initial = design_expando_operating_point(rate)
            self.assertAlmostEqual(op['input_W'], initial['input_W'])
            self.assertAlmostEqual(op['pulse_drive_W'], initial['pulse_drive_W'])
            self.assertEqual(op['bubble_array']['total_event_rate_hz'], 224*rate)
            self.assertGreater(result['useful_recovery_W'], LiveSession._useful_recovery_rate(initial))
            self.assertLess(result['instantaneous_loss_pct'], LiveSession._loss_pct(initial))
            self.assertLess(result['useful_recovery_W'], op['pulse_drive_W'])
            self.assertEqual(result['target_0p01_loss_met'], rate == 8)
            self.assertEqual(result['target_0p01_recovery_met'], rate == 256)
            self.assertAlmostEqual(result['useful_recovery_W'],
                                   max(r['useful_recovery_W'] for r in result['trials'] if 'rejected' not in r))
            library = [p for p in profiles if p['rate_hz']==rate and not p['low_loss']]
            self.assertEqual(len(library), sum('rejected' not in row for row in result['trials']))
            best, = [p for p in library if p['tuned']]
            self.assertAlmostEqual(best['useful_w']/result['useful_recovery_W'], 1., delta=.002)
            self.assertAlmostEqual(best['startup_s']/op['startup']['delay_s'], 1., delta=.002)
            s = run(op, [3600.])
            self.assertAlmostEqual(best['checkpoints'][3]['recovered_j']/s['cumulative_useful_recovery_J'], 1., delta=.002)
            self.assertGreater(s['current_ideal_full_pulse_return_gap_W'], 0.)
            self.assertFalse(s['cumulative_achieved_break_even'])

    def test_low_loss_matches_screened_minimum_and_original_run(self):
        profiles = json.loads((ROOT/'assets/profiles.json').read_text())['profiles']
        for rate in (8, 256):
            trials, best = screen_low_drive(rate)
            low = low_loss_point(rate)
            self.assertEqual(low['compression'], best['compression'])
            preset, = [p for p in profiles if p['rate_hz'] == rate and p['low_loss']]
            self.assertAlmostEqual(preset['deficit_w'], min(
                t['deficit_W'] for t in trials if 'rejected' not in t), delta=1e-8)
            bank = low['startup']
            self.assertGreaterEqual(bank['input_after_esr_W_pooled'],
                                    STARTUP_MARGIN * bank['minimum_input_W_pooled'])
            self.assertEqual(low['bubble_array']['total_event_rate_hz'], 224*rate)
            s = run(low, [640.81])
            before = run(design_expando_operating_point(rate), [640.81])
            for key in ('source_energy_J','cumulative_converter_loss_energy_J'):
                self.assertEqual(s[key], before[key])
            self.assertGreater(s['cumulative_useful_recovery_J'], 0)
            self.assertGreater(s['cumulative_net_balance_J'], before['cumulative_net_balance_J'])
            self.assertAlmostEqual(-s['cumulative_net_balance_J'],
                s['cumulative_converter_loss_energy_J'] + s['cumulative_array_loss_J'], delta=1e-9)
            if rate == 8:
                self.assertAlmostEqual(-before['cumulative_net_balance_J'], 3.24019, places=4)
                self.assertAlmostEqual(-s['cumulative_net_balance_J'], 1.44928, places=4)

    def test_switch_to_high_return_is_explicit_and_does_not_reset_loss(self):
        clock = [0.]
        low = low_loss_point()
        high = optimize_expando()['operating']
        sim = LiveSession(low, clock=lambda: clock[0])
        clock[0] = 6.
        cold = sim.advance()
        self.assertFalse(sim.apply_if_better(high)[0])
        applied, switched = sim.apply_if_better(high, objective='return')
        self.assertTrue(applied)
        self.assertEqual(cold['cumulative_startup_debit_J'], switched['cumulative_startup_debit_J'])
        clock[0] = 60.
        warm = sim.advance()
        applied, back = sim.apply_if_better(low)
        self.assertTrue(applied)
        self.assertEqual(warm['cumulative_net_balance_J'], back['cumulative_net_balance_J'])
        clock[0] = 600.
        self.assertAlmostEqual(sim.advance()['energy_residual_J'], 0., delta=1e-8)

    def test_wave_budget_is_independent_of_ringdown_duration(self):
        longer = direct_array(replace(ARRAY_CASE, duration_s=500e-6))
        self.assertEqual(longer['bubble']['coherent_wave_scale'], self.op['bubble']['coherent_wave_scale'])
        for op in [longer, self.op]:
            audit = op['event_budget']
            self.assertLess(abs(audit['ode_residual_J'])/audit['input_J'], 1e-4)
            self.assertAlmostEqual(audit['input_J'], audit['rectified_J'] +
                                   sum(audit['sinks_J'].values()) + audit['ode_residual_J'], delta=1e-16)

    def test_dc_path_must_be_passive(self):
        for r in (-1, 100, float('nan')):
            with self.assertRaises(ValueError):
                DirectFeed(path_resistance_ohm=r).electrical()
