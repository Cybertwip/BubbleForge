#!/usr/bin/env python3
"""Rebuild Return5 from KiCad 9 stock libraries. No Python packages required."""

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "hardware" / "return5"
DOCS = ROOT / "docs"
CHECK = ROOT / "build" / "return5"
MAC = Path("/Applications/KiCad/KiCad.app/Contents")
SHARE = MAC / "SharedSupport" if MAC.exists() else Path("/usr/share/kicad")
CLI = (
    os.getenv("KICAD_CLI") or shutil.which("kicad-cli") or str(MAC / "MacOS/kicad-cli")
)
FOOTPRINTS = Path(os.getenv("KICAD9_FOOTPRINT_DIR", SHARE / "footprints"))
SYMBOLS = Path(os.getenv("KICAD9_SYMBOL_DIR", SHARE / "symbols"))
MODELS = Path(os.getenv("KICAD9_3DMODEL_DIR", SHARE / "3dmodels"))


@dataclass(frozen=True)
class Part:
    symbol: str
    value: str
    footprint: str
    maker: str
    mpn: str
    spec: str
    url: str
    nets: tuple
    placement: tuple
    grid: tuple
    caption: tuple


def header(count):
    return f"Connector_PinHeader_2.54mm:PinHeader_1x0{count}_P2.54mm_Vertical"


def probe(net, x, sx, sy):
    return Part(
        "Connector:TestPoint",
        net,
        "TestPoint:TestPoint_Keystone_5005-5009_Compact",
        "Keystone Electronics",
        "5005",
        "Compact loop, 1.6 mm hole",
        "https://www.keyelco.com/product.cfm/product_id/1314",
        (net,),
        (x, 28, 0),
        (sx, sy, 0),
        (sx, sy - 7),
    )


def diode(nets, y, sy, angle):
    # Pin one is the cathode for both the stock schematic and DO-41 land pattern.
    return Part(
        "Device:D_Schottky",
        "1N5819",
        "Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal",
        "Vishay",
        "1N5819-E3/54",
        "40 V Schottky, DO-41, band at pad 1",
        "https://www.vishay.com/docs/88525/1n5817.pdf",
        nets,
        (44.16 if angle else 34, y, angle),
        (136, sy, angle),
        (136, sy - 5),
    )


