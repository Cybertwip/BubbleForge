"""Finite, unpowered Return 5 Rev B run. SI units throughout.

The state is defined when OE is released, after precharging and oscillator
startup. No source terms after that instant. See hardware/return5b/README.md
for device limits, approximations and the end-of-validity criterion.
"""
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path


@dataclass(frozen=True)
class Circuit:
    tank_f: float = 8e-6         # C1 effective, pending DC-bias characterization
    load_f: float = 1e-6         # C2
    ctrl_f: float = 1.2e-6       # C3 + C4 + C5
    inductance_h: float = 100e-6
    dcr_ohm: float = .040
    core_ohm: float = .040       # equivalent AC loss assumption
    cap_esr_ohm: float = .050    # combined C1 and C2
    trace_ohm: float = .030
    bleed_ohm: float = 1e6       # R1 and R2
    divider_ohm: float = 1.28e6  # R3 + R4
    set_ohm: float = 365e3       # R5
    gate_ohm: float = 270.       # R6
    pull_ohm: float = 100e3      # R7
    output_ohm: float = 30.
    gate_c: float = 6e-9         # one AO3400A at 4.5 V
    gate_cross_v: float = 1.8    # effective switching threshold, not Vgs(th)
    pair_output_f: float = 50e-12
    clamp_v: float = 9.3
    cutoff_v: float = 2.93
    supervisor_a: float = .25e-6
    precharge_v: float = 5.
    frequency_error: float = 0.

    @property
    def half_s(self):
        # U1 DIVCODE = 3. One pulse pair per two oscillator periods.
        return self.set_ohm * 8 / (2 * 50e3 * 1e6 * (1 + self.frequency_error))

    def resistance(self, v):
        # AO3400A maximum Rds(on) at 2.5 and 4.5 V. Do not extrapolate
        # an improvement above 4.5 V.
        fet = .032 + .008 * max(0., 4.5 - v)
        return self.dcr_ohm + self.core_ohm + self.cap_esr_ohm + self.trace_ohm + 2 * fet

    def control(self, v, t):
        """Supply at t from one rising edge (0 <= t <= one period).

        Integrate LTC6990 typical supply-current equation with R7 averaged
        over the period. Gate charge is a separate RC transient at turn-on.
        R8 draws no steady current while the open-drain reset is released.
        """
        f = .5 / self.half_s
        conductance = ((8 * 7e-12 + 13e-12) * f + 1/480e3
                       + 1/(2*self.pull_ohm) + 1/self.divider_ohm)
        bias = 1.75 / self.set_ohm + 50e-6 + self.supervisor_a
        decay = conductance / self.ctrl_f
        inv_tau = 1 / self.gate_tau
        # dV/dt = -decay*V - bias/C - Q*exp(-t/tau)/(C*tau)
        gate = (2 * self.gate_c * v / 4.5 / self.ctrl_f * inv_tau / (inv_tau - decay)
                * (math.exp(-t*decay) - math.exp(-t*inv_tau)))
        return v + (v + bias/conductance) * math.expm1(-t*decay) - gate

    @property
    def gate_tau(self):
        return (self.gate_ohm + self.output_ohm) * 2 * self.gate_c / 4.5


def energy(c, v):
    return .5 * c * v * v


