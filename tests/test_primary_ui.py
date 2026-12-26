"""The public web entry point must operate without an array session."""
from pathlib import Path
import unittest

from server import Handler, ROOT


class PrimaryDashboard(unittest.TestCase):
    def test_root_and_return5_resolve_to_same_page(self):
        handler = object.__new__(Handler)
        for url in ('/', '/return5', '/return5/', '/?train=0&pulse=12', '/return5?case=3'):
            self.assertEqual(Path(handler.translate_path(url)), ROOT/'index.html')
        self.assertEqual(Path(handler.translate_path('/array?rate=8')), ROOT/'assets/array.html')
        page = (ROOT/'index.html').read_text()
        self.assertEqual(page, (ROOT/'index_template.html').read_text())
        for control in ('Continuous', 'Theory', 'Loop', 'Speed', 'Pulse', 'Single', 'Sequence', 'Case', 'Train', 'Play', 'Step', 'Reset',
                        'Chart', 'Cumulative', 'Fraction', 'Export', 'Wiring'):
            self.assertEqual(page.count(f'id="return5{control}"'), 1)
        self.assertIn('/assets/return5.js', page)
        self.assertNotIn('/assets/simulator.js', page)
        code = (ROOT/'assets/return5.js').read_text()
        self.assertNotIn('/api/live/', code)
        self.assertIn('/assets/return5.json', code)
        self.assertIn('/assets/return5b.json', code)
        self.assertIn('/research/return5_sequence.json', code)
