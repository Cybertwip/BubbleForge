"""Independent time-domain check of single-cell, outgoing spherical acoustics.

Only q(t) is prescribed at the origin. The finite difference solver never
receives the retarded solution, the production accelerations or a shell trace.
"""
from pathlib import Path
import json
import sys

import numpy as np
from scipy.integrate import trapezoid
from scipy.interpolate import CubicSpline

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# The 24/25 Courant number avoids the exact grid shift at unity. All grids
# place both probes and their wavefront arrival times on mesh points.
COURANT = 24 / 25
GRIDS = (192, 384, 768)


def propagate(q, rho, c, dr, probes, courant=COURANT):
    """March psi = -r*phi with prescribed psi(0,t) = q(t), from rest.

    Input q samples are dt = courant*dr/c apart. One extra time sample is
    needed for the last centered time derivative. Probe indices refer to dr.
    """
    q = np.asarray(q, dtype=float)
    probes = np.asarray(probes)
    if (q.ndim != 1 or len(q) < 4 or not np.all(np.isfinite(q)) or q[0] != 0 or
            not 0 < courant <= 1 or not np.all(np.isfinite([rho, c, dr])) or min(rho, c, dr) <= 0
            or probes.ndim != 1 or not probes.size or probes.dtype.kind not in 'iu'
            or np.any(probes < 2) or np.any(probes >= len(q) - 1)):
        raise ValueError('Expected a causal source, interior probes and stable mesh')

    # The last node is beyond the numerical wavefront for this entire run.
    # Only update the expanding stencil, including one cell of zero padding.
    prev, now, nxt = np.zeros((3, len(q) + 1))
    trace = np.zeros((len(q), len(probes), 3))
    stencil = probes[:, None] + np.array([-1, 0, 1])
    for n in range(1, len(q)):
        nxt[0] = q[n]
        nxt[1:n+1] = (courant**2 * (now[:n] + now[2:n+2])
                      + 2*(1 - courant**2) * now[1:n+1] - prev[1:n+1])
        trace[n] = nxt[stencil]
        prev, now, nxt = now, nxt, prev

    # Differentiate the numerical potential itself. This retains radial
    # near-field motion without inserting an analytic 1/r² correction.
    phi = -trace / (stencil * dr)
    dt = courant * dr / c
    pressure = -rho * (phi[2:, :, 1] - phi[:-2, :, 1]) / (2*dt)
    velocity = (phi[1:-1, :, 2] - phi[1:-1, :, 0]) / (2*dr)
    return np.arange(1, len(q)-1) * dt, pressure, velocity


def compact_pulse(t, duration, amplitude=1e-9):
    """Compact, smooth manufactured monopole and its exact time derivative."""
    angle = np.clip(t / duration, 0., 1.) * np.pi
    s = np.where((t > 0) & (t < duration), np.sin(angle), 0.)
    return amplitude*s**6, amplitude*6*np.pi/duration*s**5*np.cos(angle)


def relative_error(actual, exact):
    return float(np.linalg.norm(actual - exact) / np.linalg.norm(exact))


