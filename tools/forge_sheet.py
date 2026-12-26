#!/usr/bin/env python3
"""Generate the editable BubbleForge sheet. Grid units are 25 mil (0.635 mm).
Adapted from Vision's KiCad module generator. Routes are shared by both views.
Run build_hardware.py to regenerate all KiCad and CSV artifacts.
"""

from collections import defaultdict
from itertools import pairwise
from dataclasses import dataclass
import re
import csv
import json
from pathlib import Path
import uuid
import sys

EXPANSION = "--expansion96" in sys.argv
PROJECT = "BubbleForge96" if EXPANSION else "BubbleForge"


ROOT = Path(__file__).resolve().parents[1] / "hardware"
if EXPANSION:
    from expansion_hardware import BANKS, LANES, design, write_schedules, harness
    D = design()
    ROOT /= 'expansion96'
ROOT.mkdir(parents=True, exist_ok=True)
parts, definitions, items = {}, {}, []
layout = {}
nets = defaultdict(list)
q = json.dumps
namespace = "bubbleforge/expansion96/" if EXPANSION else "bubbleforge/array-v1/"
uid = lambda key: str(uuid.uuid5(uuid.NAMESPACE_URL, namespace + str(key)))
sheet = uid("sheet")


def pt(x, y):
    return f"{0.635*x:.4f} {0.635*y:.4f}"


def font(size=1.27, justify="", hide=False):
    size /= 2
    return f'(effects (font (size {size} {size})) {justify} {"(hide yes)" if hide else ""})'


def note(x, y, text, size=1.75):
    items.append(
        f'(text {q(text)} (at {pt(x,y)} 0) {font(size,"(justify left)")} (uuid {uid(("text",x,y))}))'
    )


def line(x, y, xx, yy):
    items.append(
        f'(polyline (pts (xy {pt(x,y)}) (xy {pt(xx,yy)})) (stroke (width 0.16) (type default) (color 54 106 121 1)) (fill (type none)) (uuid {uid(("rule",x,y,xx,yy))}))'
    )


def wire(a, b):
    if a != b:
        items.append(
            f'(wire (pts (xy {pt(*a)}) (xy {pt(*b)})) (stroke (width 0.085) (type default)) (uuid {uid(("wire",a,b))}))'
        )


def label(net, x, y, left=True):
    side, angle = ("left", 0) if left else ("right", 180)
    items.append(
        f'(label {q(net)} (at {pt(x,y)} {angle}) {font(1.05,"(justify "+side+" bottom)")} (uuid {uid((net,x,y))}))'
    )


def props(ref, value, x, y, dy, kind):
    return (
        f'(property "Reference" "{ref}" (at {pt(x,y+dy*2.6)} 0) {font(1.45)})\n'
        f'(property "Value" "{value}" (at {pt(x,y+dy)} 0) {font(1.27)})\n'
        + "".join(
            f'(property "{key}" "{fp}" (at {pt(x,y)} 0) {font(hide=True)})'
            for key, fp in (("Footprint", "BubbleForge:" + kind), ("Datasheet", ""))
        )
    )


# A port's optional column gives a routing lane, relative to its bank's origin.
def inp(pin, net, column=None):
    return pin, "input", net, column


def out(pin, net, column=None):
    return pin, "output", net, column


def supply(pin, net, column=None):
    return pin, "power_out", net, column


def rail(net, column=None, pin=None):
    return pin or net, "power_in", net, column


def gnd(column):
    return rail("GND", column)


