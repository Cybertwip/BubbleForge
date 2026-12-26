# Return 5 · charge recovery

[Rev B project](../hardware/return5b/Return5B.kicad_pro) · [Schematic](Return5B.pdf) · [Assembly](Return5B-3D.png) · [Wiring](Return5BWiring.png) · [BOM](../hardware/return5b/BOM.csv) · [All 56 pins](../hardware/return5b/connections.csv)

## Rev B component simulation

The default simulation follows two common-source AO3400A MOSFETs, a 100 µH inductor and the floating timer and supervisor on the Rev B board. It includes both precharges in the 115 µJ starting energy. C2 keeps residual charge after each pulse. The nominal first transfer returns 96.33% to C1. The total lost over 79 complete cycles is 21.303 µJ, including 9.828 µJ for control and gate drive. The next pulse would cross the control cutoff. The [circuit equations, component sources, timing, limits and verification](../hardware/return5b/README.md) explain how to reproduce these estimates.

![Rev B transfer](Simulator.png)

Only Rev B has a PCB layout. The following comparisons use different assumptions and omit controller consumption.

## Continuous operation

The **Theory** tab substitutes a theoretical timed switch for the diode selector. The switch closes for each resonant half-cycle and opens at zero current. Both capacitors are isolated during the 50 µs hold. Clearing C2 takes a modeled 10 ms between pulses, giving about 98.92 pulses per simulated second. J1 stays disconnected. The model includes no useful external load and no controller or gate drive cost.

| Path | Sent on pulse 1 | Net return | Recovery | C1 energy after 200 pulses |
| --- | ---: | ---: | ---: | ---: |
| Ideal limit | 39.506 µJ | 39.506 µJ | 100% | 100 µJ |
| Low loss, 50 mΩ | 39.379 µJ | 39.027 µJ | 99.11% | 49.419 µJ |
| Standard R, 550 mΩ | 38.146 µJ | 34.808 µJ | 91.25% | 0.112 µJ |

