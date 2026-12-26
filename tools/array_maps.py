#!/usr/bin/env python3
"""Generate the archived array interface maps for the simulator and wiring explorer."""

import argparse
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))


def inp(pin, net):
    return pin, "input", net


def out(pin, net):
    return pin, "output", net


def supply(pin, net):
    return pin, "power_out", net


def rail(net, pin=None):
    return pin or net, "power_in", net


def generate(expansion=False):
    directory = ROOT / "research" / "arrays" / ("96" if expansion else "224")
    directory.mkdir(parents=True, exist_ok=True)
    if expansion:
        from tools.expansion_hardware import BANKS, LANES, design, write_schedules, harness
        from tools.expansion_rack import emit_rack

        config = design()
        banks, count = BANKS, LANES
    else:
        banks, count = 7, 32

    tiles = 144
    feeder_nets = [f"{prefix}{i}" for i in range(1, 9) for prefix in ("SUP", "RET")]
    length_mm, width_mm, thickness_mm = 100, 4, 2
    parts, ports = {}, {}
    nets = defaultdict(list)

    def block(ref, kind, value, left, right):
        # Preserve terminal numbering for every module in the archive.
        if ref in parts:
            raise ValueError(f"Duplicate module {ref}")
        parts[ref] = kind, value
        pins = left + right
        signature = [(pin, typ) for pin, typ, _ in pins]
        if ports.setdefault(kind, signature) != signature:
            raise ValueError(f"Inconsistent interface on {ref}")
        for num, (pin, typ, net) in enumerate(pins, 1):
            nets[net].append((ref, num, pin, typ))

    block("J1", "Feed", "42.72 V DC", [], [supply("DC", "VIN"), supply("RETURN", "SRC_RET")])
    block("F1", "Fuse", "Fuse", [rail("VIN")], [supply("OUT", "FUSED")])
    block("TVS1", "Clamp", "Transient clamp", [rail("FUSED"), rail("SRC_RET")], [])
    block(
        "MON1",
        "Distribution",
        "TPS37 study",
        [rail("FUSED"), rail("SRC_RET")],
        [supply("OUT", "HOT")],
    )
    block(
        "FAN1",
        "SourceStar",
        "Source star",
        [rail("HOT"), rail("SRC_RET")],
        [supply(net, net) for net in feeder_nets],
    )
    block(
        "HUB1",
        "LoadStar",
        "Load star",
        [rail(net) for net in feeder_nets],
        [supply("BUS", "BUS"), supply("GND", "GND")],
    )
    block(
        "LOAD1",
        "MainLoad",
        "Residual load" if expansion else "Selectable load",
        [rail("BUS"), rail("GND")],
        [],
    )

    # Pooled harvester and storage.
    block(
        "OR1",
        "Combiner",
        "Reverse blocking",
        [rail(f"RAW{b}", f"IN{b}") for b in range(1, banks + 1)] + [rail("GND")],
        [supply("OUT", "POOL")],
    )
    block("CIN1", "InputCap", "4.7 uF", [rail("POOL", "IN"), rail("GND")], [])
    block("L1", "BoostCoil", "22 uH study", [rail("POOL", "IN")], [supply("SW", "BOOST1")])
    block(
        "PM1",
        "Harvester",
        "Shared PMIC",
        [rail("BOOST1", pin="SW"), rail("POOL", "IN"), rail("GND")],
        [supply("VSTOR", "STORE1"), supply("GATED", "BUFFER")],
    )
    block("COUT1", "OutputCap", "4.7 uF", [rail("STORE1", pin="OUT"), rail("GND")], [])
    block("C1", "Buffer", "10 uF", [rail("BUFFER"), rail("GND")], [])
    block("R1", "SenseLoad", "1 M ohm", [rail("BUFFER"), rail("GND")], [])
    block("R2", "Leakage", "50 M ohm", [rail("BUFFER"), rail("GND")], [])
    block(
        "PATH1",
        "Charger",
        "2.1 V threshold",
        [rail("BUFFER"), rail("BUS"), rail("GND")],
        [supply("BAT", "CHARGE"), supply("AUX", "AUX")],
    )
    block("BT1", "Storage", "20 mAh / 3.7 V", [rail("CHARGE"), rail("GND")], [])
    block("AUX1", "Auxiliary", "10 mW limit", [rail("AUX"), rail("GND")], [])
    if expansion:
        block(
            "SYNC1", "FrameClock", "768 slots/s", [rail("BUS"), rail("GND")], [out("FRAME", "FRAME")]
        )

    # Preserve reverse indexing on the sequencer and collector connectors.
    for bank in range(1, banks + 1):
        first = 1 + (bank - 1) * count
        ids = range(first, first + count)
        logic, low = (f"LOGIC{bank}", f"LV{bank}")
        lock, permit, enable = (f"INTERLOCK{bank}", f"PERMIT{bank}", f"ENABLE{bank}")
        raw = f"RAW{bank}"
        block(
            f"PR{bank}",
            "Preregulator",
            "3.7 V buffer",
            [rail("BUS"), rail("GND")],
            [supply("LV", low)],
        )
        block(
            f"REG{bank}",
            "Regulator",
            "3.3 V logic",
            [rail(low, pin="LV"), rail("GND")],
            [supply("VDD", logic)],
        )
        block(
            f"HALL{bank}",
            "Hall",
            "Hall interlock",
            [rail(logic, "VDD"), rail("GND")],
            [out("SAFE", lock)],
        )
        block(
            f"CMP{bank}",
            "Comparator",
            "Comparator",
            [inp("IN", lock), rail(logic, "VDD"), rail("GND")],
            [out("OK", permit)],
        )
        block(
            f"MCU{bank}",
            "Supervisor",
            "Supervisor",
            [inp("OK", permit), rail(logic, "VDD"), rail("GND")],
            [out("EN", enable)],
        )
        if expansion:
            good, power = (f"GOOD{bank}", f"BANK{bank}")
            block(
                f"LIM{bank}",
                "BankGate",
                f"{config['bank_limit_w']:g} W budget",
                [rail("BUS"), rail("GND"), inp("ARM", enable)],
                [supply("OUT", power), out("GOOD", good)],
            )
            block(
                f"SEQ{bank}",
                "Sequencer",
                f"Phase {bank} / 3",
                [out(f"Q{j + 1}", f"FIRE{i}") for j, i in reversed(list(enumerate(ids)))],
                [
                    inp("EN", enable),
                    rail(logic, "VDD"),
                    rail("GND"),
                    inp("SYNC", "FRAME"),
                    inp("GOOD", good),
                ],
            )
            block(
                f"COL{bank}",
                "Collector",
                "32-way sum",
                [supply("DC", raw), rail("GND")],
                [rail(f"DC{i}", f"IN{j + 1}") for j, i in reversed(list(enumerate(ids)))],
            )
            for i in ids:
                ready, store = (f"READY{i}", f"RES{i}")
                block(
                    f"CHG{i}",
                    "Precharge",
                    "Charge + inhibit",
                    [rail(power, "BANK"), rail("GND"), inp("ARM", enable)],
                    [out("READY", ready), supply("OUT", store)],
                )
                block(
                    f"CP{i}",
                    "PulseStore",
                    f"{config['buffer_nominal_uf']:g} uF study",
                    [rail(store, "POS"), rail("GND")],
                    [],
                )
                block(
                    f"DRV{i}",
                    "Driver",
                    f"{config['heating_s'] * 1000000.0:.3f} us shaped",
                    [inp("FIRE", f"FIRE{i}"), rail("GND"), inp("READY", ready), rail(store, "IN")],
                    [out("PREP", f"PREP{i}"), out("COS", f"WAVE{i}"), out("HEAT", f"HEAT{i}")],
                )
                block(
                    f"JH{i}",
                    "Feedthrough",
                    "Pod interface",
                    [
                        inp("PREP", f"PREP{i}"),
                        inp("COS", f"WAVE{i}"),
                        inp("HEAT", f"HEAT{i}"),
                        rail("GND"),
                    ],
                    [out("PA", f"PA{i}"), out("PB", f"PB{i}"), out("PLASMA", f"PLASMA{i}")],
                )
                block(
                    f"CELL{i}",
                    "Chamber",
                    f"Source {config['source_mm']:g} mm",
                    [
                        inp("PREP", f"PA{i}"),
                        inp("COS", f"PB{i}"),
                        inp("HEAT", f"PLASMA{i}"),
                        rail("GND"),
                    ],
                    [out("WALL", f"M_WALL{i}"), out("SOUND", f"M_SHELL{i}")],
                )
                block(
                    f"WALL{i}",
                    "Wall",
                    "Wall pickup",
                    [inp("MOTION", f"M_WALL{i}")],
                    [out("AC", f"AC_W{i}"), rail("GND")],
                )
                block(
                    f"RX{i}",
                    "Shell",
                    f"R {config['shell_mm']:.3f} mm",
                    [inp("SOUND", f"M_SHELL{i}")],
                    [out("AC", f"AC_S{i}"), rail("GND")],
                )
                block(
                    f"BR{i}",
                    "Rectifier",
                    "Dual rectifier",
                    [inp("WALL", f"AC_W{i}"), inp("SHELL", f"AC_S{i}")],
                    [supply("DC", f"DC{i}"), rail("GND")],
                )
            continue
        block(
            f"SEQ{bank}",
            "Sequencer",
            "32-way timing",
            [out(f"Q{j + 1}", f"FIRE{i}") for j, i in reversed(list(enumerate(ids)))],
            [inp("EN", enable), rail(logic, "VDD"), rail("GND")],
        )
        block(
            f"COL{bank}",
            "Collector",
            "32-way sum",
            [supply("DC", raw), rail("GND")],
            [rail(f"DC{i}", f"IN{j + 1}") for j, i in reversed(list(enumerate(ids)))],
        )
        for i in ids:
            block(
                f"DRV{i}",
                "Driver",
                "Pulse reservoir",
                [inp("FIRE", f"FIRE{i}"), rail("BUS"), rail("GND")],
                [out("PREP", f"PREP{i}"), out("COS", f"WAVE{i}"), out("HEAT", f"HEAT{i}")],
            )
            block(
                f"CELL{i}",
                "Chamber",
                "Bubble chamber",
                [
                    inp("PREP", f"PREP{i}"),
                    inp("COS", f"WAVE{i}"),
                    inp("HEAT", f"HEAT{i}"),
                    rail("GND"),
                ],
                [out("WALL", f"M_WALL{i}"), out("SOUND", f"M_SHELL{i}")],
            )
            block(
                f"WALL{i}",
                "Wall",
                "Wall pickup",
                [inp("MOTION", f"M_WALL{i}")],
                [out("AC", f"AC_W{i}"), rail("GND")],
            )
            block(
                f"RX{i}",
                "Shell",
                "144-tile shell",
                [inp("SOUND", f"M_SHELL{i}")],
                [out("AC", f"AC_S{i}"), rail("GND")],
            )
            block(
                f"BR{i}",
                "Rectifier",
                "Dual rectifier",
                [inp("WALL", f"AC_W{i}"), inp("SHELL", f"AC_S{i}")],
                [supply("DC", f"DC{i}"), rail("GND")],
            )

    rows = []
    for name, endpoints in sorted(nets.items()):
        if len(endpoints) < 2 or sum(p[3] in ("output", "power_out") for p in endpoints) != 1:
            raise ValueError(f"Invalid endpoints on {name}")
        for ref, num, pin, typ in endpoints:
            rows.append([ref, *parts[ref], num, pin, typ, name])

    with (directory / "connections.csv").open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["reference", "model", "value", "pin", "function", "type", "net"])
        w.writerows(sorted(rows))
    print(f"{len(parts)} components / {len(nets)} nets / {len(rows)} terminals")

    # Independently index every physical tile within its shell. A matched parallel
    # array shares voltage and return. Each tile accepts only 1/144 of the sound.
    with (directory / "tiles.csv").open("w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["tile", "shell", "index", "acoustic", "positive", "negative"])
        for cell in range(1, banks * count + 1):
            for t in range(1, tiles + 1):
                writer.writerow(
                    [f"T{(cell-1)*tiles+t}", f"RX{cell}", t, f"M_SHELL{cell}", f"AC_S{cell}", "GND"]
                )

    # Pin order and model geometry match the mounted bundles. The contacts,
    # fuse, monitor path and both hubs share one lumped series resistance.
    with (directory / "feeders.csv").open("w", newline="") as f:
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
        resistance = (
            rho20 * (1 + alpha * (temperature - 20)) * length_mm * 1000 / (width_mm * thickness_mm)
        )
        for net in feeder_nets:
            fan, hub = nets[net]
            assert fan[0] == "FAN1" and hub[0] == "HUB1"
            writer.writerow(
                [
                    net[3:],
                    "supply" if net.startswith("SUP") else "return",
                    net,
                    f"{fan[0]}.{fan[1]}",
                    f"{hub[0]}.{hub[1]}",
                    length_mm,
                    width_mm,
                    thickness_mm,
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
        "Shell": f"{tiles} matched acoustic tiles, see tiles.csv for internal channels",
        "Rectifier": "Independent wall and shell rectification, isolated summed DC output",
    }
    if expansion:
        write_schedules(directory, config)
        harness(directory, rows)
        emit_rack(directory)
        notes.update(
            {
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
            }
        )
    groups = defaultdict(list)
    with (directory / "parts.csv").open("w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["Reference", "Value", "Model"])
        for ref in sorted(
            parts, key=lambda r: (r.rstrip("0123456789"), int(re.search(r"\d+", r)[0]))
        ):
            model, value = parts[ref]
            writer.writerow([ref, value, model])
            groups[model, value].append(ref)
    with (directory / "BOM.csv").open("w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            [
                "Item",
                "Qty",
                "References",
                "Description",
                "Model",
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
                    model,
                    len(ports[model]),
                    notes[model],
                    "Concept only, MPN unselected",
                ]
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--expansion96",
        action="store_true",
        help="Select the 96-cell study instead of the 224-cell study.",
    )
    generate(parser.parse_args().expansion96)
