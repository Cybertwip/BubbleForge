"""Screen the 8 Hz array against a strict 1 mW steady DC deficit limit."""
from dataclasses import asdict, replace
import json
from math import isclose
from pathlib import Path
import sys
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from electronics.distribution import FEEDER
from expando import low_loss_point
from live_runtime import LiveSession
from tools.energy_diagram import INK, MUTED, PURPLE, RUST, TEAL, mw

TARGET_W = .001
FUSE_OHM = .0227
SOURCES = {
    'Littelfuse 451/453, 3 A nominal cold resistance, p. 2':
        'https://www.littelfuse.com/assetdocs/fuse-451-and-453-datasheet?assetguid=533cd5cc-956c-4243-867f-6ab5a62f6ba1#page=2',
    'Campolo et al., low-field bimorph energy recovery with quasi-square waves':
        'https://www3.ntu.edu.sg/home/d.campolo/pdf/2003_IEEE_UFFC.pdf#page=1',
    'Ultrasound pre-matching and measured transducer impedance':
        'https://pmc.ncbi.nlm.nih.gov/articles/PMC9696025/',
    'NBS copper wire tables, p. 52':
        'https://nvlpubs.nist.gov/nistpubs/Legacy/circ/nbscircular31e2.pdf#page=52',
    'TI TPS37 electrical characteristics':
        'https://www.ti.com/lit/ds/symlink/tps37.pdf#page=7',
}


def limit(passes, step):
    """Bracket an exclusive, monotonic boundary by consecutive design increments."""
    if not passes(0.):
        return None
    lo, hi = 0, 1
    while passes(hi * step):
        lo, hi = hi, hi * 2
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if passes(mid * step):
            lo = mid
        else:
            hi = mid
    return {'last_pass': lo * step, 'first_fail': hi * step}


def recycling(op):
    """Bound the unmeasured reactive share of the two wave drivers together."""
    c, b, a = op['compression'], op['bubble'], op['bubble_array']
    wave_j = c['pulse_energy_j'] + c['active_wave_source_j']
    eligible_j = wave_j - b['incident_wave_energy_j']
    if not 0 <= eligible_j <= wave_j or not isclose(
            eligible_j, op['event_budget']['sinks_J']['wave_drive_and_transport'], abs_tol=1e-16):
        raise ValueError('Wave accounting does not match the event ledger')
    ceiling = eligible_j * a['total_event_rate_hz']
    recovery_fraction = .56
    saving = ceiling * recovery_fraction
    return dict(credited_W=0., wave_sources_J_per_event=wave_j,
                incident_J_per_event=b['incident_wave_energy_j'],
                wave_loss_J_per_event=eligible_j, perfect_saving_ceiling_W=ceiling,
                example_recovery_fraction=recovery_fraction,
                example_gross_saving_ceiling_W=saving,
                example_break_even_extra_electronics_W=saving,
                existing_drive_overhead_W=op['microsystem']['additional_drive_electronics_W'],
                illustrative_extra_overhead_sweep=[
                    dict(added_W=extra, net_saving_ceiling_W=saving-extra)
                    for extra in (0., .5e-6, 1e-6, 2e-6)],
                assumptions=[
                    'Only residual capacitive energy is recyclable. The ceiling treats all wave drive and transport loss as eligible.',
                    'The 56% sensitivity uses a low-field bimorph result. Pulse duration, load and coupling differ here.',
                    'Hold the incident waveform and existing overhead fixed. Subtract added gate, switch, magnetic and idle losses from gross savings.',
                    'Measure loaded impedance across the pulse spectrum and compare signed supply energy at equal pressure and complete ring-down.',
                    'No credit for deposited plasma energy, the incident field, receiver output or stored energy used a second time.'])