# Nets in physical pin order, board placement (mm), symbol and text placement (50 mil).
PARTS = {
    "C1": Part(
        "Device:C",
        "10uF",
        "Capacitor_SMD:C_1210_3225Metric",
        "KEMET",
        "C1210C106K3RACTU",
        "25 V X7R ±10%, 1210",
        "https://search.kemet.com/component-documentation/download/specsheet/C1210C106K3RACTU",
        ("TANK", "GND"),
        (12.475, 19, 0),
        (56, 82, 0),
        (62, 81),
    ),
    "C2": Part(
        "Device:C",
        "1uF",
        "Capacitor_THT:C_Rect_L7.2mm_W3.5mm_P5.00mm_FKS2_FKP2_MKS2_MKP2",
        "WIMA",
        "MKS2B041001C00KSSD",
        "50 V PET ±10%, 5 mm pitch",
        "https://www.digikey.com/en/products/detail/taw-electronics-inc/MKS2B041001C00KSSD/16692706",
        ("LOAD", "GND"),
        (51, 10.5, 0),
        (176, 82, 0),
        (182, 81),
    ),
    "D1": diode(("LOAD", "SEND"), 10.5, 42, 180),
    "D2": diode(("RECLAIM", "LOAD"), 19, 78, 0),
    "J1": Part(
        "Connector_Generic:Conn_01x02",
        "PRECHARGE",
        header(2),
        "Samtec",
        "TSW-102-07-G-S",
        "1 x 2 vertical 2.54 mm",
        "https://www.samtec.com/products/tsw-102-07-g-s",
        ("TANK", "GND"),
        (4, 16, 0),
        (32, 60, 0),
        (32, 54),
    ),
    "J2": Part(
        "Connector_Generic:Conn_01x03",
        "SELECT",
        header(3),
        "Samtec",
        "TSW-103-07-G-S",
        "1 x 3 vertical 2.54 mm",
        "https://www.samtec.com/products/tsw-103-07-g-s",
        ("SEND", "COM", "RECLAIM"),
        (26, 12, 0),
        (112, 60, 0),
        (119, 59),
    ),
    "J3": Part(
        "Connector_Generic:Conn_01x02",
        "RESET",
        header(2),
        "Samtec",
        "TSW-102-07-G-S",
        "1 x 2 vertical 2.54 mm",
        "https://www.samtec.com/products/tsw-102-07-g-s",
        ("LOAD", "RESET"),
        (58, 18, 0),
        (202, 60, 0),
        (202, 54),
    ),
    "L1": Part(
        "Device:L",
        "100uH",
        "Inductor_THT:L_Radial_D8.7mm_P5.00mm_Fastron_07HCP",
        "Bourns",
        "RLB0914-101KL",
        "±10%, 0.28 ohm max, radial 5 mm pitch",
        "https://www.bourns.com/docs/product-datasheets/rlb.pdf",
        ("TANK", "COM"),
        (10, 9.5, 0),
        (83, 60, 90),
        (83, 55),
    ),
    "R1": Part(
        "Device:R",
        "1k",
        "Resistor_SMD:R_0805_2012Metric",
        "Yageo",
        "RC0805FR-071KL",
        "1% 125 mW 0805",
        "https://www.digikey.com/en/products/detail/yageo/RC0805FR-071KL/727444",
        ("RESET", "GND"),
        (55.9125, 25, 0),
        (194, 82, 0),
        (200, 81),
    ),
    "TP1": probe("TANK", 10, 56, 48),
    "TP2": probe("LOAD", 47.5, 176, 48),
    "TP3": probe("GND", 31, 116, 92),
}
NETS = {
    name: i
    for i, name in enumerate(
        ("TANK", "GND", "COM", "SEND", "LOAD", "RECLAIM", "RESET"), 1
    )
}


def uid(key):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "BubbleForge/Return5/" + str(key)))


def pin_function(ref, i):
    if ref.startswith("D"):
        return ("K", "A")[i - 1]
    if ref.startswith("J"):
        return f"Pin_{i}"
    if ref.startswith(("TP", "L")):
        return str(i)
    return "~"


def csv_files():
    with (OUT / "connections.csv").open("w", newline="") as file:
        write = csv.writer(file, lineterminator="\n").writerow
        write(["reference", "model", "value", "pin", "function", "type", "net"])
        for ref, p in PARTS.items():
            for i, net in enumerate(p.nets, 1):
                write([ref, p.symbol, p.value, i, pin_function(ref, i), "passive", net])
    groups = {}
    for ref, p in PARTS.items():
        groups.setdefault(p.mpn, []).append(ref)
    with (OUT / "BOM.csv").open("w", newline="") as file:
        write = csv.writer(file, lineterminator="\n").writerow
        write(
            [
                "Item",
                "Qty",
                "References",
                "Value",
                "Manufacturer",
                "MPN",
                "Specification",
                "Footprint",
                "Source",
            ]
        )
        for i, (mpn, refs) in enumerate(groups.items(), 1):
            p = PARTS[refs[0]]
            values = " / ".join(dict.fromkeys(PARTS[ref].value for ref in refs))
            write(
                [i, len(refs), " ".join(refs), values, p.maker, mpn, p.spec, p.footprint, p.url]
            )


def stock_symbol(name):
    lib, key = name.split(":")
    text = (SYMBOLS / (lib + ".kicad_sym")).read_text()
    # These seven stock symbols are all base symbols without inheritance.
    block = text.split(f'\n\t(symbol "{key}"\n', 1)[1].split("\n\t)\n", 1)[0]
    assert "(extends " not in block
    return f'(symbol "{name}"\n{block}\n)'


def mm(x, y):
    return f"{x*1.27:.4f} {y*1.27:.4f}"


