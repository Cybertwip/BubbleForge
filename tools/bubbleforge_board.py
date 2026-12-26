#!/usr/bin/env python3
"""Generate Bubble Forge revision B using KiCad 9 libraries, then optionally validate and export."""

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import uuid
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "hardware"
DOCS = ROOT / "docs"
CHECK = ROOT / "build" / "bubbleforge"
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


def stock_symbol(name):
    lib, key = name.split(":")
    text = (SYMBOLS / (lib + ".kicad_sym")).read_text()
    # These stock symbols are all base symbols without inheritance.
    block = text.split(f'\n\t(symbol "{key}"\n', 1)[1].split("\n\t)\n", 1)[0]
    assert "(extends " not in block
    return f'(symbol "{name}"\n{block}\n)'


def mm(x, y):
    return f"{x*1.27:.4f} {y*1.27:.4f}"


def board_xy(x, y):
    return f"{110+x:.5f} {75+y:.5f}"


def resistor(value, nets, xy, grid, caption):
    mpn = "RC0805FR-07" + value.upper().replace("Ω", "R") + "L"
    return Part(
        "Device:R",
        value,
        "Resistor_SMD:R_0805_2012Metric",
        "Yageo",
        mpn,
        "1% 125 mW 0805",
        "https://yageogroup.com/component-documentation/download/specsheet/" + mpn,
        nets,
        xy,
        grid,
        caption,
    )


def fet(drain, x, sx):
    return Part(
        "Transistor_FET:Q_NMOS_GSD",
        "AO3400A",
        "Package_TO_SOT_SMD:SOT-23",
        "Alpha & Omega Semiconductor",
        "AO3400A",
        "30 V N-MOSFET, G/S/D",
        "https://www.aosmd.com/sites/default/files/res/datasheets/AO3400A.pdf",
        ("GATE", "FRET", drain),
        (x, 20, 90),
        (sx, 50, 90),
        (sx, 40),
    )


def probe(net, x, y, sx, sy):
    return Part(
        "Connector:TestPoint",
        net,
        "TestPoint:TestPoint_Keystone_5005-5009_Compact",
        "Keystone Electronics",
        "5005",
        "Compact loop, 1.6 mm hole",
        "https://www.keyelco.com/product.cfm/product_id/1314",
        (net,),
        (x, y, 0),
        (sx, sy, 0),
        (sx, sy - 7),
    )


def bypass(x, y, sx):
    return Part(
        "Device:C",
        "100nF",
        "Capacitor_SMD:C_0805_2012Metric",
        "KEMET",
        "C0805C104K5RACTU",
        "50 V X7R ±10%, 0805",
        "https://search.kemet.com/component-documentation/download/specsheet/C0805C104K5RACTU",
        ("VCTRL", "FRET"),
        (x, y, 180),
        (sx, 114, 0),
        (sx + 6, 113),
    )


def film(nets, placement, grid, caption):
    return Part(
        "Device:C",
        "1uF",
        "Capacitor_THT:C_Rect_L7.2mm_W3.5mm_P5.00mm_FKS2_FKP2_MKS2_MKP2",
        "WIMA",
        "MKS2B041001C00KSSD",
        "50 V PET ±10%, 5 mm pitch",
        "https://www.digikey.com/en/products/detail/taw-electronics-inc/MKS2B041001C00KSSD/16692706",
        nets,
        placement,
        grid,
        caption,
    )


def header(
    value, nets, placement, grid, caption, symbol="Connector_Generic:Conn_01x02"
):
    return Part(
        symbol,
        value,
        "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical",
        "Samtec",
        "TSW-102-07-G-S",
        "1 x 2 vertical 2.54 mm",
        "https://www.samtec.com/products/tsw-102-07-g-s",
        nets,
        placement,
        grid,
        caption,
    )


