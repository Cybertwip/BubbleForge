"""Mechanical checks for the dimensioned external chamber rack and CAD exchange."""
from collections import Counter
from csv import DictReader
from itertools import combinations, product
from math import cos, dist, hypot, pi, remainder, tau
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools import expansion_rack as rack


class ExpansionRackTests(unittest.TestCase):
    def test_rack_and_probe_clearances(self):
        centres = [rack.pod_center(i) for i in range(1, 97)]
        self.assertEqual(centres[0], (40, -40, 46))
        self.assertEqual(centres[32], (360, -40, 46))
        self.assertEqual(centres[-1], (920, -600, 46))
        self.assertEqual(min(dist(p, q) for p, q in combinations(centres, 2)), 80)
        self.assertEqual((rack.WIDTH, rack.DEPTH, rack.SOURCE, rack.SHELL), (960, 640, 30, 33.033))
        self.assertAlmostEqual(rack.PEAK, 2.7123182, places=7)
        self.assertGreater(rack.SOURCE, 10 * (rack.PEAK + abs(rack.RISE)))
        self.assertLess(rack.SOURCE, rack.LINER-1)
        for invalid in (0, 97, False, 1.5):
            with self.assertRaises(ValueError):
                rack.pod_center(invalid)

    def test_equal_area_balanced_receivers(self):
        sites = rack.receiver_sites()
        self.assertEqual(len(sites), 144)
        for k, s in enumerate(sites):
            self.assertAlmostEqual(s.area_mm2, .90*4*pi*rack.SHELL**2/144)
            self.assertAlmostEqual(hypot(*s.normal), 1.)
            self.assertTrue(s.low < s.normal[2] < s.high)
            opposite = sites[(k+72) % 144]
            self.assertLess(dist(s.normal, tuple(-c for c in opposite.normal)), 1e-12)
        for i, j in product(range(3), repeat=2):
            moment = sum(s.normal[i]*s.normal[j] for s in sites) / 144
            self.assertAlmostEqual(moment, 1/3 if i == j else 0., places=12)

    def test_clearance_between_actual_tile_facets(self):
        # Adjacent latitude bands have different sector counts. Bound the
        # latitude of each facet including the inward bow of azimuth chords.
        sites = rack.receiver_sites()
        limits = {}
        for s in sites:
            pts, faces = rack.tile_mesh(s)
            self.assertGreater(min(abs(z) for x, y, z in pts), .15)  # equator tongue
            low, high = sorted((abs(s.low), abs(s.high)))
            # Every polygon spans at most one azimuth subdivision.
            half_arc = s.span / 8
            xy_min = (1-high**2)**.5 * cos(half_arc)
            self.assertGreater(xy_min*rack.SHELL, rack.BORE)
            limits[s] = low, high / hypot(xy_min, high)
            for indices in faces:
                points = [pts[i] for i in indices]
                axis = tuple(sum(coords) for coords in zip(*points))
                # A separating plane between the facet and the spherical liner.
                closest = min(sum(a*b for a, b in zip(axis, p))/hypot(*axis) for p in points)
                self.assertGreater(closest, rack.LINER + .1)
        for a, b in combinations(sites, 2):
            if a.low * b.low < 0:
                continue
            if a.band == b.band:
                sweep = abs(remainder(a.azimuth-b.azimuth, tau))
                self.assertGreater(sweep, (a.span + b.span)/2)
            else:
                self.assertGreater(limits[a][0], limits[b][1])

    def test_mesh_closure_and_frame_registration(self):
        pod = rack.pod_models(rack.receiver_sites())
        for model in (*pod, rack.rack_frame()):
            for shapes in model.groups.values():
                for pts, faces in shapes:
                    edges = Counter((i, j) for f in faces for i, j in zip(f, f[1:] + f[:1]))
                    self.assertTrue(all(i != j and n == edges[j, i] == 1 for (i, j), n in edges.items()))
                    self.assertEqual({v for edge in edges for v in edge}, set(range(len(pts))))
                    for x, y, z in pts:
                        if model in pod:
                            self.assertLess(max(abs(x), abs(y)), rack.PITCH/2)
                            self.assertTrue(6 <= z+rack.HEIGHT <= 82.6)
                        else:
                            self.assertTrue(0 <= x <= rack.WIDTH and -rack.DEPTH <= y <= 0)
                            if z > rack.RAIL_TOP:
                                self.assertTrue(y > -14 or y < -rack.DEPTH+14)
        _, hardware, marker = pod
        source = hardware.groups[rack.RED][0][0]
        self.assertEqual(max(z for _, _, z in source), -rack.SOURCE)
        for x, y, z in marker.groups[rack.RED][0][0]:
            self.assertAlmostEqual(hypot(x, y, z-rack.RISE), rack.PEAK)

    def test_exported_tile_and_chamber_registrations(self):
        build = rack.PROJECT / 'build'
        build.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=build) as temp:
            root = Path(temp)
            rack.emit_rack(root, root/'models')
            for kind in ('Frame', 'Pod'):
                model = root/'models'/f'Expansion{kind}.wrl'
                self.assertTrue(model.read_text().startswith('#VRML V2.0 utf8'))
            self.assertIn('cutaway = true', (root/'ExpansionPod.scad').read_text())
            with (root/'chambers.csv').open() as fp, (root/'receiver_sites.csv').open() as fs:
                pods, tiles = list(DictReader(fp)), DictReader(fs)
                self.assertEqual(len(pods), 96)
                for i, pod in enumerate(pods, 1):
                    center = tuple(float(pod[k+'_mm']) for k in 'xyz')
                    source = tuple(float(pod['source_'+k+'_mm']) for k in 'xyz')
                    self.assertEqual(rack.pod_center(i), center)
                    self.assertEqual(dist(center, source), rack.SOURCE)
                    self.assertEqual(int(pod['bank']), (i-1)//32 + 1)
                    for key, ref in zip(('cell','wall','shell','driver','rectifier'), ('CELL','WALL','RX','DRV','BR')):
                        self.assertEqual(pod[key], f'{ref}{i}')
                    for k in range(1, 145):
                        row = next(tiles)
                        self.assertEqual(row['tile'], f'T{(i-1)*144+k}')
                        self.assertEqual((row['shell'], int(row['index'])), (pod['shell'], k))
                        point = tuple(float(row[axis+'_mm']) for axis in 'xyz')
                        normal = tuple(float(row['n'+axis]) for axis in 'xyz')
                        self.assertAlmostEqual(dist(point, center), rack.SHELL, places=7)
                        predicted = tuple(x + rack.SHELL*n for x, n in zip(center, normal))
                        self.assertLess(dist(predicted, point), 2e-8)
                self.assertIsNone(next(tiles, None))


if __name__ == '__main__':
    unittest.main()
