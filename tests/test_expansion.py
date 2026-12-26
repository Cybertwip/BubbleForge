"""Numerical and energy regressions for the independent expansion study."""
from dataclasses import replace
import json
from math import pi
from pathlib import Path
import unittest

import numpy as np

from expando import low_loss_point
from physics.expansion import (EARTH_G, MACH_LIMIT, SHAPED_SCALE_M_S, first_expansion,
                               gravity_scales, pulse, radius_bound, storage, target_injection)
from physics.forced_compression import CompressionCase, simulate_compression

ROOT = Path(__file__).resolve().parents[1]


class PlasmaGrowth(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.op = low_loss_point()
        cls.s = CompressionCase(**cls.op['compression'])
        cls.table = json.loads((ROOT/'assets'/'expansion.json').read_bytes())
        cls.ref = first_expansion(cls.s, cls.s.plasma_source_j)

    def test_turning_point_matches_existing_cell(self):
        p = self.ref
        self.assertTrue(p['peak'])
        self.assertAlmostEqual(p['radius_m']/self.op['bubble']['maximum_radius_m'], 1., delta=2e-6)
        self.assertAlmostEqual(p['volume_ratio'], 5.2876, delta=.0001)
        self.assertAlmostEqual(p['heat_j']*1e9, 76.245, delta=.0001)
        self.assertAlmostEqual(p['stored_j']*1e9, 41.038, delta=.001)
        self.assertAlmostEqual(p['bond'], self.op['bubble_array']['peak_expansion']['bond'], delta=1e-8)
        self.assertGreater(p['lossless_bound_m'], p['radius_m'])

    def test_growth_not_clamped_to_live_limits(self):
        larger = first_expansion(self.s, 2*self.s.plasma_source_j)
        self.assertGreater(larger['radius_m'], 2*self.s.radius_m)
        self.assertGreater(larger['stored_j'], 2*self.ref['stored_j'])
        self.assertLess(larger['stored_j'], larger['heat_j'])
        self.assertEqual(larger['status'], 'Beyond live screen')
        invalid = simulate_compression(replace(self.s, plasma_source_j=2*self.s.plasma_source_j))
        self.assertFalse(invalid['valid'])
        self.assertEqual(invalid['receiver_rectified_j'], 0.)

    def test_timing_confinement_and_cooling_affect_growth(self):
        for shaped in (False, True):
            width, budget, heat = pulse(self.s, .02, shaped, SHAPED_SCALE_M_S)
            t = np.linspace(0., width, 10001)
            power = [heat['heat_power_at'](v) for v in t]
            integral = (np.trapezoid if hasattr(np, 'trapezoid') else np.trapz)(power, t)
            self.assertAlmostEqual(integral/budget, 1., delta=1e-8)
        cold = first_expansion(replace(self.s, plasma_confinement_fraction=0.), .01)
        fast = first_expansion(replace(self.s, plasma_cooling_time_s=1e-6), self.s.plasma_source_j)
        self.assertEqual(cold['heat_j'], 0.)
        self.assertLess(cold['radius_m'], fast['radius_m'])
        self.assertLess(fast['radius_m'], self.ref['radius_m'])

    def test_hydrostatic_impulse_and_gravity_reversal(self):
        p = self.ref
        g = gravity_scales(self.s, self.table['capillary_m'])
        self.assertAlmostEqual(g['bond'], 1.)
        self.assertLess(g['zeta'], .00031)
        self.assertAlmostEqual(g['hydrostatic_span_pa'], 2*self.s.surface_tension_n_m/self.table['capillary_m'])
        self.assertGreater(p['excess_impulse_ns'], 0.)
        added_mass = self.s.liquid_density*(4*pi*p['radius_m']**3/3)/2
        self.assertAlmostEqual(added_mass*p['velocity_m_s']/p['impulse_ns'], 1., delta=1e-8)
        opposite = first_expansion(self.s, self.s.plasma_source_j, gravity=-EARTH_G)
        for k in ('rise_m', 'impulse_ns', 'velocity_m_s'):
            self.assertAlmostEqual(opposite[k]/p[k], -1., delta=1e-7)
        self.assertAlmostEqual(opposite['radius_m']/p['radius_m'], 1., delta=1e-8)
        weightless = first_expansion(self.s, self.s.plasma_source_j, gravity=0.)
        for k in ('rise_m','bond','zeta','hydrostatic_j','impulse_ns','translation_j'):
            self.assertEqual(weightless[k], 0.)

    def test_cubic_volume_scaling_and_inversion(self):
        self.assertEqual(storage(self.s, self.s.radius_m), 0.)
        self.assertAlmostEqual(storage(self.s, .002)/storage(self.s, .001), 8., delta=.02)
        for r in (2*self.s.radius_m, .001, self.table['capillary_m']):
            self.assertAlmostEqual(radius_bound(self.s, storage(self.s, r))/r, 1., places=10)

    def test_mach_stop_not_a_peak_and_step_refinement(self):
        e = self.table['capillary_injection_j']
        stopped = first_expansion(self.s, e)
        self.assertFalse(stopped['peak'])
        self.assertEqual(stopped['status'], 'Mach limit')
        self.assertAlmostEqual(stopped['mach'], MACH_LIMIT, delta=1e-8)
        self.assertLess(stopped['heat_j'], stopped['planned_heat_j'])
        resolved = first_expansion(self.s, e, shaped=True, refinement=2)
        self.assertTrue(resolved['peak'])
        self.assertAlmostEqual(resolved['bond'], 1., delta=1e-5)
        self.assertLess(resolved['mach'], .08)
        self.assertEqual(resolved['status'], 'Geometry exceeded')
        self.assertLess(abs(resolved['residual_j'])/resolved['heat_j'], .005)

    def test_exported_sweep_closes_at_every_completed_peak(self):
        data = self.table
        self.assertEqual(data['added_electrical_credit_j'], 0.)
        self.assertEqual(data['shaped_scale_m_s'], SHAPED_SCALE_M_S)
        self.assertEqual(len(data['studies']), 4)
        for series in data['studies']:
            prev = self.s.radius_m
            for p in series['points']:
                expected = (p['source_j']+self.s.pulse_energy_j+self.s.active_wave_source_j)*224*8*1.1
                self.assertAlmostEqual(p['array_w'], expected)
                if not p['peak']:
                    self.assertEqual(p['status'], 'Mach limit')
                    continue
                self.assertGreater(p['radius_m'], prev)
                self.assertLess(p['radius_m'], p['lossless_bound_m'])
                prev = p['radius_m']
                outgoing = sum(p[k] for k in ('stored_j','radial_kinetic_j','translation_j',
                               'hydrostatic_j','cooling_j','hot_j','wall_j','viscous_j','radiation_j'))
                net = p['heat_j']+p['wave_work_j']
                self.assertAlmostEqual(net-outgoing, p['residual_j'], delta=1e-16)
                self.assertLess(abs(p['residual_j'])/p['heat_j'], .01)

    def test_reject_invalid_parameters(self):
        for param in (-1, True, float('inf'), float('nan')):
            with self.assertRaises(ValueError):
                first_expansion(self.s, param)
        with self.assertRaises(ValueError):
            first_expansion(self.s, .01, shaped=True, duration_scale_m_s=0.)
        with self.assertRaises(ValueError):
            target_injection(self.s, self.s.radius_m, (.01, .1))