# Physical pin order. Unconnected precharge headers do not supply energy.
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
        (11, 23.475, -90),
        (51, 59, 0),
        (57, 58),
    ),
    "C2": film(("LOAD", "GND"), (56, 21, -90), (174, 59, 0), (180, 58)),
    "C3": film(("VCTRL", "FRET"), (9, 44, 0), (39, 114, 0), (44, 113)),
    "C4": bypass(44, 41.5, 108),
    "C5": bypass(30, 43, 52),
    "D1": Part(
        "Device:D_TVS",
        "SMAJ8.0CA",
        "Diode_SMD:D_SMA",
        "Littelfuse",
        "SMAJ8.0CA",
        "Bidirectional TVS, 8 V standoff, DO-214AC",
        "https://www.littelfuse.com/~/media/electronics/datasheets/tvs_diodes/littelfuse_tvs_diode_smaj_datasheet.pdf.pdf",
        ("TANK", "SW"),
        (26, 34, 0),
        (91, 37, 0),
        (91, 31),
    ),
    "J1": header("TANK 5V", ("TANK", "GND"), (4, 15, 0), (25, 48, 0), (25, 42)),
    "J2": header(
        "CTRL 5V",
        ("VCTRL", "FRET"),
        (4, 44, 0),
        (22, 103, 0),
        (22, 97),
        "BubbleForge:Precharge",
    ),
    "J3": header(
        "INHIBIT", ("OE", "FRET"), (18.1, 39.05, 0), (100, 106, 0), (100, 100)
    ),
    "L1": Part(
        "Device:L",
        "100uH",
        "Inductor_SMD:L_Bourns_SRP2313AA",
        "Bourns",
        "SRP2313AA-101M",
        "±20%, 40 mΩ max DCR at 25 °C",
        "https://www.bourns.com/docs/product-datasheets/srp2313aa.pdf",
        ("TANK", "SW"),
        (26, 18.5, 0),
        (91, 48, 90),
        (91, 54),
    ),
    "Q1": fet("SW", 44, 118),
    "Q2": fet("LOAD", 50.5, 145),
    "R1": resistor("1M", ("LOAD", "GND"), (61, 23.5, -90), (194, 59, 0), (200, 58)),
    "R2": resistor("1M", ("TANK", "GND"), (7, 23.475, -90), (66, 59, 0), (72, 58)),
    "R3": resistor("1M", ("VCTRL", "DIV"), (50, 42, 180), (166, 101, 0), (172, 100)),
    "R4": resistor("280k", ("DIV", "FRET"), (50, 39, 0), (166, 123, 0), (172, 122)),
    "R5": resistor("365k", ("SET", "FRET"), (37, 41, 180), (121, 123, 0), (127, 122)),
    "R6": resistor("270Ω", ("OUT", "GATE"), (45, 32, 90), (184, 107, 90), (184, 101)),
    "R7": resistor("100k", ("GATE", "FRET"), (47.5, 28, 0), (200, 119, 0), (207, 118)),
    "R8": resistor("100k", ("VCTRL", "OE"), (23, 43.5, 90), (86, 98, 0), (92, 97)),
    "TP1": probe("TANK", 10, 9, 51, 37),
    "TP2": probe("LOAD", 56, 11, 174, 37),
    "TP3": probe("GND", 11, 31, 102, 62),
    "TP4": probe("FRET", 56, 33, 131, 37),
    "TP5": probe("GATE", 40.7, 30, 157, 57),
    "U1": Part(
        "BubbleForge:LTC6990CS6",
        "LTC6990CS6",
        "Package_TO_SOT_SMD:TSOT-23-6",
        "Analog Devices",
        "LTC6990CS6#TRMPBF",
        "TimerBlox oscillator, S6 TSOT-23-6",
        "https://www.analog.com/media/en/technical-documentation/data-sheets/ltc6990.pdf",
        ("OE", "FRET", "SET", "DIV", "VCTRL", "OUT"),
        (44, 38, 0),
        (142, 111, 0),
        (132, 98),
    ),
    "U2": Part(
        "BubbleForge:TLV803EB29DBZ",
        "TLV803EB29DBZ",
        "Package_TO_SOT_SMD:SOT-23",
        "Texas Instruments",
        "TLV803EB29DBZR",
        "2.93 V falling, 40 us delay, open drain DBZ",
        "https://www.ti.com/lit/ds/symlink/tlv803e.pdf",
        ("FRET", "OE", "VCTRL"),
        (30, 40, 0),
        (68, 106, 0),
        (77, 96),
    ),
}
NETS = {
    name: i
    for i, name in enumerate(
        dict.fromkeys(n for part in PARTS.values() for n in part.nets), 1
    )
}