def block(ref, kind, value, x, y, left, right, width=11):
    """(x,y) is on the first pin row. Pin positions never depend on annotation."""
    assert ref not in parts
    height = max(len(left), len(right), 3)
    h = height + 1
    center = y + height - 1
    geometry = []
    x += origin
    layout[ref] = (x, center, width, h)
    ids = []
    parts[ref] = (kind, value)
    for side, pins in [(-1, left), (1, right)]:
        for row, (name, typ, net, column) in enumerate(pins):
            n = len(ids) + 1
            if column is not None:
                taps[net, ref] = origin + column
            dx, dy = side * (width + 3), height - 1 - 2 * row
            geometry.append(
                f'(pin {typ} line (at {pt(dx,dy)} {0 if side < 0 else 180}) (length 1.905) (name "{name}" {font(1.08)}) (number "{n}" {font(0.94)}))'
            )
            ids.append(f'(pin "{n}" (uuid {uid((ref,n))}))')
            nets[net].append((ref, n, name, typ, side, (x + dx, center - dy)))
    prefix = ref.rstrip("0123456789")
    definition = (
        f"(pin_names (offset 0.508)) (exclude_from_sim no) (in_bom yes) (on_board yes)\n"
        + props(prefix, kind, 0, h, 1, kind)
        + "\n"
        + f'(symbol "{kind}_0_1" (rectangle (start {pt(-width,h)}) (end {pt(width,-h)}) (stroke (width 0.14) (type default)) (fill (type background))))\n'
        + f'(symbol "{kind}_1_1"\n'
        + "\n".join(geometry)
        + "))"
    )
    assert definitions.setdefault(kind, definition) == definition
    items.append(
        (
            f'(symbol (lib_id "BubbleForge:{kind}") (at {pt(x,center)} 0) (unit 1) (in_bom yes) (on_board yes) (dnp no) (uuid {uid(ref)})\n'
            + props(ref, value, x, center - h, -1, kind)
            + "\n"
            + " ".join(ids)
            + f'\n(instances (project "{PROJECT}" (path "/{sheet}" (reference "{ref}") (unit 1)))))'
        )
    )


if EXPANSION:
    COUNT, TILES = LANES, 144
else:
    BANKS, COUNT, TILES = 7, 32, 144
FEEDER_LANES = 8
FEEDER_NETS = [f"{prefix}{i}" for i in range(1, FEEDER_LANES + 1) for prefix in ("SUP", "RET")]
LENGTH_MM, WIDTH_MM, THICKNESS_MM = 100, 4, 2
START, STRIDE, FIRST, ROW = 30, 334, 308, 32
if EXPANSION:
    STRIDE, FIRST = 780, 328
RIGHT, BOTTOM = START * 2 + BANKS * STRIDE, FIRST + ROW * COUNT + 32
origin = 0
taps = {}
# Horizontal trunks serve multiple widely separated routing columns. Other
# nets use a single tap column or connect directly to the next device.
trunks = {"BUS": 114, "GND": 120, "SRC_RET": 90, "POOL": 78, "BUFFER": 84}

note(34, 26, "BUBBLE FORGE     /     DIRECT DC     +     ACOUSTIC RECOVERY", 4.4)
note(800, 26, "EXPANSION 96     /     3 BANKS     /     13 824 SHELL TILES" if EXPANSION else "224   CHAMBERS     /     7   RECEIVER BANKS     /     32 256   SHELL TILES", 3.8)
note(1850, 26, "FUNCTIONAL MODEL     /     UNQUALIFIED FOR FABRICATION", 3.2)
line(32, 32, RIGHT - 32, 32)
note(34, 38, "01     /     SOURCE    +    DISTRIBUTION", 2.6)
note(920, 38, "02     /     SHARED HARVESTER    +    REGULATED TRANSFER", 2.6)
note(1810, 38, "03     /     READING THE SHEET", 2.6)
note(
    1810,
    49,
    "Follow FIRE to each driver. Preparation, cosine and thermal inputs are independently source funded.",
    2.0,
)
note(
    1810,
    59,
    "M_WALL and M_SHELL show mechanical coupling. Dots join wires. Plain crossings are isolated.",
    2.0,
)
note(
    1810,
    69,
    "Every RX contains 144 matched tile channels. See tiles.csv for acoustic and electrical endpoints.",
    2.0,
)
note(
    1810,
    79,
    "Controller and PMIC pins describe functional ports. Vendor packages and board losses remain unqualified.",
    2.0,
)
note(392, 38, "EXTERNAL FEEDER    /    EIGHT SUPPLY AND EIGHT RETURN BARS", 2.6)
note(392, 45, "100 x 4 x 2 mm Cu each at 60 deg C. Star junctions inside FAN1 and HUB1.", 1.85)
note(440, 88, "Pin direction identifies the source end. Return current flows back to FAN1.", 1.7)
note(778, 50, "BUS     /     24 W" if EXPANSION else "BUS     /     UP TO 72 W", 2.6)
note(778, 63, "LOAD1 receives the selected through-load after all array debits.", 2.0)
note(778, 73, "Upstream generation is outside the DC terminal boundary.", 2.0)