def study():
    op = low_loss_point(8)
    voltage = op['circuit']['vin_V']
    draw = op['controller_bus_W'] + op['pulse_drive_W']
    useful = LiveSession._useful_recovery_rate(op)
    array_loss = draw - useful
    if not (0 < useful < draw < 4 and op['converter_output_W'] == 72
            and isclose(op['main_load_W'] + draw, 72., abs_tol=1e-12, rel_tol=0)):
        raise ValueError('Expected the 72 W low-loss model in steady charging')
    profiles = {
        'Model': FEEDER,
        'Cold fuse': replace(FEEDER, common_ohm=.0005 + FUSE_OHM),
        'Short bars': replace(FEEDER, length_mm=50., area_mm2=16., common_ohm=.0001),
    }
    cases, limits = [], {}
    for name, feeder in profiles.items():
        def passes(bus, path=feeder):
            return path.solve(volts=voltage, watts=bus)['loss_W'] + array_loss < TARGET_W

        limits[name] = dict(geometry=asdict(feeder),
                            through_load_W=limit(lambda load: passes(load + draw), 1e-6),
                            bus_W=limit(lambda bus: passes(max(draw, bus)), 1e-6))
        for bus in ([72.] if name == 'Short bars' else [72., 24., 4.]):
            f = feeder.solve(volts=voltage, watts=bus)
            total = f['loss_W'] + array_loss
            load = bus - draw
            if not isclose(f['source_W'] - load - useful, total, abs_tol=1e-12, rel_tol=0):
                raise ValueError('Unbalanced DC ledger')
            max_r = limit(lambda r: passes(bus, replace(feeder, common_ohm=r)), 1e-9)
            cases.append(dict(profile=name, bus_W=bus, through_load_W=load,
                              source_W=f['source_W'], source_A=f['source_A'],
                              shared_ohm=f['common_ohm'], copper_ohm=f['parallel_ohm'],
                              shared_W=f['common_W'], copper_W=f['parallel_W'], bias_W=f['bias_W'],
                              feeder_loss_W=f['loss_W'], deficit_W=total, margin_W=TARGET_W-total,
                              below_limit=total < TARGET_W, shared_resistance_limit_ohm=max_r))
    return dict(
        basis='Steady charging at the J1 DC boundary. Startup and upstream conversion excluded.',
        hardware_validated=False, strict_limit_W=TARGET_W, input_V=voltage,
        definition='Deficit = J1 input minus LOAD1 and useful recovery. HUB1 output includes array draw.',
        assumptions=[
            'Only the 72 W Model row is the reference installation. Other rows are sensitivities.',
            'The array remains at its 8 Hz point across the bus sweep. All eight pairs share current equally.',
            'The shared path includes fuse, hubs and contacts once. Model and short-bar resistances are unmeasured targets.',
            'Cold fuse adds 22.7 mΩ nominal cold resistance to 0.5 mΩ of other contacts and hubs. Engineering illustration only.',
            'Short bars change both copper geometry and shared resistance. No protection or component rating is qualified.',
            'Limits bracket the strict threshold in 1 µW through-load or 1 nΩ total shared resistance steps. Null means zero already fails.',
            'Measure the complete protected circuit at temperature. Any unbudgeted load consumes the quoted margin.'],
        array=dict(cells=op['bubble_array']['cell_count'], rate_hz=op['bubble_array']['repetition_hz_per_cell'],
                   event_J=op['event_budget']['input_J'], plasma_J=op['compression']['plasma_source_j'],
                   pulse_W=op['pulse_drive_W'], controls_W=op['controller_bus_W'], draw_W=draw,
                   useful_W=useful, deficit_W=array_loss),
        exclusive_feeder_budget_W=TARGET_W-array_loss, scenarios=cases,
        limits=limits, recycling=recycling(op), sources=SOURCES)


