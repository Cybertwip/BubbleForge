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
CLI = os.getenv("KICAD_CLI") or shutil.which("kicad-cli") or str(MAC/"MacOS/kicad-cli")
FOOTPRINTS = Path(os.getenv("KICAD9_FOOTPRINT_DIR", SHARE/"footprints"))
SYMBOLS = Path(os.getenv("KICAD9_SYMBOL_DIR", SHARE/"symbols"))
MODELS = Path(os.getenv("KICAD9_3DMODEL_DIR", SHARE/"3dmodels"))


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
    return Part("Connector:TestPoint",net,"TestPoint:TestPoint_Keystone_5000-5004_Miniature",
        "Keystone Electronics","5000","Miniature loop, 1 mm hole","https://www.keyelco.com/product-pdf.cfm?p=1310",
        (net,),(x,28,0),(sx,sy,0),(sx,sy-6))


def diode(nets, y, sy, angle):
    # Pin one is the cathode for both the stock schematic and DO-41 land pattern.
    return Part("Device:D_Schottky","1N5819","Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal",
        "Vishay","1N5819-E3/54","40 V Schottky, DO-41, band at pad 1",
        "https://www.vishay.com/docs/88525/1n5817.pdf",nets,
        (44.16 if angle else 34,y,angle),(136,sy,angle),(136,sy-5))


# Nets in physical pin order, board placement (mm), symbol and text placement (50 mil).
PARTS = {
 "C1":Part("Device:C","10uF","Capacitor_SMD:C_1210_3225Metric","KEMET","C1210C106K3RACTU",
    "25 V X7R ±10%, 1210","https://search.kemet.com/component-documentation/download/specsheet/C1210C106K3RACTU",
    ("TANK","GND"),(12.475,19,0),(56,82,0),(62,81)),
 "C2":Part("Device:C","1uF","Capacitor_THT:C_Rect_L7.2mm_W3.5mm_P5.00mm_FKS2_FKP2_MKS2_MKP2",
    "WIMA","MKS2B041001C00KSSD","50 V PET ±10%, 5 mm pitch",
    "https://www.digikey.com/en/products/detail/taw-electronics-inc/MKS2B041001C00KSSD/16692706",
    ("LOAD","GND"),(51,10.5,0),(176,82,0),(182,81)),
 "D1":diode(("LOAD","SEND"),10.5,42,180),
 "D2":diode(("RECLAIM","LOAD"),19,78,0),
 "J1":Part("Connector_Generic:Conn_01x02","PRECHARGE",header(2),"Samtec","TSW-102-07-G-S",
    "1 x 2 vertical 2.54 mm","https://www.samtec.com/products/tsw-102-07-g-s",
    ("TANK","GND"),(4,16,0),(32,60,0),(32,54)),
 "J2":Part("Connector_Generic:Conn_01x03","SELECT",header(3),"Samtec","TSW-103-07-G-S",
    "1 x 3 vertical 2.54 mm","https://www.samtec.com/products/tsw-103-07-g-s",
    ("SEND","COM","RECLAIM"),(26,12,0),(112,60,0),(119,59)),
 "J3":Part("Connector_Generic:Conn_01x02","RESET",header(2),"Samtec","TSW-102-07-G-S",
    "1 x 2 vertical 2.54 mm","https://www.samtec.com/products/tsw-102-07-g-s",
    ("LOAD","RESET"),(58,18,0),(202,60,0),(202,54)),
 "L1":Part("Device:L","100uH","Inductor_THT:L_Radial_D8.7mm_P5.00mm_Fastron_07HCP",
    "Bourns","RLB0914-101KL","±10%, 0.28 ohm max, radial 5 mm pitch",
    "https://www.digikey.com/en/products/detail/bourns-inc/RLB0914-101KL/2352772",
    ("TANK","COM"),(10,9.5,0),(83,60,90),(83,55)),
 "R1":Part("Device:R","1k","Resistor_SMD:R_0805_2012Metric","Yageo","RC0805FR-071KL",
    "1% 125 mW 0805","https://www.digikey.com/en/products/detail/yageo/RC0805FR-071KL/727444",
    ("RESET","GND"),(55.9125,25,0),(194,82,0),(200,81)),
 "TP1":probe("TANK",10,56,48),
 "TP2":probe("LOAD",47.5,176,48),
 "TP3":probe("GND",31,116,92),
}
NETS = {name:i for i,name in enumerate(("TANK","GND","COM","SEND","LOAD","RECLAIM","RESET"),1)}


def uid(key):
    return str(uuid.uuid5(uuid.NAMESPACE_URL,"BubbleForge/Return5/"+str(key)))


def pin_function(ref,i):
    if ref.startswith("D"):
        return ("K","A")[i-1]
    if ref.startswith("J"):
        return f"Pin_{i}"
    if ref.startswith(("TP","L")):
        return str(i)
    return "~"


def csv_files():
    with (OUT/"connections.csv").open("w",newline="") as file:
        write=csv.writer(file,lineterminator="\n").writerow
        write(["reference","model","value","pin","function","type","net"])
        for ref,p in PARTS.items():
            for i,net in enumerate(p.nets,1):
                write([ref,p.symbol,p.value,i,pin_function(ref,i),"passive",net])
    groups={}
    for ref,p in PARTS.items():
        groups.setdefault(p.mpn,[]).append(ref)
    with (OUT/"BOM.csv").open("w",newline="") as file:
        write=csv.writer(file,lineterminator="\n").writerow
        write(["Item","Qty","References","Manufacturer","MPN","Specification","Footprint","Source"])
        for i,(mpn,refs) in enumerate(groups.items(),1):
            p=PARTS[refs[0]]
            write([i,len(refs)," ".join(refs),p.maker,mpn,p.spec,p.footprint,p.url])