# Pin name, electrical type, position relative to the symbol in 50 mil units,
# inward direction. J2 represents the initial floating precharge.
CUSTOM = {
    "J2": (
        1,
        2,
        (
            ("+", "power_out", 4, 0, 180),
            ("−", "power_out", 4, 2, 180),
        ),
    ),
    "U1": (
        9,
        6,
        (
            ("OE", "input", -12, -4, 0),
            ("GND", "power_in", 0, 9, 90),
            ("SET", "passive", -12, 4, 0),
            ("DIV", "input", 12, 4, 180),
            ("V+", "power_in", 0, -9, 270),
            ("OUT", "output", 12, -4, 180),
        ),
    ),
    "U2": (
        7,
        4,
        (
            ("GND", "power_in", 0, 7, 90),
            ("~{RESET}", "open_collector", 10, 0, 180),
            ("VDD", "power_in", 0, -7, 270),
        ),
    ),
}


def pin_data(ref, i):
    if ref in CUSTOM:
        return CUSTOM[ref][2][i - 1][:2]
    if ref.startswith("Q"):
        return ("G", "S", "D")[i - 1], "input" if i == 1 else "passive"
    if ref == "D1":
        return f"A{i}", "passive"
    if ref.startswith("J"):
        return f"Pin_{i}", "passive"
    if ref.startswith(("TP", "L")):
        return str(i), "passive"
    return "~", "passive"


def uid(key):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "BubbleForge/RevB/" + str(key)))


