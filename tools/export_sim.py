"""Generate the native simulator's screened event library and Python check values.

Run after changing the solver, installation or ledger. No network or KiCad needed.
"""
from dataclasses import replace
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from expando import (AUXILIARY_LOAD_DEMAND_W, DIRECT_BANKS, CELLS_PER_BANK,
                     EXPANDO_COMPRESSION, STUDY_RATES_HZ, direct_array,
                     optimize_expando, screened_profiles, screen_low_drive, low_loss_point,
                     high_return_point, BUS_LOADS_W, at_bus_load)
from live_runtime import (LiveSession, BAT_CAP_J, BAT_INIT_J, CAP_F,
                          CAP_LEAK_OHM, CAP_LOAD_OHM, CHARGER_ETA)


def checkpoints(op):
    now = 0.
    session = LiveSession(op, clock=lambda: now)
    for now in (0.05, 1., 10., 3600., 4_000_000.):
        s = session.advance()
        yield dict(elapsed_s=now, source_j=s['source_energy_J'],
                   recovered_j=s['cumulative_useful_recovery_J'],
                   battery_delta_j=s['battery_delta_J'],
                   buffer_v=s['buffer_voltage_V'], auxiliary_j=s['recovered_auxiliary_load_energy_J'],
                   deficit_j=-s['cumulative_net_balance_J'],
                   delivery_w=s['current_storage_or_aux_delivery_W'], full=s['battery_full'])


def profile(op, tuned, low_loss=False):
    b, c = op['bubble'], op['compression']
    useful = LiveSession._useful_recovery_rate(op)
    return dict(
        rate_hz=int(c['repetition_hz']), tuned=tuned, low_loss=low_loss,
        distribution={**op['distribution'], 'bus_w':int(op['converter_output_W'])},
        pmic_count=op['microsystem']['pmic_count'],
        pooled_input_w=op['startup']['input_after_esr_W_pooled'],
        source_w=op['input_W'], main_load_w=op['main_load_W'],
        feed_loss_w=op['input_W']-op['converter_output_W'],
        pulse_w=op['pulse_drive_W'], controls_w=op['controller_bus_W'],
        wall_w=op['wall_receiver_W'], shell_w=op['acoustic_receiver_W'],
        managed_w=op['storage_available_W'], useful_w=useful,
        loss_pct=LiveSession._loss_pct(op),
        deficit_w=op['input_W']-op['main_load_W']-useful,
        contraction_pct=100*(1-b['minimum_radius_m']/c['radius_m']),
        radius_um=c['radius_m']*1e6, min_um=b['minimum_radius_m']*1e6, max_um=b['maximum_radius_m']*1e6,
        plasma_uj=c['plasma_source_j']*1e6, pressure_uj=c['pulse_energy_j']*1e6,
        wave_uj=c['active_wave_source_j']*1e6, width_us=c['pulse_sigma_s']*1e6,
        wall_impedance=c['wall_impedance_pa_s_m'], startup_s=op['startup']['delay_s'],
        acoustic_field=b['acoustic_field'],
        samples=[dict(time_us=t['time_s']*1e6, radius_um=t['radius_um'],
                      pressure_pa=t['pressure_pa'], plasma_pa=t['plasma_pressure_pa'])
                 for t in b['trajectory']],
        checkpoints=list(checkpoints(op)))


def generate():
    data = dict(cells=DIRECT_BANKS*CELLS_PER_BANK, battery_j=BAT_CAP_J, initial_j=BAT_INIT_J,
                cap_f=CAP_F, sense_ohm=CAP_LOAD_OHM, leak_ohm=CAP_LEAK_OHM,
                charger_efficiency=CHARGER_ETA, auxiliary_w=AUXILIARY_LOAD_DEMAND_W,
                profiles=[])
    report = {'hardware_validated':False, 'source_boundary':'J1 compatible DC terminals',
              'historical_v030_published_steady_return_uW':55.87,
              'v030_excitation_under_new_startup_screen': direct_array(
                  replace(EXPANDO_COMPRESSION, repetition_hz=8),pooled=False)['startup'],
              'studies':[]}
    data['loads'] = []
    for bus in BUS_LOADS_W:
        point = at_bus_load(low_loss_point(), bus)
        data['loads'].append(dict(**point['distribution'], bus_w=bus))
    for rate in STUDY_RATES_HZ:
        study, economy = screen_low_drive(rate)
        # Fail regeneration if the live quick-start preset has gone stale.
        assert low_loss_point(rate)['compression'] == economy['compression']
        report['distribution'] = economy['distribution']
        data['profiles'].append(profile(economy, False, low_loss=True))
        trials, accepted, best = screened_profiles(rate)
        assert accepted and best in accepted
        assert high_return_point(rate)['compression'] == best['compression']
        data['hold_v'] = best['startup']['buffer_hold_V']
        for op in accepted:
            assert op['startup']['screen_passed'] and op['startup']['buffer_hold_V'] == data['hold_v']
            data['profiles'].append(profile(op, op is best))
        result = {k:v for k,v in optimize_expando(rate).items() if k != 'operating'}
        result.update(event=best['event_budget'], startup=best['startup'],
                      excitation=best['compression'], reference=list(checkpoints(best)),
                      main_load_W=best['main_load_W'], input_W=best['input_W'],
                      pulse_W=best['pulse_drive_W'], controls_W=best['controller_bus_W'],
                      deficit_W=best['input_W']-best['main_load_W']-result['useful_recovery_W'])
        result['low_loss'] = dict(trials=study, event=economy['event_budget'],
                                  startup=economy['startup'], excitation=economy['compression'],
                                  reference=list(checkpoints(economy)),
                                  useful_recovery_W=LiveSession._useful_recovery_rate(economy),
                                  deficit_W=economy['input_W']-economy['main_load_W']-
                                  LiveSession._useful_recovery_rate(economy))
        result['load_cases'] = [dict(bus_W=bus, checkpoints=list(checkpoints(at_bus_load(economy,bus))))
                                for bus in BUS_LOADS_W]
        report['studies'].append(result)
        print(f"{rate} Hz per cell. {len(accepted)}/{len(trials)} accepted, "
              f"best {result['useful_recovery_W']*1e6:.3f} µW")
    return data, report


if __name__ == '__main__':
    library, summary = generate()
    (ROOT/'assets'/'profiles.json').write_text(json.dumps(library, allow_nan=False, separators=(',', ':'))+'\n')
    (ROOT/'research'/'array_v032.json').write_text(json.dumps(summary, allow_nan=False, indent=2)+'\n')
