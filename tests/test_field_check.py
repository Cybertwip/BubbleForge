"""Causality, spherical spreading and grid convergence for the radial field check."""
import unittest

import numpy as np

from tools.field_check import GRIDS, check_event, compare, propagate


ERRORS = ('pressure_rel_l2', 'velocity_rel_l2', 'energy_density_rel_l2', 'flux_relative_error')


class FieldCheckTests(unittest.TestCase):
    def test_causal_stencil_and_unit_courant_arrival(self):
        # A wave travels exactly one grid cell per step at C=1. Centered
        # derivatives at the probe first see the source one sample early.
        q = np.zeros(160)
        q[1] = 1.
        indices = (10, 60)
        for courant in (.96, 1.):
            t, p, u = propagate(q, 1., 2., .25, indices, courant)
            for col, idx in enumerate(indices):
                self.assertFalse(p[:idx-1, col].any())
                self.assertFalse(u[:idx-1, col].any())
                self.assertGreater(p[idx-1, col], 0.)
                self.assertGreater(u[idx-1, col], 0.)
                if courant == 1.:
                    self.assertEqual(t[idx-1], idx*.25/2.)
                    self.assertFalse(p[idx+2:, col].any())
                    self.assertFalse(u[idx+2:, col].any())

    def test_invalid_wave_problem(self):
        for source, probe, courant in [
                ([0., 1., 0., 0.], 2, 1.001), ([0., 1., 0., 0.], 1, .9),
                ([1., 0., 0., 0.], 2, .9), ([0., np.nan, 0., 0.], 2, .9)]:
            with self.assertRaises(ValueError):
                propagate(source, 1., 1., 1., [probe], courant)

    def test_compact_monopole_has_second_order_convergence(self):
        grids = [compare(n, rho=998., c=1480., shell_m=.012033) for n in GRIDS]
        for probes in zip(*(grid['probes'] for grid in grids)):
            for key in ERRORS:
                for coarse, fine in zip(probes, probes[1:]):
                    self.assertAlmostEqual(coarse[key] / fine[key], 4., delta=.1)
                self.assertLess(probes[-1][key], 3e-4)
            self.assertLess(probes[-1]['prearrival_peak_fraction'], 1e-7)
        near, shell = grids[-1]['probes']
        peak_ratio = near['peak_abs_pressure_Pa'] / shell['peak_abs_pressure_Pa']
        self.assertAlmostEqual(peak_ratio, shell['radius_m']/near['radius_m'], delta=.001)
        self.assertAlmostEqual(near['integrated_flux_J']/shell['integrated_flux_J'], 1., delta=1e-4)

    def test_default_event_matches_independent_propagation(self):
        event = check_event()
        self.assertEqual(event['rate_hz'], 8)
        self.assertGreater(event['ode_radiated_J'], 0.)
        self.assertLess(event['full_event_relative_error'], 2e-5)
        self.assertLess(event['source_window_s'], event['source_duration_s'])
        for probes in zip(*(grid['probes'] for grid in event['grids'])):
            for key in ERRORS:
                for coarse, fine in zip(probes, probes[1:]):
                    self.assertLess(fine[key], .65 * coarse[key], key)
                self.assertLess(probes[-1][key], 4e-4, key)
            self.assertLess(probes[-1]['prearrival_peak_fraction'], 2e-4)
            self.assertGreater(probes[-1]['integrated_flux_J'], 0.)


if __name__ == '__main__':
    unittest.main()