block("J1", "Feed", "42.72 V DC", 60, 52, [], [supply("DC", "VIN"), supply("RETURN", "SRC_RET", 88)])
block("F1", "Fuse", "Fuse", 138, 52, [rail("VIN")], [supply("OUT", "FUSED", 182)])
block("TVS1", "Clamp", "Transient clamp", 230, 72, [rail("FUSED", 182), rail("SRC_RET", 202)], [])
block(
    "MON1",
    "Distribution",
    "TPS37 study",
    282,
    52,
    [rail("FUSED", 182), rail("SRC_RET", 254)],
    [supply("OUT", "HOT")],
)
# Each path has its own two terminals. Keep the ideal star junctions inside
# the functional interfaces so that KiCad can trace every parallel conductor.
block(
    "FAN1",
    "SourceStar",
    "Source star",
    354,
    52,
    [rail("HOT"), rail("SRC_RET", 322)],
    [supply(net, net) for net in FEEDER_NETS],
)
block(
    "HUB1",
    "LoadStar",
    "Load star",
    632,
    52,
    [rail(net) for net in FEEDER_NETS],
    [supply("BUS", "BUS", 668), supply("GND", "GND", 674)],
)
block("LOAD1", "MainLoad", "Residual load" if EXPANSION else "Selectable load", 734, 52, [rail("BUS", 694), gnd(700)], [])

# All collectors feed one reverse-blocking combiner before startup.
# The local STORE1 reserve charges before PM1 releases its gated output.
block(
    "OR1",
    "Combiner",
    "Reverse blocking",
    1060,
    50,
    [rail(f"RAW{b}", 976 + 8 * b, f"IN{b}") for b in range(1, BANKS + 1)] + [gnd(1040)],
    [supply("OUT", "POOL", 1092)],
)
block("CIN1", "InputCap", "4.7 uF", 1132, 68, [rail("POOL", 1108, "IN"), gnd(1112)], [])
block("L1", "BoostCoil", "22 uH study", 1202, 50, [rail("POOL", 1162, "IN")], [supply("SW", "BOOST1")])
block(
    "PM1",
    "Harvester",
    "Shared PMIC",
    1288,
    50,
    [rail("BOOST1", pin="SW"), rail("POOL", 1242, "IN"), gnd(1256)],
    [supply("VSTOR", "STORE1"), supply("GATED", "BUFFER", 1322)],
)
block("COUT1", "OutputCap", "4.7 uF", 1370, 50, [rail("STORE1", pin="OUT"), gnd(1350)], [])
block("C1", "Buffer", "10 uF", 1430, 52, [rail("BUFFER", 1402), gnd(1410)], [])
block("R1", "SenseLoad", "1 M ohm", 1490, 52, [rail("BUFFER", 1462), gnd(1466)], [])
block("R2", "Leakage", "50 M ohm", 1550, 52, [rail("BUFFER", 1522), gnd(1526)], [])
block(
    "PATH1",
    "Charger",
    "2.1 V threshold",
    1630,
    52,
    [rail("BUFFER", 1602), rail("BUS", 1606), gnd(1610)],
    [supply("BAT", "CHARGE"), supply("AUX", "AUX", 1662)],
)
block("BT1", "Storage", "20 mAh / 3.7 V", 1710, 52, [rail("CHARGE"), gnd(1684)], [])
block("AUX1", "Auxiliary", "10 mW limit", 1710, 72, [rail("AUX", 1662), gnd(1684)], [])
note(1104, 38, "POOL   /   1 V ASSUMED", 2.1)
note(1280, 38, "STORE1   /   STARTUP RESERVE", 2.1)
note(1420, 38, "BUFFER   /   GATED AFTER STARTUP", 2.1)

if EXPANSION:
    trunks["FRAME"] = 126
    block("SYNC1", "FrameClock", "768 slots/s", 1940, 106,
          [rail("BUS", 1822), gnd(1830)], [out("FRAME", "FRAME", 1980)])
    note(2030, 92, "FRAME   /   125 ms    /    A1 B1 C1 ... A32 B32 C32", 2.1)
    note(2030, 102, f"{D['total_drive_w']:.3f} W drive only. Load and controls share the balance.", 2.1)