The ideal case removes resistance and leakage. Its two half-cycles undo one another exactly, so C2 is already empty at reset. The two resistive studies use the same 10 MΩ hold leakage and C1 reset leakage as the finite pulse train. The 50 mΩ total is an optimistic design target. For scale, the 100 µH [Bourns SRP2313AA-101M](https://www.bourns.com/docs/product-datasheets/srp2313aa.pdf#page=1) specifies 40 mΩ maximum DC resistance at 25 °C. This leaves 10 mΩ for the rest of the path at that value. Core loss, AC resistance, component tolerances, switch timing and driver consumption require separate evaluation. Rev A uses a different [RLB0914-101KL](https://www.bourns.com/docs/product-datasheets/rlb.pdf#page=6) with a 280 mΩ maximum. No switch PCB has been qualified.

![Tank energy falls even with high recovery](Return5LowLoss.png)

**Recovery** is the net gain in C1 after send divided by the energy sent. **Retention** is the fraction of the entire starting tank energy left after reset. For retention $k$ and $n$ completed pulses, the next pulse starts with $E_0 k^n$. All voltages and currents scale by $k^{n/2}$ because the switch has zero fixed voltage drop, the remaining elements are linear, and C2 and L1 both start empty. This recurrence avoids growing memory and supports long jumps in time. The [numerical test](../tests/test_return5.py) independently integrates the circuit and checks the energy recurrence over 1,000 pulses. The diode board requires a different solution for each starting voltage.

The four display phases use separate time scales for legibility. The controls and JSON distinguish the current sample from the settled pulse. In continuous exports, `pulse_count` and `cursor.total_duration_s` are null. The ideal model also has `cycle.leakage_ohm` set to null, meaning the branch is absent. Below 1 pJ sent per pulse the display reads **Idle**. The simulation continues advancing without adding energy.

## Archived diode simulations

**Does more of a pulse come back than is lost?** For this isolated capacitor test, the analytical model predicts yes. In the reference case, C1 starts with 100.00 µJ and sends 35.43 µJ. It regains 25.77 µJ, leaving 90.34 µJ on C1. The 9.66 µJ difference pays for resistance, the two diode drops, leakage and clearing C2. Another full-amplitude shot requires at least that much replenishment. No hardware has been tested.

![Desktop simulator for a single transfer](Return5RevA.png)

The live storage display adds the energy in C1, C2 and L1. Pulse totals include the loss of clearing the residual C2 charge at the endpoint.

The measurement boundary starts with C1 precharged, C2 empty, J1 disconnected and zero inductor current. It ends after reclaim with zero inductor current and the residual on C2 assigned to the reset resistor. C1's unused charge is excluded from recovery. Initial charging losses, selector drive, any control electronics and the energy required to operate instrumentation are outside this passive measurement. These costs matter for a powered product. The reference case has only **16.11 µJ** of margin between returned energy and losses before additional costs.

The diode model tests one way to reclaim capacitive drive energy. [Robbins, IEEE TUFFC (2005)](https://doi.org/10.1109/TUFFC.2005.1509802) describes charge recovery from a piezoelectric actuator. Here C2 is a film capacitor and C1 is a finite, isolated reservoir. The comparison contains no transducer, bubble or plasma. Its recovery cannot be added to the array simulator.

## Diode comparison model

The comparison assumes a selector for separate send and reclaim diodes. Each contact remains closed through the first current zero. A resistor clears C2 between pulses. The Rev B circuit instead uses the same transistor pair for both directions and has no reset shunt.

For constant capacitances and a fixed forward drop, define $C_e=C_1C_2/(C_1+C_2)$, $a=R/(2L)$ and $b=\sqrt{1/(LC_e)-a^2}$. With $D=\max(V_{from}-V_{to}-V_f,0)$, the positive current and charge magnitude in each selected direction are

$$
i(t)=\frac{D}{Lb}e^{-at}\sin(bt),\quad
q(\pi/b)=C_eD(1+e^{-a\pi/b}).
$$

Update each capacitor by moving exactly that charge. The second leg starts from the held voltages, including leakage. The [analytical solver](../tools/return5.py) integrates $Ri^2$ and $V_f |i|$ independently and checks closure against the change in tank energy. [MSU Tech Note 512](https://www.maec.msu.edu/application/files/6516/4555/7412/Tech_Note_512_Capacitors.pdf#page=10) gives the constant-capacitance energy relation.

| Case | Sent, µJ | Regained, µJ | Lost, µJ | Regained / sent |
| --- | ---: | ---: | ---: | ---: |
| 0.55 Ω and 0.40 V | 35.430 | 25.768 | 9.662 | 72.73% |
| 0.55 Ω and 0.60 V | 34.050 | 21.295 | 12.755 | 62.54% |
| 1.50 Ω and 0.40 V | 33.420 | 20.143 | 13.277 | 60.27% |
| 3.00 Ω and 0.60 V | 29.473 | 10.182 | 19.291 | 34.55% |

The 5 V starting point assumes C1 has 8 µF effective capacitance under bias, C2 has 1 µF, L1 has 100 µH, and each capacitor sees 10 MΩ during the hold. The 0.40 V diode model is illustrative. The [Vishay 1N5819 sheet](https://www.vishay.com/docs/88525/1n5817.pdf) specifies 0.60 V maximum at 1 A under its stated test conditions. The selector and wiring contribute to the assumed 0.55 Ω total path. A 50 µs hold requires a timed external selector. At a 250 ms hold the same leakage model returns 67.26%, at one second 51.83%, and at two seconds 33.37%. Long holds can produce a negative net return as C1 also leaks. Measured contact and probe behavior could change these outcomes.

The [ngspice circuit](../circuits/Return5.cir) independently integrates capacitor and inductor dynamics with switched contacts, continuous leakage and illustrative exponential junctions. The reference run returns 26.29 µJ of 35.55 µJ, or 73.94%. The diode and switching models differ. Agreement cannot validate parts or assembly.

## Can the same charge keep circulating?

Select **Pulse train** in either simulator. The [sequence study](../research/return5_sequence.json) starts C1 at 5 V once and never reconnects the supply. Each cycle starts at the previous final voltage, allowing another 10 ms of C1 leakage while J3 resets C2. The solver treats the tiny residual on C2 after ten time constants as dissipated. It stops when the net gain from reclaim, after leakage, is zero or negative.

| Delay before reclaim | Last consecutive pulse above 50% | First pulse with nonpositive net return |
| --- | ---: | ---: |
| 50 µs | 12 | 19 |
| 250 ms | 9 | 16 |
| 1 s | 1 | 12 |
| 2 s | None | 8 |

![Reclaim on pulse 5 of the finite train](Return5.png)

Each event contains the full solution from its actual starting voltage. D2 can stay off throughout the last reclaim interval. The scope displays zero reclaim current and disables the peak shortcut in that case.

For the 50 µs hold, C1 retains only 3.71 µJ of its initial 100 µJ at pulse 19. Adding the recovered amounts across repeated shots would count some of the same energy multiple times. The independent balance is remaining C1 energy plus accumulated losses, which equals the initial 100 µJ throughout the run.

## Verification and bench readings

For the active design use the [Rev B procedure](../hardware/return5b/README.md#accounting-and-verification). The following checks apply only to the historical comparison, which assumes C2 starts and finishes empty.

~~~sh
python3 -B tools/return5.py
python3 -B tools/return5_sequence.py
ngspice -b circuits/Return5.cir
python3 -B -m unittest discover -s tests -p test_return5.py -v
~~~

To assess a measured cycle, prepare a CSV of differential capacitance with columns `voltage_v,differential_uf` from 0 V through the highest reading plus uncertainty. The tool integrates $V C_{diff}(V)$ with piecewise-linear interpolation. Use the three settled TP1 readings just before send, at end of send before the hold, and after reclaim and reset. Verify C2 starts and ends empty and J1 stays disconnected. Use a consistent timebase. Include measured or upper-bound external losses, excluding the replacement of the tank deficit itself, which is already counted.

These example readings come from the model. Replace them with measurements and set both uncertainty and external losses for the test setup.

~~~sh
python3 tools/return5_measure.py calibration.csv --start-v 5 --trough-v 4.01777 --final-v 4.75232 --error-v 0.01 --extra-loss-uj 0
~~~

The reported margin uses the lower final voltage bound and upper start and end-of-send bounds. It does not bound calibration error, hysteresis, unmeasured external work or transient sampling artifacts. Repeat with the relevant capacitance limits before drawing a hardware conclusion.