def compare(cells, *, rho, c, shell_m, source=None, reference=None):
    """Observe the same two shell transit times of emission at both radii."""
    if cells <= 0 or cells % 96:
        raise ValueError('Choose a positive multiple of 96 for aligned probe arrivals')
    dr = shell_m / cells
    dt = COURANT * dr / c
    transit = round(cells / COURANT)
    time = np.arange(3 * transit + 2) * dt
    duration = .5 * shell_m / c
    q = compact_pulse(time, duration)[0] if source is None else source(time)
    probes = [cells // 4, cells]
    t, p, u = propagate(q, rho, c, dr, probes)
    results = []
    for k, index in enumerate(probes):
        radius = shell_m * (index / cells)
        arrival = round(index / COURANT)
        active = slice(arrival - 1, arrival + 2 * transit)
        sample = t[active]
        if source is None:
            value, rate = compact_pulse(sample - radius/c, duration)
            expected_p = rho * rate / radius
            expected_u = value / radius**2 + expected_p / (rho*c)
            expected_density = .5 * (expected_p**2/(rho*c*c) + rho*expected_u**2)
            # Integral of sin^10(x)*cos^2(x) over [0,pi] is 21*pi/1024.
            expected_j = 4*np.pi*rho/c * 189*np.pi**2 * 1e-18 / (256*duration)
        else:
            exact = reference(radius, sample)
            expected_p = exact['pressure_pa']
            expected_u = exact['velocity_m_s']
            expected_density = exact['density_j_m3']
            expected_j = 4*np.pi*radius**2 * trapezoid(exact['intensity_w_m2'], sample)
            if any(np.any(v) for v in reference(radius, t[:arrival-1]).values()):
                raise ArithmeticError('Retarded field present before the sound front')

        peak = np.max(abs(expected_p))
        flux = p[active, k] * u[active, k]
        density = .5 * (p[active, k]**2/(rho*c*c) + rho*u[active, k]**2)
        observed_j = 4*np.pi*radius**2 * trapezoid(flux, sample)
        results.append(dict(
            radius_m=radius, flight_s=radius/c,
            peak_abs_pressure_Pa=float(np.max(abs(p[active, k]))),
            pressure_rel_l2=relative_error(p[active, k], expected_p),
            velocity_rel_l2=relative_error(u[active, k], expected_u),
            energy_density_rel_l2=relative_error(density, expected_density),
            prearrival_peak_fraction=float(np.max(abs(p[:arrival-1, k])) / peak),
            integrated_flux_J=float(observed_j), reference_flux_J=float(expected_j),
            flux_relative_error=float(abs(observed_j / expected_j - 1))))
    return dict(cells_to_shell=cells, dr_m=dr, dt_s=dt, probes=results)


def check_event():
    from expando import low_loss_point
    from physics.acoustic_field import Monopole
    from physics.forced_compression import CompressionCase

    op = low_loss_point(8)
    event = Monopole.from_case(CompressionCase(**op['compression']))
    medium = dict(rho=event.rho, c=event.c, shell_m=event.shell_m)

    # Differencing q only one ulp apart amplifies the rounding of R²U.
    t = event.time_s
    if np.any(np.diff(t) <= 32 * np.spacing(t[1:])):
        raise ValueError('Ill-conditioned source knots at an integration boundary')
    spline = CubicSpline(t, event.q, extrapolate=False)
    # On each interval with x=(t-t_i)/h, dq/dt = a*x² + b*x + d.
    # Integrate its square analytically, independently of the ODE ledger.
    h = np.diff(spline.x)
    a, b, d = spline.derivative().c
    a, b = a*h*h, b*h
    integral = h * (a*a/5 + a*b/2 + (b*b + 2*a*d)/3 + b*d + d*d)
    radiated = 4*np.pi*event.rho/event.c * np.sum(integral)
    emitted = op['bubble']['acoustic_emission_j']
    return dict(
        medium=medium, source_duration_s=float(event.time_s[-1]),
        source_knots=len(spline.x), input_J=op['event_budget']['input_J'],
        rate_hz=op['bubble_array']['repetition_hz_per_cell'],
        full_event_radiated_J=float(radiated), ode_radiated_J=emitted,
        full_event_relative_error=float(abs(radiated/emitted - 1)),
        source_window_s=2*event.shell_m/event.c,
        grids=[compare(n, source=spline, reference=event.at, **medium) for n in GRIDS])


def study():
    event = check_event()
    return dict(
        scope='Linear outgoing field from one spherical source in unbounded homogeneous water. No incident field or reflections.',
        method=[
            'With psi = -r phi, advance psi_tt = c² psi_rr from rest by centered second differences. Set psi(0,t) = q(t) = R²U.',
            'Differentiate phi numerically to obtain p = -rho phi_t and u = phi_r. Sample at one quarter of the shell radius and at the shell.',
            'The outer grid is longer than the numerical domain of dependence. The physical wavefront is at r/c. The discrete stencil can have a small dispersive precursor at CFL below one.',
            'Compare the same two transit times of emission using relative L2 waveform errors and signed 4 pi r² integral(p u dt). Partial-window flux can include reversible near-field energy.',
            'The manufactured source is 1e-9 sin^6(pi t/T) m³/s for 0 < t < T, zero elsewhere, with T = half a shell transit. Compare to the closed-form outgoing solution and its exact integrated energy.',
            'The 8 Hz source uses a cubic spline of adaptive R²U knots alone, coalescing step boundaries within 32 floating-point increments. Compare to the production retarded field. Separately integrate 4 pi rho/c times the squared spline derivative over the full event by exact polynomial integration on each interval.',
        ],
        limits='Shared bubble trajectory. Tests propagation and quadrature only. No independent validation of bubble dynamics, shocks, hardware, receiver efficiency or energy gain.',
        courant=COURANT, manufactured=[compare(n, **event['medium']) for n in GRIDS],
        event=event,
        sources={
            'MIT 2.682, acoustic velocity potential': 'https://ocw.mit.edu/courses/2-682-acoustical-oceanography-spring-2012/842efb3f10cb24ec5ac67c17b2f5cd4f_MIT2_682S12_lec02.pdf',
            'Syracuse MAE 600, spherical waves and particle velocity': 'https://ecs.syr.edu/faculty/zigunov/teaching/MAE600_Acoustics/files/04%20-%20Spherical%20Waves%20and%20Sources.pdf#page=18',
            'Langtangen, finite difference methods for wave motion': 'https://hplgit.github.io/INF5620/doc/notes/wave-sphinx/main_wave.html'})


if __name__ == '__main__':
    path = ROOT / 'research/field_check.json'
    path.write_text(json.dumps(study(), indent=2, ensure_ascii=False, allow_nan=False) + '\n', encoding='utf-8')
    print(path)
