#!/usr/bin/env python3
"""Check the committed KiCad project independently of the generator, then plot it."""

import csv
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
HW = ROOT / "hardware"
EXPANSION = "--expansion96" in sys.argv
if EXPANSION:
    HW /= "expansion96"
NAME = "BubbleForge96" if EXPANSION else "BubbleForge"
SHEET = HW / f"{NAME}.kicad_sch"
PCB = HW / f"{NAME}.kicad_pcb"
KICAD = (
    os.getenv("KICAD_CLI")
    or shutil.which("kicad-cli")
    or "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli"
)


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def run(source, target, *args):
    cmd = [KICAD, *args, "-o", target, source]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode:
        print(proc.stdout, proc.stderr)
        if target.suffix == ".rpt" and target.exists():
            print(target.read_text(encoding="utf-8"))
        raise SystemExit(proc.returncode)


def spans(source, tag):
    """Find balanced KiCad forms, ignoring parentheses inside quoted strings."""
    start = None
    for match in re.finditer(r'"(?:[^"\\]|\\.)*"|\([^\s()]+|\)', source):
        token = match[0]
        if start is None:
            if token == "(" + tag:
                start, depth = match.start(), 1
        elif token.startswith("("):
            depth += 1
        elif token == ")":
            depth -= 1
            if not depth:
                yield start, match.end()
                start = None
    require(start is None, f"Unterminated {tag}")


def read_design(file):
    source = file.read_text(encoding="utf-8")
    ids = re.findall(r'\(uuid\s+"?([\w-]+)', source)
    require(ids and len(ids) == len(set(ids)), f"Missing or duplicate item IDs in {file}")
    return source


def export_nets(sheet, scratch):
    xml = scratch / (sheet.stem + ".xml")
    run(sheet, xml, "sch", "export", "netlist", "--format", "kicadxml")
    return ET.parse(xml)


def groups(doc):
    # New net names are expected once the local labels are removed.
    return sorted(
        sorted((n.get("ref"), n.get("pin")) for n in net.findall("node")) for net in doc.findall("nets/net")
    )


