"""First expansion of a thermally driven seed in a hydrostatic pressure gradient.

Use the same wall, acoustic lobes, gas, cooling and compression equation as
the live simulator. The study ends before collapse. Growth outside the live
geometry is an unbounded-water extrapolation with no new electrical credit.
"""
from functools import lru_cache
from math import isfinite, pi, sqrt

import numpy as np
from scipy.integrate import solve_ivp
from scipy.optimize import brentq

from physics.forced_compression import incident_drive, mechanical_energy, radial_rhs
from physics.plasma_capture import PlasmaCapture, prepare_capture

EARTH_G = 9.80665
MACH_LIMIT = .10
SHAPED_SCALE_M_S = 400.
SHORT = PlasmaCapture()
SHORT_WINDOW = SHORT.injection_center_s + 8*SHORT.injection_sigma_s


def gravity_scales(s, radius, gravity=EARTH_G):
    """Radius-based Bond number and hydrostatic anisotropy at a given radius."""
    gradient = s.liquid_density*gravity
    return dict(bond=gradient*radius**2/s.surface_tension_n_m,
                zeta=gradient*radius/(s.liquid_pressure_pa-s.vapor_pressure_pa),
                hydrostatic_span_pa=2*gradient*radius,
                buoyancy_n=gradient*4*pi*radius**3/3)


def storage(s, radius):
    return mechanical_energy(s, radius, 0.) - mechanical_energy(s, s.radius_m, 0.)


def radius_bound(s, work_j):
    """Outer turning radius with reversible cold gas and no dissipative losses."""
    if not isfinite(work_j) or work_j < 0:
        raise ValueError('Expected nonnegative available work')
    if work_j == 0:
        return s.radius_m
    upper = 2*s.radius_m
    while storage(s, upper) < work_j:
        upper *= 2
    return brentq(lambda r: storage(s, r)-work_j, s.radius_m, upper, xtol=1e-16)


@lru_cache(maxsize=8)
def _waves(s):
    s.check()
    return incident_drive(s)


def pulse(s, source_j, shaped, duration_scale_m_s):
    """Scale a unit-integral temporal shape independently of deposit efficiency."""
    thermal = source_j*s.plasma_confinement_fraction*s.plasma_thermalization_fraction
    duration = SHORT_WINDOW
    if shaped:
        # Holding the characteristic deposition rate per expanding volume
        # comparable across scales avoids an ever-higher initial power spike.
        length = (thermal*3/(4*pi*(s.liquid_pressure_pa-s.vapor_pressure_pa)))**(1/3)
        duration = max(SHORT_WINDOW, length / duration_scale_m_s)
        def heat(t):
            x = t/duration
            return 140*thermal*(x*(1-x))**3/duration if 0 < x < 1 else 0.
    else:
        # Use the production Gaussian normalized on the injection window.
        unit = prepare_capture(SHORT, duration)
        scale = thermal/unit['thermalized_energy_j']
        def heat(t):
            return scale*unit['heat_power_at'](t)
    return duration, thermal, dict(heat_power_at=heat, gamma=SHORT.adiabatic_index,
                                  cooling_time_s=s.plasma_cooling_time_s)