for bank in range(1, BANKS + 1):
    origin = START + STRIDE * (bank - 1)
    first = 1 + (bank - 1) * COUNT
    ids = range(first, first + COUNT)
    note(origin + 88, 136, f"BANK {bank:02} / {first:03}-{ids[-1]:03}", 2.6)
    line(origin + 88, 142, origin + 122, 142)
    logic, low = f"LOGIC{bank}", f"LV{bank}"
    lock, permit, enable = f"INTERLOCK{bank}", f"PERMIT{bank}", f"ENABLE{bank}"
    raw = f"RAW{bank}"
    trunks[raw] = 92 + 2 * bank
    trunks[logic] = 174
    trunks[enable] = 182
    block(
        f"PR{bank}",
        "Preregulator",
        "3.7 V buffer",
        38,
        156,
        [rail("BUS", 14), gnd(18)],
        [supply("LV", low)],
    )
    block(
        f"REG{bank}",
        "Regulator",
        "3.3 V logic",
        96,
        156,
        [rail(low, pin="LV"), gnd(68)],
        [supply("VDD", logic, 116)],
    )
    block(
        f"HALL{bank}",
        "Hall",
        "Hall interlock",
        154,
        156,
        [rail(logic, 134, "VDD"), gnd(126)],
        [out("SAFE", lock)],
    )
    block(
        f"CMP{bank}",
        "Comparator",
        "Comparator",
        232,
        156,
        [inp("IN", lock), rail(logic, 192, "VDD"), gnd(210)],
        [out("OK", permit)],
    )
    block(
        f"MCU{bank}",
        "Supervisor",
        "Supervisor",
        282,
        156,
        [inp("OK", permit), rail(logic, 258, "VDD"), gnd(264)],
        [out("EN", enable, 308)],
    )
    if EXPANSION:
        # Supervisory power is always upstream of the bank limit. Suppress
        # FIRE unless the bank and channel independently report readiness.
        good, power = f"GOOD{bank}", f"BANK{bank}"
        trunks[good] = 186
        trunks[power] = 190
        block(f"LIM{bank}", "BankGate", f"{D['bank_limit_w']:g} W budget", 386, 156,
              [rail("BUS", 334), gnd(340), inp("ARM", enable, 348)],
              [supply("OUT", power, 412), out("GOOD", good, 420)])
        block(f"SEQ{bank}", "Sequencer", f"Phase {bank} / 3", 106, 202,
              [out(f"Q{j+1}", f"FIRE{i}", 62-2*j) for j,i in reversed(list(enumerate(ids)))],
              [inp("EN", enable, 132), rail(logic, 140, "VDD"), gnd(172),
               inp("SYNC", "FRAME", 180), inp("GOOD", good, 184)])
        block(f"COL{bank}", "Collector", "32-way sum", 650, 202,
              [supply("DC", raw, 612), gnd(618)],
              [rail(f"DC{i}", 678+2*j, f"IN{j+1}") for j,i in reversed(list(enumerate(ids)))])
        note(origin+204, 210, f"BANK {bank}    /    {D['bank_drive_w']:.3f} W average drive    /    32 channels at 8 Hz", 2.8)
        note(origin+204, 223, f"Per channel    {D['plasma_j']*1e3:.3f} mJ plasma    /    {D['heating_s']*1e6:.3f} us shaped window", 2.1)
        note(origin+204, 236, "ARM and GOOD gate sequencing. READY gates each driver. Skip unavailable slots.", 2.1)
        note(origin+204, 249, f"RAW{bank} leads to OR1. Recovery path shown without assumed electrical return.", 2.1)
        note(origin+204, 262, "Off-board chambers    /    80 mm pitch    /    See chambers.csv and receiver_sites.csv", 2.1)
        for xc, title in ((92, "CHARGE"), (181, "STORE"), (230,"DRIVE"), (301,"FEEDTHROUGH"),
                          (385,"POD"), (519,"WALL + SHELL"), (630,"RECTIFIER")):
            note(origin+xc, 306, title, 1.9)
        for j, i in enumerate(ids):
            y = FIRST+ROW*j
            ready, store = f"READY{i}", f"RES{i}"
            block(f"CHG{i}", "Precharge", "Charge + inhibit", 110, y+10,
                  [rail(power, 78, "BANK"), gnd(68), inp("ARM", enable, 90)],
                  [out("READY", ready, 142), supply("OUT", store, 150)])
            block(f"CP{i}", "PulseStore", f"{D['buffer_nominal_uf']:g} uF study", 196, y+16,
                  [rail(store, 150, "POS"), gnd(172)], [])
            block(f"DRV{i}", "Driver", f"{D['heating_s']*1e6:.3f} us shaped", 244, y,
                  [inp("FIRE", f"FIRE{i}", 62-2*j), gnd(172),
                   inp("READY", ready, 142), rail(store, 150, "IN")],
                  [out("PREP", f"PREP{i}"), out("COS", f"WAVE{i}"), out("HEAT", f"HEAT{i}")])
            block(f"JH{i}", "Feedthrough", "Pod interface", 320, y,
                  [inp("PREP", f"PREP{i}"), inp("COS", f"WAVE{i}"), inp("HEAT", f"HEAT{i}"), gnd(300)],
                  [out("PA", f"PA{i}"), out("PB", f"PB{i}"), out("PLASMA", f"PLASMA{i}")])
            block(f"CELL{i}", "Chamber", f"Source {D['source_mm']:g} mm", 398, y,
                  [inp("PREP", f"PA{i}"), inp("COS", f"PB{i}"), inp("HEAT", f"PLASMA{i}"), gnd(338)],
                  [out("WALL", f"M_WALL{i}"), out("SOUND", f"M_SHELL{i}", 458)])
            block(f"WALL{i}", "Wall", "Wall pickup", 544, y, [inp("MOTION", f"M_WALL{i}")],
                  [out("AC", f"AC_W{i}"), gnd(576)])
            block(f"RX{i}", "Shell", f"R {D['shell_mm']:.3f} mm", 544, y+14,
                  [inp("SOUND", f"M_SHELL{i}", 458)], [out("AC", f"AC_S{i}", 584), gnd(576)])
            block(f"BR{i}", "Rectifier", "Dual rectifier", 650, y,
                  [inp("WALL", f"AC_W{i}"), inp("SHELL", f"AC_S{i}", 584)],
                  [supply("DC", f"DC{i}", 678+2*j), gnd(670)])
        continue

    # Reversed pin order avoids any crossovers between individual FIRE
    # lanes, or between their corresponding isolated collection lanes.
    block(
        f"SEQ{bank}",
        "Sequencer",
        "32-way timing",
        96,
        202,
        [out(f"Q{j+1}", f"FIRE{i}", 62 - j * 2) for j, i in reversed(list(enumerate(ids)))],
        [inp("EN", enable, 114), rail(logic, 118, "VDD"), gnd(126)],
    )
    block(
        f"COL{bank}",
        "Collector",
        "32-way sum",
        240,
        202,
        [supply("DC", raw, 216), gnd(210)],
        [rail(f"DC{i}", 268 + j * 2, f"IN{j+1}") for j, i in reversed(list(enumerate(ids)))],
    )
    note(origin + 144, 214, f"RAW{bank}   /   TO   OR1", 2.35)
    note(origin + 144, 228, "32 rectified inputs", 1.9)
    note(origin + 144, 239, "Shared PM1 startup", 1.9)
    note(origin + 144, 250, "Local supervision", 1.9)
    note(origin + 84, 292, "DRIVE", 1.9)
    note(origin + 133, 292, "CAVITY", 1.9)
    note(origin + 181, 292, "PICKUPS", 1.9)
    note(origin + 227, 292, "RECTIFIER", 1.9)

    for j, i in enumerate(ids):
        y = FIRST + ROW * j
        block(
            f"DRV{i}",
            "Driver",
            "Pulse reservoir",
            96,
            y,
            [inp("FIRE", f"FIRE{i}", 62 - j * 2), rail("BUS", 72), gnd(68)],
            [out("PREP", f"PREP{i}"), out("COS", f"WAVE{i}"), out("HEAT", f"HEAT{i}")],
        )
        block(
            f"CELL{i}",
            "Chamber",
            "Bubble chamber",
            144,
            y,
            [inp("PREP", f"PREP{i}"), inp("COS", f"WAVE{i}"), inp("HEAT", f"HEAT{i}"), gnd(126)],
            [out("WALL", f"M_WALL{i}"), out("SOUND", f"M_SHELL{i}", 166)],
        )
        block(
            f"WALL{i}",
            "Wall",
            "Wall pickup",
            192,
            y,
            [inp("MOTION", f"M_WALL{i}")],
            [out("AC", f"AC_W{i}"), gnd(210)],
        )
        block(
            f"RX{i}",
            "Shell",
            "144-tile shell",
            192,
            y + 14,
            [inp("SOUND", f"M_SHELL{i}", 166)],
            [out("AC", f"AC_S{i}", 218), gnd(210)],
        )
        block(
            f"BR{i}",
            "Rectifier",
            "Dual rectifier",
            240,
            y,
            [inp("WALL", f"AC_W{i}"), inp("SHELL", f"AC_S{i}", 218)],
            [supply("DC", f"DC{i}", 268 + j * 2), gnd(264)],
        )