def render(data):
    a, r = data['array'], data['recycling']
    cases = data['scenarios']
    out = ['''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 1130" role="img" aria-labelledby="title desc">
<title id="title">Bubble Forge · The 1 mW loss limit</title>
<desc id="desc">Seven DC feed scenarios at fixed array activity. The table compares each steady deficit with a strict one milliwatt limit. A separate sensitivity bounds the potential savings from recycling unused capacitive drive energy.</desc>
<style>text {font-family:Arial,Helvetica,sans-serif;font-variant-numeric:tabular-nums}
@media print {svg {width:100%}}</style>
<rect width="1600" height="1130" fill="#fbfaff"/>''']

    def text(x, y, value, size=19, color=MUTED, weight=400, align='start'):
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                   f'font-weight="{weight}" text-anchor="{align}">{escape(value)}</text>')

    def box(x, y, w, h, fill='#fff', stroke='#cdc0e6', radius=16):
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" '
                   f'fill="{fill}" stroke="{stroke}" stroke-width="2"/>')

    def bound(result, scale):
        if result is None:
            return 'None'
        # Show a conservative passing value. Full brackets are in the JSON.
        return f"{int(round(result['last_pass'] * scale * 1e6)) // 1000 / 1000:.3f}"

    box(36, 26, 1528, 112, '#322052', 'none')
    text(62, 63, f"BUBBLE FORGE    /    {a['rate_hz']:g} Hz    /    STEADY CHARGING    /    SIMULATION", 18, '#d6c4ff', 700)
    text(62, 112, 'Which feeds stay below 1 mW?', 42, '#fff', 700)
    text(1535, 66, '72 W REFERENCE   /   DC DEFICIT', 18, '#ecdeff', 700, 'end')
    text(1535, 111, mw(cases[0]['deficit_W']), 41, '#ffd3bc', 700, 'end')

    for x, heading, amount, note in [
        (48, 'Array draw', a['draw_W'], f"{a['cells']} cells × {a['rate_hz']:g} Hz × {a['event_J'] * 1e9:g} nJ plus controls"),
        (554, 'Array loss after recovery', a['deficit_W'], f"{a['useful_W'] * 1e6:.3f} µW delivered to storage"),
        (1060, 'Feeder must lose less than', data['exclusive_feeder_budget_W'],
         f"Includes {cases[0]['bias_W'] * 1e6:g} µW monitoring and leakage")]:
        box(x, 160, 492, 125)
        text(x+20, 192, heading, 19, PURPLE, 700)
        text(x+20, 232, mw(amount), 32, INK, 700)
        text(x+20, 264, note)

    box(48, 307, 1504, 412)
    text(72, 347, f"DC input at {data['input_V']:.2f} V", 25, INK, 700)
    text(1528, 345, 'Deficit = input − main load − useful recovery', 20, PURPLE, 700, 'end')
    xs = [72, 360, 550, 729, 918, 1114, 1324, 1526]
    for i, heading in enumerate(['Feed', 'Bus', 'Main load', 'Shared R', 'R limit¹', 'Feed loss', 'Deficit', 'Below 1 mW']):
        text(xs[i], 385, heading, 18, MUTED, 700, 'end' if i else 'start')
    for index, row in enumerate(cases):
        y = 423 + index * 39
        color = TEAL if row['below_limit'] else RUST
        if index % 2 == 0:
            box(62, y-26, 1476, 37, '#f7f4fc', 'none', 6)
        values = [row['profile'], f"{row['bus_W']:g} W", f"{row['through_load_W']:.6f} W",
                  f"{row['shared_ohm'] * 1000:.3f} mΩ", bound(row['shared_resistance_limit_ohm'], 1000) + ' mΩ',
                  mw(row['feeder_loss_W']), mw(row['deficit_W']), 'Yes' if row['below_limit'] else 'No']
        for i, value in enumerate(values):
            text(xs[i], y, value, 19, color if i >= 6 else INK, 700 if i in (0, 6, 7) else 400, 'end' if i else 'start')
    text(72, 698, '¹ Largest passing shared resistance, rounded down to 0.001 mΩ. Bus power includes the main load and the array.', 18)

    box(48, 741, 740, 235)
    text(72, 782, 'Maximum main load by feed', 25, INK, 700)
    for i, (name, entry) in enumerate(data['limits'].items()):
        f = entry['geometry']
        y = 824 + i * 39
        text(72, y, name, 19, PURPLE, 700)
        text(216, y, f"{f['length_mm']:g} mm × {f['area_mm2']:g} mm²   /   {f['common_ohm'] * 1000:g} mΩ")
        text(764, y, bound(entry['through_load_W'], 1) + ' W', 21, INK, 700, 'end')
    text(72, 949, 'Rounded down to 0.001 W. Eight pairs share current equally at 60 °C.', 18)

    box(812, 741, 740, 235)
    text(836, 782, 'Piezo driver recycling', 25, INK, 700)
    text(1528, 780, 'ZERO CREDIT IN TABLE', 17, PURPLE, 700, 'end')
    text(836, 824, f"Two wave sources supply {r['wave_sources_J_per_event'] * 1e9:g} nJ per event. "
         f"The field takes {r['incident_J_per_event'] * 1e9:.3f} nJ.")
    text(836, 863, f"Perfect recycling saves at most {r['perfect_saving_ceiling_W'] * 1e6:.3f} µW.", 21, INK, 700)
    text(836, 902, f"At 56%, the ceiling is {r['example_gross_saving_ceiling_W'] * 1e6:.3f} µW before extra circuit losses.")
    text(836, 949, 'The 56% example comes from a different actuator. Validate under load.', 18)

    box(48, 998, 1504, 106, '#f0ebfc', 'none')
    text(72, 1031, f"At 72 W the short bars leave only {cases[-1]['margin_W'] * 1e6:.3f} µW of margin. All figures assume steady charging at the DC terminals.", 20, PURPLE, 700)
    text(72, 1061, 'Cold fuse adds the Littelfuse 451/453 3 A example at 22.7 mΩ to 0.5 mΩ of contacts and hubs. Measure the protected path at temperature.')
    text(72, 1088, 'Short bars require an unverified 0.1 mΩ shared path. Startup and upstream conversion are outside this steady DC comparison.')
    return '\n'.join(out) + '\n</svg>\n'


if __name__ == '__main__':
    report = study()
    for path, content in [(ROOT / 'research/loss_study.json', json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + '\n'),
                          (ROOT / 'docs/LossStudy.svg', render(report))]:
        path.write_text(content, encoding='utf-8')
        print(path)
