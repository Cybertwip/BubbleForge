"""Draw the installed DC feeder and its modeled steady losses as a printable SVG."""
from csv import DictReader
from dataclasses import replace
from math import isclose
from pathlib import Path
import sys
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from electronics.distribution import FEEDER
from expando import low_loss_point
from tools.energy_diagram import INK, MUTED, PURPLE, RUST, TEAL, mw


def read_rows(name):
    with (ROOT / 'hardware' / name).open(encoding='utf-8', newline='') as stream:
        return list(DictReader(stream))


def harness(feed):
    """Verify the fixed module connections and obtain the pin labels from the schedule."""
    nets = {}
    for pin in read_rows('connections.csv'):
        terminal = f"{pin['reference']}.{pin['pin']}"
        nets.setdefault(pin['net'], []).append(terminal)
    for net, terminals in {
        'VIN': ['J1.1', 'F1.1'], 'FUSED': ['F1.2', 'MON1.1', 'TVS1.1'],
        'HOT': ['MON1.3', 'FAN1.1'], 'SRC_RET': ['J1.2', 'MON1.2', 'TVS1.2', 'FAN1.2'],
    }.items():
        if sorted(nets[net]) != sorted(terminals):
            raise ValueError(f'Unexpected terminals on {net}')
    for net, terminals in [('BUS', {'HUB1.17', 'LOAD1.1'}), ('GND', {'HUB1.18', 'LOAD1.2'})]:
        if not terminals.issubset(nets[net]):
            raise ValueError(f'Missing load connection on {net}')

    bars = read_rows('feeders.csv')
    if feed['pairs'] != 8 or len(bars) != 2 * feed['pairs']:
        raise ValueError('Expected eight supply and return pairs')
    for index, bar in enumerate(bars):
        pair, polarity = divmod(index, 2)
        net = ('SUP', 'RET')[polarity] + str(pair + 1)
        if (bar['net'] != net or bar['role'] != ('supply', 'return')[polarity]
                or int(bar['pair']) != pair + 1
                or sorted(nets[net]) != [bar['source_end'], bar['load_end']]
                or not bar['source_end'].startswith('FAN1.')
                or not bar['load_end'].startswith('HUB1.')
                or float(bar['length_mm']) != feed['length_mm']
                or float(bar['temperature_C']) != feed['copper_degC']
                or bar['width_mm'] != bars[0]['width_mm']
                or bar['thickness_mm'] != bars[0]['thickness_mm']
                or float(bar['width_mm']) * float(bar['thickness_mm']) != feed['area_mm2']
                or not isclose(float(bar['resistance_ohm']), feed['single_bar_ohm'])):
            raise ValueError(f'Feeder schedule and model disagree on {net}')
    return bars


