#!/usr/bin/env python3
"""Two-layer connectivity demonstrator, using the schematic's routing trees."""

from collections import defaultdict
from forge_sheet import (
    ROOT, PROJECT, EXPANSION,
    nets,
    layout,
    parts,
    paths,
    uid,
    BANKS,
    STRIDE,
    START,
    ROW,
    FIRST,
    COUNT,
    BOTTOM,
    RIGHT,
    FEEDER_NETS,
    LENGTH_MM,
    WIDTH_MM,
    THICKNESS_MM,
)

LIB = ROOT / "BubbleForge.pretty"
MODELS = ROOT / "BubbleForge.3dshapes"
LIB.mkdir(exist_ok=True)
MODELS.mkdir(exist_ok=True)
(ROOT / "fp-lib-table").write_text(
    '(fp_lib_table (version 7) (lib (name "BubbleForge") (type "KiCad") (uri "${KIPRJMOD}/BubbleForge.pretty") (options "") (descr "Concept module carriers")))\n'
)
S = 0.4
if EXPANSION:
    from expansion_rack import emit_rack, pod_center
    emit_rack(ROOT, MODELS)



def xy(pos):
    x, y = pos
    return f"{20+x*S:.4f} {16+y*S:.4f}"


def ident(key):
    return f'(uuid "{uid(("board",key))}")'


def mechanical(net):
    return net.startswith("M_")


board = ["""(kicad_pcb (version 20241229) (generator "pcbnew") (general (thickness 1.6))
(paper "A0")
(layers (0 "F.Cu" signal) (2 "B.Cu" signal)
(9 "F.Adhes" user) (11 "B.Adhes" user) (13 "F.Paste" user) (15 "B.Paste" user)
(5 "F.SilkS" user) (7 "B.SilkS" user) (1 "F.Mask" user) (3 "B.Mask" user)
(17 "Dwgs.User" user) (19 "Cmts.User" user) (21 "Eco1.User" user) (23 "Eco2.User" user)
(25 "Edge.Cuts" user) (27 "Margin" user) (31 "F.CrtYd" user) (29 "B.CrtYd" user)
(35 "F.Fab" user) (33 "B.Fab" user) (39 "User.1" user "Mechanical paths"))
(setup (pad_to_mask_clearance 0) (tenting front back)
(stackup
(layer "F.SilkS" (type "Top Silk Screen"))
(layer "F.Paste" (type "Top Solder Paste"))
(layer "F.Mask" (type "Top Solder Mask") (color "Black") (thickness 0.01))
(layer "F.Cu" (type "copper") (thickness 0.035))
(layer "dielectric 1" (type "core") (thickness 1.51) (material "FR4") (epsilon_r 4.5) (loss_tangent 0.02))
(layer "B.Cu" (type "copper") (thickness 0.035))
(layer "B.Mask" (type "Bottom Solder Mask") (color "Black") (thickness 0.01))
(layer "B.Paste" (type "Bottom Solder Paste"))
(layer "B.SilkS" (type "Bottom Silk Screen"))))
(net 0 "")"""]
# Preserve the existing array net IDs when the harness is added or resized.
external = {"HOT", "SRC_RET", *FEEDER_NETS}
# Retain the old per-bank allocation slots to avoid renumbering every route
# when moving to one PMIC. Vacant slots are never emitted into the board.
reserved = {f"{prefix}{bank}" for prefix in ("BOOST", "STORE") for bank in range(1, BANKS + 1)}
ordered = sorted((nets.keys() | reserved) - external - {"POOL"}) + sorted(external) + ["POOL"]
codes = {net: i + 1 for i, net in enumerate(ordered) if net in nets}
contacts = defaultdict(list)
# Keep the common rails first in both placement and route serialization.
route_order = dict.fromkeys(["VIN", "GND", *nets])
for net in route_order:
    board.append(f'(net {codes[net]} "/{net}")')
    for ref, pin, signal, kind, side, pos in nets[net]:
        contacts[ref].append((pin, signal, kind, side, pos, net))


