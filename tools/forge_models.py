"""Parametric VRML module envelopes. KiCad's VRML file unit is 0.1 inch."""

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


def emit_models(folder, scale, layout, parts, contacts, paths):
    for kind in sorted({k for k, v in parts.values()}):
        ref = next(r for r, (k, v) in parts.items() if k == kind)
        cx, cy, w, h = layout[ref]
        width, height = 2 * w * scale, 2 * h * scale
        m = Model()
        if kind == "Driver":
            accent = RED
        elif kind in ("Wall", "Shell", "Rectifier", "Collector", "Harvester", "Combiner"):
            accent = TEAL
        elif kind in ("Feed", "Distribution", "Storage", "Charger", "Regulator", "Preregulator"):
            accent = GOLD
        else:
            accent = BLUE
        m.box(0, 0, 0.15, width, height, 1.26, BASE, 0.14)
        m.box(0, 0, 1.41, width - 0.36, height - 0.36, 0.28, PLASTIC, 0.1)
        m.box(-width / 2 + 0.64, 0, 1.69, 0.38, height - 0.87, 0.04, accent)
        m.tube(
            (-width / 2 + 1.21, height / 2 - 0.61, 1.69),
            (-width / 2 + 1.21, height / 2 - 0.61, 1.74),
            0.16,
            NICKEL,
        )
        for _, _, _, side, (x, y), net in contacts[ref]:
            xp, yp = (x - cx) * scale, (cy - y) * scale
            if net.startswith("M_"):
                m.box(xp - side * 0.74, yp, 0.54, 1.66, 0.57, 0.93, GOLD, 0.1)
                m.tube((xp, yp, 1.4), (xp, yp, 2.05), 0.25, BASE)
            else:
                m.box(xp - side * 0.26, yp, 0.02, 0.87, 0.33, 0.15, NICKEL)
                m.box(xp - side * 0.63, yp, 0.12, 0.18, 0.33, 0.59, NICKEL)
                m.box(xp - side * 0.98, yp, 0.56, 0.8, 0.33, 0.16, NICKEL)
        if kind in ("SourceStar", "LoadStar"):
            # The integral joints are represented by a molded housing.
            # A separate overlay places the external bars in its sockets.
            m.box(0, 0, 1.69, width + 2.4, height + 0.8, 14.3, PLASTIC, 0.36)
            m.box(0, 0, 15.99, width, height - 0.4, 0.4, TOP, 0.18)
            for x, color in [(-2.1, GOLD), (2.1, BLUE)]:
                m.box(x, 0, 16.39, 2.1, height - 2.0, 0.36, color, 0.12)
                for y in (-4.5, 4.5):
                    m.tube((x, y, 16.75), (x, y, 17.16), 0.69, NICKEL)
        elif kind == "PulseStore":
            for x in (-1.58, 1.58):
                m.tube((x, 0, 1.69), (x, 0, 5.9), 1.29, BLUE)
                m.tube((x, 0, 5.9), (x, 0, 6.06), 1.21, NICKEL)
                m.box(x, 0, 6.06, 1.35, 0.16, 0.07, BASE)
        elif kind == "Feedthrough" or (kind == "Chamber" and "SYNC1" in parts):
            m.box(0, 0, 1.69, 6.1, 2.75, 1.8, BASE, 0.1)
            for x in (-2.1, -0.7, 0.7, 2.1):
                for y in (-0.65, 0.65):
                    m.tube((x, y, 3.49), (x, y, 3.79), 0.43, GOLD)
                    m.tube((x, y, 3.79), (x, y, 3.83), 0.27, PLASTIC)
        elif kind in ("FrameClock", "Precharge", "BankGate"):
            m.box(-0.94, 0, 1.69, 3.3, 2.45, 1.12, TOP, 0.12)
            m.box(1.68, 0, 1.69, 1.5, 2.42, 0.57, GOLD if kind == "BankGate" else BLUE)
        elif kind == "Chamber":
            # Concentric boss, seal, and a faceted raised blue window.
            m.box(0, 0, 1.69, 5.8, 3.3, 0.37, NICKEL, 0.12)
            m.tube((0, 0, 2.06), (0, 0, 2.32), 1.52, GOLD)
            m.tube((0, 0, 2.32), (0, 0, 2.41), 1.36, BASE)
            m.prism(
                [
                    [(r * cos(j * tau / 24), r * sin(j * tau / 24), z) for j in range(24)]
                    for r, z in [(1.28, 2.4), (1.22, 2.72), (1.0, 3.0), (0.54, 3.24), (0.12, 3.32)]
                ],
                BLUE,
            )
            for x in (-2.34, 2.34):
                for y in (-0.97, 0.97):
                    m.tube((x, y, 2.06), (x, y, 2.18), 0.25, TOP)
        elif kind == "Wall":
            m.box(0, 0, 1.69, 5.7, 2.4, 0.16, GOLD, 0.05)
            m.box(0, 0, 1.85, 5.4, 2.1, 0.24, TEAL, 0.06)
            for j in range(7):
                m.box((j - 3) * 0.7, 0, 2.09, 0.25, 1.85, 0.04, NICKEL)
        elif kind == "Shell":
            # Visual index of the 144 pickup surfaces, in two 12x6 fields.
            m.box(0, 0, 1.69, 6.0, 2.5, 0.13, BASE)
            for side in (-1, 1):
                for col in range(12):
                    for row in range(6):
                        x = side * (0.26 + 0.23 * col)
                        m.box(x, (row - 2.5) * 0.37, 1.82, 0.18, 0.31, 0.18, TEAL)
            m.box(0, 0, 1.82, 0.15, 2.26, 0.20, GOLD)
        elif kind in ("Sequencer", "Collector"):
            m.box(0, 0, 1.69, width - 2.6, height - 1.2, 0.4, TOP, 0.16)
            for j in range(32):
                m.box(
                    0,
                    (15.5 - j) * 0.8,
                    2.09,
                    width - 3.3,
                    0.36,
                    0.31,
                    accent if j % 4 == 0 else NICKEL,
                    0.06,
                )
        elif kind in ("Driver", "Distribution", "Charger", "Harvester"):
            m.box(0, 0, 1.69, width - 2.6, height - 1.0, 0.4, TOP, 0.1)
            for j in range(8):
                m.box((j - 3.5) * 0.74, 0, 2.09, 0.38, height - 1.4, 0.73, accent, 0.06)
        elif kind in ("Feed", "Storage", "Buffer", "InputCap", "OutputCap", "BoostCoil"):
            for x in (-1.5, 1.5):
                m.tube((x, 0, 1.69), (x, 0, 2.18), 1.18, TOP)
                m.tube((x, 0, 2.18), (x, 0, 2.62), 0.91, GOLD)
                m.tube((x, 0, 2.62), (x, 0, 2.65), 0.52, BASE)
        elif kind == "Rectifier":
            for x in (-1.36, 1.36):
                m.box(x, 0, 1.69, 2.1, 1.9, 0.46, TOP, 0.11)
                m.box(x, 0, 2.15, 1.54, 0.34, 0.045, TEAL)
        else:
            m.box(0, 0, 1.69, width * 0.56, min(height - 1, 4.2), 0.22, TOP, 0.08)
        m.save(folder / (kind + ".wrl"))

    # Position the two non-electrical transfers relative to the input datum.
    m = Model()
    cx, cy, _, _ = layout["J1"]

    def pos(p, z):
        return ((p[0] - cx) * scale, (cy - p[1]) * scale, z)

    for name, path in paths.items():
        if not name.startswith("M_"):
            continue
        color = TEAL if name.startswith("M_WALL") else BLUE
        levels = defaultdict(list)
        for a, b in path.segments:
            z = 2.46 if a[1] == b[1] else 3.1
            m.tube(pos(a, z), pos(b, z), 0.18, color)
            levels[a].append(z)
            levels[b].append(z)
        for point, z in levels.items():
            if len(z) == 1:
                z.append(2.0)
            m.tube(pos(point, min(z) - 0.1), pos(point, max(z) + 0.1), 0.18, color)
    m.save(folder / "MechanicalOverlay.wrl")


def emit_feeder(folder, scale, layout, paths, conductors, length, width, thickness):
    """Model the external harness above the PCB's copper continuity traces.

    Bars stand on their narrow edge. Staggering three heights allows 2 mm
    bars on a 0.8 mm projected pin pitch, at 2.4 mm pitch within each tier.
    """
    m = Model()
    cx, cy, _, _ = layout["FAN1"]
    for index, net in enumerate(conductors):
        ((a, b),) = paths[net].segments
        assert a[1] == b[1] and (b[0] - a[0]) * scale == length
        x = ((a[0] + b[0]) / 2 - cx) * scale
        y = (cy - a[1]) * scale
        z = 2.4 + (index % 3) * (width + 0.6)
        m.box(x, y, z, length, thickness, width, GOLD if net.startswith("SUP") else BLUE)
    m.save(folder / "FeederOverlay.wrl")
