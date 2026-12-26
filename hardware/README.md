# Bubble Forge Rev B

[KiCad 9 project](Bubble%20Forge.kicad_pro) · [Schematic](../docs/BubbleForge.pdf) · [Board view](../docs/BubbleForge-3D.png) · [Wiring](../docs/BubbleForgeWiring.png) · [56 pins](connections.csv) · [BOM](BOM.csv)

Rev B is the sole PCB for the Bubble Forge simulator. This is an **unbuilt 5 V resonant charge-transfer prototype** for engineering review. It has no transducer, external load, plasma source or energy input during a run. The two-layer 66 × 55 mm design uses 27 components and 11 nets. The KiCad project needs the adjacent symbol library and `sym-lib-table`.

![Bubble Forge Rev B assembly](../docs/BubbleForge-3D.png)

## Power path

C1 and C2 share GND. Q1 and Q2 have common sources on FRET and common gates on GATE. The opposed body diodes interrupt the path when the gates are low. With both channels conducting, current travels from TANK through L1, SW, Q1, FRET and Q2 to LOAD or in the reverse direction. D1 sits across L1 to limit voltage during turn-off. R1 and R2 bleed the load and tank continuously. C2 keeps its residual charge between transfers.

| Interface | Connections | Role |
| --- | --- | --- |
| J1 | 1 TANK, 2 GND | Tank precharge, absent during simulation |
| J2 | 1 VCTRL, 2 FRET | Independent floating control precharge, absent during simulation |
| J3 | 1 OE, 2 FRET | Inhibit while closed. R8 pulls OE high after release if U2 allows it. |
| TP1, TP2, TP3 | TANK, LOAD, GND | Tank and load measurements |
| TP4, TP5 | FRET, GATE | Gate-to-source measurement |

**Keep FRET separate from GND.** FRET follows the common sources of Q1 and Q2 and moves with the signal. Bonding the two returns, including through grounded probe leads, changes the circuit. The drive supply must float with FRET. This arrangement provides no certified isolation barrier. The 5 V precharge does not bound internal voltages. The model predicts about 8.74 V on C2 and 0.464 A peak in L1. Verify common-mode range, startup, turn-off, probing, transients and all part ratings before hardware testing.

## Simulation boundary

Time zero is the first enabled clock edge after startup, with both precharge connections open, C1 at 5 V, C2 at 0 V, L1 at zero current and C3–C5 at 5 V relative to FRET. The initial **115 µJ** includes 100 µJ in C1 and 15 µJ in control storage. Charging and fixture losses before this instant are excluded. The simulator credits no further input.

A physical test would require coordinated isolated fixture contacts to disconnect both chargers and promptly release inhibit after power-up reset. A manual delay can consume the controller charge before the first edge. R8 alone would drain the modeled 1.2 µF from 5 V to 2.93 V in about 64 ms with J3 closed. U1 shortens this interval. The simulation assumes the stated initial voltages at the edge. A fixture is outside this PCB and its energy must be measured separately in a system test.

| Quantity | First cycle | After 79 complete cycles |
| --- | ---: | ---: |
| Elapsed time | 116.8 µs | 9.2272 ms |
| Control voltage | 4.968 V | 2.936 V |
| C1 energy | 98.570 µJ | 78.758 µJ |
| C2 energy | 0.041 µJ | 9.767 µJ |
| Control energy | 14.809 µJ | 5.172 µJ |
| Total stored | 113.420 µJ | 93.697 µJ |
| Total loss to date | 1.580 µJ | 21.303 µJ |

The next complete cycle would bring VCTRL to about 2.915 V, below the 2.93 V nominal trip point. Playback stops at the last complete modeled cycle. **U2 acts asynchronously.** In hardware it may interrupt a transfer. The model omits that partial cycle, subsequent discharge, and behavior below the operating range. Remaining energy is a snapshot. It cannot keep the timer running indefinitely.

## Model and parts

The [solver](../tools/bubbleforge.py) checks the pin map and parts against the supported circuit and reads passive values from the BOM. The [waveform file](../assets/bubbleforge.json) is shared by web, native and CLI playback. With current positive toward C2, the conducting state follows

$$
C_1 \dot V_1=-i-V_1/R_2, \qquad C_2 \dot V_2=i-V_2/R_1, \qquad L\dot i=V_1-V_2-Ri.
$$

RK4 integrates these equations, path heating and bleed loss with steps up to 100 ns. In the off state each capacitor decays through its own bleeder. A short constant-voltage clamp interval absorbs the residual magnetic energy. A lumped 50 pF commutation capacitance transfers charge proportional to the voltage difference. Cursor interpolation conserves interpolated charge and energy between stored samples.