def first_expansion(s, source_j, *, gravity=EARTH_G, shaped=False, refinement=1,
                    duration_scale_m_s=SHAPED_SCALE_M_S):
    """Solve from rest to the first outward-to-inward turning point or Mach screen."""
    if (any(isinstance(x, bool) or not isinstance(x, (int, float)) or not isfinite(x)
            for x in (source_j, gravity, refinement, duration_scale_m_s))
            or not 0 <= source_j <= 1 or abs(gravity) > 100 or not 1 <= refinement <= 8
            or not 10 <= duration_scale_m_s <= 500 or not isinstance(shaped, bool)):
        raise ValueError('Invalid expansion energy, gravity or integration settings')
    drive = _waves(s)
    width, thermal, plasma = pulse(s, source_j, shaped, duration_scale_m_s)
    rhs = radial_rhs(s, plasma, s.wall_coverage_fraction*s.wall_impedance_pa_s_m,
                     drive, gravity=gravity)
    rho, c = s.liquid_density, s.liquid_sound_speed_m_s
    r0 = s.radius_m
    budget = thermal + drive.total_wave_budget
    bound = radius_bound(s, budget)
    transit = bound * sqrt(rho/(s.liquid_pressure_pa-s.vapor_pressure_pa))

    def apex(t, y):
        return y[1]
    def speed_limit(t, y):
        return MACH_LIMIT*c - abs(y[1])
    apex.direction = speed_limit.direction = -1
    apex.terminal = speed_limit.terminal = True

    # Resolve the sub-microsecond drive independently of the expansion time.
    # Bracket terminal events rather than clipping R at a multiple of the seed.
    initial = [r0] + [0.]*13
    atol = [1e-14, 1e-8] + [1e-20]*9 + [1e-18, 1e-12, 1e-25]
    steps = [(width, width/80), (13*s.pulse_sigma_s+4*s.active_decay_s,
                                 min(s.pulse_sigma_s, s.active_rise_s)/4),
             (width+4*transit, transit/64)]
    segments = []
    start = 0.
    for stop in sorted(set(t for t, _ in steps)):
        step = min(dt for end, dt in steps if end >= stop)/refinement
        sol = solve_ivp(rhs, (start, stop), initial, method='DOP853',
                        rtol=2e-9/refinement, atol=atol, dense_output=True,
                        max_step=step, events=(apex, speed_limit))
        if not sol.success:
            raise ArithmeticError(sol.message)
        segments.append(sol)
        if sol.status == 1:
            break
        start, initial = stop, sol.y[:, -1]

    y = sol.y[:, -1]
    r, u = map(float, y[:2])
    z, w, impulse = map(float, y[11:14])
    peak = bool(sol.t_events[0].size)
    end = float(sol.t[-1])
    mach = max(float(np.max(np.abs(seg.y[1]))) for seg in segments)/c
    volume = 4*pi*r**3/3
    stored = storage(s, r)
    translation = rho*volume*w*w/4
    hydrostatic = -rho*gravity*volume*z
    kinetic = 2*pi*rho*r**3*u*u
    wave_work = float(sum(y[2:5]))
    injected = float(y[9])
    residual = (injected + wave_work - stored - kinetic - translation - hydrostatic
                - y[5] - y[6] - y[7] - y[8] - y[10])
    if peak and (abs(residual) > .01*budget or wave_work > drive.total_wave_budget*(1+1e-6)
                 or injected > thermal*(1+1e-6)+1e-18):
        raise ArithmeticError('Inconsistent expansion energy budget')
    if not peak:
        status = 'Mach limit' if sol.t_events[1].size else 'Time limit'
    elif r+abs(z) >= min(s.source_distance_m, s.radius_m+s.receiver_gap_m):
        status = 'Geometry exceeded'
    elif r > 1.75*r0 or 10*r > min(s.source_distance_m, s.radius_m+s.receiver_gap_m):
        status = 'Beyond live screen'
    else:
        status = 'First peak'
    times = np.linspace(0, end, 81)
    trace = []
    for seg in segments:
        mask = (times <= seg.t[-1]) & (times >= seg.t[0] if not trace else times > seg.t[0])
        if mask.any():
            trace.extend(np.column_stack((times[mask], seg.sol(times[mask])[0])).tolist())
    return dict(source_j=source_j, heat_j=injected, planned_heat_j=thermal, pulse_s=width,
                radius_m=r, time_s=end, stored_j=stored, volume_ratio=(r/r0)**3,
                rise_m=z, velocity_m_s=w, impulse_ns=impulse,
                excess_impulse_ns=impulse-rho*gravity*(4*pi*r0**3/3)*end,
                mach=mach, peak=peak, status=status, trace=trace,
                lossless_bound_m=bound, wave_work_j=wave_work, wave_budget_j=drive.total_wave_budget,
                wall_j=float(y[10]), viscous_j=float(y[5]), radiation_j=float(y[6]),
                hot_j=float(y[7]), cooling_j=float(y[8]), radial_kinetic_j=kinetic,
                translation_j=translation, hydrostatic_j=hydrostatic, residual_j=float(residual),
                **gravity_scales(s, r, gravity))


def target_injection(s, target_m, bracket_j, *, duration_scale_m_s=SHAPED_SCALE_M_S):
    """Solve the inverse problem on a bracket with resolved first peaks."""
    if not isfinite(target_m) or target_m <= s.radius_m:
        raise ValueError('Target radius must exceed the seed radius')
    def error(energy):
        point = first_expansion(s, energy, shaped=True, duration_scale_m_s=duration_scale_m_s)
        if not point['peak']:
            raise ValueError('Injection bracket crosses the speed or time limit')
        return point['radius_m'] - target_m
    return brentq(error, *bracket_j, xtol=1e-11, rtol=1e-8)