def csv_files():
    with (OUT / "connections.csv").open("w", newline="") as f:
        row = csv.writer(f, lineterminator="\n").writerow
        row(["reference", "model", "value", "pin", "function", "type", "net"])
        for ref, p in PARTS.items():
            for i, net in enumerate(p.nets, 1):
                row([ref, p.symbol, p.value, i, *pin_data(ref, i), net])
    groups = {}
    for ref, p in PARTS.items():
        groups.setdefault(p.mpn, []).append(ref)
    with (OUT / "BOM.csv").open("w", newline="") as f:
        row = csv.writer(f, lineterminator="\n").writerow
        row(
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
            values = " / ".join(dict.fromkeys(PARTS[r].value for r in refs))
            row(
                [
                    i,
                    len(refs),
                    " ".join(refs),
                    values,
                    p.maker,
                    mpn,
                    p.spec,
                    p.footprint,
                    p.url,
                ]
            )


def symbols():
    result = {
        p.symbol: stock_symbol(p.symbol)
        for ref, p in PARTS.items()
        if ref not in CUSTOM
    }
    lib = ['(kicad_symbol_lib (version 20241209) (generator "kicad_symbol_editor")']
    for ref, (w, h, pins) in CUSTOM.items():
        p = PARTS[ref]
        name = p.symbol.split(":")[1]
        font = "(effects (font (size 1.27 1.27)))"
        pieces = [
            f'(symbol "{name}" (pin_names (offset 0.762)) (exclude_from_sim no) (in_bom yes) (on_board yes)',
            f'(property "Reference" "{ref[0]}" (at {mm(w,h+2)} 0) {font})',
            f'(property "Value" "{name}" (at {mm(w,h+4)} 0) {font})',
            f'(property "Footprint" "{p.footprint}" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))',
            f'(property "Datasheet" "{p.url}" (at 0 0 0) (effects (font (size 1.27 1.27)) (hide yes)))',
            f'(symbol "{name}_0_1" (rectangle (start {mm(-w, h-1 if ref=="J2" else h)}) '
            f'(end {mm(w,-3 if ref=="J2" else -h)}) (stroke (width 0.254) (type default)) (fill (type background))))',
            f'(symbol "{name}_1_1"',
        ]
        for i, (fn, kind, x, y, angle) in enumerate(pins, 1):
            pieces.append(
                f"(pin {kind} line (at {mm(x,-y)} {angle}) (length 3.81) "
                f'(name "{fn}" {font}) (number "{i}" {font}))'
            )
        block = "\n".join(pieces) + "))"
        lib.append(block)
        result[p.symbol] = block.replace(f'"{name}"', f'"{p.symbol}"', 1)
    (OUT / "Bubble Forge.kicad_sym").write_text("\n".join(lib) + ")\n")
    (OUT / "sym-lib-table").write_text(
        "(sym_lib_table (version 7)\n"
        '  (lib (name "BubbleForge")(type "KiCad")(uri "${KIPRJMOD}/Bubble Forge.kicad_sym")(options "")(descr ""))\n)\n'
    )
    return list(result.values())


def schematic():
    sheet = uid("sheet")
    shapes = [
        '(kicad_sch (version 20250114) (generator "eeschema")',
        f'(uuid "{sheet}") (paper "A4")',
        '(title_block (title "Bubble Forge   /   Timed resonant transfer") (rev "B") (company "Bubble Forge") (comment 1 "5 V precharge   /   isolated returns   /   unverified prototype"))',
        "(lib_symbols",
        *symbols(),
        ")",
    ]
    for ref, p in PARTS.items():
        x, y, a = p.grid
        tx, ty = p.caption
        shapes.append(f'(symbol (lib_id "{p.symbol}") (at {mm(x,y)} {a})')
        if ref in {"J1", "Q2"}:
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
            f'(instances (project "Bubble Forge" (path "/{sheet}" (reference "{ref}") (unit 1)))))'
        )

    def wire(*points):
        for u, v in zip(points, points[1:]):
            shapes.append(
                f'(wire (pts (xy {mm(*u)}) (xy {mm(*v)})) (stroke (width 0.25) (type default)) (uuid "{uid((u,v))}"))'
            )

    def junction(x, y):
        shapes.append(
            f'(junction (at {mm(x,y)}) (diameter 0.95) (color 0 0 0 0) (uuid "{uid(("junction",x,y))}"))'
        )

    def rail(y, start, *taps):
        x = start
        for t, end in taps:
            wire((x, y), (t, y))
            if x != start:
                junction(x, y)
            wire((t, y), (t, end))
            x = t

    def label(net, x, y):
        shapes.append(
            f'(label "{net}" (at {mm(x,y)} 0) (effects (font (size 1.45 1.45)) (justify left bottom)) (uuid "{uid((net,x,y))}"))'
        )

    # Power stage. Common sources and the gate connect only to the floating side.
    wire((29, 48), (51, 48), (66, 48), (80, 48), (88, 48))
    wire((51, 37), (51, 48), (51, 56))
    wire((66, 48), (66, 56))
    wire((80, 48), (80, 37), (88, 37))
    wire((94, 37), (102, 37), (102, 48))
    wire((94, 48), (102, 48), (114, 48))
    wire((122, 48), (131, 48), (141, 48))
    wire((131, 37), (131, 48))
    wire((118, 54), (118, 59), (145, 59), (157, 59), (157, 57))
    wire((145, 54), (145, 59))
    wire((149, 48), (174, 48), (194, 48), (194, 56))
    wire((174, 37), (174, 48), (174, 56))
    wire((29, 50), (34, 50), (34, 69))
    rail(69, 34, (51, 62), (66, 62), (102, 62), (174, 62), (194, 62))
    for x in (51, 66, 80, 102, 131, 174):
        junction(x, 48)
    junction(145, 59)
    for row in (
        ("TANK", 38, 48),
        ("SW", 106, 48),
        ("LOAD", 154, 48),
        ("GND", 80, 69),
        ("GATE", 127, 59),
        ("FRET", 124, 48),
    ):
        label(*row)

    # Separate 5 V reservoir, supervisor, timer and gate network.
    wire((26, 103), (31, 103), (31, 90))
    rail(
        90,
        31,
        (39, 111),
        (52, 111),
        (68, 99),
        (86, 95),
        (108, 111),
        (142, 102),
        (166, 98),
    )
    wire((26, 105), (31, 105), (31, 128))
    rail(
        128,
        31,
        (39, 117),
        (52, 117),
        (68, 113),
        (96, 108),
        (108, 117),
        (121, 126),
        (142, 120),
        (166, 126),
        (200, 122),
    )
    wire((78, 106), (86, 106), (96, 106))
    wire((86, 101), (86, 106))
    junction(86, 106)
    wire((116, 107), (130, 107))
    wire((121, 120), (121, 115), (130, 115))
    wire((154, 115), (166, 115), (166, 120))
    wire((166, 115), (166, 104))
    junction(166, 115)
    wire((154, 107), (181, 107))
    wire((187, 107), (200, 107), (200, 116))
    for row in (
        ("VCTRL", 32, 90),
        ("FRET", 33, 128),
        ("OE", 88, 106),
        ("OE", 116, 107),
        ("SET", 123, 115),
        ("DIV", 157, 115),
        ("OUT", 157, 107),
        ("GATE", 192, 107),
    ):
        label(*row)

    def note(x, y, text, size=1.5, accent=False):
        style = "(bold yes) (color 35 86 128 1)" if accent else ""
        shapes.append(
            f'(text "{text}" (at {mm(x,y)} 0) (effects (font (size {size} {size}) {style}) (justify left)) (uuid "{uid(text)}"))'
        )

    for y in (24, 75):
        shapes.append(
            f'(polyline (pts (xy {mm(18,y)}) (xy {mm(215,y)})) (stroke (width 0.32) (type default) (color 35 86 128 1)) (fill (type none)) (uuid "{uid(("rule",y))}"))'
        )
    note(18, 17, "BUBBLE FORGE   /   Resonant charge transfer", 3, True)
    note(147, 17, "REV B    /    FLOATING GATE DRIVE", 1.7, True)
    note(18, 30, "01   TANK", 1.9, True)
    note(192, 30, "02   LOAD", 1.9, True)
    note(18, 82, "03   FLOATING CONTROL", 1.9, True)
    note(
        109,
        82,
        "04   17.12 kHz   /   DIVCODE 3   /   29.20 us nominal high",
        1.75,
        True,
    )
    note(18, 140, "J1 and J2   /   Separate isolated 5 V precharges", 1.55, True)
    note(
        18,
        145,
        "J3 closed inhibits the timer. Disconnect both supplies before release.",
    )
    note(18, 149, "Never bond FRET to GND. Use isolated probes on TP4 and TP5.")
    shapes.append('(sheet_instances (path "/" (page "1"))))')
    (OUT / "Bubble Forge.kicad_sch").write_text("\n".join(shapes) + "\n")


