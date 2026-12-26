"""The public web entry point must operate without an array session."""
from pathlib import Path
import unittest

from server import Handler, ROOT


class PrimaryDashboard(unittest.TestCase):
    def test_root_and_bubbleforge_resolve_to_same_page(self):
        handler = object.__new__(Handler)
        for url in ('/', '/bubbleforge', '/bubbleforge/', '/?train=0&pulse=12', '/bubbleforge?case=3'):
            self.assertEqual(Path(handler.translate_path(url)), ROOT/'index.html')
        self.assertEqual(Path(handler.translate_path('/array?rate=8')), ROOT/'assets/array.html')
        page = (ROOT/'index.html').read_text()
        self.assertEqual(page, (ROOT/'index_template.html').read_text())
        self.assertEqual(page.count('<h1>Bubble Forge</h1>'), 1)
        self.assertIn('href="/docs/BubbleForge.pdf"', page)
        self.assertIn('href="/hardware/connections.csv"', page)
        for control in ('Continuous', 'Theory', 'Loop', 'Speed', 'Pulse', 'Single', 'Sequence', 'Case', 'Train', 'Play', 'Step', 'Reset',
                        'Chart', 'Cumulative', 'Fraction', 'Export', 'Wiring'):
            self.assertEqual(page.count(f'id="bubbleforge{control}"'), 1)
        self.assertIn('/assets/bubbleforge.js', page)
        self.assertNotIn('/assets/simulator.js', page)
        code = (ROOT/'assets/bubbleforge.js').read_text()
        self.assertNotIn('/api/live/', code)
        self.assertIn('/assets/comparisons.json', code)
        self.assertIn('/assets/bubbleforge.json', code)
        self.assertIn('/research/pulse_sequence.json', code)
