"""Reproduce the plasma expansion sweep embedded by both simulators."""
import json
from dataclasses import replace
from math import ceil, pi, sqrt
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from expando import (low_loss_point, DIRECT_BANKS, CELLS_PER_BANK, DEFAULT_BUS_W,
                     DRIVER_OVERHEAD_FRACTION)
from physics.forced_compression import CompressionCase
from physics.expansion import (EARTH_G, SHAPED_SCALE_M_S, first_expansion, storage,
                               target_injection)


def study():
    case = CompressionCase(**low_loss_point(8)['compression'])
    events = case.repetition_hz*DIRECT_BANKS*CELLS_PER_BANK
    draw = events*(1 + DRIVER_OVERHEAD_FRACTION)
    waves = case.pulse_energy_j + case.active_wave_source_j
    plasma_limit = DEFAULT_BUS_W/draw-waves
    capillary = sqrt(case.surface_tension_n_m/(case.liquid_density*EARTH_G))
    target = target_injection(case, capillary, (.020, .030))
    grid = [20e-9, 69e-9, case.plasma_source_j, 276e-9, 500e-9, 1e-6, 2e-6, 5e-6,
            10e-6, 20e-6, 50e-6, 100e-6, 200e-6, 500e-6, 1e-3, 2e-3, 5e-3,
            10e-3, plasma_limit, 15e-3, 20e-3, ceil(target*1e6)*1e-6, 30e-3, 40e-3, 50e-3, 100e-3]
    studies = []
    for g, label in [(EARTH_G, '1 g'), (0., '0 g')]:
        for shaped, name in [(False, 'Short pulse'), (True, 'Shaped pulse')]:
            rows = []
            for energy in grid:
                result = first_expansion(case, energy, gravity=g, shaped=shaped)
                result['array_w'] = (energy+waves)*draw
                if result['peak']:
                    assert abs(result['residual_j']) < .01*(result['heat_j']+result['wave_budget_j'])
                    assert result['wave_work_j'] <= result['wave_budget_j']
                    assert result['radius_m'] <= result['lossless_bound_m']*1.00001
                rows.append(result)
            studies.append(dict(name=f'{name} · {label}', gravity_m_s2=g, shaped=shaped, points=rows))
            print(studies[-1]['name'], len(rows), 'injections', sum(p['peak'] for p in rows), 'peaks')
    return dict(shaped_scale_m_s=SHAPED_SCALE_M_S, capillary_injection_j=target,
                initial_m=case.radius_m, capillary_m=capillary,
                default_index=grid.index(case.plasma_source_j), studies=studies,
                seed=vars(case), array_events_s=events, driver_overhead=DRIVER_OVERHEAD_FRACTION,
                plasma_only_bus_ceiling_j=plasma_limit,
                capillary_storage_j=storage(case, capillary),
                added_electrical_credit_j=0., hardware_validated=False,
                scope='Expansion only in unbounded water. Tests beyond the source clearance need a different chamber. A speed stop is not a maximum. No collapse or electrical return is inferred.')


def chamber_study(data):
    """Resize the acoustic geometry before comparing pulse durations at Bo = 1."""
    s = replace(CompressionCase(**data['seed']), source_distance_m=.030, receiver_gap_m=.033)
    target = data['capillary_m']
    waves = s.pulse_energy_j + s.active_wave_source_j
    trials = []
    for scale in (55., 95., 150., 220., 300., 400.):
        energy = target_injection(s, target, (.013, .050), duration_scale_m_s=scale)
        point = first_expansion(s, energy, shaped=True, duration_scale_m_s=scale, refinement=2)
        if abs(point['radius_m']/target-1) > 1e-5 or point['mach'] >= .08:
            raise ArithmeticError('Failed refinement or speed margin')
        if 10*(point['radius_m']+abs(point['rise_m'])) >= min(s.source_distance_m, s.radius_m+s.receiver_gap_m):
            raise ArithmeticError('Insufficient source or shell clearance')
        point.pop('trace')
        per_cell = (energy + waves)*s.repetition_hz*(1+DRIVER_OVERHEAD_FRACTION)
        trials.append(dict(scale_m_s=scale, first_peak=point, drive_w_224=per_cell*224,
                           drive_w_96=per_cell*96))
        print('Expanded geometry', scale, 'm/s', energy*1e3, 'mJ')
    best = min(trials, key=lambda t: t['first_peak']['source_j'])
    if best['scale_m_s'] != SHAPED_SCALE_M_S:
        raise ArithmeticError('Stale duration scale')
    # Hold both the source energy and pulse duration fixed. If thermal coupling
    # changes, compensate for it in the length used to schedule injection.
    base = best['first_peak']
    sensitivity = []
    for label, gravity, settings in (
            ('zero gravity', 0., {}),
            ('half confinement', EARTH_G, {'plasma_confinement_fraction': s.plasma_confinement_fraction/2}),
            ('fast cooling', EARTH_G, {'plasma_cooling_time_s': s.plasma_cooling_time_s/2}),
            ('slow cooling', EARTH_G, {'plasma_cooling_time_s': s.plasma_cooling_time_s*2}),
            ('dry gas', EARTH_G, {'vapor_pressure_pa': 0.})):
        test = replace(s, **settings)
        thermal = base['source_j']*test.plasma_confinement_fraction*test.plasma_thermalization_fraction
        length = (thermal*3/(4*pi*(test.liquid_pressure_pa-test.vapor_pressure_pa)))**(1/3)
        q = first_expansion(test, base['source_j'], gravity=gravity, shaped=True,
                            duration_scale_m_s=length/base['pulse_s'], refinement=2)
        q.pop('trace')
        sensitivity.append(dict(label=label, changes=settings, gravity_m_s2=gravity, first_peak=q))
    return dict(sensitivity=sensitivity, source_distance_m=s.source_distance_m, shell_radius_m=s.radius_m+s.receiver_gap_m,
                target_m=target, trials=trials, selected_scale_m_s=best['scale_m_s'],
                hardware_validated=False, recovery_credit_j=0.,
                assumptions='Larger hypothetical chamber, unchanged coupling and cooling. Drive watts exclude controls and main load. No return predicted.')


if __name__ == '__main__':
    data = study()
    (ROOT/'assets'/'expansion.json').write_text(json.dumps(data, allow_nan=False, separators=(',',':'))+'\n')
    report = chamber_study(data)
    (ROOT/'research'/'expansion_targets.json').write_text(json.dumps(report, indent=2, allow_nan=False)+'\n')
