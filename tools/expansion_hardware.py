"""Design inputs for the Expansion 96 functional interface project.

These are simulation assumptions and functional ports. Nothing here rates a
driver, qualifies a power stage or specifies the construction of a plasma head.
"""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BANKS = 3
LANES = 32
CELLS = BANKS * LANES
BANK_LIMIT_W = 7.
BUS_W = 24.
NOMINAL_UF = 220.
STORE_HIGH_V = 40.
STORE_LOW_V = 36.
CAP_FACTOR = .8


def design():
    report = json.loads((ROOT / 'research/expansion_targets.json').read_bytes())
    sweep = json.loads((ROOT / 'assets/expansion.json').read_bytes())
    trial, = [p for p in report['trials'] if p['scale_m_s'] == report['selected_scale_m_s']]
    peak = trial['first_peak']
    seed = sweep['seed']
    hz = seed['repetition_hz']
    event = (peak['source_j'] + seed['pulse_energy_j'] + seed['active_wave_source_j'])
    debit = event * (1+sweep['driver_overhead'])
    bank = LANES * hz * debit
    if not 0 < bank < BANK_LIMIT_W or BANKS*BANK_LIMIT_W >= BUS_W:
        raise ValueError('Bank drive or bus allocation exceeded')
    if abs(BANKS*bank - trial['drive_w_96']) > 1e-8 or hz != 8 or not peak['peak']:
        raise ValueError('Stale expansion chamber study')
    if 10*(peak['radius_m']+abs(peak['rise_m'])) >= min(report['source_distance_m'], report['shell_radius_m']):
        raise ValueError('Chamber clearance failed')
    swing = (STORE_HIGH_V**2-STORE_LOW_V**2)/2
    available = NOMINAL_UF*1e-6*CAP_FACTOR*swing
    # Compare recharge time with the interval between requests to ONE head.
    # Each channel reserves an equal share, including the 10% drive allowance.
    recharge = debit*LANES/BANK_LIMIT_W
    if debit > available or recharge*hz >= 1.:
        raise ValueError('Insufficient ideal buffer energy or charge interval')
    # A deliberately generous bound. Treat every joule except known heating
    # shortfall, cooling, viscosity and overhead as recoverable, even the
    # entire residual, both auxiliary inputs, and the remaining cavity work.
    # This is a ceiling on the specified mechanical paths, never output.
    bounds = []
    for sample in report['trials']:
        p = sample['first_peak']
        waves = seed['pulse_energy_j'] + seed['active_wave_source_j']
        cost = (p['source_j'] + waves) * (1 + sweep['driver_overhead'])
        ceiling = p['heat_j'] + waves - p['cooling_j'] - p['viscous_j']
        if not 0 <= ceiling <= cost:
            raise ValueError('Invalid receiver bound')
        bounds.append(dict(scale_m_s=sample['scale_m_s'], event_debit_j=cost,
                           receiver_ceiling_j=ceiling, receiver_fraction_max=ceiling/cost,
                           loss_floor_j=cost-ceiling, clears_half=2*ceiling>cost))
    selected, = [b for b in bounds if b['scale_m_s']==report['selected_scale_m_s']]
    return dict(project='BubbleForge96', banks=BANKS, cells_per_bank=LANES, cells=CELLS,
                driver_overhead=sweep['driver_overhead'], bus_w=BUS_W, input_v=42.72,
                source_mm=report['source_distance_m']*1e3, shell_mm=report['shell_radius_m']*1e3,
                peak_mm=peak['radius_m']*1e3, seed_um=seed['radius_m']*1e6,
                heating_s=peak['pulse_s'], peak_time_s=peak['time_s'], plasma_j=peak['source_j'],
                preparation_j=seed['pulse_energy_j'], packet_j=seed['active_wave_source_j'],
                event_debit_j=debit, rate_per_cell_hz=hz, frame_s=1/hz, slot_s=1/(CELLS*hz),
                bank_drive_w=bank, bank_limit_w=BANK_LIMIT_W, total_drive_w=BANKS*bank,
                remainder_before_controls_w=BUS_W-BANKS*bank,
                unallocated_at_bank_limits_w=BUS_W-BANKS*BANK_LIMIT_W,
                buffer_nominal_uf=NOMINAL_UF, assumed_capacitance_ratio=CAP_FACTOR,
                buffer_high_v=STORE_HIGH_V, buffer_low_v=STORE_LOW_V,
                minimum_effective_uf=debit*1e6/swing, available_swing_j=available,
                ideal_recharge_s=recharge, initial_charge_j=.5*NOMINAL_UF*1e-6*STORE_HIGH_V**2*CELLS,
                receiver_bounds=bounds, receiver_ceiling_w=selected['receiver_ceiling_j']*CELLS*hz,
                irreversible_floor_w=selected['loss_floor_j']*CELLS*hz,
                added_recovery_w=0, hardware_validated=False,
                limits='Average drive and ideal energy swing only. ESR, ESL, pulse delivery, losses beyond the allowance, isolation and full-cycle recovery are unverified.')


def write_schedules(folder, d):
    (folder/'power.json').write_text(json.dumps(d, indent=2, allow_nan=False)+'\n')
    with (folder/'schedule.csv').open('w', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(['slot','offset_s','bank','channel','cell','reservoir','driver','fire','ready','charge_rail','rectified'])
        for slot in range(CELLS):
            lane, bank = divmod(slot, BANKS)
            i = bank*LANES+lane+1
            w.writerow([slot,format(slot*d['slot_s'],'.12g'),bank+1,lane+1,f'CELL{i}',f'CP{i}',f'DRV{i}',
                        f'FIRE{i}',f'READY{i}',f'BANK{bank+1}',f'DC{i}'])


def harness(folder, rows):
    """Resolve eight functional cable paths per head against actual pin numbers."""
    pins = {(ref, func):(str(pin), net) for ref, _, _, pin, func, _, net in rows}
    with (folder/'harness.csv').open('w', newline='') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(['pod','way','role','net','carrier','remote'])
        for i in range(1,CELLS+1):
            for way,(role, board, a, remote, b) in enumerate((
                    ('preparation','JH','PA','CELL','PREP'),
                    ('wave','JH','PB','CELL','COS'),
                    ('thermal','JH','PLASMA','CELL','HEAT'),
                    ('return','JH','GND','CELL','GND'),
                    ('wall','BR','WALL','WALL','AC'),
                    ('shell','BR','SHELL','RX','AC'),
                    ('wall return','BR','GND','WALL','GND'),
                    ('shell return','BR','GND','RX','GND')),1):
                br, rr = f'{board}{i}', f'{remote}{i}'
                bp, net = pins[br,a]
                rp, other = pins[rr,b]
                if net != other:
                    raise ValueError('Harness endpoint mismatch')
                w.writerow([f'CELL{i}', way, role, net, f'{br}.{bp}', f'{rr}.{rp}'])