def schematic():
    sheet = uid("sheet")
    shapes = [
        '(kicad_sch (version 20250114) (generator "eeschema")',
        f'(uuid "{sheet}") (paper "A4")',
        '(title_block (title "Return5   /   Passive resonant transfer") (rev "A") (company "Bubble Forge") (comment 1 "5 V precharge only   /   disconnect source before transfer"))',
        "(lib_symbols",
        *(stock_symbol(s) for s in sorted({p.symbol for p in PARTS.values()})),
        ")",
    ]
    for ref, p in PARTS.items():
        x, y, a = p.grid
        tx, ty = p.caption
        shapes.append(f'(symbol (lib_id "{p.symbol}") (at {mm(x,y)} {a})')
        if ref == "J1":
            shapes.append("(mirror y)")
        shapes.append(
            f'(unit 1) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (uuid "{uid(ref)}")'
        )
        for i, (key, value) in enumerate(
            [
                ("Reference", ref),
                ("Value", p.value),
                ("Footprint", p.footprint),
                ("Datasheet", p.url),
                ("Manufacturer", p.maker),
                ("MPN", p.mpn),
            ]
        ):
            loc = mm(tx, ty + i * 2.3) if i < 2 else mm(x, y)
            hide = "(hide yes)" if i >= 2 else ""
            shapes.append(
                f'(property "{key}" "{value}" (at {loc} {a%180}) (effects (font (size 1.4 1.4)) {hide}))'
            )
        for pin in range(1, len(p.nets) + 1):
            shapes.append(f'(pin "{pin}" (uuid "{uid((ref,pin))}"))')
        shapes.append(
            f'(instances (project "Return5" (path "/{sheet}" (reference "{ref}") (unit 1)))))'
        )

    def wire(*points):
        for u, v in zip(points, points[1:]):
            shapes.append(
                f'(wire (pts (xy {mm(*u)}) (xy {mm(*v)})) (stroke (width 0.25) (type default)) (uuid "{uid((u,v))}"))'
            )

    wire((36, 60), (56, 60), (80, 60))
    wire((56, 48), (56, 60), (56, 79))
    wire((86, 60), (108, 60))
    wire((108, 58), (102, 58), (102, 42), (133, 42))
    wire((108, 62), (102, 62), (102, 78), (133, 78))
    wire((139, 42), (158, 42), (158, 60), (158, 78), (139, 78))
    wire((158, 60), (176, 60), (198, 60))
    wire((176, 48), (176, 60), (176, 79))
    wire((198, 62), (194, 62), (194, 79))
    wire(
        (36, 62),
        (40, 62),
        (40, 103),
        (56, 103),
        (116, 103),
        (176, 103),
        (194, 103),
        (194, 85),
    )
    for x in (56, 176):
        wire((x, 85), (x, 103))
    wire((116, 92), (116, 103))
    for x, y in ((56, 60), (158, 60), (176, 60), (56, 103), (116, 103), (176, 103)):
        shapes.append(
            f'(junction (at {mm(x,y)}) (diameter 0.95) (color 0 0 0 0) (uuid "{uid(("junction",x,y))}"))'
        )
    for net, x, y in [
        ("TANK", 65, 60),
        ("COM", 92, 60),
        ("SEND", 111, 42),
        ("RECLAIM", 111, 78),
        ("LOAD", 164, 60),
        ("RESET", 194, 72),
        ("GND", 77, 103),
    ]:
        shapes.append(
            f'(label "{net}" (at {mm(x,y)} 0) (effects (font (size 1.45 1.45)) (justify left bottom)) (uuid "{uid(net)}"))'
        )

    def note(x, y, text, size=1.5, accent=False):
        style = "(bold yes) (color 35 86 128 1)" if accent else ""
        shapes.append(
            f'(text "{text}" (at {mm(x,y)} 0) (effects (font (size {size} {size}) {style}) (justify left)) (uuid "{uid(text)}"))'
        )

    def rule(y):
        shapes.append(
            f'(polyline (pts (xy {mm(18,y)}) (xy {mm(215,y)})) (stroke (width 0.32) (type default) (color 35 86 128 1)) (fill (type none)) (uuid "{uid(("rule",y))}"))'
        )

    note(18, 18, "RETURN 5   /   Resonant charge transfer", 3.2, True)
    note(
        18,
        24,
        "5 V precharge     /     125 uJ nominal at C1     /     External break-before-make selector",
        1.65,
    )
    rule(29)
    note(18, 34, "01    PRECHARGE", 1.8, True)
    note(82, 34, "02    SEND AND RECLAIM", 1.8, True)
    note(164, 34, "03    LOAD AND RESET", 1.8, True)
    note(59, 88, "25 V  X7R", 1.25)
    note(179, 88, "50 V  PET", 1.25)
    rule(109)
    note(18, 115, "J1    /    SOURCE", 1.55, True)
    note(18, 120, "Pin 1 to +5 V, pin 2 to GND.")
    note(18, 124, "Disconnect before closing J2.")
    note(82, 115, "J2    /    SELECT ONE PATH", 1.55, True)
    note(82, 120, "1-2 sends. Open first, then 2-3 reclaims.")
    note(82, 124, "Allow current to decay before switching.")
    note(164, 115, "J3    /    RESIDUAL", 1.55, True)
    note(164, 120, "Close only with J1 and J2 open.")
    note(164, 124, "R1 drains C2 only. Check both probes.")
    note(18, 143, "D1 and D2   /   Band at pad 1", 1.5, True)
    note(18, 148, "D1 cathode to LOAD. D2 cathode to RECLAIM.")
    shapes.append('(sheet_instances (path "/" (page "1"))))')
    (OUT / "Return5.kicad_sch").write_text("\n".join(shapes) + "\n")


