"""Follow the *same* finite C1 through successive pulses, with J1 disconnected."""
from math import exp, isclose
import json

if __package__:
    from .comparisons import ROOT, cycle
else:
    from comparisons import ROOT, cycle


def sequence(hold, reset=.01, limit=32):
    """Debit tank leakage during a ten-time-constant C2 reset interval.

    Book C2's residual as fully dissipated. Stop at the first net-negative
    reclaim. No new preparation energy or selector actuation is included.
    """
    volts = 5.
    points = []
    losses = 0.
    for n in range(1,limit+1):
        r = cycle(hold=hold, start=volts)
        if not points:
            initial = r['initial_j']
        factor = exp(-reset/(r['leakage_ohm']*r['tank_f']))
        after = r['final_j']*factor**2
        returned = after - (r['initial_j']-r['sent_j'])
        lost = r['initial_j']-after
        losses += lost
        if not isclose(losses + after, initial, abs_tol=1e-15):
            raise ArithmeticError('A repeated cycle created or lost unaccounted energy')
        # Keep the actual waveform. Fixed diode drops mean the first 5 V
        # waveform cannot simply be scaled down as the tank empties.
        points.append(dict(shot=n, cycle=r, initial_v=volts, initial_j=r['initial_j'], sent_j=r['sent_j'],
                           net_regained_j=returned, loss_j=lost, remaining_j=after,
                           recovered_more_than_lost=returned>lost, fraction=returned/r['sent_j']))
        volts = r['tank_final_v']*factor
        if returned <= 0:
            break
    return dict(hold_s=hold, reset_s=reset, initial_j=initial, final_j=after,
                first_missed_target=next((p['shot'] for p in points if not p['recovered_more_than_lost']),None),
                external_replenishment_j=0., cumulative_losses_j=losses, events=points)


def report():
    return dict(hardware_validated=False, cases=[sequence(t) for t in (50e-6,.25,1.,2.)],
                scope='One precharge, no replenishment. The same joules can circulate repeatedly. Only remaining C1 energy and cumulative losses are additive. No actuator, selector or thermal load.')


if __name__=='__main__':
    results=report()
    (ROOT/'research').mkdir(exist_ok=True)
    (ROOT/'research/pulse_sequence.json').write_text(json.dumps(results, separators=(",", ":"), allow_nan=False)+'\n')
    for c in results['cases']:
        print(c['hold_s'], 'first miss', c['first_missed_target'], 'end', len(c['events']), c['final_j']*1e6)