line(32, BOTTOM - 30, RIGHT - 32, BOTTOM - 30)
note(34, BOTTOM - 18, "M_ PORTS     /     MECHANICAL DOMAINS", 2.5)
note(
    450,
    BOTTOM - 18,
    "Board alignment pads test continuity only. No energy is recovered through a copper surrogate.",
    2.1,
)
note(
    1300,
    BOTTOM - 18,
    "GND is the shared electrical return. Cell independence assumes acoustic isolation.",
    2.1,
)


@dataclass
class Route:
    segments: list
    junctions: list


def routing(name, pins):
    edges = []

    def join(points):
        edges.extend(pairwise(points))

    if (name, pins[0][0]) not in taps:
        assert len(pins) == 2 and pins[0][-1][1] == pins[1][-1][1], name
        join([pin[-1] for pin in pins])
    else:
        slots = defaultdict(set)
        for ref, _, _, _, side, (x, y) in pins:
            col = taps[name, ref]
            assert (col - x) * side > 0, (name, ref)
            slots[col].add(y)
            join([(x, y), (col, y)])
        if len(slots) > 1:
            bus = trunks[name]
            join([(col, bus) for col in sorted(slots)])
            for heights in slots.values():
                heights.add(bus)
        for col, heights in slots.items():
            join([(col, y) for y in sorted(heights)])
    degree = defaultdict(int)
    for a, b in edges:
        degree[a] += 1
        degree[b] += 1
    assert {p for p in degree if degree[p] == 1} == {e[-1] for e in pins}, name
    return Route(edges, [p for p, n in degree.items() if n > 2])


