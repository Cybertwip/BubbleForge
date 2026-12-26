"""Propagation, independent power checks and synchronized export contracts."""
import json
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

from expando import DEFAULT_BUS_W, at_bus_load, low_loss_point
from live_runtime import LiveSession
from physics.acoustic_field import Monopole
from physics.forced_compression import CompressionCase


class RetardedRadiation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.op = at_bus_load(low_loss_point(), DEFAULT_BUS_W)
        cls.case = CompressionCase(**cls.op['compression'])
        cls.source = Monopole.from_case(cls.case)
        cls.profile = cls.op['bubble']['acoustic_field']

    def test_causality_spreading_and_velocity(self):
        src = self.source
        tau = np.linspace(1e-9, 80e-6, 5000)
        small = src.at(.002, tau+.002/src.c)
        self.assertLess(small['intensity_w_m2'].min(), 0.)
        for r in (.002, .006, src.shell_m):
            for x in src.at(r, [-1e-5, .99999*r/src.c]).values():
                np.testing.assert_array_equal(x, 0.)
            y = src.at(r, tau+r/src.c)
            p, v = y['pressure_pa'], y['velocity_m_s']
            np.testing.assert_allclose(r*p, .002*small['pressure_pa'], atol=1e-10)
            # Subtract the traveling term to isolate the 1/r² velocity.
            near = lambda y: y['velocity_m_s'] - y['pressure_pa']/(src.rho*src.c)
            np.testing.assert_allclose(r**2*near(y), .002**2*near(small), atol=1e-19)
            np.testing.assert_allclose(y['intensity_w_m2'], p*v)
            self.assertTrue((np.abs(p*v) <= src.c*y['density_j_m3']+1e-14).all())

    def test_radial_wave_and_energy_equations(self):
        s = self.source
        r, dr, dt = .004, 1e-7, 1e-10
        t = np.linspace(8e-6, 68e-6, 1500)
        left, right = s.at(r-dr, t), s.at(r+dr, t)
        before, after = s.at(r, t-dt), s.at(r, t+dt)
        def compare(a, b):
            self.assertLess(np.linalg.norm(a-b)/np.linalg.norm(b), .0002)
        # Linear momentum and local energy continuity, including signed flux.
        compare((right['pressure_pa']-left['pressure_pa'])/(2*dr),
                -s.rho*(after['velocity_m_s']-before['velocity_m_s'])/(2*dt))
        compare(((r+dr)**2*right['intensity_w_m2']-(r-dr)**2*left['intensity_w_m2'])/(2*dr*r**2),
                -(after['density_j_m3']-before['density_j_m3'])/(2*dt))

    def test_finite_window_flux_includes_reactive_term(self):
        # Stop partway through an oscillation, so the endpoint term matters.
        end = np.searchsorted(self.source.time_s, 14e-6)
        src = self.source
        t = src.time_s[:end]
        q, qdot = src.q[:end], src.qdot[:end]
        radius = self.case.radius_m * np.ones_like(t)
        velocity = q/radius**2
        acceleration = (qdot-2*radius*velocity**2)/radius**2
        cut = Monopole(self.case, t, radius, velocity, acceleration, 0.)
        a, b = cut.flux(.002), cut.flux(src.shell_m)
        self.assertGreater(a['reactive_delta_j'], b['reactive_delta_j'])
        self.assertGreater(a['signed_j'], b['signed_j'])
        self.assertAlmostEqual(a['outgoing_j']/b['outgoing_j'], 1., places=12)

    def test_spectral_convergence_and_energy(self):
        f = self.profile
        self.assertEqual(f['extra_recovery_j'], 0.)
        self.assertLess(f['flux_error_fraction'], 1e-5)
        for count in (32768, 65536, 131072):
            spec = self.source.spectrum(count)
            self.assertEqual(spec['peak_hz'], f['spectrum']['peak_hz'])
            self.assertEqual(spec['f95_hz'], f['spectrum']['f95_hz'])
            self.assertLess(spec['ka95'], .1)
            self.assertAlmostEqual(spec['integrated_j']/self.source.radiation_j, 1., delta=1e-5)

    def test_display_traces_resolve_rebounds_between_adaptive_steps(self):
        for p in self.profile['probes']:
            samples = np.asarray(p['samples'])
            times = np.linspace(0., self.case.duration_s, 65537) + p['delay_s']
            fields = self.source.at(p['radius_m'], times)
            for k, column in enumerate(self.profile['columns'][1:], start=1):
                displayed = np.interp(times, samples[:, 0], samples[:, k])
                actual = fields[column]
                self.assertLess(max(abs(displayed-actual))/max(abs(actual)), .00055)

    def test_invalid_probes_and_unscreened_events(self):
        for r in (0, -1., .5*self.source.inner_m, .02, float('nan')):
            with self.assertRaises(ValueError):
                self.source.at(r, 1e-5)
        for t in (float('inf'), float('nan'), .001):
            with self.assertRaises(ValueError):
                self.source.at(.002, t)
        with self.assertRaises(ValueError):
            Monopole.from_case(replace(self.case, receiver_gap_m=.00002))

    def test_no_double_credit_or_repeat_streaming(self):
        self.assertEqual(DEFAULT_BUS_W, 24)
        now = 0.
        sim = LiveSession(self.op, clock=lambda: now)
        self.assertEqual(sim.advance(include_field=True)['acoustic_field'], self.profile)
        now = 361.65
        tick = sim.advance()
        self.assertNotIn('acoustic_field', tick)
        self.assertAlmostEqual(-tick['cumulative_net_balance_J'], .304436935, places=7)
        self.assertEqual(sim.export_profiles()['cumulative_accounting']['acoustic_field'], self.profile)
        library = json.loads((Path(__file__).resolve().parents[1]/'assets/profiles.json').read_bytes())
        self.assertEqual(library['profiles'][0]['acoustic_field']['columns'], self.profile['columns'])
        for p in library['profiles']:
            f = p['acoustic_field']
            self.assertLess(f['flux_error_fraction'], 1e-4)
            self.assertLess(p['shell_w'], f['radiation_j']*library['cells']*p['rate_hz'])
            for probe in f['probes']:
                samples = np.asarray(probe['samples'])
                self.assertTrue(np.all(np.diff(samples[:, 0]) > 0.))
                self.assertEqual(probe['delay_s'], samples[0, 0])
                self.assertEqual(probe['peak_pa'], max(abs(samples[:, 1])))
                self.assertEqual(probe['peak_intensity_w_m2'], max(abs(samples[:, 3])))
