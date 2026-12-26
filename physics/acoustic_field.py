"""Retarded, outgoing pressure and energy flux of one screened bubble.

Linear monopole in unbounded, homogeneous water, evaluated before the separate
receiver transfer model. The source strength q = dV/dt / (4 pi) comes from
the loaded Keller–Miksis solution. See docs/Acoustics.md for the derivation.
"""
from math import isfinite, pi

import numpy as np
from scipy.interpolate import CubicHermiteSpline


class Monopole:
    def __init__(self, case, time_s, radius, speed, acceleration, acoustic_j):
        # An integration segment can terminate a few floating-point steps
        # after its last knot. Such intervals make cubic slopes ill-conditioned.
        keep = np.r_[np.diff(time_s) > 32*np.spacing(time_s[1:]), True]
        time_s, radius, speed, acceleration = (a[keep] for a in (time_s, radius, speed, acceleration))
        self.time_s = time_s
        self.rho = case.liquid_density
        self.c = case.liquid_sound_speed_m_s
        self.shell_m = case.radius_m + case.receiver_gap_m
        self.inner_m = 10 * float(max(radius))
        self.max_radius_m = float(max(radius))
        self.radiation_j = acoustic_j
        self.q = radius**2 * speed
        self.qdot = 2 * radius * speed**2 + radius**2 * acceleration
        # A single differentiable interpolant ensures p and u come from the
        # same potential between the adaptive time steps as well as at them.
        self._source = CubicHermiteSpline(time_s, self.q, self.qdot, extrapolate=False)

    @classmethod
    def from_case(cls, case):
        from physics.forced_compression import simulate_compression
        event = simulate_compression(case, _field_projection=cls)
        if not event['valid']:
            raise ValueError('Field requires an accepted trajectory')
        return event['acoustic_field']

    def _check(self, r):
        if not isfinite(r) or not self.inner_m <= r <= self.shell_m:
            raise ValueError('Probe must lie between 10 maximum bubble radii and the receiver')

    def at(self, radius_m, time_s):
        """Evaluate one probe at absolute event times in seconds, in SI units.

        Water is quiescent before first arrival. The solution is available
        through the last arrival only; do not extrapolate past the run.
        """
        self._check(radius_m)
        t = np.asarray(time_s, dtype=float)
        delay = radius_m / self.c
        if not np.all(np.isfinite(t)) or np.any(t > self.time_s[-1] + delay):
            raise ValueError('Expected finite times within the solved event')
        tau = np.clip(t - delay, 0., self.time_s[-1])
        q = np.where(t < delay, 0., self._source(tau))
        qdot = np.where(t < delay, 0., self._source(tau, 1))
        return self._fields(radius_m, q, qdot)

    def _fields(self, r, q, qdot):
        p = self.rho * qdot / r
        u = q / r**2 + qdot / (self.c * r)
        return dict(pressure_pa=p, velocity_m_s=u, intensity_w_m2=p*u,
                    density_j_m3=0.5*(p**2/(self.rho*self.c**2) + self.rho*u**2))

    def flux(self, radius_m):
        """Integrate signed spherical power and remove the finite-window end term."""
        self._check(radius_m)
        # Three-point Gauss–Legendre integrates the degree-five product of
        # a cubic q with its quadratic derivative exactly on each interval.
        x, w = np.polynomial.legendre.leggauss(3)
        h = np.diff(self.time_s)[:, None] / 2
        tau = self.time_s[:-1, None] + h * (1 + x)
        fields = self._fields(radius_m, self._source(tau), self._source(tau, 1))
        signed_j = float(4*pi*radius_m**2 * np.sum(h * w * fields['intensity_w_m2']))
        reactive_j = float(2*pi*self.rho/radius_m * (self.q[-1]**2 - self.q[0]**2))
        return dict(signed_j=signed_j, reactive_delta_j=reactive_j,
                    outgoing_j=signed_j-reactive_j)

    def spectrum(self, count=65536):
        """One-sided radiated-energy spectrum on a uniform midpoint grid."""
        if type(count) is not int or count < 4 or count % 2:
            raise ValueError('Use an even FFT length of at least four')
        dt = self.time_s[-1] / count
        # Transform qdot, not the signed near-field intensity. Parseval
        # maps the per-bin weights back to the radiated energy in joules.
        qdot = self._source((np.arange(count)+.5)*dt, 1)
        energy = (4*pi*self.rho/self.c) * (dt/count) * np.abs(np.fft.rfft(qdot))**2
        energy[1:-1] *= 2
        freq = np.fft.rfftfreq(count, dt)
        cumulative = np.cumsum(energy)
        f95 = float(freq[np.searchsorted(cumulative, .95*cumulative[-1])])
        return dict(peak_hz=float(freq[energy.argmax()]), f95_hz=f95,
                    ka95=2*pi*f95*self.max_radius_m/self.c,
                    bin_width_hz=float(freq[1]), nyquist_hz=float(freq[-1]),
                    integrated_j=float(cumulative[-1]))

    def profile(self):
        """Compact synchronized probe traces and a full-resolution flux audit."""
        probes = []
        worst = 0.
        # Resolve pressure extrema inside solver steps, including the long
        # free-decay steps. Keep flux integration independent of UI sampling.
        extrema = self._source.derivative(2).roots(extrapolate=False)
        # The late DOP853 steps can span a sharp rebound. Subdivide before
        # simplifying, so curvature between solver knots is visible in the UI.
        grid = np.linspace(0., self.time_s[-1], 32769)
        t = np.union1d(np.union1d(self.time_s, grid), extrema[np.isfinite(extrema)])
        # Avoid duplicate timestamps when a small delay is added, and
        # retain the endpoints on the closed interpolation interval.
        near = np.diff(t) <= 32*np.spacing(self.time_s[-1]+self.shell_m/self.c)
        t = t[np.r_[True, ~near]]
        t[-1] = self.time_s[-1]
        q, qdot = self._source(t), self._source(t, 1)
        for r in sorted({d for d in (.002, .006, self.shell_m) if self.inner_m <= d <= self.shell_m}):
            fields = self._fields(r, q, qdot)
            flux = self.flux(r)
            error = abs(flux['outgoing_j'] - self.radiation_j) / max(self.radiation_j, 1e-30)
            worst = max(worst, error)
            samples = np.column_stack((t + r/self.c, *fields.values()))
            keep = _trace_indices(samples)
            probes.append(dict(radius_m=r, delay_s=r/self.c, **flux,
                               peak_pa=float(np.max(np.abs(fields['pressure_pa']))),
                               peak_intensity_w_m2=float(np.max(np.abs(fields['intensity_w_m2']))),
                               samples=samples[keep].tolist()))
        return dict(rho=self.rho, c=self.c, shell_m=self.shell_m,
                    radiation_j=self.radiation_j, flux_error_fraction=worst,
                    columns=['arrival_time_s', *fields], probes=probes, spectrum=self.spectrum(),
                    model='Outgoing monopole in lossless water before receiver transfer',
                    extra_recovery_j=0.)


def _trace_indices(samples):
    """Bound the displayed linear interpolation error on all four channels."""
    t, y = samples[:, 0], samples[:, 1:]
    y = y / np.maximum(np.abs(y).max(axis=0), 1e-30)
    keep = np.zeros(len(t), dtype=bool)
    keep[[0, -1]] = True
    keep[np.argmax(y, axis=0)] = True
    keep[np.argmin(y, axis=0)] = True
    peaks = np.flatnonzero(keep)
    spans = list(zip(peaks, peaks[1:]))
    while spans:
        a, b = spans.pop()
        if b <= a+1:
            continue
        weight = (t[a+1:b] - t[a]) / (t[b] - t[a])
        err = np.abs(y[a+1:b] - y[a] - weight[:, None] * (y[b] - y[a]))
        i = np.argmax(err)
        if err.flat[i] > .0004:
            k = a + 1 + i // y.shape[1]
            keep[k] = True
            spans.extend(((a, k), (k, b)))
    return keep


def probe_profile(*args):
    return Monopole(*args).profile()