def clear_labels(paths):
    """Label a clear run of wire, avoiding through-lines and junctions."""
    columns = defaultdict(set)
    for path in paths.values():
        for (x, y), (u, v) in path.segments:
            if x == u:
                for row in range(min(y, v), max(y, v) + 1, 2):
                    columns[row].add(x)
    for name, path in paths.items():
        runs = []
        for (x, y), (u, v) in path.segments:
            if y != v:
                continue
            lo, hi = sorted((x, u))
            cuts = sorted([lo, hi] + [c for c in columns[y] if lo < c < hi])
            runs.extend((b - a, a, y) for a, b in pairwise(cuts))
        length, left, y = max(runs)
        assert length >= 2 + 0.7 * len(name), (name, length)
        # Odd-grid attachment leaves both segment endpoints unmodified.
        yield name, left + 1, y


def check_clearance(paths):
    """Only horizontal/vertical crossings in segment interiors are permitted."""
    occupied = {}
    for name, path in paths.items():
        for (x, y), (u, v) in path.segments:
            assert all(n % 2 == 0 for n in (x, y, u, v))
            assert (x == u) != (y == v)
            for i in range(min(x, u), max(x, u) + 1, 2):
                for j in range(min(y, v), max(y, v) + 1, 2):
                    end = (i, j) in ((x, y), (u, v))
                    if (i, j) in occupied:
                        other, vertical, corner = occupied[i, j]
                        if other == name:
                            assert end and corner, (name, i, j)
                            continue
                        assert not (corner or end or vertical == (x == u)), (name, other, i, j)
                        continue
                    occupied[i, j] = name, x == u, end
    if EXPANSION:
        # KiCad accepts a wire running through the middle of a symbol. Keep
        # the body and both lines of annotation clear in every repeated row.
        for ref, (x, y, w, h) in layout.items():
            for i in range(x-w-2, x+w+3):
                for j in range(y-h-3, y+h+1):
                    assert (i, j) not in occupied, (ref, i, j, occupied.get((i, j)))


paths = {name: routing(name, pins) for name, pins in nets.items()}
check_clearance(paths)
rows = []
for name, endpoints in sorted(nets.items()):
    assert sum(p[3] in ("output", "power_out") for p in endpoints) == 1, name
    for ref, num, pin, typ, side, xy in endpoints:
        rows.append([ref, *parts[ref], num, pin, typ, name])
    path = paths[name]
    for a, b in path.segments:
        wire(a, b)
    for x, y in path.junctions:
        items.append(
            f'(junction (at {pt(x,y)}) (diameter 0.45) (color 0 0 0 0) (uuid {uid(("join",name,x,y))}))'
        )
for name, lx, ly in clear_labels(paths):
    label(name, lx, ly)