def verify_sheet(scratch):
    sheet = read_design(SHEET)
    run(SHEET, scratch / "erc.rpt", "sch", "erc", "--severity-all", "--exit-code-violations")
    doc = export_nets(SHEET, scratch)
    require(len(doc.findall("design/sheet")) == 1, "Expected one consolidated schematic")
    symbols = {lib.get("part"): lib.findall("pins/pin") for lib in doc.findall("libparts/libpart")}
    parts = {}
    pins = Counter()
    for comp in doc.findall("components/comp"):
        ref = comp.get("ref")
        lib = comp.find("libsource")
        model = lib.get("part")
        require(ref not in parts and lib.get("lib") == "BubbleForge", f"Unexpected part {ref}")
        require(comp.findtext("footprint") == "BubbleForge:" + model, f"Unexpected footprint on {ref}")
        parts[ref] = model, comp.findtext("value")
        for pin in symbols[model]:
            pins[ref, pin.get("num"), pin.get("name"), pin.get("type")] += 1

    rows = Counter()
    nets = doc.findall("nets/net")
    for net in nets:
        name = net.get("name").removeprefix("/")
        nodes = net.findall("node")
        drivers = [n for n in nodes if n.get("pintype") in ("output", "power_out")]
        require(len(nodes) > 1 and len(drivers) == 1, f"Check endpoints of {name}")
        for node in nodes:
            ref, pin, func, kind = (node.get(k) for k in ("ref", "pin", "pinfunction", "pintype"))
            pins[ref, pin, func, kind] -= 1
            model, value = parts[ref]
            rows[ref, model, value, pin, func, kind, name] += 1
    require(not any(pins.values()), "Netlist does not cover every library terminal exactly once")
    with (HW / "connections.csv").open(encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        require(
            next(reader) == "reference model value pin function type net".split(), "Unexpected pin map header"
        )
        expected = Counter(map(tuple, reader))
    require(
        rows == expected,
        f"Pin map differs from KiCad: missing {list(expected - rows)[:3]}, extra {list(rows - expected)[:3]}",
    )
    print(f"ERC clean. {len(parts)} components, {len(nets)} nets and {len(rows)} pins match connections.csv.")

    labels = list(spans(sheet, "label"))
    require(len(labels) == len(nets), "Expected one local label per net")
    require(
        not re.search(r"\((?:global_label|hierarchical_label|sheet)\s", sheet),
        "Unexpected sheet or global interconnect",
    )
    stripped = scratch / "unlabelled.kicad_sch"
    with stripped.open("w", encoding="utf-8") as f:
        pos = 0
        for start, end in labels:
            f.write(sheet[pos:start])
            pos = end
        f.write(sheet[pos:])
    require(groups(doc) == groups(export_nets(stripped, scratch)), "A connection depends on a label")
    print("Wire continuity verified with every label removed.")
    return parts, nets


def point(x, y):
    return round(float(x) * 1000), round(float(y) * 1000)


def verify_board(scratch, parts, nets):
    board = read_design(PCB)
    run(
        PCB,
        scratch / "drc.rpt",
        "pcb",
        "drc",
        "--schematic-parity",
        "--severity-all",
        "--exit-code-violations",
    )
    placed = set()
    pads = {}
    for start, end in spans(board, "footprint"):
        block = board[start:end]
        ref = re.search(r'property\s+"Reference"\s+"([^"]+)"', block)[1]
        require(ref in parts and ref not in placed, f"Unexpected placement {ref}")
        placed.add(ref)
        model = parts[ref][0]
        require((HW / "BubbleForge.pretty" / (model + ".kicad_mod")).is_file(), f"Missing footprint {model}")
        expected = [model] + (["MechanicalOverlay"] if ref == "J1" else [])
        if EXPANSION and ref == "J1":
            expected.append("ExpansionFrame")
        if EXPANSION and ref.startswith("CELL"):
            expected.append("ExpansionPod")
        if ref == "FAN1":
            expected.append("FeederOverlay")
        models = re.findall(r'\(model\s+"\$\{KIPRJMOD\}/BubbleForge.3dshapes/([^"]+)\.wrl"', block)
        require(sorted(models) == sorted(expected), f"Wrong 3D model on {ref}")
        for name in models:
            require((HW / "BubbleForge.3dshapes" / (name + ".wrl")).is_file(), f"Missing 3D model {name}")
        x, y = point(*re.search(r"\(at\s+([-.\d]+)\s+([-.\d]+)\)", block).groups())
        for pin, dx, dy in re.findall(
            r'\(pad\s+"(\d+)"\s+smd\s+circle\s+\(at\s+([-.\d]+)\s+([-.\d]+)\)', block
        ):
            u, v = point(dx, dy)
            pads[ref, pin] = x + u, y + v
    require(placed == parts.keys(), "Missing PCB placement")
    print("DRC and schematic parity clean. Footprints and 3D assignments present.")

    # Mechanical paths have their own graphics, independent of the copper continuity traces.
    graph = defaultdict(set)
    for start, end in spans(board, "gr_line"):
        line = board[start:end]
        if re.search(r'\(layer\s+"User.1"\)', line):
            a, b = [point(x, y) for x, y in re.findall(r"\((?:start|end)\s+([-.\d]+)\s+([-.\d]+)\)", line)]
            graph[a].add(b)
            graph[b].add(a)
    used = set()
    guides = [net for net in nets if net.get("name").removeprefix("/").startswith("M_")]
    for net in guides:
        name = net.get("name")
        a, b = [pads[n.get("ref"), n.get("pin")] for n in net.findall("node")]
        require(len(graph[a]) == len(graph[b]) == 1, f"Missing guide endpoint on {name}")
        stack = [a]
        seen = set()
        while stack:
            p = stack.pop()
            require(len(graph[p]) <= 2, f"Branch on {name}")
            seen.add(p)
            stack.extend(graph[p] - seen)
        require(b in seen and not used.intersection(seen), f"Discontinuous or shared guide on {name}")
        used.update(seen)
    require(
        guides and len(pads) == 2 * len(guides) and used == graph.keys(), "Orphan mechanical guide or pad"
    )
    print(f"Traced {len(guides)} independent mechanical guides on User.1.")


def main():
    require(shutil.which(KICAD), "KiCad CLI not found. Set KICAD_CLI to the KiCad 9 executable.")
    with tempfile.TemporaryDirectory(prefix="bubbleforge-check-") as tmp:
        scratch = Path(tmp)
        parts, nets = verify_sheet(scratch)
        verify_board(scratch, parts, nets)
        pdf = scratch / f"{NAME}.pdf"
        # Over 1,100 symbols otherwise generate over 10,000 popups, beyond
        # the page annotation limit in some PDF readers.
        run(SHEET, pdf, "sch", "export", "pdf", "--exclude-pdf-property-popups")
        shutil.copyfile(pdf, ROOT / "docs" / pdf.name)
        print(f"Updated docs/{pdf.name}.")


if __name__ == "__main__":
    main()
