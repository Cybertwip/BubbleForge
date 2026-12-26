"""DC distribution study, referenced to J1. All resistances need measurement.

Copper follows NBS Circular 31 at 20 °C. The supervision allowance uses
TI TPS37 Rev E §7.5 (800 mV comparator option). The module model includes
a high impedance sensing network. It does not predict fault performance.
"""
from dataclasses import asdict, dataclass
from math import isfinite, sqrt

RHO_20 = 1.7241e-8
ALPHA_20 = .00393
PREVIOUS_PATH_OHM = .001
PREVIOUS_MONITOR_W = .0005


def supervisor(vin):
    divider = 9.76e6 + 49.9e3 + 165e3
    # Two comparator inputs and two unloaded outputs. Account for the
    # upstream conversion cost of the output leakage on the logic rail.
    nominal = vin**2 / divider + vin * 1e-6
    estimate = (vin**2 / (.999 * divider) + vin * (2.6e-6 + 2*100e-9)
                + 2*300e-9 * 3.3 / (.80 * .88))
    return dict(divider_ohm=divider, nominal_W=nominal, estimate_W=estimate,
                budget_W=max(.000310, estimate), tvs_allowance_W=.000050)


def constant_power_current(volts, watts, ohms):
    """Stable high-voltage solution of P = I (V - IR)."""
    if volts <= 0 or volts**2 <= 4 * ohms * watts:
        raise ValueError('Insufficient headroom for DC load')
    return 2 * watts / (volts + sqrt(volts**2 - 4 * ohms * watts))


@dataclass(frozen=True)
class Feeder:
    pairs: int = 8
    length_mm: float = 100.
    area_mm2: float = 8.
    copper_degC: float = 60.
    common_ohm: float = .0005  # one shared lumped allowance, never divided by N

    def solve(self, volts=42.72, watts=72.):
        if (type(self.pairs) is not int or self.pairs < 1 or
                not all(isfinite(v) for v in (*asdict(self).values(), volts, watts)) or
                min(self.length_mm, self.area_mm2, volts, watts) <= 0 or
                not -40 <= self.copper_degC <= 125 or self.common_ohm < 0):
            raise ValueError('Invalid feeder study')
        rho = RHO_20 * (1 + ALPHA_20 * (self.copper_degC - 20))
        bar = rho * self.length_mm * 1e-3 / (self.area_mm2 * 1e-6)
        parallel = 2 * bar / self.pairs
        monitor = supervisor(volts)
        bias = monitor['budget_W'] + monitor['tvs_allowance_W']
        # Lump all shared contact, hub and fuse resistance ahead of the
        # supervisor. Only through current traverses the paired sections.
        fused = volts
        for _ in range(50):
            load_a = constant_power_current(fused, watts, parallel)
            source_a = load_a + bias / fused
            updated = volts - self.common_ohm * source_a
            if abs(fused - updated) < 1e-13:
                break
            fused = updated
        else:
            raise ValueError('No converged high-voltage feeder point')
        common_w = self.common_ohm * source_a**2
        bars_w = parallel * load_a**2
        vin_w = volts * source_a
        if abs(vin_w - watts - common_w - bars_w - bias) > 1e-11:
            raise ValueError('Feeder fails power balance')
        return dict(**asdict(self), monitor=monitor, single_bar_ohm=bar,
                    parallel_ohm=parallel, path_ohm=self.common_ohm + parallel,
                    source_A=source_a, lane_A=load_a/self.pairs, source_W=vin_w,
                    output_V=fused - parallel * load_a, common_W=common_w,
                    parallel_W=bars_w, bias_W=bias, loss_W=vin_w-watts)


FEEDER = Feeder()