def footprint(ref, local):
    model, value = parts[ref]
    x, y, w, h = layout[ref]
    fp_id = "BubbleForge:" + model if local else model
    fp = [f'(footprint "{fp_id}"']
    if local:
        fp.append(
            f'(layer "F.Cu") (uuid "{uid(("fp",ref))}") (at {xy((x,y))}) (path "/{uid(ref)}") (sheetname "/") (sheetfile "{PROJECT}.kicad_sch")'
        )
    else:
        fp.append('(version 20241229) (generator "pcbnew") (layer "F.Cu")')
    fp.append(
        f'(property "Reference" "{ref if local else "REF**"}" (at 0 {-S*h-1.0:.4f} 0) (layer "F.SilkS") (effects (font (size 0.92 0.92) (thickness 0.15))))'
    )
    fp.append(
        f'(property "Value" "{value if local else model}" (at 0 0 0) (layer "F.Fab") (hide yes) (effects (font (size 0.65 0.65) (thickness 0.12))))'
    )
    fp.append("(attr smd)")
    for layer, dx, dy in (("F.Fab", 0, 0), ("F.SilkS", 0.18, 0.04), ("F.CrtYd", 1.8, 0.28)):
        half_w, half_h = S * w + dx, S * h + dy
        fp.append(
            f'(fp_rect (start {-half_w:.4f} {-half_h:.4f}) (end {half_w:.4f} {half_h:.4f}) (stroke (width {0.05 if layer=="F.CrtYd" else 0.1}) (type default)) (fill none) (layer "{layer}"))'
        )
    for num, signal, kind, side, (px, py), net in sorted(contacts[ref]):
        a, b = (px - x) * S, (py - y) * S
        if mechanical(net):
            fp.append(
                f'(fp_circle (center {a:.4f} {b:.4f}) (end {a+0.24:.4f} {b:.4f}) (stroke (width 0.1) (type default)) (fill none) (layer "User.1"))'
            )
            fp.append(
                f'(fp_text user "{num}" (at {a-0.7*side:.4f} {b:.4f}) (layer "F.Fab") (effects (font (size 0.35 0.35) (thickness 0.06))))'
            )
            # Passive, isolated alignment/continuity coupon for the mechanical overlay.
            conn = (
                f'(net {codes[net]} "/{net}") (pinfunction "{signal}") (pintype "{kind}")'
                if local
                else ""
            )
            fp.append(
                f'(pad "{num}" smd circle (at {a:.4f} {b:.4f}) (size 0.50 0.50) (layers "F.Cu" "F.Mask") {conn})'
            )
        else:
            conn = (
                f'(net {codes[net]} "/{net}") (pinfunction "{signal}") (pintype "{kind}")'
                if local
                else ""
            )
            fp.append(
                f'(pad "{num}" smd roundrect (at {a:.4f} {b:.4f}) (size 0.85 0.48) (layers "F.Cu" "F.Paste" "F.Mask") (roundrect_rratio 0.17) {conn})'
            )
    fp.append(
        f'(model "${{KIPRJMOD}}/BubbleForge.3dshapes/{model}.wrl" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))'
    )
    if local and EXPANSION and (ref == "J1" or ref.startswith("CELL")):
        # Display the external rack beside the interface board. KiCad model
        # offsets use the opposite Y axis to board placements, all in mm.
        frame = ref == "J1"
        model_name = "ExpansionFrame" if frame else "ExpansionPod"
        px, py, pz = (0, 0, 0) if frame else pod_center(int(ref[4:]))
        dx, dy = S*(18-x)+px, S*(y-BOTTOM-80)+py
        fp.append(
            f'(model "${{KIPRJMOD}}/BubbleForge.3dshapes/{model_name}.wrl" (offset (xyz {dx:.4f} {dy:.4f} {pz:.4f})) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))'
        )
    if ref == "J1":
        fp.append(
            '(model "${KIPRJMOD}/BubbleForge.3dshapes/MechanicalOverlay.wrl" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))'
        )
    if ref == "FAN1":
        fp.append(
            '(model "${KIPRJMOD}/BubbleForge.3dshapes/FeederOverlay.wrl" (offset (xyz 0 0 0)) (scale (xyz 1 1 1)) (rotate (xyz 0 0 0)))'
        )
    fp.append(")")
    return "\n".join(fp)


written = set()
for ref, (kind, _) in parts.items():
    board.append(footprint(ref, True))
    if kind not in written:
        (LIB / f"{kind}.kicad_mod").write_text(footprint(ref, False) + "\n")
        written.add(kind)


vias = 0
tracks = 0
for net in route_order:
    path = paths[net]
    layers = defaultdict(set)
    for a, b in path.segments:
        if mechanical(net):
            board.append(
                f'(gr_line (start {xy(a)}) (end {xy(b)}) (stroke (width 0.25) (type solid)) (layer "User.1") {ident(("guide",net,a,b))})'
            )
        layer = "F.Cu" if a[1] == b[1] else "B.Cu"
        layers[a].add(layer)
        layers[b].add(layer)
        width = 0.28 if net in ("GND", "VIN", "FUSED", "BUS", "HOT", "SRC_RET", *FEEDER_NETS) else 0.16
        board.append(
            f'(segment (start {xy(a)}) (end {xy(b)}) (width {width}) (layer "{layer}") (net {codes[net]}) {ident((net,a,b))})'
        )
        tracks += 1
    for p, ls in layers.items():
        if len(ls) > 1:
            board.append(
                f'(via (at {xy(p)}) (size 0.55) (drill 0.30) (layers "F.Cu" "B.Cu") (net {codes[net]}) {ident((net,p))})'
            )
            vias += 1