def pulse(p, initial, step_s=0.10e-6):
    """Two switch closures, free evolution between them, no forced C2 reset."""
    a, b, ctrl = initial
    c1, c2, l, h = p.tank_f, p.load_f, p.inductance_h, p.half_s
    i = peak = conduction = leakage = clamp = switching = 0.
    trace, supply, resistances, conduction_times = [], [], [], []
    start = energy(c1, a)
    start_load = energy(c2, b)

    def deriv(x):
        v1, v2, current, _, _ = x
        return (-(current + v1/p.bleed_ohm)/c1,
                (current - v2/p.bleed_ohm)/c2,
                (v1 - v2 - resistance*current)/l,
                current**2 * resistance, (v1**2 + v2**2)/p.bleed_ohm)

    def sample(t):
        trace.append([offset + t, a, b, i])
        supply.append(p.control(ctrl, t))

    def coast(t):
        nonlocal a, b, leakage
        before = energy(c1, a) + energy(c2, b)
        a *= math.exp(-t / (p.bleed_ohm * c1))
        b *= math.exp(-t / (p.bleed_ohm * c2))
        leakage += before - energy(c1, a) - energy(c2, b)

    for phase in range(2):
        offset = phase * 2*h
        if phase == 0:
            sample(0.)
        resistance = p.resistance(p.control(ctrl, h/2))
        resistances.append(resistance)
        on = -p.gate_tau * math.log1p(-p.gate_cross_v/ctrl)
        off = h + p.gate_tau * math.log(p.control(ctrl, h)/p.gate_cross_v)
        conduction_times.append(off-on)
        coast(on)
        # Lumped charge sharing when the switch's output capacitance
        # commutates. Transfer charge, debit exactly the dissipated energy.
        charge = p.pair_output_f * (a - b)
        switching += charge*(a-b) - .5*charge**2*(1/c1 + 1/c2)
        a -= charge/c1
        b += charge/c2
        sample(on)

        # Integrate I²R and both bleed losses independently of stored energy.
        # Keep PWM transitions and the end of the clamp explicitly on the
        # nonuniform display grid even when downsampling the RK4 solution.
        for left, right in ((on, h), (h, off)):
            steps = max(1, math.ceil((right-left)/step_s))
            dt = (right-left)/steps
            stride = max(1, round(steps/64))
            for k in range(1, steps+1):
                x = (a, b, i, conduction, leakage)
                d1 = deriv(x)
                d2 = deriv([v + .5*dt*d for v, d in zip(x, d1)])
                d3 = deriv([v + .5*dt*d for v, d in zip(x, d2)])
                d4 = deriv([v + dt*d for v, d in zip(x, d3)])
                a, b, i, conduction, leakage = (
                    v + dt*(u + 2*y + 2*z + w)/6 for v, u, y, z, w in zip(x, d1, d2, d3, d4))
                peak = max(peak, abs(i))
                if k % stride == 0 or k == steps:
                    sample(right if k == steps else left + dt*k)
        # D1 recirculates residual current locally around L1. Lump the
        # remaining magnetic energy into the clamp path (incl. winding).
        tail = l*abs(i)/p.clamp_v
        if off + tail >= 2*h:
            raise ValueError("Clamp transient overlaps the next closure")
        clamp += energy(l, i)
        i = 0.
        if tail > 1e-15:
            coast(tail)
            sample(off + tail)
        coast(2*h - off - tail)
        sample(2*h)
        ctrl = supply[-1]
        if phase == 0:
            sent = start - energy(c1, a)

    final = energy(c1, a)
    returned = final - (start - sent)
    loss = conduction + leakage + clamp + switching
    final_load = energy(c2, b)
    ctrl_loss = energy(p.ctrl_f, initial[2]) - energy(p.ctrl_f, ctrl)
    if not math.isclose(start + start_load - final - final_load, loss, abs_tol=1e-14):
        raise ArithmeticError("Rev B energy balance did not close")
    cycle = dict(name="Rev B", resistance_ohm=sum(resistances)/2, diode_v=0.,
                 tank_f=c1, load_f=c2, inductance_h=l, hold_s=h,
                 leakage_ohm=p.bleed_ohm, half_s=h, initial_j=start, final_j=final,
                 sent_j=sent, returned_j=returned, loss_j=loss,
                 fraction=returned/sent if sent > 0 else 0., peak_a=peak, tank_final_v=a,
                 conduction_j=conduction, diode_j=0., hold_loss_j=leakage, reset_j=0.,
                 reset_tau_s=0., trace=trace)
    return dict(cycle=cycle, control_v=supply, control_loss_j=ctrl_loss,
                load_j=final_load, clamp_j=clamp, switching_j=switching,
                conduction_s=conduction_times, loss_j=loss+ctrl_loss,
                remaining_j=final + final_load + energy(p.ctrl_f, ctrl)), (a, b, ctrl)


def simulate(p=Circuit()):
    state = (p.precharge_v, 0., p.precharge_v)
    events = []
    while True:
        predicted = p.control(p.control(state[2], 2*p.half_s), 2*p.half_s)
        if predicted <= p.cutoff_v:
            break
        event, state = pulse(p, state)
        events.append(event)
    return dict(model="Return 5 Rev B", hardware_validated=False, parameters=asdict(p),
                initial_j=energy(p.tank_f + p.ctrl_f, p.precharge_v),
                external_replenishment_j=0., ctrl_f=p.ctrl_f, cutoff_v=p.cutoff_v,
                reset_s=p.half_s, next_control_v=predicted,
                stop_reason="Next cycle would cross the nominal supervisor threshold",
                events=events)


if __name__ == "__main__":
    doc = simulate()
    target = Path(__file__).resolve().parents[1] / "assets" / "return5b.json"
    target.write_text(json.dumps(doc, allow_nan=False, separators=(',', ':')) + "\n")
    print(f"{target.name}: {len(doc['events'])} complete cycles")

