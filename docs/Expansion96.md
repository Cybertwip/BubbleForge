# Expansion 96 · chamber and electrical design

[KiCad project](../hardware/expansion96/BubbleForge96.kicad_pro) · [Single-sheet PDF](BubbleForge96.pdf) · [Controller](BubbleForge96-3D.png) · [Assembly](Expansion96-Assembly.png) · [Wiring UI](Wiring96.png) · [Pulse studies](Expansion96.png)

**The enlarged array fits the assumed average drive budget. Its mechanical receivers cannot beat losses under the modeled assumptions.** The selected pulse reaches a first peak at 2.712 mm with a 30 mm source distance. The 96 drives need 18.244 W, leaving 5.756 W of the 24 W budget before controls, main load and additional losses. The 224-cell equivalent needs 42.57 W.

![Chamber map with paths for drive, timing, recovery and the energy ceiling](Expansion96.svg)

## What limits recovery

The [larger-chamber trials](../research/expansion_targets.json) include 10% drive overhead. The [first-expansion model](Expansion.md) deposits 55.25% of the plasma source input as heat. It also tracks cooling and viscous dissipation through the first peak. In this design those losses are inaccessible to the mechanical receivers. An optimistic upper bound for the two receivers together is

$$
E_{max}=Q_{deposited} + E_{prep} + E_{wave} - E_{cooling} - E_{viscous}.
$$

The calculation allows the entire remaining energy to reach storage with no additional loss, including the whole acoustic drive budget and any numerical residual. It counts the cavity work, wall transfer and radiation only once. The calculation assumes a cyclic return to the initial bubble state, with no net draw from the surrounding liquid or other reservoirs. It neither predicts collapse nor qualifies a transducer.

The selected event costs **23.755 mJ**. At most **9.494 mJ** remains available to these receivers. At least **14.260 mJ** is lost. Across the six shaped windows, the ceiling ranges from 21.60% to 39.97%. Even perfect receivers fall short of the 50% crossover. Additional electrical losses only reduce the achievable fraction. The [budget and all six bounds](../hardware/expansion96/power.json) carry zero added recovery in the live ledger.

## One wired controller and an external rack

![Controller and external rack at the same scale](Expansion96-Assembly.png)

- The [schematic](../hardware/expansion96/BubbleForge96.kicad_sch) and [board](../hardware/expansion96/BubbleForge96.kicad_pcb) contain 811 functional parts, 1,397 nets and 3,912 pins. Use the [BOM](../hardware/expansion96/BOM.csv), [reference list](../hardware/expansion96/parts.csv), [pin map](../hardware/expansion96/connections.csv) and [feeder schedule](../hardware/expansion96/feeders.csv) together. All external cable ends have functional pin numbers in the [768-row harness map](../hardware/expansion96/harness.csv). Returns share a net. Connector types, pin ratings and isolation remain open.
- SYNC1 defines 96 slots per 125 ms frame. The [schedule](../hardware/expansion96/schedule.csv) interleaves the banks, beginning with CELL1, CELL33, CELL65 and CELL2. Each channel is requested once per frame. LIM gates a bank, SEQ observes enable and power-good, and DRV requires local READY. A missed slot is skipped. These are interface requirements. The board contains no controller firmware.
- The 7 W average limit per bank leaves 3 W unallocated at the limits. Each CP reservoir is an ideal 220 µF study at 80% effective capacitance. Its 40 to 36 V [energy swing](https://www.maec.msu.edu/application/files/6516/4555/7412/Tech_Note_512_Capacitors.pdf#page=10) is 26.752 mJ. The ideal recharge interval at 7/32 W is 108.59 ms. The 96 fully charged nominal reservoirs represent 16.896 J paid at startup. No reservoir energy is classified as recovered. Average power and stored energy say nothing about the capability to deliver the 8.024 µs pulse.
- The [96 chamber centers](../hardware/expansion96/chambers.csv) are grouped into three 4 × 8 banks. The rack occupies 960 × 640 mm. Coordinates are in millimetres from the upper left with +X right, −Y down and +Z up. The 3D view places the rack 32 mm beyond the controller edge for inspection. This spacing is a display convention. The [receiver sites](../hardware/expansion96/receiver_sites.csv) give 13,824 positions and outward normals on the 33.033 mm shell. Match tile IDs to the [electrical and acoustic endpoints](../hardware/expansion96/tiles.csv). The [OpenSCAD cutaway](../hardware/expansion96/ExpansionPod.scad) is a visual assembly with contacting pieces. Combining everything into one printable solid can produce non-manifold geometry.
- The wall and shell paths have 192 isolated mechanical guides on User.1 and corresponding electrical continuity coupons. BR and COL collect the signals before OR1 and PM1. The array has no battery-to-drive feedback. The [separate 5 V experiment](Return5.md) returns charge to its own capacitor and has no electrical connection here.

**Do not fabricate or energize this carrier as a power or plasma system.** KiCad checks connectivity. The symbols and footprints are functional proxies. There is no qualified discharge stage, chamber pressure boundary, ignition or fill system, protection circuit, power routing, insulation design, thermal rating or full-cycle receiver validation.

## Rebuild

Keep manual changes outside generated files. Run the following from the repository root with KiCad 9 available.

~~~sh
python3 -B tools/build_hardware.py --expansion96
python3 -B tools/check_hardware.py --expansion96
python3 -B tools/expansion_diagram.py
sh tools/render_hardware.sh --expansion96
sh tools/render_hardware.sh --assembly
python3 -B -m unittest discover -s tests -p 'test_expansion_*.py' -v
~~~

Omit the flag on the build and check commands to select the reference 224-cell project. The two projects have separate local libraries. After changing the expansion physics in the source checkout, regenerate the trials with `python3 -B tools/expansion_study.py` first.