def library(prefix):
    return "\n".join(f'(symbol "{prefix}{k}" {v}' for k, v in definitions.items())


(ROOT / "BubbleForge.kicad_sym").write_text(
    "(kicad_symbol_lib (version 20231120) (generator kicad_symbol_editor)\n" + library("") + ")\n"
)
(ROOT / "sym-lib-table").write_text(
    '(sym_lib_table (version 7) (lib (name "BubbleForge") (type "KiCad") (uri "${KIPRJMOD}/BubbleForge.kicad_sym") (options "") (descr "Functional direct DC array modules")))\n'
)
if not (ROOT / f"{PROJECT}.kicad_pro").exists():
    (ROOT / f"{PROJECT}.kicad_pro").write_text(
        json.dumps({"meta":{"filename":PROJECT+".kicad_pro","version":1}},separators=(",",":"))+"\n"
    )
(ROOT / f"{PROJECT}.kicad_sch").write_text(f"""(kicad_sch (version 20231120) (generator "eeschema")
(uuid {sheet}) (paper "User" {int((RIGHT+10)*0.635)} {int((BOTTOM+86)*0.635)})
(title_block (title "BubbleForge | {'Expansion 96' if EXPANSION else 'Direct DC acoustic array'}") (rev "{'0.35' if EXPANSION else '1.0'}")
(company "BubbleForge   /   Functional schematic") (comment 1 "Simulation interfaces only"))
(lib_symbols
{library("BubbleForge:")})
""" + "\n".join(items) + '\n(sheet_instances (path "/" (page "1")))\n)\n')
with (ROOT / "connections.csv").open("w", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(["reference", "model", "value", "pin", "function", "type", "net"])
    w.writerows(sorted(rows))
print(f"{len(parts)} components / {len(nets)} nets / {len(rows)} terminals")

# Independently index every physical tile within its shell. A matched parallel
# array shares voltage and return. Each tile accepts only 1/144 of the sound.
with (ROOT / "tiles.csv").open("w", newline="") as f:
    writer = csv.writer(f, lineterminator="\n")
    writer.writerow(["tile", "shell", "index", "acoustic", "positive", "negative"])
    for cell in range(1, BANKS * COUNT + 1):
        for t in range(1, TILES + 1):
            writer.writerow(
                [f"T{(cell-1)*TILES+t}", f"RX{cell}", t, f"M_SHELL{cell}", f"AC_S{cell}", "GND"]
            )

# Pin order and model geometry match the mounted bundles. The contacts,
# fuse, monitor path and both hubs share one lumped series resistance.
with (ROOT / "feeders.csv").open("w", newline="") as f:
    writer = csv.writer(f, lineterminator="\n")
    writer.writerow(
        [
            "pair",
            "role",
            "net",
            "source_end",
            "load_end",
            "length_mm",
            "width_mm",
            "thickness_mm",
            "temperature_C",
            "rho20_ohm_m",
            "alpha_per_C",
            "resistance_ohm",
        ]
    )
    rho20, alpha, temperature = 1.7241e-8, 0.00393, 60
    resistance = rho20 * (1 + alpha * (temperature - 20)) * LENGTH_MM * 1000 / (WIDTH_MM * THICKNESS_MM)
    for net in FEEDER_NETS:
        fan, hub = nets[net]
        assert fan[0] == "FAN1" and hub[0] == "HUB1"
        writer.writerow(
            [
                net[3:],
                "supply" if net.startswith("SUP") else "return",
                net,
                f"{fan[0]}.{fan[1]}",
                f"{hub[0]}.{hub[1]}",
                LENGTH_MM,
                WIDTH_MM,
                THICKNESS_MM,
                temperature,
                rho20,
                alpha,
                f"{resistance:.12g}",
            ]
        )

notes = {
    "Feed": "Compatible source at study terminals, upstream production excluded",
    "Fuse": "DC protection placeholder, selection and interrupt rating unqualified",
    "Clamp": "Unqualified transient clamp, assumed 0.05 mW leakage",
    "Distribution": "Unqualified TPS37 adjustable dual window 0.8 V, assumed 0.31 mW incl divider. Common 0.5 mOhm loop includes fuse, contacts and both stars",
    "SourceStar": "Eight supply and eight return Cu bars, each 100 x 4 x 2 mm at 60 deg C, see feeders.csv",
    "LoadStar": "Separate supply and return collector joints feed BUS and GND, equal sharing assumed",
    "MainLoad": "Selectable through-load on a bus rated up to 72 W including control and pulse debits",
    "Combiner": "Seven isolated collectors pooled at assumed 1 V before PM1, reverse blocking unqualified",
    "Buffer": "Shared finite recovery reservoir",
    "SenseLoad": "Sense dissipation across buffer",
    "Leakage": "Equivalent leakage across buffer",
    "Charger": "Regulated transfer to battery then auxiliary demand, control charged to BUS",
    "Storage": "Protected 1S equivalent finite store, initial charge excluded",
    "Auxiliary": "Useful finite demand after battery fills",
    "Preregulator": "Hypothetical high-voltage stage, powers low-voltage logic supply",
    "Regulator": "TPS62740 study on low-voltage rail",
    "Hall": "MLX92216/17 study, low-rate interlock only",
    "Comparator": "TLV3691 study, threshold reference internal to module",
    "Supervisor": "Ambiq Apollo power budget, low-rate supervision",
    "Sequencer": "Independent analogue event timing on 32 outputs",
    "Collector": "32 isolated DC inputs, lumped aggregation loss",
    "BoostCoil": "Boost series inductance, direction indicates power flow",
    "Harvester": "One pooled BQ25570 study module, startup reserve on STORE1 and internal transfer gate to BUFFER",
    "InputCap": "One common 1 V reservoir after OR1, value unqualified",
    "OutputCap": "Local PM1 startup reserve, isolated from C1 during startup",
    "Driver": "Funded event reservoir, pressure, cosine wave and thermal excitation",
    "Chamber": "One isolated spherical cell, M_ ports are physical coupling proxies",
    "Wall": "Passive reciprocal wall impedance transducer",
    "Shell": f"{TILES} matched acoustic tiles, see tiles.csv for internal channels",
    "Rectifier": "Independent wall and shell rectification, isolated summed DC output",
}
if EXPANSION:
    write_schedules(ROOT, D)
    harness(ROOT, rows)
    notes.update({
        "FrameClock": "Frame marker and 768 round-robin slots per second. Phase order A B C in schedule.csv",
        "BankGate": "Supervised bank input with 7 W average allocation and power-good output. No pulse rating implied",
        "Sequencer": "Every third slot drives one channel if enabled and bank good. No catch-up firing",
        "Precharge": "Independent input-limited storage charger with local ready and inhibit. Fail-off action assumed",
        "PulseStore": "Local event reservoir. Ideal 40 to 36 V swing at 80% nominal C. No ESR or pulse qualification",
        "Driver": "Ready-gated shaped driver. Budget includes plasma, two acoustic branches and 10% drive overhead",
        "Feedthrough": "Remote pod interface. Logical channels only. Unqualified insulation and return paths",
        "Chamber": "Expansion pod. 30 mm source to center, 33 um seed. Mechanical outputs reference rack sites",
        "Shell": "144 receive sites on 33.033 mm radius. Internal terminal and coordinate schedules supplied",
        "Combiner": "Three isolated collector ports before PM1. Expanded-pulse recovery uncharacterized",
        "MainLoad": "Shed first. Only remaining 24 W bus allocation after all drives and control expenses",
    })
pin_count = defaultdict(int)
for _, model, *_ in rows:
    pin_count[model] += 1
groups = defaultdict(list)
with (ROOT / "parts.csv").open("w", newline="") as f:
    writer = csv.writer(f, lineterminator="\n")
    writer.writerow(["Reference", "Value", "Footprint"])
    for ref in sorted(parts, key=lambda r: (r.rstrip("0123456789"), int(re.search(r"\d+", r)[0]))):
        model, value = parts[ref]
        writer.writerow([ref, value, "BubbleForge:" + model])
        groups[model, value].append(ref)
with (ROOT / "BOM.csv").open("w", newline="") as f:
    writer = csv.writer(f, lineterminator="\n")
    writer.writerow(
        [
            "Item",
            "Qty",
            "References",
            "Description",
            "Footprint",
            "Ports each",
            "Model assumptions",
            "Sourcing",
        ]
    )
    for i, ((model, value), refs) in enumerate(sorted(groups.items()), 1):
        writer.writerow(
            [
                i,
                len(refs),
                " ".join(refs),
                value,
                "BubbleForge:" + model,
                pin_count[model] // len(refs),
                notes[model],
                "Concept only, MPN unselected",
            ]
        )