def board_xy(x, y):
    return f"{110+x:.5f} {75+y:.5f}"


# Shift the reference fields toward the visible edge without changing pads,
# assembly outlines, courtyards or the stock STEP models.
REF_OFFSETS = {
    "J1": (0, 5.1),
    "J2": (0, 7.7),
    "J3": (0, 5.1),
    "C1": (0, 2.55),
    "L1": (2.5, 5.6),
    "C2": (2.5, 3.1),
    "R1": (0, 1.9),
    "TP1": (-4, 0),
    "TP2": (-4, 0),
    "TP3": (-4, 0),
}


def footprint(ref, p):
    lib, name = p.footprint.split(":")
    text = (FOOTPRINTS / (lib + ".pretty") / (name + ".kicad_mod")).read_text()
    model = re.search(r'\(model "([^"]+)"', text).group(1).split("}/", 1)[1]
    if not (MODELS / model).is_file():
        raise FileNotFoundError(MODELS / model)
    x, y, angle = p.placement
    text = text.replace(f'(footprint "{name}"', f'(footprint "{p.footprint}"', 1)
    text = re.sub(
        r"^\s*\((?:version|generator|generator_version|uuid) [^\n]+$",
        "",
        text,
        flags=re.M,
    )
    text = text.replace(
        '(layer "F.Cu")',
        f"""(layer "F.Cu") (uuid "{uid(("fp",ref))}")
    (at {board_xy(x,y)} {angle}) (path "/{uid(ref)}") (sheetname "/") (sheetfile "Return5.kicad_sch")""",
        1,
    )
    if ref in REF_OFFSETS:
        a, b = REF_OFFSETS[ref]
        text = re.sub(
            r'(\(property "Reference" "REF\*\*"\s+\(at )[^)]+',
            lambda m: f"{m[1]}{a} {b} 0",
            text,
            count=1,
        )
    text = text.replace(
        '(property "Reference" "REF**"', f'(property "Reference" "{ref}"', 1
    )
    text = re.sub(
        r'\(property "Value" "[^"]*"', f'(property "Value" "{p.value}"', text, count=1
    )

    def assign(match):
        pin = int(match[1])
        net = p.nets[pin - 1]
        pad = match[0][:-1]
        if angle:
            pad = re.sub(
                r"\(at ([-\d.]+) ([-\d.]+)\)",
                lambda m: f"(at {m[1]} {m[2]} {angle})",
                pad,
                count=1,
            )
        fn = pin_function(ref, pin)
        return (
            pad
            + f'(net {NETS[net]} "/{net}") (pinfunction "{fn}") (pintype "passive") (uuid "{uid(("pad",ref,pin))}"))'
        )

    text, count = re.subn(r'\(pad "(\d+)" .*?\n\t\)', assign, text, flags=re.S)
    if count != len(p.nets):
        raise ValueError(f"{ref} pad count mismatch")
    return text.rstrip()