| Element | Basis and approximation |
| --- | --- |
| C1, C2 | [KEMET C1210C106K3RACTU](https://search.kemet.com/component-documentation/download/specsheet/C1210C106K3RACTU) has 10 µF nameplate capacitance. The solver assumes 8 µF effective under bias. C2 is 1 µF film. Combined ESR is assumed 50 mΩ. |
| L1 and routing | [Bourns SRP2313AA-101M](https://www.bourns.com/docs/product-datasheets/srp2313aa.pdf) specifies 100 µH ±20% and 40 mΩ maximum DC resistance at 25 °C. Added AC loss of 40 mΩ and traces of 30 mΩ are estimates. |
| Q1 and Q2 | [AO3400A](https://www.aosmd.com/sites/default/files/res/datasheets/AO3400A.pdf) resistance is interpolated between 48 mΩ at 2.5 V and 32 mΩ at 4.5 V per device and held at 32 mΩ above 4.5 V. The model uses 6 nC typical gate charge per device at 4.5 V, scaled linearly. R6 and estimated 30 Ω output impedance give 0.8 µs gate RC. An assumed 1.8 V switching point approximates the conduction delay at both edges. |
| D1 | [Littelfuse SMAJ8.0CA](https://www.littelfuse.com/~/media/electronics/datasheets/tvs_diodes/littelfuse_tvs_diode_smaj_datasheet.pdf.pdf#page=2) is a bidirectional TVS. The solver approximates turn-off at 9.3 V across L1. Actual clamp voltage, junction capacitance, ringing and leakage need characterization. |
| U1 | [LTC6990](https://www.analog.com/media/en/technical-documentation/data-sheets/ltc6990.pdf), Table 1 and pp. 12, 20. R3 and R4 select DIVCODE 3 and divide by 8. R5 of 365 kΩ sets 17.123 kHz with a nominal high time of 29.20 µs. The supply model uses the typical current equation, dynamic gate charge, R7, and divider current. |
| U2 | [TLV803EB29DBZR](https://www.ti.com/product/TLV803E/part-details/TLV803EB29DBZR) monitors the local control rail. The [datasheet](https://www.ti.com/lit/ds/symlink/tlv803e.pdf) gives typical supervisor supply current and threshold options. The model uses 0.25 µA and a nominal falling threshold of 2.93 V. R8 has negligible DC current with reset released. |

The 29.20 µs command gives approximately 29.66 µs conduction at the initial voltage, close to the nominal 29.62 µs resonant half-period. Two oscillator periods make one complete send, hold, reclaim and rest cycle. This is fixed timing without current-zero feedback. The [sensitivity grid](../research/bubbleforge_corners.csv) tests L1 at 80, 100 and 120 µH and C2 at 0.9, 1 and 1.1 µF. First-cycle return ranges from **81.13% to 96.33%** with the fitted 365 kΩ setting. It also lists a slower 374 kΩ comparison. These nine combinations omit C1 bias variation, timer error, temperature and many other uncertainties.

## Accounting and verification

C1 sends 38.941 µJ through the end of hold and regains 37.511 µJ through the end of rest, a nominal **96.33%** return. The remaining C2 charge is stored energy. Total loss includes 1.380 µJ of series heating and 0.191 µJ of drive and controller use on the first cycle, plus the bleeders, commutation and clamp. Over the run the controls alone use 9.828 µJ. The independent check is the decrease in total capacitor and inductor energy. Repeated transfers circulate the same charge.

The [ngspice deck](../circuits/BubbleForge.cir) uses separate switched channels, explicit driver resistance, a gate capacitor and a pair of avalanche junctions to cross-check the first cycle. It uses the same nominal assumptions and estimates 96.33% return and 1.579 µJ loss. It has no vendor transistor or timer macromodel. Numerical agreement and clean KiCad checks leave device behavior, fit and thermal or electrical margin unverified. The two stock SOT-23 family STEP imports can issue reference warnings. Check the 3D models and land patterns against the actual purchased parts.

Run from the project root with Python 3.10+, KiCad 9 and standard libraries. The SPICE test runs when ngspice is installed.

```sh
python3 -B tools/bubbleforge_board.py --check
python3 -B tools/bubbleforge.py
python3 -B -m unittest discover -s tests -p test_bubbleforge.py -v
ngspice -b circuits/BubbleForge.cir
python3 -B tools/bubbleforge_export.py
```

Use `python3 -B tools/bubbleforge_board.py --export` to regenerate the schematic, PCB, libraries, tables, PDF and render from the generator. This overwrites generated design files. Preserve manual edits first. Regenerate the simulation data and rebuild the desktop programs after a design change.