# Reference positions relative to the component centre in local coordinates.
REF_OFFSETS = {
    "J1": (0, 5.1),
    "J2": (0, -2.7),
    "J3": (0, -2.7),
    "C1": (4.1, 0),
    "C2": (2.5, 3.2),
    "C3": (2.5, -3.1),
    "C4": (0, -1.9),
    "C5": (0, -1.9),
    "R1": (0, -2.1),
    "R2": (0, 2),
    "R3": (0, -1.9),
    "R4": (0, -1.9),
    "R5": (0, -1.9),
    "R6": (0, 2),
    "R7": (0, -1.9),
    "R8": (0, 2),
    "TP1": (-4, 0),
    "TP2": (-4, 0),
    "TP3": (-4, 0),
    "TP4": (4, 0),
    "TP5": (0, 3),
    "Q1": (2.9, 0),
    "Q2": (2.9, 0),
    "U1": (0, -2.55),
    "U2": (0, -2.55),
    "L1": (0, 12.5),
    "D1": (0, 2.35),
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
    (at {board_xy(x,y)} {angle}) (path "/{uid(ref)}") (sheetname "/") (sheetfile "Bubble Forge.kicad_sch")""",
        1,
    )
    if ref in REF_OFFSETS:
        a, b = REF_OFFSETS[ref]
        text = re.sub(
            r'(\(property "Reference" "REF\*\*"\s+\(at )[^)]+',
            lambda m: f"{m[1]}{a} {b} {angle}",
            text,
            count=1,
        )
    text = text.replace(
        '(property "Reference" "REF**"', f'(property "Reference" "{ref}"', 1
    )
    text = re.sub(
        r'\(property "Value" "[^"]*"', f'(property "Value" "{p.value}"', text, count=1
    )

    assigned = Counter()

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
        assigned[pin] += 1
        fn, kind = pin_data(ref, pin)
        return (
            pad
            + f'(net {NETS[net]} "/{net}") (pinfunction "{fn}") (pintype "{kind}") (uuid "{uid(("pad",ref,pin,assigned[pin]))}"))'
        )

    text = re.sub(r'\(pad "(\d+)" .*?\n\t\)', assign, text, flags=re.S)
    if set(assigned) != set(range(1, len(p.nets) + 1)):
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

    outline((2, 0), (64, 0))
    outline((64, 0), (65.414214, 0.585786), (66, 2))
    outline((66, 2), (66, 53))
    outline((66, 53), (65.414214, 54.414214), (64, 55))
    outline((64, 55), (2, 55))
    outline((2, 55), (0.585786, 54.414214), (0, 53))
    outline((0, 53), (0, 2))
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

    def route(name, *points, layer="F.Cu", width=0.8):
        for a, b in zip(points, points[1:]):
            items.append(
                f'(segment (start {board_xy(*a)}) (end {board_xy(*b)}) (width {width}) (layer "{layer}") (net {NETS[name]}) (uuid "{uid((name,a,b,layer))}"))'
            )

    def via(net, x, y):
        items.append(
            f'(via (at {board_xy(x,y)}) (size 0.8) (drill 0.4) (layers "F.Cu" "B.Cu") (net {NETS[net]}) (uuid "{uid(("via",net,x,y))}"))'
        )

    silk(16, 3.2, "BUBBLE FORGE", 1.95, True)
    silk(48, 3.2, "TIMED LC TRANSFER   /   B", 1.1)
    stripe(2.5, 5.7, 63.5, 5.7)
    silk(10, 11.85, "TANK", 1, True)
    silk(8, 15, "+5V", 0.9)
    silk(8, 17.54, "GND", 0.9)
    silk(11, 34.05, "GND", 1, True)
    silk(56, 13.95, "LOAD", 1, True)
    silk(41, 27.1, "GATE", 0.95, True)
    silk(56, 35.85, "FRET", 1, True)
    silk(50.5, 8.1, "BIDIRECTIONAL SWITCH", 0.93)
    silk(8.5, 39, "+5V CTRL", 0.86)
    silk(6.4, 44, "+", 0.85)
    silk(6.4, 46.54, "-", 0.85)
    silk(8.5, 47.1, "FRET", 0.85)
    silk(18.1, 34.5, "INHIBIT", 0.9)
    silk(21.5, 39.05, "OE", 0.8)
    silk(21.85, 41.59, "FRET", 0.8)
    silk(59, 40.2, "17.12 kHz", 1.1, True)
    silk(59, 42.65, "365k SET", 0.92)
    stripe(2.5, 49, 63.5, 49)
    silk(33, 51.8, "ISOLATE FRET    /    REMOVE J1 + J2 BEFORE RUN", 0.98)

    # Power loop and local clamp. The load capacitor is never reset.
    route("TANK", (4, 15), (10, 15), (16.875, 15), width=1.2)
    route("TANK", (10, 9), (10, 15), (11, 16), (11, 22), (16.875, 22), width=1.2)
    route("TANK", (7, 22.5625), (10.4375, 22.5625), (11, 22), width=0.45)
    route("TANK", (16.875, 27), (23.875, 34), (24, 34), width=1.2)
    route("SW", (35.125, 27), (28.125, 34), (28, 34), width=1.2)
    route("SW", (35.125, 19.0625), (44, 19.0625), width=1.2)
    route("LOAD", (50.5, 19.0625), (54.0625, 19.0625), (56, 21), width=1.2)
    route("LOAD", (56, 11), (56, 21), (59.4125, 21), (61, 22.5875), width=0.6)
    route("GND", (61, 24.4125), (59.4125, 26), (56, 26), width=0.6)
    route("GND", (7, 24.3875), (10.4375, 24.3875), (11, 24.95), width=0.45)
    route("GND", (11, 24.95), (11, 26.8), (11, 31), width=1.2)
    via("GND", 11, 26.8)
    via("GND", 11.95, 26.8)
    route("GND", (11, 26.8), (11.95, 26.8), width=1.2)
    route(
        "GND",
        (4, 17.54),
        (4, 24.8),
        (6, 26.8),
        (11, 26.8),
        (11.95, 26.8),
        (55.2, 26.8),
        (56, 26),
        layer="B.Cu",
        width=1.5,
    )

    # Short common-source connection and gate fanout.
    for x in (44.95, 51.45):
        via("FRET", x, 22.55)
        route("FRET", (x, 20.9375), (x, 22.55), width=0.6)
    route("FRET", (44.95, 22.55), (51.45, 22.55), layer="B.Cu", width=1.2)
    route(
        "FRET",
        (51.45, 22.55),
        (51.45, 26),
        (49.45, 28),
        (48.4125, 28),
        (48.4125, 30),
        width=0.6,
    )
    via("FRET", 48.4125, 30)
    route(
        "GATE",
        (43.05, 20.9375),
        (43.05, 24),
        (45.05, 26),
        (46.5875, 26),
        (49.55, 26),
        (49.55, 20.9375),
        width=0.45,
    )
    route(
        "GATE", (46.5875, 26), (46.5875, 28), (46.5875, 29.5), (45, 31.0875), width=0.45
    )
    route("GATE", (40.7, 30), (40.7, 26.35), (43.05, 24), width=0.45)
    route("OUT", (45, 32.9125), (45, 36.9125), (45.1375, 37.05), width=0.45)

    # Set and divider traces stay on the top side next to the timer.
    route("SET", (42.8625, 38.95), (39.9625, 38.95), (37.9125, 41), width=0.32)
    route(
        "DIV",
        (45.1375, 38.95),
        (49.0375, 38.95),
        (49.0875, 39),
        (49.0875, 42),
        width=0.32,
    )
    route(
        "VCTRL",
        (45.1375, 38),
        (44.35, 38),
        (44, 38.35),
        (44, 40.55),
        (44.95, 41.5),
        width=0.32,
    )
    route("VCTRL", (44.95, 41.5), (44.95, 44), (48.9125, 44), (50.9125, 42), width=0.45)
    route("FRET", (42.8625, 38), (41.3, 38), width=0.45)
    route("FRET", (43.05, 41.5), (41.4, 41.5), width=0.6)
    route("FRET", (36.0875, 41), (34.4, 41), width=0.6)
    route("FRET", (50.9125, 39), (52.5, 39), width=0.6)

    # Independent control precharge, enable interlock and monitor.
    route(
        "OE",
        (29.0625, 40.95),
        (25, 40.95),
        (24, 39.95),
        (24, 37.05),
        (42.8625, 37.05),
        width=0.32,
    )
    route("OE", (18.1, 39.05), (23.1, 39.05), (24, 39.95), width=0.32)
    route("OE", (25, 40.95), (24.6375, 40.95), (23, 42.5875), width=0.32)
    route(
        "VCTRL",
        (4, 44),
        (9, 44),
        (11.5, 46.5),
        (23, 46.5),
        (30.95, 46.5),
        (42.45, 46.5),
        (44.95, 44),
        width=0.6,
    )
    route("VCTRL", (23, 44.4125), (23, 46.5), width=0.6)
    route(
        "VCTRL",
        (30.9375, 40),
        (30.9375, 42.9875),
        (30.95, 43),
        (30.95, 46.5),
        width=0.6,
    )
    route("FRET", (29.0625, 39.05), (27.3, 39.05), width=0.45)
    route("FRET", (29.05, 43), (27.3, 43), width=0.6)
    for x, y in (
        (41.3, 38),
        (41.4, 41.5),
        (34.4, 41),
        (52.5, 39),
        (27.3, 39.05),
        (27.3, 43),
    ):
        via("FRET", x, y)
    # Dedicated floating return on the bottom copper, separate from tank GND.
    route(
        "FRET",
        (4, 46.54),
        (11.46, 46.54),
        (14, 44),
        (15.69, 44),
        (18.1, 41.59),
        (24.76, 41.59),
        (27.3, 39.05),
        (32.45, 39.05),
        (34.4, 41),
        (34.9, 41.5),
        (41.4, 41.5),
        (43.9, 39),
        (52.5, 39),
        (56, 35.5),
        (56, 33),
        layer="B.Cu",
        width=1.2,
    )
    route("FRET", (27.3, 39.05), (27.3, 43), layer="B.Cu", width=1.2)
    route(
        "FRET",
        (41.4, 41.5),
        (41.4, 38.1),
        (41.3, 38),
        (48.4125, 30.8875),
        (48.4125, 30),
        (53, 30),
        (56, 33),
        layer="B.Cu",
        width=1.2,
    )
    items.append(")")
    (OUT / "Bubble Forge.kicad_pcb").write_text("\n".join(items) + "\n")


def project_file():
    return {
        "meta": {"version": 1, "filename": "Bubble Forge.kicad_pro"},
        "board": {
            "design_settings": {
                "drc_exclusions": [],
                "rules": {"min_clearance": 0.2, "min_track_width": 0.2},
                "track_widths": [0, 0.32, 0.45, 0.6, 0.8, 1.2, 1.5],
            }
        },
        "net_settings": {
            "classes": [{"name": "Default", "clearance": 0.2, "track_width": 0.8}],
            "meta": {"version": 4},
        },
        "sheets": [[uid("sheet"), "Root"]],
    }


def validate(sch, pcb, reports=CHECK):
    reports.mkdir(exist_ok=True, parents=True)
    cli("sch", "erc", "--severity-all", "--exit-code-violations", "-o", reports / "erc.rpt", sch)
    cli(
        "pcb",
        "drc",
        "--schematic-parity",
        "--severity-all",
        "--exit-code-violations",
        "-o",
        reports / "drc.rpt",
        pcb,
    )
    xml = reports / "BubbleForge.xml"
    cli("sch", "export", "netlist", "--format", "kicadxml", "-o", xml, sch)
    netlist = ET.parse(xml)
    components = {c.get("ref"): c for c in netlist.findall("components/comp")}
    with (OUT / "BOM.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    references = Counter()
    for row in rows:
        refs = row["References"].split()
        references.update(refs)
        if len(refs) != int(row["Qty"]):
            raise ValueError(f"Incorrect quantity for {row['MPN']}")
        values = []
        for ref in refs:
            item = components[ref]
            if (
                item.findtext("footprint") != row["Footprint"]
                or item.findtext("fields/field[@name='MPN']") != row["MPN"]
            ):
                raise ValueError(f"{ref} package or MPN differs from the BOM")
            values.append(item.findtext("value"))
        if " / ".join(dict.fromkeys(values)) != row["Value"]:
            raise ValueError(f"BOM value mismatch for {refs}")
    if references != Counter(components.keys()) or len(components) != 27:
        raise ValueError("BOM references differ from the schematic")
    pins = Counter(
        (n.get("ref"), n.get("pin"), net.get("name").removeprefix("/"))
        for net in netlist.findall("nets/net")
        for n in net.findall("node")
    )
    with (OUT / "connections.csv").open(newline="") as f:
        expected = Counter(
            (r["reference"], r["pin"], r["net"]) for r in csv.DictReader(f)
        )
    if pins != expected or len(pins) != 56:
        raise ValueError((pins - expected, expected - pins))
    return set(components)


def cli(*args):
    subprocess.run([CLI, *args], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument(
        "--export",
        action="store_true",
        help="Rebuild, validate and export schematic PDF and PCB render.",
    )
    action.add_argument(
        "--check",
        action="store_true",
        help="Check existing BOM, netlist, ERC, DRC and parity without regenerating files.",
    )
    args = parser.parse_args()
    sch, pcb = OUT / "Bubble Forge.kicad_sch", OUT / "Bubble Forge.kicad_pcb"
    if args.check:
        validate(sch, pcb)
        return
    OUT.mkdir(parents=True, exist_ok=True)
    project = OUT / "Bubble Forge.kicad_pro"
    if not project.exists():
        project.write_text(json.dumps(project_file(), indent=2) + "\n")
    schematic()
    csv_files()
    board()
    if args.export:
        validate(sch, pcb)
        DOCS.mkdir(exist_ok=True)
        cli("sch", "export", "pdf", "-o", DOCS / "BubbleForge.pdf", sch)
        cli(
            "pcb",
            "render",
            "--width",
            "1900",
            "--height",
            "1500",
            "--quality",
            "high",
            "--background",
            "opaque",
            "--rotate",
            "345,0,355",
            "--floor",
            "--zoom",
            "1.08",
            "-o",
            DOCS / "BubbleForge-3D.png",
            pcb,
        )


if __name__ == "__main__":
    main()
