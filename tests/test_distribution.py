"""Check the two screenshots against independent, fully funded cold runs."""
from dataclasses import replace
import unittest

from electronics.distribution import FEEDER
from expando import PREVIOUS_FEED, direct_array, low_drive_case, low_loss_point
from live_runtime import LiveSession


def cold_run(op):
    t = 0.
    session = LiveSession(op, clock=lambda: t)
    t = 361.65
    return session.advance()


class DistributionTests(unittest.TestCase):
    def test_copper_only_is_parallel(self):
        for pairs in (1, 2, 4, 8):
            f = replace(FEEDER, pairs=pairs).solve()
            self.assertAlmostEqual(f['single_bar_ohm'], .000249391065, places=12)
            self.assertAlmostEqual(f['path_ohm'], .0005 + 2*f['single_bar_ohm']/pairs)
            self.assertAlmostEqual(f['bias_W'], .00036)
            self.assertAlmostEqual(f['lane_A']*pairs*f['output_V'], 72.)
            self.assertAlmostEqual(42.72*f['source_A'],
                72. + f['parallel_W'] + f['common_W'] + f['bias_W'], places=10)
            self.assertGreater(f['monitor']['budget_W'], f['monitor']['estimate_W'])
        self.assertLess(FEEDER.solve()['loss_W'], replace(FEEDER, pairs=1).solve()['loss_W'])

    def test_shared_resistance_can_erase_the_savings(self):
        old_loss = PREVIOUS_FEED.electrical()['energy']['source_W'] - 72.
        self.assertLess(FEEDER.solve()['loss_W'], old_loss)
        self.assertGreater(replace(FEEDER, common_ohm=.001).solve()['loss_W'], old_loss)
        for change in (dict(common_ohm=-1), dict(pairs=0), dict(pairs=True), dict(area_mm2=0),
                       dict(copper_degC=float('nan')), dict(common_ohm=100)):
            with self.assertRaises(ValueError):
                replace(FEEDER, **change).solve()

    def test_matched_elapsed_time_without_sacrificing_return(self):
        prior_case = replace(low_drive_case(8, 53, 610), pulse_energy_j=10e-9,
                             active_wave_source_j=10e-9)
        old = cold_run(direct_array(prior_case, feed=PREVIOUS_FEED, pooled=False))
        feed_only = cold_run(direct_array(prior_case, pooled=False))
        current = cold_run(direct_array(low_drive_case(8, 53, 610), pooled=False))
        self.assertAlmostEqual(-old['cumulative_net_balance_J'], 1.6437, places=4)
        self.assertAlmostEqual(old['cumulative_useful_recovery_J'], .028580, places=6)
        self.assertEqual(old['cumulative_useful_recovery_J'], feed_only['cumulative_useful_recovery_J'])
        self.assertGreater(current['cumulative_useful_recovery_J'], old['cumulative_useful_recovery_J'])
        self.assertAlmostEqual(-current['cumulative_net_balance_J'], 1.13056, places=5)
        for s in (old, feed_only, current):
            self.assertLess(s['cumulative_net_balance_J'], 0.)
            self.assertAlmostEqual(s['energy_residual_J'], 0., delta=1e-9)
        self.assertGreater(current['cumulative_net_balance_J'], feed_only['cumulative_net_balance_J'])
        self.assertGreater(feed_only['cumulative_net_balance_J'], old['cumulative_net_balance_J'])
