"""Charge exchange between two finite capacitors on the Return 5 test board.

No source or ideal voltage clamp is present during a transfer. The selector
connects just one diode at a time and the current stops at its first zero.
"""
import json
from math import atan2, cos, exp, isclose, isfinite, pi, sin, sqrt
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def cycle(name='Reference', resistance=.55, diode=.40, tank=8e-6, load=1e-6,
          inductance=100e-6, hold=50e-6, leakage=10e6, start=5.):
    if not all(isfinite(n) and n > 0 for n in (tank, load, inductance, start, leakage)) or not all(
            isfinite(n) and n >= 0 for n in (diode, resistance, hold)):
        raise ValueError('Invalid circuit')
    series = tank*load/(tank+load)
    alpha = resistance/(2*inductance)
    w2 = 1/(series*inductance)-alpha**2
    if w2 <= 0:
        raise ValueError('No oscillatory half-cycle')
    omega = sqrt(w2)
    half = pi/omega
    trace = []
    conduction = diode_loss = peak = 0.
    energy = lambda c, v: .5*c*v*v

    def transfer(v1, v2, direction, t0):
        nonlocal conduction, diode_loss, peak
        drive = max(0., direction*(v1-v2)-diode)
        at_peak = atan2(omega, alpha)/omega
        peak = max(peak, drive*exp(-alpha*at_peak)*sin(omega*at_peak)/(inductance*omega))
        for k in range(129):
            if not k and trace and trace[-1][0] == t0:
                continue
            t = half*k/128
            decay = exp(-alpha*t)
            q = direction*series*drive*(1-decay*(cos(omega*t)+alpha/omega*sin(omega*t)))
            current = direction*drive*decay*sin(omega*t)/(inductance*omega)
            trace.append([t0+t, v1-q/tank, v2+q/load, current])
        # Exact integral of R*i(t)^2 and Vf*abs(i(t)) in a half-cycle.
        conduction += .5*series*drive**2*(1-exp(-2*alpha*half))
        diode_loss += diode*abs(q)
        return v1-q/tank, v2+q/load

    trough, charged = transfer(start, 0., 1, 0.)
    v1 = trough*exp(-hold/(tank*leakage))
    v2 = charged*exp(-hold/(load*leakage))
    hold_loss = energy(tank,trough)+energy(load,charged)-energy(tank,v1)-energy(load,v2)
    final, residual = transfer(v1, v2, -1, half+hold)
    initial = energy(tank, start)
    sent = initial-energy(tank, trough)
    if sent <= 0:
        raise ValueError('No energy sent')
    returned = energy(tank, final)-energy(tank, trough)
    reset = energy(load, residual)
    loss = conduction+diode_loss+hold_loss+reset
    if not isclose(sent-returned, loss, rel_tol=1e-10, abs_tol=1e-17):
        raise ArithmeticError('Energy residual exceeds precision')
    return dict(name=name, resistance_ohm=resistance, diode_v=diode, tank_f=tank, load_f=load,
                inductance_h=inductance, hold_s=hold, leakage_ohm=leakage, half_s=half,
                initial_j=initial, final_j=energy(tank, final), sent_j=sent, returned_j=returned,
                loss_j=loss, fraction=returned/sent, peak_a=peak, tank_final_v=final,
                conduction_j=conduction, diode_j=diode_loss, hold_loss_j=hold_loss,
                reset_j=reset, reset_tau_s=1000*load, trace=trace)


def report():
    cases = [cycle(), cycle('Higher diode drop', diode=.6),
             cycle('Higher resistance', resistance=1.5),
             cycle('Loss dominates', resistance=3, diode=.60),
             cycle('Lower capacitance', tank=6e-6, load=.9e-6, inductance=90e-6)]
    # Isolate hold-time sensitivity from the short timing examples in the charts.
    delays = []
    for hold in (.01, .1, .25, 1., 2., 5.):
        row = cycle(hold=hold)
        # Keep the native scope tied to the same selected delay as the dashboard.
        delays.append(row)
    return dict(cases=cases, delay_sweep=delays, hardware_validated=False,
                boundary='Precharged C1, disconnected J1. Net C1 gain from end of send through reclaim. C2 reset loss included. External precharge and selector actuation excluded. No plasma or acoustic input.',
                limits='Fixed diode drop, linear C and L, lumped series resistance, parallel leakage only during hold. Verify switching, bounce, bias, temperature and leakage on a prototype.')


if __name__ == '__main__':
    data = report()
    (ROOT/'assets/return5.json').write_text(json.dumps(data, separators=(',', ':'), allow_nan=False)+'\n')
    for row in data['cases']:
        print(row['name'], 'sent %.3f, returned %.3f, lost %.3f uJ. %.2f%%' %
              (row['sent_j']*1e6, row['returned_j']*1e6, row['loss_j']*1e6, row['fraction']*100))
