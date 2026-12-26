"""Dimensioned concept envelopes for the external 96-chamber expansion rack.

Right-handed millimetres from the upper left of the rack base in plan view.
Columns run along +X, rows along -Y, +Z is up. Receiver normals point out
from the cell centre. The shell radius locates the active ceramic faces.
No pressure rating, plumbing, ignition system or cable routing is implied.
"""
from csv import writer
from dataclasses import dataclass
from itertools import product
import json
from math import asin, copysign, cos, pi, sin, sqrt, tau
from pathlib import Path
import sys

PROJECT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(PROJECT))
from physics.receiver import DistributedReceiver
from tools.forge_models import Model, BASE, PLASTIC, TOP, BLUE, GOLD, NICKEL, TEAL, RED

TARGET = json.loads((PROJECT / 'research/expansion_targets.json').read_text(encoding='utf-8'))
SHELL = 1000 * TARGET['shell_radius_m']
SOURCE = 1000 * TARGET['source_distance_m']
PEAK = 1000 * TARGET['target_m']
RISE = 1000 * next(t['first_peak']['rise_m'] for t in TARGET['trials']
                   if t['scale_m_s'] == TARGET['selected_scale_m_s'])
RECEIVER = DistributedReceiver()
BANKS, COLUMNS_PER_BANK, ROWS = 3, 4, 8
PITCH, HEIGHT, RAIL_TOP = 80., 46., 6.
PER_BANK = ROWS * COLUMNS_PER_BANK
CELLS = PER_BANK * BANKS
WIDTH, DEPTH = PITCH * COLUMNS_PER_BANK * BANKS, PITCH * ROWS
BANDS = (6, 12, 16, 18, 20)
AZIMUTH_FILL = .97
HEIGHT_FILL = RECEIVER.shell_coverage_fraction / AZIMUTH_FILL
TILE_DEPTH = 1.1
LINER = SHELL - .25
BORE = 2.
RECEIVER_COLORS = ((.14, .49, .68), (.09, .65, .70), (.11, .42, .64),
                   (.13, .60, .71), (.10, .51, .63))


def address(i):
    """One-based cell to one-based bank, global column and row."""
    if type(i) is not int or not 1 <= i <= CELLS:
        raise ValueError('Expected a chamber index from 1 through 96')
    bank, member = divmod(i-1, PER_BANK)
    row, col = divmod(member, COLUMNS_PER_BANK)
    return bank + 1, bank*COLUMNS_PER_BANK + col + 1, row + 1


def pod_center(i):
    _, column, row = address(i)
    return (column-.5)*PITCH, -(row-.5)*PITCH, HEIGHT


@dataclass(frozen=True)
class Site:
    """A conformal patch bounded by azimuth and normalized height z/r."""
    band: int
    azimuth: float
    span: float
    low: float
    high: float

    @property
    def normal(self):
        # Representative direction within the tile. Use the full sector's
        # RMS latitude coordinate to preserve <n_i n_j> = delta_ij / 3.
        mid = (self.low + self.high)/2
        width = (self.high - self.low) / HEIGHT_FILL
        z = copysign(sqrt(mid**2 + width**2/12), mid)
        return sqrt(1-z*z)*cos(self.azimuth), sqrt(1-z*z)*sin(self.azimuth), z

    @property
    def area_mm2(self):
        return SHELL**2 * self.span * (self.high - self.low)


def receiver_sites():
    # dA = r² d(phi) d(z/r). Scale both spans to leave seams, a mounting
    # land at the equator and open pole bores, with exact nominal area.
    count = sum(BANDS)
    if 2*count != RECEIVER.tile_count:
        raise ValueError('Receiver count and band partition disagree')
    north = []
    top = 1.
    for band, n in enumerate(BANDS):
        bottom = top - n/count
        trim = (top-bottom)*(1-HEIGHT_FILL)/2
        for j in range(n):
            north.append(Site(band, (j+.5)*tau/n, AZIMUTH_FILL*tau/n, bottom+trim, top-trim))
        top = bottom
    return north + [Site(s.band, s.azimuth+pi, s.span, -s.high, -s.low) for s in north]