def edge(a, b):
    board.append(
        f'(gr_line (start {xy(a)}) (end {xy(b)}) (stroke (width 0.05) (type solid)) (layer "Edge.Cuts") {ident(("edge",a,b))})'
    )


def silk(x, y, text, size=1.2):
    board.append(
        f'(gr_text "{text}" (at {xy((x,y))} 0) (layer "F.SilkS") {ident((text,x,y))} (effects (font (size {size} {size}) (thickness {size/6}))))'
    )


corners = [(18, 8), (RIGHT - 18, 8), (RIGHT - 18, BOTTOM), (18, BOTTOM)]
for i, (x, y) in enumerate(corners):
    edge(corners[i - 1], (x, y))
    cx, cy = x + (12 if x == 18 else -12), y + (12 if y == 8 else -12)
    board.append(
        f'(gr_circle (center {xy((cx,cy))}) (end {xy((cx+4,cy))}) (stroke (width 0.05) (type solid)) (fill no) (layer "Edge.Cuts") {ident((x,y))})'
    )

silk(240, 26, "B U B B L E   /   F O R G E", 4.8)
silk(700, 26, "EXPANSION   /   96    +    THREE BANKS   /   8 Hz" if EXPANSION else "224    +    DIRECT DC    /    ACOUSTIC RECOVERY", 2.8)
silk(1250, 26, "OR1    >    PM1    >    BUFFER    >    STORAGE   /   AUX", 2.7)
silk(2020, 26, "CONNECTIVITY DEMONSTRATOR      /      NOT FOR FABRICATION", 2.6)
silk(1980, 64, "M_WALL     +     M_SHELL       /       ISOLATED CONTINUITY TRACES", 1.7)
silk(842, 58, "42.72 V     /     TERMINAL MODEL", 1.8)
silk(842, 72, "8 PAIRS    /    EXTERNAL Cu    /    PCB TRACES FOR CONTINUITY", 1.2)
for bank in range(BANKS):
    x = START + STRIDE * bank
    silk(
        x + 166,
        134,
        f"BANK    {bank+1:02}      /      CELLS    {bank*COUNT+1:03}   -   {(bank+1)*COUNT:03}",
        2.3,
    )
    if EXPANSION:
        silk(x+369, 224, "32 CHANNELS     /     PHASE "+str(bank+1)+" OF 3     /     7 W LIMIT", 2.6)
        silk(x+369, 244, "ARM    +    GOOD    +    READY       /       SKIP MISSED SLOTS", 1.8)
        for xc, text in [(110,"CHARGE"), (196,"STORE"), (244,"DRIVE"), (320,"INTERFACE"),
                         (398,"POD"), (544,"PICKUP"), (650,"RECTIFY")]:
            silk(x+xc, 296, text, 1.6)
        for row in range(0, COUNT, 4):
            silk(x+490, FIRST+ROW*row+13, f"POD  {bank*COUNT+row+1:03}", 1.5)
        silk(x+369, BOTTOM-18, "REMOTE HEADS     /     80 mm PITCH     /     REFERENCE CHAMBERS.CSV", 1.6)
        continue
    silk(x + 166, 227, f"RAW{bank+1}    /    OR1", 1.7)
    silk(x + 166, 242, "32   >   POOL", 1.2)
    for xc, text in [(96, "DRIVE"), (144, "CAVITY"), (192, "PICKUP"), (240, "RECTIFY")]:
        silk(x + xc, 290, text)
    for row in range(COUNT):
        if row % 4 == 0:
            silk(x + 40, FIRST + ROW * row, f"{bank*COUNT+row+1:03}", 1.6)
    silk(
        x + 166,
        BOTTOM - 18,
        f"FIRE    >    PULSE    >    WALL    +    SHELL    >    DC   /   {bank+1:02}",
        1.45,
    )
board.append(")")
(ROOT / f"{PROJECT}.kicad_pcb").write_text("\n".join(board) + "\n")
print(f"{tracks} copper segments, {vias} vias, {sum(map(mechanical,nets))} mechanical routes")

from forge_models import emit_models, emit_feeder

emit_models(MODELS, S, layout, parts, contacts, paths)
emit_feeder(MODELS, S, layout, paths, FEEDER_NETS, LENGTH_MM, WIDTH_MM, THICKNESS_MM)
