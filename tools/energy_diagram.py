"""Render both drives at each screened clock and bus power as standalone SVGs."""
from math import isclose
from pathlib import Path
import sys
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from expando import BUS_LOADS_W, STUDY_RATES_HZ, at_bus_load, high_return_point, low_loss_point
from live_runtime import LiveSession


def diagram_cases(name):
    """Both diagram sets use the same URL suffixes and 24 W, 8 Hz default."""
    for rate in STUDY_RATES_HZ:
        clock = '' if rate == 8 else str(rate)
        for drive, solve in [('', low_loss_point), ('High', high_return_point)]:
            point = solve(rate)
            for watts in BUS_LOADS_W:
                load = '' if watts == 24 else f'-{watts}W'
                path = ROOT / 'docs' / f'{name}{clock}{drive}{load}.svg'
                yield path, at_bus_load(point, watts)


def start_diagram(op, title, description):
    drive = {'low_loss': 'LOW LOSS', 'high_return': 'HIGH RETURN'}[op['profile_mode']]
    rate = op['bubble_array']['repetition_hz_per_cell']
    operating = f"{op['converter_output_W']:g} W BUS    /    {drive}    /    {rate:g} Hz PER CELL"
    return [f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 1130" role="img" aria-labelledby="title desc">
<title id="title">Bubble Forge · {escape(title)} · {operating}</title>
<desc id="desc">{escape(description)}</desc>
<style>
text {{font-family:Arial,Helvetica,sans-serif;font-variant-numeric:tabular-nums}}
@media print {{svg {{width:100%}}}}
</style>
<rect width="1600" height="1130" fill="#fbfaff"/>
<rect x="36" y="26" width="1528" height="112" rx="16" fill="#322052"/>
<text x="62" y="63" font-size="18" fill="#d6c4ff" font-weight="700">BUBBLE FORGE    /    {operating}    /    SIMULATION</text>''']


def steady(op):
    """Measure loss rates from one second of the live ledger after regulation."""
    clock = [0.]
    sim = LiveSession(op, clock=lambda: clock[0])
    clock[0] = 100.
    start = sim.advance()
    clock[0] += 1.
    s = sim.advance()

    def delta(key):
        return s[key] - start[key]

    shunt = delta('cumulative_buffer_sense_loss_J') + delta('cumulative_buffer_leak_J')
    charge_loss = delta('cumulative_charger_loss_J')
    useful = s['current_storage_or_aux_delivery_W']
    pulse = s['pulse_power_W']
    raw = s['receiver_raw_W']
    managed = s['current_managed_recovery_W']
    losses = [s['current_converter_loss_W'], s['microcontroller_bus_W'], pulse - raw,
              raw - managed, shunt, charge_loss]
    balances = [
        (s['wall_receiver_raw_W'] + s['acoustic_receiver_raw_W'], raw),
        (managed, shunt + charge_loss + useful),
        (s['source_W'], s['main_load_W'] + useful + sum(losses)),
        (delta('cumulative_useful_recovery_J'), useful),
        (sum(losses), -s['current_net_balance_W']),
    ]
    if (not useful or s['battery_full'] or min(losses) < 0 or
            any(not isclose(a, b, abs_tol=1e-12, rel_tol=1e-12) for a, b in balances)):
        raise ValueError('Expected a balanced, regulated charging interval')
    return s, shunt, charge_loss


PURPLE, TEAL, RUST = '#6543aa', '#087065', '#ae4229'
INK, MUTED = '#271944', '#574e6d'


def mw(power):
    return f'{power * 1e3:,.5f} mW'


def uw(power):
    return f'{power * 1e3:.3f} mW' if power >= .001 else f'{power * 1e6:,.3f} µW'


def render(op):
    s, shunt, charge_loss = steady(op)
    a, startup = op['bubble_array'], op['startup']
    pulse, raw = s['pulse_power_W'], s['receiver_raw_W']
    managed = s['current_managed_recovery_W']
    delivery = s['current_storage_or_aux_delivery_W']
    out = start_diagram(op, 'Steady-state energy balance',
                        'The DC bus powers a through-load and a pulsed array. Separate wall and shell '
                        'receivers recover part of each pulse. Total useful power falls short of DC input.')

    def text(x, y, value, size=19, color=MUTED, weight=400, align='start'):
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                   f'font-weight="{weight}" text-anchor="{align}">{escape(value)}</text>')

    def box(x, y, w, h, fill, stroke='none'):
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="16" '
                   f'fill="{fill}" stroke="{stroke}" stroke-width="2"/>')

    def card(x, y, w, title, amount, *notes, color=PURPLE):
        fill, border = {PURPLE: ('#fff', '#cdc0e6'), TEAL: ('#ecfaf6', '#86c7b8'),
                        RUST: ('#fff5ef', '#e6b196')}[color]
        box(x, y, w, 144, fill, border)
        text(x + 21, y + 30, title, 18, color, 700)
        text(x + 21, y + 70, amount, 32, INK, 700)
        for i, note in enumerate(notes):
            text(x + 21, y + 101 + 24*i, note)

    for color in (PURPLE, TEAL, RUST):
        out.append(f'<marker id="arrow{color[1:]}" markerWidth="12" markerHeight="14" '
                   f'refX="12" refY="7" markerUnits="userSpaceOnUse" orient="auto">'
                   f'<path d="M0 0 L12 7 L0 14 Z" fill="{color}"/></marker>')

    def arrow(path, color=PURPLE):
        out.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="3" '
                   f'stroke-linejoin="round" marker-end="url(#arrow{color[1:]})"/>')

    # Keep the through-load visibly separate from the bubble recovery path.
    text(62, 112, 'Where the input power goes', 42, '#fff', 700)
    text(1535, 66, 'NET AT THE DC TERMINALS', 18, '#ecdeff', 700, 'end')
    text(1535, 111, '−' + mw(-s['current_net_balance_W']), 41, '#ffd3bc', 700, 'end')

    card(48, 164, 412, 'J1   /   External DC input', f"{s['source_W']:.8f} W",
         f"{op['circuit']['vin_V']:.2f} V at the source terminals",
         'Upstream conversion excluded')
    card(591, 164, 418, 'HUB1   /   DC bus', f"{op['converter_output_W']:.8f} W",
         'After MON1 and eight copper pairs', 'Feeds the load and the array')
    card(1140, 164, 412, 'LOAD1   /   Main through-load', f"{s['main_load_W']:.8f} W",
         'Direct delivery from the bus', 'Counted separately from recovery')
    arrow('M460 236 H587')
    arrow('M1009 236 H1136')

    card(48, 360, 412, 'Distribution loss', mw(s['current_converter_loss_W']),
         'Conduction, monitoring and leakage',
         f"{op['circuit']['path_resistance_ohm'] * 1e3:.5f} mΩ total path assumed", color=RUST)
    card(591, 360, 418, 'Array draw', mw(s['array_draw_W']),
         f"{a['bank_count']} banks × {a['cells_per_bank']} cells × {a['repetition_hz_per_cell']:g} Hz",
         f"{a['total_event_rate_hz']:,.0f} events per second")
    card(1140, 360, 412, 'Control and driver losses', uw(s['microcontroller_bus_W']),
         'Supervision, logic supply, timing', 'and driver overhead', color=RUST)
    arrow('M254 308 V356', RUST)
    arrow('M800 308 V356')
    arrow('M1009 432 H1136', RUST)
    arrow('M800 504 V536 H215 V564')

    # Fold the return path back on the page. This is a graph of rates, not a
    # Sankey diagram. The wall and shell labels refer to rectified outputs.
    card(48, 568, 334, 'DRV   /   Pulse input', mw(pulse),
         f"{op['event_budget']['input_J'] * 1e6:.3f} µJ per cell event",
         'Pressure, wave and plasma')
    for y, title, key in [(546, 'WALL   /   Rectified wall', 'wall_receiver_raw_W'),
                          (648, 'RX   /   Rectified sound', 'acoustic_receiver_raw_W')]:
        box(438, y, 282, 86, '#f0ecff', '#c5b3ed')
        text(458, y + 30, title, 18, PURPLE, 700)
        text(458, y + 64, uw(s[key]), 27, INK, 700)
        arrow(f'M382 640 H410 V{y + 43} H434')
        arrow(f'M720 {y + 43} H748 V640 H772')
    card(776, 568, 346, 'BR   /   Rectified total', uw(raw),
         'Seven collectors feed OR1',
         f"{100 * raw / pulse:.3f}% of pulse power")
    card(1178, 568, 374, 'PM1   /   Pooled output', uw(managed),
         f"{uw(raw - managed)} lost to resistance,",
         'conversion, bias and triggering')
    arrow('M1122 640 H1174')

    card(48, 784, 334, 'Pulse to DC losses', mw(pulse - raw),
         'Heat, uncaptured energy',
         'and numerical residual', color=RUST)
    card(438, 784, 282, 'BT1   /   Useful return', uw(delivery),
         f"{s['array_return_pct']:.3f}% of array draw",
         'AUX1 after battery fills', color=TEAL)
    card(776, 784, 346, 'PATH1   /   Charger input', uw(managed - shunt),
         f"{uw(charge_loss)} conversion loss",
         f"{100 * delivery / (managed - shunt):.0f}% transfer assumed")
    card(1178, 784, 374, 'C1   /   Regulated buffer', f"{s['buffer_voltage_V']:.2f} V",
         f"{uw(shunt)} lost to sensing",
         'and leakage through R1 and R2')
    arrow('M215 712 V780', RUST)
    arrow('M1365 712 V780')
    arrow('M1178 856 H1126')
    arrow('M776 856 H724', TEAL)

    box(48, 960, 1504, 140, '#f0ebfc')
    text(70, 996, f"Main load + useful return = {s['main_load_W'] + delivery:.8f} W", 23, PURPLE, 700)
    text(70, 1029, f"The shared PMIC first consumes {startup['total_reserve_J'] * 1e3:.5f} mJ over "
         f"{startup['delay_s']:.3f} s. Delivery begins after C1 reaches {startup['buffer_hold_V']:.2f} V.")
    text(70, 1056, 'Steady rates assume isolated cells, receiver coupling and electronic efficiencies that have yet to be measured.')
    text(70, 1083, 'The initial battery charge contributes no power. Displayed values are rounded.')
    text(1526, 998, 'USEFUL RETURN / DC INPUT', 17, TEAL, 700, 'end')
    text(1526, 1041, f"{s['current_useful_recovery_pct']:.7f}%", 34, TEAL, 700, 'end')
    text(1526, 1078, f"{s['instantaneous_loss_pct']:.7f}% net loss", 21, RUST, 700, 'end')
    return '\n'.join(out) + '\n</svg>\n'


if __name__ == '__main__':
    for path, op in diagram_cases('Energy'):
        path.write_text(render(op), encoding='utf-8')
        print(path)