def tile_mesh(site):
    """Closed radial tile with curved, triangulable faces and outward winding."""
    # Subdivide both spans to limit the inward chord error of the VRML mesh.
    m, n = 4, 3
    pts, faces = [], []
    for r in (SHELL, SHELL + TILE_DEPTH):
        for j in range(n+1):
            elevation = asin(site.low) + j/n * (asin(site.high)-asin(site.low))
            for i in range(m+1):
                a = site.azimuth + (i/m-.5)*site.span
                pts.append((r*cos(elevation)*cos(a), r*cos(elevation)*sin(a), r*sin(elevation)))
    size = (n+1)*(m+1)
    for j, i in product(range(n), range(m)):
        p = j*(m+1) + i
        face = [p, p+1, p+m+2, p+m+1]
        faces.extend([face[::-1], [v+size for v in face]])
        for k, edge in enumerate((j == 0, i == m-1, j == n-1, i == 0)):
            if edge:
                a, b = face[k], face[(k+1) % 4]
                faces.append([a, b, b+size, a+size])
    return pts, faces


def revolve(model, section, color, steps=48):
    """Closed solid of revolution from a counter-clockwise (radius,z) loop."""
    pts = [(r*cos(i*tau/steps), r*sin(i*tau/steps), z)
           for r, z in section for i in range(steps)]
    faces = []
    for row in range(len(section)):
        for i in range(steps):
            a = row*steps + i
            b = row*steps + (i+1) % steps
            faces.append([a, b, (b+steps) % len(pts), (a+steps) % len(pts)])
    model.groups[color].append((pts, faces))


def pod_models(sites):
    """Return the external shell, feed hardware and simulated peak marker."""
    shell, hardware, marker = Model(), Model(), Model()
    for site in sites:
        shell.groups[RECEIVER_COLORS[site.band]].append(tile_mesh(site))

    # A one-millimetre liner with through bores. The stand-off to the active
    # radius leaves a nominal 0.25 mm coupling allowance under each tile.
    section = []
    for r, sign in [(LINER, 1), (LINER-1, -1)]:
        limit = pi/2 - asin(BORE/r)
        for k in range(-12, 13):
            angle = k*limit/12 * sign
            section.append((r*cos(angle), r*sin(angle)))
    revolve(shell, section, PLASTIC)
    # Thin equatorial tongue spans the seam to a two-sided support band.
    band = SHELL + TILE_DEPTH + .4
    revolve(shell, [(LINER, -.15), (band, -.15), (band, .15), (LINER, .15)], GOLD)
    revolve(shell, [(band, -1.4), (36.9, -1.4), (36.9, 1.4), (band, 1.4)], NICKEL)
    revolve(shell, [(36.9, -.48), (37.15, -.48), (37.15, .48), (36.9, .48)], GOLD)

    foot = RAIL_TOP - HEIGHT
    hardware.box(0, 0, foot, PITCH-2.4, 12, 2.4, TOP, .25)
    for side in (-1, 1):
        x = side*35.8
        hardware.box(x, 0, foot+2.4, 2.6, 8., -1.4-foot-2.4, PLASTIC)
        hardware.tube((x, 0, 1.4), (x, 0, 1.95), .98, TOP)
        hardware.tube((x, 0, 1.95), (x, 0, 2.25), .75, NICKEL)
        hardware.tube((side*30, 0, foot+2.4), (side*30, 0, foot+3.6), 2, NICKEL)

    # The source face, rather than its connector, is the 30 mm datum.
    def post(z0, z1, r, color):
        hardware.tube((0, 0, z0), (0, 0, z1), r, color)
    post(foot+2.4, -34.6, 3.5, GOLD)
    post(-34.6, -SOURCE-.3, 1.85, PLASTIC)
    post(-SOURCE-.3, -SOURCE, 1.85, RED)
    post(31.7, 34.6, 1.85, BLUE)
    post(34.6, 35.8, 3.35, GOLD)
    post(35.8, 36.2, 2.6, BASE)
    post(36.2, 36.6, 1.95, TEAL)

    marker.prism([[(PEAK*cos(a)*cos(j*tau/20), PEAK*cos(a)*sin(j*tau/20),
                    RISE+PEAK*sin(a)) for j in range(20)]
                  for a in (i*(pi/2-.005)/8 for i in range(-8, 9))], RED)
    return shell, hardware, marker