def board():
    items = [
        """(kicad_pcb (version 20241229) (generator "pcbnew") (general (thickness 1.6))
 (paper "A4")
 (layers (0 "F.Cu" signal) (2 "B.Cu" signal)
  (9 "F.Adhes" user) (11 "B.Adhes" user) (13 "F.Paste" user) (15 "B.Paste" user)
  (5 "F.SilkS" user) (7 "B.SilkS" user) (1 "F.Mask" user) (3 "B.Mask" user)
  (17 "Dwgs.User" user) (19 "Cmts.User" user) (21 "Eco1.User" user) (23 "Eco2.User" user)
  (25 "Edge.Cuts" user) (27 "Margin" user) (31 "F.CrtYd" user) (29 "B.CrtYd" user)
  (35 "F.Fab" user) (33 "B.Fab" user))
 (setup (pad_to_mask_clearance 0) (tenting front back)
  (stackup
   (layer "F.SilkS" (type "Top Silk Screen"))
   (layer "F.Paste" (type "Top Solder Paste"))
   (layer "F.Mask" (type "Top Solder Mask") (color "Blue") (thickness 0.01))
   (layer "F.Cu" (type "copper") (thickness 0.035))
   (layer "dielectric 1" (type "core") (thickness 1.51) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))
   (layer "B.Cu" (type "copper") (thickness 0.035))
   (layer "B.Mask" (type "Bottom Solder Mask") (color "Blue") (thickness 0.01))
   (layer "B.Paste" (type "Bottom Solder Paste"))
   (layer "B.SilkS" (type "Bottom Silk Screen"))
   (copper_finish "ENIG")))
 (net 0 "")"""
    ]
    for net, code in NETS.items():
        items.append(f'(net {code} "/{net}")')
    for ref, p in PARTS.items():
        items.append(footprint(ref, p))

    def outline(*points):
        if len(points) == 3:
            u, v, w = points
            shape = f"gr_arc (start {board_xy(*u)}) (mid {board_xy(*v)}) (end {board_xy(*w)})"
        else:
            u, w = points
            shape = f"gr_line (start {board_xy(*u)}) (end {board_xy(*w)})"
        items.append(
            f'({shape} (stroke (width 0.05) (type default)) (layer "Edge.Cuts") (uuid "{uid(points)}"))'
        )

    outline((2, 0), (62, 0))
    outline((62, 0), (63.414214, 0.585786), (64, 2))
    outline((64, 2), (64, 36))
    outline((64, 36), (63.414214, 37.414214), (62, 38))
    outline((62, 38), (2, 38))
    outline((2, 38), (0.585786, 37.414214), (0, 36))
    outline((0, 36), (0, 2))
    outline((0, 2), (0.585786, 0.585786), (2, 0))

    def silk(x, y, text, size=1, bold=False):
        weight = "(bold yes)" if bold else ""
        items.append(
            f'(gr_text "{text}" (at {board_xy(x,y)}) (layer "F.SilkS") (uuid "{uid(("legend",x,y))}") (effects (font (size {size} {size}) (thickness {size*.17}) {weight})))'
        )

    def stripe(x, y, u, v):
        items.append(
            f'(gr_line (start {board_xy(x,y)}) (end {board_xy(u,v)}) (stroke (width 0.2) (type default)) (layer "F.SilkS") (uuid "{uid(("silk",x,y,u,v))}"))'
        )

    silk(28, 3.2, "RETURN 5", 2.1, True)
    silk(49, 3.2, "LC TRANSFER    /    A", 1.05)
    stripe(19, 5.8, 60, 5.8)
    silk(7.8, 16, "+5V", 0.88)
    silk(7.8, 18.54, "GND", 0.88)
    silk(21.35, 12, "SEND", 0.91)
    silk(21.35, 14.54, "COM", 0.91)
    silk(20.35, 17.08, "RECLAIM", 0.91)
    silk(52.75, 18, "LOAD", 0.91)
    silk(52.75, 20.54, "RESET", 0.91)
    for x, name in ((10, "TANK"), (31, "GND"), (47.5, "LOAD")):
        silk(x, 31.15, name, 1.08, True)
    stripe(3, 33, 61, 33)
    silk(32, 35.45, "OPEN J1 BEFORE TRANSFER     /     BREAK BEFORE MAKE", 0.91)

    def route(name, *points, layer="F.Cu", width=0.8):
        for a, b in zip(points, points[1:]):
            items.append(
                f'(segment (start {board_xy(*a)}) (end {board_xy(*b)}) (width {width}) (layer "{layer}") (net {NETS[name]}) (uuid "{uid((name,a,b,layer))}"))'
            )

    route("TANK", (4, 16), (7, 16), (10, 13), (10, 9.5))
    route("TANK", (7, 16), (8, 16), (11, 19), (11, 27), (10, 28))
    route("COM", (15, 9.5), (18, 9.5), (23.04, 14.54), (26, 14.54))
    route("SEND", (26, 12), (28.5, 12), (30, 10.5), (34, 10.5))
    route("RECLAIM", (26, 17.08), (28.5, 17.08), (30.42, 19), (34, 19))
    route(
        "LOAD", (51, 10.5), (44.16, 10.5), (44.16, 19), (46.5, 19), (47.5, 18), (58, 18)
    )
    route("LOAD", (47.5, 18), (47.5, 28))
    route("RESET", (58, 20.54), (56.5, 20.54), (55, 22.04), (55, 25), width=0.5)
    route("GND", (56.825, 25), (58, 25), (61, 22), (61, 15.5), (56, 10.5), width=0.5)
    route("GND", (13.95, 19), (22.95, 28), (31, 28))
    route(
        "GND",
        (4, 18.54),
        (12, 18.54),
        (21.46, 28),
        (31, 28),
        (41, 28),
        (56, 13),
        (56, 10.5),
        layer="B.Cu",
        width=1.2,
    )
    items.append(")")
    (OUT / "Return5.kicad_pcb").write_text("\n".join(items) + "\n")