def render(op):
    if op['profile_mode'] != 'low_loss':
        raise ValueError('Expected the low-loss operating point')
    vin, bus = op['circuit']['vin_V'], op['converter_output_W']
    feed = FEEDER.solve(vin, bus)
    if feed != op['distribution'] or not isclose(feed['source_W'], op['input_W'], rel_tol=1e-12):
        raise ValueError('Feeder does not match the operating point')
    bars = harness(feed)
    monitor = feed['monitor']
    array = op['bubble_array']
    main = op['main_load_W']
    load_a = feed['lane_A'] * feed['pairs']
    out = ['''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 1130" role="img" aria-labelledby="title desc">
<title id="title">Bubble Forge · Paired DC feeder</title>
<desc id="desc">J1 supplies the load through a fuse, monitored feed and eight parallel copper pairs.
The arrows show conventional current. Equal sharing and common contact resistance require measurement.
A table shows how shared resistance changes the voltage drop and loss between J1 and HUB1.</desc>
<style>
text {font-family:Arial,Helvetica,sans-serif;font-variant-numeric:tabular-nums}
@media print {svg {width:100%}}
</style>
<rect width="1600" height="1130" fill="#fbfaff"/>''']

    def text(x, y, label, size=19, color=MUTED, weight=400, align='start'):
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                   f'font-weight="{weight}" text-anchor="{align}">{escape(str(label))}</text>')

    def box(x, y, w, h, fill, stroke='none', radius=16):
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" '
                   f'fill="{fill}" stroke="{stroke}" stroke-width="2"/>')

    def wire(x1, y1, x2, y2, color=PURPLE):
        out.append(f'<path d="M{x1} {y1} L{x2} {y2}" stroke="{color}" stroke-width="3"/>')

    def dot(x, y, color):
        out.append(f'<circle cx="{x}" cy="{y}" r="4.5" fill="{color}"/>')

    def arrow(x, y, color):
        offset = -12 if color == PURPLE else 12
        out.append(f'<path d="M{x} {y} l{offset} -7 v14 Z" fill="{color}"/>')

    def label(x, y, name, color=PURPLE, size=17):
        text(x, y, name, size, color, 700, 'middle')

    box(36, 26, 1528, 112, '#322052')
    text(62, 63, f"BUBBLE FORGE    /    LOW LOSS    /    {array['repetition_hz_per_cell']:g} Hz    /    SIMULATION",
         18, '#d6c4ff', 700)
    text(62, 112, 'Eight parallel DC feeder pairs', 42, '#fff', 700)
    text(1535, 66, 'DISTRIBUTION LOSS   /   J1 TO HUB1', 18, '#ecdeff', 700, 'end')
    text(1535, 111, mw(feed['loss_W']), 41, '#ffd3bc', 700, 'end')

    # Source and load stars are distinct nodes. Only the harness joins their returns.
    box(48, 162, 1504, 495, '#fff', '#cdc0e6')
    text(72, 200, 'J1   /   External DC input', 18, PURPLE, 700)
    text(72, 242, f"{feed['source_W']:.8f} W", 32, INK, 700)
    text(72, 274, f"{vin:.2f} V   ·   {feed['source_A']:.6f} A")
    text(1156, 200, 'HUB1   /   DC bus output', 18, PURPLE, 700)
    text(1156, 242, f'{bus:.8f} W', 32, INK, 700)
    text(1156, 274, f"{feed['output_V']:.6f} V   ·   {load_a:.6f} A")

    wire(114, 338, 470, 338)
    wire(114, 480, 470, 480, TEAL)
    box(72, 314, 42, 190, '#f0ebfc', '#cdc0e6', 10)
    label(93, 344, 1)
    label(93, 415, 'J1', INK, 19)
    label(93, 486, 2, TEAL)
    label(143, 320, 'VIN')
    box(166, 318, 50, 40, '#f0ebfc', '#cdc0e6', 8)
    label(191, 344, 'F1', INK)
    label(257, 320, 'FUSED')
    wire(257, 338, 257, 410)
    wire(257, 410, 257, 480, TEAL)
    box(220, 389, 74, 42, '#fff5ef', '#e6b196', 8)
    label(257, 416, 'TVS1', RUST)
    dot(257, 338, PURPLE)
    dot(257, 480, TEAL)
    box(308, 312, 102, 126, '#f0ebfc', '#cdc0e6', 10)
    wire(308, 338, 410, 338)
    wire(359, 338, 359, 358)
    dot(359, 338, PURPLE)
    label(359, 383, 'MON1', INK, 19)
    label(359, 411, 'TPS37')
    wire(359, 438, 359, 480, TEAL)
    dot(359, 480, TEAL)
    label(440, 320, 'HOT')
    arrow(456, 338, PURPLE)
    arrow(133, 480, TEAL)
    label(288, 509, 'SRC_RET', TEAL)
    text(72, 557, 'MON1   /   Monitored pass-through', 19, PURPLE, 700)
    text(72, 588, 'The TPS37 senses the fused supply.')
    text(72, 619, 'Upstream conversion is excluded.')

    # Each number is a physical pin on the adjacent functional module.
    label(522, 200, 'FAN1', PURPLE, 19)
    label(1078, 200, 'HUB1', PURPLE, 19)
    label(800, 200, f"{feed['lane_A'] * 1e3:.3f} mA per pair", INK, 21)
    for x, pin in [(470, 1), (1026, 17)]:
        box(x, 215, 104, 384, '#f0ebfc', '#cdc0e6', 11)
        terminal_x = x + (22 if pin == 1 else 82)
        label(terminal_x, 344, pin)
        label(terminal_x, 486, pin + 1, TEAL)

    for bar in bars:
        pair = int(bar['pair'])
        supply = bar['role'] == 'supply'
        y = 215 + 48 * (pair - 1) + (14 if supply else 34)
        color = PURPLE if supply else TEAL
        if supply and pair % 2 == 0:
            box(575, y - 14, 450, 48, '#f8f7fc', radius=0)
        label(550, y + 6, bar['source_end'].split('.')[1], color)
        label(1050, y + 6, bar['load_end'].split('.')[1], color)
        wire(574, y, 756, y, color)
        wire(844, y, 1026, y, color)
        dot(574, y, color)
        dot(1026, y, color)
        arrow(946 if supply else 654, y, color)
        label(800, y + 6, bar['net'], color)
    label(800, 634, f"Each copper bar   /   {feed['length_mm']:g} × {bars[0]['width_mm']} × "
          f"{bars[0]['thickness_mm']} mm   /   {feed['copper_degC']:g} °C", MUTED, 18)

    wire(1130, 338, 1436, 338)
    wire(1130, 480, 1436, 480, TEAL)
    label(1180, 320, 'BUS')
    label(1180, 509, 'GND', TEAL)
    arrow(1205, 338, PURPLE)
    arrow(1149, 480, TEAL)
    for x, name, power in [(1246, 'LOAD1', f'{main:.6f} W'),
                           (1436, f"{array['cell_count']} cells", f'{(bus-main)*1e3:.5f} mW')]:
        wire(x, 338, x, 367)
        wire(x, 451, x, 480, TEAL)
        box(x - 88, 367, 176, 84, '#f0ebfc', '#cdc0e6', 10)
        label(x, 399, name, PURPLE, 18)
        label(x, 430, power, INK, 20)
    dot(1246, 338, PURPLE)
    dot(1246, 480, TEAL)
    text(1156, 557, 'Array draw includes control power', 19, PURPLE, 700)
    text(1156, 588, 'LOAD1 receives power from the bus.')
    text(1156, 619, 'Recovery is accounted for separately.')

    # The bar shows fractions of the feeder loss only, in the same order as the rows.
    box(48, 681, 740, 322, '#fff', '#cdc0e6')
    text(72, 723, 'Distribution loss by component', 25, INK, 700)
    losses = [
        (RUST, 'Shared path', f"{feed['common_ohm'] * 1e3:.3f} mΩ assumed", feed['common_W']),
        (PURPLE, 'Copper pairs', f"{feed['parallel_ohm'] * 1e3:.5f} mΩ combined", feed['parallel_W']),
        (TEAL, 'MON1', 'Supervisor and divider', monitor['budget_W']),
        ('#806f98', 'TVS1', 'Leakage allowance', monitor['tvs_allowance_W']),
    ]
    x = 72
    for i, (color, name, note, loss) in enumerate(losses):
        y = 803 + 41 * i
        width = 692 * loss / feed['loss_W']
        box(round(x, 3), 747, round(width - 2, 3), 20, color, radius=3)
        x += width
        box(72, y - 15, 16, 16, color, radius=4)
        text(102, y, name, 19, INK, 700)
        text(277, y, note)
        text(764, y, mw(loss), 19, color, 700, 'end')
    text(72, 975, f"Copper only   /   2 × {feed['single_bar_ohm'] * 1e3:.5f} mΩ ÷ {feed['pairs']}"
         f" = {feed['parallel_ohm'] * 1e3:.5f} mΩ", 19, PURPLE, 700)

    box(812, 681, 740, 322, '#fff', '#cdc0e6')
    text(836, 723, 'Sensitivity to shared resistance', 25, INK, 700)
    for x, heading in [(960, 'Shared R'), (1135, 'Total R'), (1312, 'Bus drop'), (1528, 'Feeder loss')]:
        text(x, 765, heading, 18, MUTED, 700, 'end')
    for i, factor in enumerate((.5, 1, 2, 4)):
        trial = replace(FEEDER, common_ohm=factor * FEEDER.common_ohm).solve(vin, bus)
        y = 803 + 41 * i
        if factor == 1:
            box(827, y - 27, 710, 37, '#fff0e6', radius=7)
        row = [f"{trial['common_ohm'] * 1e3:.3f} mΩ", f"{trial['path_ohm'] * 1e3:.5f} mΩ",
               f"{(vin - trial['output_V']) * 1e3:.5f} mV", mw(trial['loss_W'])]
        for x, value in zip((960, 1135, 1312, 1528), row):
            text(x, y, value, 19, RUST if factor == 1 else INK, 700 if factor == 1 else 400, 'end')
    text(836, 975, f'Highlighted row is the model assumption at {bus:g} W bus output.', 19, RUST, 700)

    box(48, 1024, 1504, 80, '#f0ebfc')
    text(72, 1057, 'Equal current sharing assumes matched supply and return paths. Measure the current in each bar under load.', 20, PURPLE, 700)
    text(72, 1086, f"The shared {feed['common_ohm'] * 1e3:g} mΩ is unverified. Measure the combined fuse, hub and contact resistance with a four-wire test at operating temperature.")
    return '\n'.join(out) + '\n</svg>\n'


if __name__ == '__main__':
    path = ROOT / 'docs' / 'Feed.svg'
    path.write_text(render(low_loss_point(8)), encoding='utf-8')
    print(path)
