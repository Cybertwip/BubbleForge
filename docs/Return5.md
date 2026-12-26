# Return 5 · passive charge recovery

[KiCad project](../hardware/return5/Return5.kicad_pro) · [Schematic](Return5.pdf) · [Board view](Return5-3D.png) · [Wiring and assembly](../hardware/return5/README.md) · [BOM](../hardware/return5/BOM.csv) · [All 22 pins](../hardware/return5/connections.csv)

**Does more of a pulse come back than is lost?** For this isolated capacitor test, the analytical model predicts yes. In the reference case, C1 starts with 100.00 µJ and sends 35.43 µJ. It regains 25.77 µJ, leaving 90.34 µJ on C1. The 9.66 µJ difference pays for resistance, the two diode drops, leakage and clearing C2. Another full-amplitude shot requires at least that much replenishment. No hardware has been tested.

![Desktop simulator for a single transfer](Simulator.png)

[Inspect the 22 pins and selector sequence](Return5Wiring.png). The live storage display adds the energy in C1, C2 and L1. Pulse totals include the loss of clearing the residual C2 charge at the endpoint.

The measurement boundary starts with C1 precharged, C2 empty, J1 disconnected and zero inductor current. It ends after reclaim with zero inductor current and the residual on C2 assigned to the reset resistor. C1's unused charge is excluded from recovery. Initial charging losses, selector drive, any control electronics and the energy required to operate instrumentation are outside this passive measurement. These costs matter for a powered product. The reference case has only **16.11 µJ** of margin between returned energy and losses before additional costs.

The board tests one way to reclaim capacitive drive energy. [Robbins, IEEE TUFFC (2005)](https://doi.org/10.1109/TUFFC.2005.1509802) describes charge recovery from a piezoelectric actuator. Here C2 is a film capacitor and C1 is a finite, isolated reservoir. The board contains no transducer, bubble or plasma. Its recovery cannot be added to the array simulator.

## Circuit and model

J2 selects D1 for send and D2 for reclaim. Each contact remains closed through the first current zero. The diodes prevent a reverse half-cycle on the selected path. J3 and R1 reset C2 after J2 opens. The detailed [connection sequence and component checks](../hardware/return5/README.md) cover both test points, the common return, contact bounce and the remaining charge on C1.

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

Run from the repository root with Python 3.10+, ngspice and KiCad 9 with standard libraries.

~~~sh
python3 -B tools/return5.py
python3 -B tools/return5_sequence.py
ngspice -b circuits/Return5.cir
python3 -B -m unittest discover -s tests -p test_return5.py -v
python3 -B tools/return5_board.py --export
python3 -B tools/return5_export.py
~~~

The export checks ERC, DRC, schematic parity, netlist pins and placements. The resulting `dist/Return5-Prototype.zip` contains Gerbers, drill data, the STEP assembly, the position list, sources and reports for review. Rebuilding the board overwrites its generated files. The stock inductor model is approximate. Check the actual dimensions, part fit, switch behavior, pulse limits and probe loading before considering fabrication.

To assess a measured cycle, prepare a CSV of differential capacitance with columns `voltage_v,differential_uf` from 0 V through the highest reading plus uncertainty. The tool integrates $V C_{diff}(V)$ with piecewise-linear interpolation. Use the three settled TP1 readings just before send, at end of send before the hold, and after reclaim and reset. Verify C2 starts and ends empty and J1 stays disconnected. Use a consistent timebase. Include measured or upper-bound external losses, excluding the replacement of the tank deficit itself, which is already counted.

These example readings come from the model. Replace them with measurements and set both uncertainty and external losses for the test setup.

~~~sh
python3 tools/return5_measure.py calibration.csv --start-v 5 --trough-v 4.01777 --final-v 4.75232 --error-v 0.01 --extra-loss-uj 0
~~~

The reported margin uses the lower final voltage bound and upper start and end-of-send bounds. It does not bound calibration error, hysteresis, unmeasured external work or transient sampling artifacts. Repeat with the relevant capacitance limits before drawing a hardware conclusion.
