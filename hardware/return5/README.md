# Return5 · Resonant charge transfer

A standalone passive circuit moves a packet of energy from C1 to C2 and then returns part of it to C1. During transfer, J1 is disconnected. The board has no controller, switch driver, regulated supply or connection to the bubble array.

[Open the schematic](../../docs/Return5.pdf) · [View the assembled board](../../docs/Return5-3D.png) · [BOM and sources](BOM.csv) · [Pin map](connections.csv)

## Optional external wiring

The board carries male headers. The removable wiring below is separate from the populated BOM. With power removed, identify the switch common and throws by continuity. Use a passive, non-shorting SPDT selector with a maintained center-off position. Check the actual contacts through their full travel before connecting the harness.

| Board contact | External connection | State during transfer |
| --- | --- | --- |
| J1.1 TANK | Removable +5 V lead | Unplugged |
| J1.2 GND | Supply return in the same removable plug | Unplugged |
| J2.1 SEND | First selector throw | Closed to common only for SEND |
| J2.2 COM | Selector common | Center position opens both throws |
| J2.3 RECLAIM | Second selector throw | Closed to common only for RECLAIM |
| J3.1 LOAD and J3.2 RESET | Removable two-pin shunt | Park off the board until reset |

The stock single-row header patterns assume 2.54 mm centers, 1 mm plated holes and 0.635 mm square posts. Pad 1 is square. Match the harness sockets to the posts and mark pin 1 on each plug because the headers are unkeyed. A [C&K 7103SYZQE](https://www.digikey.com/en/products/detail/littelfuse-c-k/7103SYZQE/1594) illustrates the panel-mount ON–OFF–ON format. It connects by leads and has no PCB footprint here. Verify break-before-make behavior, contact resistance, minimum load and pulse suitability on the chosen switch. A [Samtec SNT-100-BK-G](https://www.samtec.com/products/snt-100-bk-g) is a candidate J3 shunt. Check mechanical fit before assembly.

## What to measure

Measure TP1 (TANK) and TP2 (LOAD) relative to TP3 (GND). Capture both on the same timebase. LOAD can exceed the 5 V precharge voltage. The external selector, its actuation energy and the precharge supply are outside the passive board model.

| Step | Connection | Expected observation |
| --- | --- | --- |
| Clear | J1 and J2 open. Close J3 temporarily, then reopen it. | C2 discharges through R1. The nominal time constant is 1 ms. Verify that TP2 is near zero. |
| Charge | J2 and J3 open. Apply a current-limited 5 V supply to J1 pin 1, with return at pin 2. Disconnect J1 completely. | Record the initial tank voltage at TP1. |
| Send | Connect J2 pins 1–2 (SEND to COM). Keep the contact closed through the first current zero. | L1 and D1 transfer charge from TANK to LOAD. Record TP1 and TP2 at the end of send before the hold. |
| Hold | Open J2 completely before selecting the other path. | C2 holds charge. Leakage and measurement loading reduce it over time. |
| Reclaim | Connect J2 pins 2–3 (COM to RECLAIM). Allow current to decay to zero, then open J2. | D2 and L1 return charge to TANK. Record both voltages before clearing C2. |

Use a break-before-make selector. Never bridge all three J2 pins. Interrupting inductor current can create a voltage transient. A loose jumper or bouncing contact cannot establish reproducible microsecond switching. The [Python reference](../../tools/return5.py) assumes each diode conducts until the first current zero, approximately 29.6 µs, with a 50 µs hold. The [SPICE deck](../../circuits/Return5.cir) uses idealized timed contacts. Both are illustrative. Verify the actual waveform and current before relying on switching times. Keep leads short and document switch resistance, probe loading and contact bounce.

J3 dissipates the residual energy on C2. **C1 can remain charged after reset.** With J1, J2 and J3 open, discharge C1 through a suitable external resistor between TP1 and TP3 and verify both capacitor voltages before handling.

## Reading the energy balance

For constant capacitance, stored energy is ½CV². At 5 V the nameplate 10 µF gives 125 µJ. The reference calculation uses an assumed effective 8 µF, giving 100 µJ. Obtain the actual capacitance versus voltage and integrate V dQ for a quantitative measurement of a biased ceramic capacitor.

- Sent energy is C1's decrease from initial charge to the end of send.
- Returned energy is C1's increase from the end of send through reclaim.
- A complete cycle includes the loss in the C2 reset resistor. The final tank energy is below the starting value even when more than half of the sent packet returns.

The reference model assumes 0.55 Ω total series resistance and 0.40 V diode drop. Verify both values in the assembled circuit. Neither calculation validates contact behavior, transient ratings, parasitics or a fabricated assembly.

## Assembly and sourcing

The 64 × 38 mm two-layer layout uses 1.6 mm FR4 and 35 µm copper. The transfer tracks are 0.8 mm wide with a 1.2 mm back-layer return. The reset branch uses 0.5 mm tracks. The board uses KiCad 9 stock symbols, footprints and STEP models. The pin map omits KiCad's leading slash for root-sheet nets.

| Reference | Selection and checks |
| --- | --- |
| C1 | [KEMET C1210C106K3RACTU](https://search.kemet.com/component-documentation/download/specsheet/C1210C106K3RACTU), 10 µF, 25 V X7R, 1210. Check DC bias, tolerance and temperature. |
| C2 | [WIMA MKS2B041001C00KSSD](https://www.digikey.com/en/products/detail/taw-electronics-inc/MKS2B041001C00KSSD/16692706), 1 µF, 50 V metallized PET. The WIMA land pattern uses 5 mm pitch and a 7.2 × 3.5 mm body. Check [MKS 2 pulse limits](https://www.wima.de/en/our-product-range/metallized-capacitors/mks-2/) for the selected part. |
| L1 | [Bourns RLB0914-101KL](https://www.bourns.com/docs/product-datasheets/rlb.pdf), 100 µH, 0.28 Ω maximum winding resistance, 1.1 A typical RMS and 2.1 A typical saturation current. The stock Fastron land pattern matches the nominal 8.7 mm diameter and 5 mm pitch. The 3D shape is a proxy. Allow 13 mm body height and 9.2 mm diameter for the specified Bourns part. |
| D1, D2 | [Vishay 1N5819-E3/54](https://www.vishay.com/docs/88525/1n5817.pdf), horizontal DO-41 at 10.16 mm pitch. Both bands face pad 1, marked K. D1's cathode goes to LOAD and D2's to RECLAIM. Verify peak current, reverse leakage and temperature. |
| R1 | [Yageo RC0805FR-071KL](https://www.digikey.com/en/products/detail/yageo/RC0805FR-071KL/727444), 1 kΩ ±1%, 0805, 125 mW. |
| J1, J2, J3 | Samtec [two-pin](https://www.samtec.com/products/tsw-102-07-g-s) and [three-pin](https://www.samtec.com/products/tsw-103-07-g-s) headers at 2.54 mm pitch. Supply, mating contacts and selector are external. |
| TP1–TP3 | [Keystone 5005](https://www.keyelco.com/product.cfm/product_id/1314) compact test points. The stock 3D model uses an illustrative color. Identify each point by printed net and reference. |

See [the two simulation methods and bench calculation](../../docs/Return5.md) for delay sensitivity, external losses and the calibrated voltage check.

## Rebuild and verify

Open [Return5.kicad_pro](Return5.kicad_pro) with KiCad 9 and the standard libraries installed. To regenerate from the repository root, run `python3 tools/return5_board.py --export`. It writes the schematic, routed PCB, BOM and pin map, leaves an existing project settings file in place, and checks ERC, DRC and schematic parity before exporting the PDF and 3D view. Reports go to `build/return5/`. Regeneration overwrites direct edits to generated files.

For a custom installation, set `KICAD_CLI`, `KICAD9_FOOTPRINT_DIR`, `KICAD9_SYMBOL_DIR` and `KICAD9_3DMODEL_DIR`. The generator uses the KiCad 9 library file format. Verify land patterns, footprints and mechanical clearances against the actual parts before fabrication.