def project_file():
    return {
        "meta": {"version": 1, "filename": "Return5.kicad_pro"},
        "board": {
            "design_settings": {
                "drc_exclusions": [],
                "rules": {"min_clearance": 0.2, "min_track_width": 0.2},
                "track_widths": [0, 0.5, 0.8, 1.2],
            }
        },
        "net_settings": {
            "classes": [{"name": "Default", "clearance": 0.2, "track_width": 0.8}],
            "meta": {"version": 4},
        },
        "sheets": [[uid("sheet"), "Root"]],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--export",
        action="store_true",
        help="Run ERC, DRC and parity and export the sheet and board image.",
    )
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    project = OUT / "Return5.kicad_pro"
    if not project.exists():
        project.write_text(json.dumps(project_file(), indent=2) + "\n")
    schematic()
    csv_files()
    board()
    if args.export:
        DOCS.mkdir(exist_ok=True)
        CHECK.mkdir(parents=True, exist_ok=True)
        sch = OUT / "Return5.kicad_sch"
        pcb = OUT / "Return5.kicad_pcb"

        def cli(*params):
            subprocess.run([CLI, *params], check=True)

        cli("sch", "erc", "--exit-code-violations", "-o", CHECK / "erc.rpt", sch)
        cli(
            "pcb",
            "drc",
            "--schematic-parity",
            "--exit-code-violations",
            "-o",
            CHECK / "drc.rpt",
            pcb,
        )
        cli("sch", "export", "pdf", "-o", DOCS / "Return5.pdf", sch)
        cli(
            "pcb",
            "render",
            "--width",
            "1900",
            "--height",
            "1250",
            "--quality",
            "high",
            "--background",
            "opaque",
            "--rotate",
            "345,0,355",
            "--floor",
            "--zoom",
            "1.16",
            "-o",
            DOCS / "Return5-3D.png",
            pcb,
        )


if __name__ == "__main__":
    main()
