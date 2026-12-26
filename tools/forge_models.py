"""Mesh primitives for the chamber rack. VRML exports use 0.1 inch per unit."""

from collections import defaultdict
from math import cos, sin, tau

BASE = (0.045, 0.059, 0.084)
PLASTIC = (0.115, 0.141, 0.176)
TOP = (0.16, 0.19, 0.24)
GOLD = (0.96, 0.66, 0.21)
NICKEL = (0.71, 0.76, 0.81)
TEAL = (0.09, 0.78, 0.72)
RED = (1.0, 0.29, 0.1)
BLUE = (0.18, 0.57, 0.98)


class Model:
    def __init__(self):
        self.groups = defaultdict(list)

    def prism(self, rings, color):
        n = len(rings[0])
        pts = [p for ring in rings for p in ring]
        faces = [list(range(n - 1, -1, -1)), list(range(len(pts) - n, len(pts)))]
        for h in range(0, len(pts) - n, n):
            for j in range(n):
                a = h + j
                b = h + (j + 1) % n
                faces.append([a, b, b + n, a + n])
        self.groups[color].append((pts, faces))

    def box(self, x, y, z, dx, dy, dz, color, bevel=0):
        def level(h, t):
            a, b = dx / 2 - t, dy / 2 - t
            return [
                (x - a, y - b, z + h),
                (x + a, y - b, z + h),
                (x + a, y + b, z + h),
                (x - a, y + b, z + h),
            ]

        self.prism(
            [level(0, 0)] + ([level(dz - bevel, 0)] if bevel else []) + [level(dz, bevel)], color
        )

    def tube(self, a, b, r, color):
        # Axis-aligned round guide segments, including the vertical risers.
        pivot = next(i for i in range(3) if a[i] != b[i])

        def ring(p):
            points = []
            for i in range(12):
                t = tau * i / 12
                v = list(p)
                v[(pivot + 1) % 3] += cos(t) * r
                v[(pivot + 2) % 3] += sin(t) * r
                points.append(tuple(v))
            return points

        self.prism([ring(min(a, b)), ring(max(a, b))], color)

    def save(self, path):
        out = ["#VRML V2.0 utf8"]
        for color, shapes in self.groups.items():
            coords = []
            faces = []
            for pts, polys in shapes:
                ofs = len(coords)
                coords.extend(" ".join(f"{v/2.54:.5f}" for v in p) for p in pts)
                faces.extend(" ".join(str(i + ofs) for i in f) + " -1" for f in polys)
            rgb = " ".join(map(str, color))
            out.append(
                "Shape { appearance Appearance { material Material { diffuseColor "
                + rgb
                + " specularColor 0.27 0.27 0.27 shininess 0.35 } }"
            )
            out.append(
                "geometry IndexedFaceSet { solid TRUE coord Coordinate { point [\n"
                + ",\n".join(coords)
                + "\n] } coordIndex [\n"
                + ",\n".join(faces)
                + "\n] } }"
            )
        path.write_text("\n".join(out) + "\n")
