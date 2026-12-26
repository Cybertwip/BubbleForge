"""Calculate a Bubble Forge cycle from settled tank readings and a C(V) calibration."""
import argparse
import csv
import json
from itertools import pairwise
from math import isfinite


def assess(curve, start, trough, final, error, overhead):
    """Use measured differential capacitance (µF) and volts, yielding µJ.

    Hold and reset are included in the readings. Overhead is the upper bound
    on any additional losses (e.g. selector and recharge losses), in µJ.
    Error is an absolute voltage bound per reading. Hysteresis and error in
    the capacitance calibration are outside this check.
    """
    if (len(curve) < 2 or curve[0][0] != 0 or
            any(not isfinite(v) or not isfinite(c) or c<=0 for v,c in curve) or
            any(a[0]>=b[0] for a,b in pairwise(curve))):
        raise ValueError('Supply increasing voltage from 0 and positive differential capacitance')
    if (not all(isfinite(x) and x>=0 for x in (start,trough,final,error,overhead))
            or min(start,trough,final)<error or max(start,trough,final)+error>curve[-1][0]):
        raise ValueError('Voltage plus uncertainty must fit the calibration range')
    if start-trough <= 2*error or final>start:
        raise ValueError('Unresolved send or unexpected gain. Check isolation and calibration')

    def u(end):
        # Piecewise linear Cdiff. Integrate V * Cdiff(V) exactly on each interval.
        value = 0.
        for (v,c),(w,d) in pairwise(curve):
            step = min(w,end) - v
            if step <= 0:
                break
            value += c*(v*step+step**2/2)+(d-c)/(w-v)*(v*step**2/2+step**3/3)
        return value

    sent, returned, loss = u(start)-u(trough), u(final)-u(trough), u(start)-u(final)
    conservative = 2*u(final-error)-u(start+error)-u(trough+error)-overhead
    return dict(sent_uj=sent, returned_uj=returned, passive_loss_uj=loss,
                fraction=returned/sent, extra_loss_allowance_uj=overhead,
                minimum_return_minus_loss_uj=conservative, above_target=conservative>0,
                scope='Requires isolated J1, zero initial and final C2 energy and zero inductor current. Voltage uncertainty only. Verify C(V), hysteresis, instrumentation and external energy separately.')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('calibration',type=argparse.FileType('r'),help='CSV columns voltage_v,differential_uf')
    for name in ('start','trough','final','error'):
        p.add_argument('--'+name+'-v',type=float,required=True)
    p.add_argument('--extra-loss-uj',type=float,required=True)
    a=p.parse_args()
    try:
        rows = [(float(r['voltage_v']),float(r['differential_uf'])) for r in csv.DictReader(a.calibration)]
        print(json.dumps(assess(rows,a.start_v,a.trough_v,a.final_v,a.error_v,a.extra_loss_uj),
                         indent=2, allow_nan=False))
    except (ValueError,KeyError) as e:
        p.error(str(e))