def rack_frame():
    frame = Model()
    # Three independent banks with adjacent side rails. Crossing extrusions
    # stack at z=3 mm. Each of the 96 shoes sits at z=6 mm on a cross rail.
    bay = COLUMNS_PER_BANK * PITCH
    for i in range(BANKS):
        x0 = i*bay
        for x in (x0+6, x0+bay-6):
            frame.box(x, -DEPTH/2, 0, 12, DEPTH, 3, PLASTIC)
        for y in [-7, -DEPTH+7] + [-(j+.5)*PITCH for j in range(ROWS)]:
            frame.box(x0+bay/2, y, 3, bay, 14, RAIL_TOP-3, TOP, .3)
            if y in (-7, -DEPTH+7):
                frame.box(x0+bay/2, y, RAIL_TOP, bay-36, 4, .5, (TEAL, GOLD, BLUE)[i])
                for x in (x0+6, x0+bay-6):
                    frame.tube((x, y, RAIL_TOP), (x, y, RAIL_TOP+1.5), 3, NICKEL)
    return frame


def save_scad(path, shell, hardware, marker):
    """Emit the same closed meshes in millimetres with an inspectable cutaway."""
    out = ['// Expansion96 concept pod. Origin at seed centre, +Z up, dimensions in mm.',
           '// The red sphere represents a simulated first peak, not a solid part.',
           '// No pressure rating. Regenerate dimensions with tools/expansion_rack.py.',
           'cutaway = true;', 'show_peak = true;', '$vpr = [68, 0, 10];', '$vpd = 220;']
    for name, model in [('receiver', shell), ('supports', hardware), ('peak', marker)]:
        out.append(f'module {name}() {{')
        for rgb, solids in model.groups.items():
            for points, faces in solids:
                # OpenSCAD uses clockwise faces, the reverse of VRML. Split
                # each convex face to prevent roundoff from warping quads.
                pts = [[round(v, 7) for v in point] for point in points]
                triangles = [[f[0], f[j+1], f[j]] for f in faces for j in range(1, len(f)-1)]
                out.append(f' color({list(rgb)}) polyhedron(points={pts}, '
                           f'faces={triangles}, convexity=8);')
        out.append('}')
    out.extend(['difference() {', ' receiver();',
                ' if (cutaway) translate([-50,-50,-50]) cube([100,50,100]);', '}',
                'supports();', 'if (show_peak) peak();'])
    path.write_text('\n'.join(out) + '\n', encoding='utf-8')


def emit_rack(root, models=None):
    """Write archive coordinates and cutaway, optionally including VRML geometry."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    sites = receiver_sites()
    shell, hardware, marker = pod_models(sites)
    save_scad(root / 'ExpansionPod.scad', shell, hardware, marker)
    if models is not None:
        models = Path(models)
        models.mkdir(parents=True, exist_ok=True)
        pod = Model()
        for model in (shell, hardware, marker):
            for rgb, shapes in model.groups.items():
                pod.groups[rgb].extend(shapes)
        pod.save(models / 'ExpansionPod.wrl')
        rack_frame().save(models / 'ExpansionFrame.wrl')

    with (root / 'chambers.csv').open('w', newline='', encoding='utf-8') as fp, \
            (root / 'receiver_sites.csv').open('w', newline='', encoding='utf-8') as fs:
        pods, tiles = (writer(file, lineterminator='\n') for file in (fp, fs))
        pods.writerow('cell wall shell driver rectifier bank column row x_mm y_mm z_mm shell_radius_mm '
                      'peak_radius_mm source_x_mm source_y_mm source_z_mm'.split())
        tiles.writerow('tile shell index x_mm y_mm z_mm nx ny nz'.split())
        for i in range(1, CELLS+1):
            center = x, y, z = pod_center(i)
            refs = [f'{prefix}{i}' for prefix in ('CELL', 'WALL', 'RX', 'DRV', 'BR')]
            pods.writerow([*refs, *address(i), *center, f'{SHELL:.6f}', f'{PEAK:.8f}', x, y, z-SOURCE])
            for index, site in enumerate(sites, 1):
                tile = (i-1)*len(sites) + index
                normal = site.normal
                xyz = [f'{v + SHELL*n:.8f}' for v, n in zip(center, normal)]
                tiles.writerow([f'T{tile}', f'RX{i}', index, *xyz, *(f'{n:.10f}' for n in normal)])