def stock_symbol(name):
    lib,key=name.split(":")
    text=(SYMBOLS/(lib+".kicad_sym")).read_text()
    # These seven stock symbols are all base symbols without inheritance.
    block=text.split(f'\n\t(symbol "{key}"\n',1)[1].split('\n\t)\n',1)[0]
    assert "(extends " not in block
    return f'(symbol "{name}"\n{block}\n)'


def mm(x,y):
    return f"{x*1.27:.4f} {y*1.27:.4f}"


def schematic():
    sheet=uid("sheet")
    shapes=['(kicad_sch (version 20250114) (generator "eeschema")',
        f'(uuid "{sheet}") (paper "A4")',
        '(title_block (title "Return5   /   Passive resonant transfer") (rev "A") (company "Bubble Forge") (comment 1 "5 V precharge only   /   disconnect source before transfer"))',
        '(lib_symbols',*(stock_symbol(s) for s in sorted({p.symbol for p in PARTS.values()})),')']
    for ref,p in PARTS.items():
        x,y,a=p.grid
        tx,ty=p.caption
        shapes.append(f'(symbol (lib_id "{p.symbol}") (at {mm(x,y)} {a})')
        if ref=="J1":
            shapes.append("(mirror y)")
        shapes.append(f'(unit 1) (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no) (uuid "{uid(ref)}")')
        for i,(key,value) in enumerate([("Reference",ref),("Value",p.value),("Footprint",p.footprint),
                     ("Datasheet",p.url),("Manufacturer",p.maker),("MPN",p.mpn)]):
            loc=mm(tx,ty+i*2.3) if i<2 else mm(x,y)
            hide="(hide yes)" if i>=2 else ""
            shapes.append(f'(property "{key}" "{value}" (at {loc} {a%180}) (effects (font (size 1.4 1.4)) {hide}))')
        for pin in range(1,len(p.nets)+1):
            shapes.append(f'(pin "{pin}" (uuid "{uid((ref,pin))}"))')
        shapes.append(f'(instances (project "Return5" (path "/{sheet}" (reference "{ref}") (unit 1)))))')
    def wire(*points):
        for u,v in zip(points,points[1:]):
            shapes.append(f'(wire (pts (xy {mm(*u)}) (xy {mm(*v)})) (stroke (width 0.25) (type default)) (uuid "{uid((u,v))}"))')
    wire((36,60),(56,60),(80,60))
    wire((56,48),(56,60),(56,79))
    wire((86,60),(108,60))
    wire((108,58),(102,58),(102,42),(133,42))
    wire((108,62),(102,62),(102,78),(133,78))
    wire((139,42),(158,42),(158,60),(158,78),(139,78))
    wire((158,60),(176,60),(198,60))
    wire((176,48),(176,60),(176,79))
    wire((198,62),(194,62),(194,79))
    wire((36,62),(40,62),(40,103),(56,103),(116,103),(176,103),(194,103),(194,85))
    for x in (56,176):
        wire((x,85),(x,103))
    wire((116,92),(116,103))
    for x,y in ((56,60),(158,60),(176,60),(56,103),(116,103),(176,103)):
        shapes.append(f'(junction (at {mm(x,y)}) (diameter 0.95) (color 0 0 0 0) (uuid "{uid(("junction",x,y))}"))')
    for net,x,y in [('TANK',65,60),('COM',92,60),('SEND',111,42),('RECLAIM',111,78),
                        ('LOAD',164,60),('RESET',194,72),('GND',77,103)]:
        shapes.append(f'(label "{net}" (at {mm(x,y)} 0) (effects (font (size 1.45 1.45)) (justify left bottom)) (uuid "{uid(net)}"))')
    def note(x,y,text,size=1.5,accent=False):
        style='(bold yes) (color 35 86 128 1)' if accent else ''
        shapes.append(f'(text "{text}" (at {mm(x,y)} 0) (effects (font (size {size} {size}) {style}) (justify left)) (uuid "{uid(text)}"))')
    def rule(y):
        shapes.append(f'(polyline (pts (xy {mm(18,y)}) (xy {mm(215,y)})) (stroke (width 0.32) (type default) (color 35 86 128 1)) (fill (type none)) (uuid "{uid(("rule",y))}"))')
    note(18,18,"RETURN 5   /   Resonant charge transfer",3.2,True)
    note(18,24,"5 V precharge     /     125 uJ nominal at C1     /     External break-before-make selector",1.65)
    rule(29)
    note(18,34,"01    PRECHARGE",1.8,True)
    note(82,34,"02    SEND AND RECLAIM",1.8,True)
    note(164,34,"03    LOAD AND RESET",1.8,True)
    note(59,88,"25 V  X7R",1.25)
    note(179,88,"50 V  PET",1.25)
    rule(109)
    note(18,115,"J1    /    SOURCE",1.55,True)
    note(18,120,"Pin 1 to +5 V, pin 2 to GND.")
    note(18,124,"Disconnect before closing J2.")
    note(82,115,"J2    /    SELECT ONE PATH",1.55,True)
    note(82,120,"1-2 sends. Open first, then 2-3 reclaims.")
    note(82,124,"Allow current to decay before switching.")
    note(164,115,"J3    /    RESIDUAL",1.55,True)
    note(164,120,"Close only with J1 and J2 open.")
    note(164,124,"R1 drains C2 only. Check both probes.")
    note(18,143,"D1 and D2   /   Band at pad 1",1.5,True)
    note(18,148,"D1 cathode to LOAD. D2 cathode to RECLAIM.")
    shapes.append('(sheet_instances (path "/" (page "1"))))')
    (OUT/"Return5.kicad_sch").write_text("\n".join(shapes)+"\n")
