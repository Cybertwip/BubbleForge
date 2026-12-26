# Bubble Forge SIM · 0.35.1

A 224-cell compression and recovery simulator with a native desktop app, a local web app and three KiCad projects. Both apps follow the same DC source through the drivers, bubble motion, two passive receivers and finite storage. The web app, desktop app and batch command all start at **8 Hz per cell, 24 W total bus power, Low loss**.

[Desktop preview](docs/Simulator.png) · [Expansion and gravity](docs/Expansion.md) · [Acoustic field](docs/Field.png) · [Equations and checks](docs/Acoustics.md) · [1 mW design study](docs/LossStudy.svg) · [Energy balance](docs/Energy.svg) · [DC distribution](docs/Feed.svg) · [Wiring explorer](docs/Wiring.png) · [Unified schematic](docs/BubbleForge.pdf) · [Board render](docs/BubbleForge-3D.png)

## Compare recovery on the main dashboard

The [desktop Cell model](docs/Dashboard.png) and [web dashboard](docs/DashboardWeb.png) open with the Return 5 panel above the chamber. The center mark represents 50% of the energy sent. Above it, the selected pulse returns more than it loses. The storage panel and top-level power figures always describe the live 224-cell array.

- **Single pulse** starts with the 5 V reference case. The selector includes component variations and longer holds. Compare the amount sent, net return, loss and remaining charge in C1.
- **Pulse train** follows the same capacitor without replenishment. Pick a hold time, then play, step or drag to a pulse. At 50 µs the return falls below half on pulse 13. A negative value means leakage drained more from C1 than reclaim restored. The train includes another 10 ms of tank leakage during reset, so the first percentage differs slightly from Single pulse.
- **Expansion 96** compares the drive budget and optimistic recovery ceiling for six injection windows. The 96-cell study stays at 8 Hz per cell while the live 224-cell operating point can change.

**Details** on desktop and **Full simulator** or **Rack study** in the browser open the corresponding study with your selection. The train has its own playback controls. The main Run and Pause buttons control the live cell model.

## Which hardware meets the recovery goal?

| Project | Energy result | Design files |
| --- | --- | --- |
| Return 5 | The simulated 5 V capacitor transfer regains **25.77 µJ** and loses **9.66 µJ**. Enough energy returns to beat loss in this passive test. The tank still ends below its starting energy. | [Schematic](docs/Return5.pdf) · [3D](docs/Return5-3D.png) · [PCB and wiring](hardware/return5/README.md) · [Model and measurements](docs/Return5.md) |
| Expansion 96 | At the larger chamber design point the receivers could recover at most **39.97%** of drive energy. All six trials fall below 50%. | [Rack diagram](docs/Expansion96.svg) · [Assembly](docs/Expansion96-Assembly.png) · [Single sheet](docs/BubbleForge96.pdf) · [Design and limits](docs/Expansion96.md) |
| Reference 224 | Live model of the original chamber and the full energy ledger. At 24 W, 8 Hz, steady losses are **0.8415 mW**. | [Reference wiring](docs/Wiring.png) · [Design limits](#wiring-and-physical-limits) |

The 5 V board is a separate capacitor experiment. Both array boards are functional connectivity studies. No hardware has been physically validated. The simulations give the plasma array zero credit for the independent board.

Open **Return 5** on desktop or [in the web app](http://127.0.0.1:8765/return5). Choose a resistance, diode or capacitance case and inspect the send and reclaim traces. Under **Repeated pulses after one precharge**, watch the reference case fall below 50% on pulse 13 as its tank drains. **Expansion** compares the six larger chamber pulses. The [96-cell web wiring](http://127.0.0.1:8765/wiring?design=96#ref=CELL1) and [desktop wiring](docs/Wiring96.png) use the same KiCad pin maps.

## Build the simulators

Run these commands from the repository root. The desktop UI uses Rust and eframe. The browser UI uses the Python server and the files in `assets/`.

| Goal | Command | Result |
| --- | --- | --- |
| Build and open the native UI on this computer | `cargo run --release --locked` | Opens the SIM window |
| Build the native UI without launching it | `cargo build --release --locked` | `target/release/bubbleforge`, with `.exe` on Windows |
| Refresh and serve the browser UI | `python3 make_ui.py && python3 server.py` | [Open the local simulator](http://127.0.0.1:8765/) |
| Build the three desktop packages on the configured Intel Mac | `sh tools/build.sh && python3 tools/package.py` | Archives and checksums in `dist/` |

The web app requires [the Python dependencies](#start-the-web-app). Use `make_ui.py` for the current template. The similarly named `build_ui.py` updates an archived UI. Edit `src/ui/` for desktop changes, or `index_template.html`, `assets/simulator.js` and `assets/simulator.css` for web changes. Rebuilding the apps after a UI-only change can reuse the checked-in profiles.

After changing the physics or energy model, run `python3 -B tools/export_sim.py`, `python3 -B tools/energy_diagram.py`, `python3 -B tools/feed_diagram.py`, `python3 -B tools/loss_study.py`, `python3 -B tools/field_check.py` and `python3 -B tools/expansion_study.py` before compiling the desktop binaries. See [reproduction and platform setup](#reproduce-and-check) for the cross-compiler requirements.

## Start the desktop app

Extract the package for your platform from [dist](dist/). The three desktop builds target x86-64, matching Vision. They run offline without Python, a server or KiCad.

| Package | Launch |
| --- | --- |
| [Windows](dist/BubbleForge-Windows.zip) | Open `Bubble Forge SIM.exe`. The executable is unsigned. |
| [Linux](dist/BubbleForge-Linux.tar.gz) | Run `./BubbleForge-Linux/bubbleforge` with X11 or XWayland, OpenGL and glibc 2.28 or later. |
| [Intel macOS](dist/BubbleForge-macOS.zip) | Open `Bubble Forge SIM.app`. It has an ad hoc signature and no notarization. |
| [KiCad 9](dist/BubbleForge-KiCad.zip) | Extract the whole archive. Open `hardware/expansion96/BubbleForge96.kicad_pro`, `hardware/return5/Return5.kicad_pro` or the reference `hardware/BubbleForge.kicad_pro`. |
| [Return 5 prototype review](dist/Return5-Prototype.zip) | KiCad 9 component-level board, schematic, BOM, Gerbers, drills, positions and reports. Inspect the [test conditions](docs/Return5.md) before considering fabrication. |

![Desktop cell simulator](docs/Simulator.png)

1. Watch **Delivered now**. The shared PM1 capacitors charge before energy reaches the shared buffer. **Space** pauses or resumes. **Step** advances the ledger by 0.1 s and the event replay by 1 µs.
2. Drag across **Event scope** to inspect a sample. Turn **Trace window** to see up to 420 µs of motion. Playback speed changes how fast simulation time passes. The event rate stays fixed.
3. **Low loss** starts at 8 Hz and 24 W. Choose **72 W** for the original main load or **4 W** to test the fuse example with more margin. Reducing bus power reduces power delivered to the main load. **High return** trades greater drive power for faster charging. The menu also offers the earlier 1.40 µJ thermal setting on the new harvester. The three setting values are electrical input to the thermal branch in µJ, pulse width σ in µs and wall sheet impedance in Pa·s/m. Changing settings at the same rate preserves energy history. Changing rate or bus power starts a fresh run.
4. Select **Field** to follow a pressure pulse from 2 mm to the receiver. Click **Peak pressure** or **Peak inward flux** to pause at that sample. Drag the chart to inspect the wave.
5. Inspect **Energy** for the [power and storage ledger](docs/Energy.png). **Copy JSON** copies the selected profile, its event samples, the profile history and cumulative results.
6. Open **DC feed** to trace the eight supply and return pairs. Drag **Shared resistance** to estimate losses at another resistance. Use **Fuse study** to try 23.2 mΩ. This separate calculation leaves the running ledger unchanged. Select **Probe FAN1** or **Probe HUB1** to inspect the actual pins.
7. Select a cell and **Probe pins**. In **Wiring**, search for `CELL224`, `=M_WALL224` or `T32256` to trace the last chamber, its wall connection or its last shell tile.

## Start the web app

With Python 3.10+ in the checkout, run

```sh
python3 -m pip install -r requirements-circuits.txt
python3 server.py
```

Open [24 W](http://127.0.0.1:8765/), [72 W](http://127.0.0.1:8765/?load=72), [4 W](http://127.0.0.1:8765/?load=4), [256 Hz](http://127.0.0.1:8765/?rate=256) or the [wiring explorer](http://127.0.0.1:8765/wiring). Each simulator tab owns its own timeline. Select a module and open **Pins** to follow its actual net. **Export JSON** saves the energy audit. The web app solves the selected event on demand. The export script runs both full sweeps and checks the selected presets. [Try the previous 8 Hz drive with the new feeder](http://127.0.0.1:8765/?baseline=1) in a separate tab.

## Plasma expansion and gravity

Select **Expansion** on desktop or **Plasma expansion study** in the browser. The slider selects a solved plasma input per cell. Switch between the short and shaped pulses at 1 g and 0 g. The **Cavity energy** plot shows the work stored in the growing cavity. A speed stop displays the last resolved sample. The live ledger remains independent.

![First expansion and the capillary crossover](docs/ExpansionCapillary.png)

The 33 µm seed grows to 57.49 µm at 138 nJ. Doubling the plasma input to 276 nJ grows it to 70.12 µm. The live apparatus has a limited range, so the new study continues the first expansion in unbounded water and flags when the apparatus would interfere.

Use **Capillary scale** on desktop or **Shaped · Bo ≈ 1** on the web to inspect the radius at which gravity and surface tension become comparable. At about 2.71 mm, the predicted upward shift to first peak is only 0.36 µm. The present 2 mm source clearance is too small. Driving 224 such cells at 8 Hz would use about 42.57 W before control and feed losses. See the [larger chamber study and assumptions](docs/Expansion.md), [104 solved cases](assets/expansion.json) and [six duration comparisons](research/expansion_targets.json).

The simulator has a DC input at J1. Its receivers route some energy to storage or the auxiliary load. A feedback connection from storage to the plasma driver is absent. Each shot is charged to its source, and a larger bubble’s stored mechanical energy receives no electrical credit until a modeled receiver extracts it.

## Acoustic field

The **Field** tab and the web **Acoustic field** link show one bubble’s emitted wave. Select 2 mm, 6 mm or the shell. The time axis includes propagation delay. The web inspector can hold a reading while the ledger runs. The desktop inspector pauses the simulation. Both JSON exports include SI units and full-event energy checks.

![Desktop pressure map and pressure and flux traces](docs/Field.png)

At the default shell radius of 12.033 mm, the modeled wave takes **8.130 µs** to travel from the center. Its strongest pressure excursion is **751 Pa** at **22.64 µs**. The event radiates **5.161 nJ** and the shell model rectifies **1.864 nJ** from that budget. Reversible fluid motion can briefly send energy inward. Counting outward crossings alone would overstate recovery. See the [field derivation and limits](docs/Acoustics.md) and the [independent wave propagation check](research/field_check.json).

## Recovery results

**At 8 Hz the revised model loses 0.8415 mW at 24 W and 2.2615 mW at the original 72 W.** The bus setting changes the power available to the main load. The source voltage, 224 cells, 1,792 events per second and seven supervisors stay fixed. All figures are simulations. See the [loss diagram](docs/LossStudy.svg), [numerical study](research/loss_study.json) and [full sweeps](research/array_v032.json).

| HUB1 power | Main load | Steady loss, 0.5 mΩ shared | Steady loss, 23.2 mΩ shared | Deficit after 361.65 s, 0.5 mΩ |
| ---: | ---: | ---: | ---: | ---: |
| 72 W | 71.999683 W | 2.2615 mW | 66.8641 mW | 0.81797 J |
| 24 W | 23.999683 W | **0.8415 mW** | 8.0107 mW | 0.30444 J |
| 4 W | 3.999683 W | **0.6689 mW** | **0.8680 mW** | 0.24203 J |

The 0.5 mΩ figure is an aggressive, unmeasured allowance for the complete shared path. The second column of losses instead assumes 0.5 mΩ for contacts and hubs plus 22.7 mΩ for one fuse. The latter value is nominal cold resistance from the 3 A row of the [Littelfuse 451/453 data sheet, page 2](https://www.littelfuse.com/assetdocs/fuse-451-and-453-datasheet?assetguid=533cd5cc-956c-4243-867f-6ab5a62f6ba1#page=2). The example illustrates sensitivity. Fuse suitability, heating and fault interruption require separate qualification.

**Charging tradeoff.** At 361.65 seconds the new 72 W model loses 27.6% less energy than the previous 1.13056 J run. It recovers 4.719 mJ versus the previous 28.609 mJ. All three new bus settings return the same 13.365 µW after startup. Shared PM1 reduces the input needed to start, so the cell drivers can spend less energy per shot. A positive deficit continues to accumulate. A closed loop cannot return more energy than it receives, by [conservation of energy](https://www.nasa.gov/aeronautics/aeronautics-stem/bga/first-law-conservation-of-energy/).

### The 72 W limit

The array draws 317.35 µW and returns 13.37 µW. That leaves less than 696.01 µW for all distribution and monitoring losses combined. The installed feeder alone loses 1,957.46 µW. With its current copper geometry, a 72 W result below 1 mW would require less than about 56 µΩ in the entire common path, including the fuse. No verified assembly meeting that budget was identified.

A separate short-bar study reduces each bar from 100 mm to 50 mm and doubles the cross-section to 16 mm². With an additional assumption of 100 µΩ total common resistance, the calculation gives **0.9923 mW**, just 7.7 µW below the target. This is a conditional limit study. The shipped board, wiring schedule and live ledger retain the reference geometry and protection.

### Mode comparison at 72 W

| Mode and diagram | Event input | Contraction | PM1 startup | Pulse + controls | Useful return | Steady deficit |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [8 Hz · Low loss](docs/Energy-72W.svg) | 0.140 µJ | 15.37% | 8.986 s | 0.317 mW | 13.37 µW | 2.261 mW |
| [8 Hz · High return](docs/EnergyHigh-72W.svg) | 1.65 µJ | 25.01% | 0.712 s | 3.294 mW | 227.52 µW | 5.024 mW |
| [256 Hz · Low loss](docs/Energy256-72W.svg) | 0.36 µJ | 14.22% | 0.134 s | 22.750 mW | 1.222 mW | 23.485 mW |
| [256 Hz · High return](docs/Energy256High-72W.svg) | 1.65 µJ | 25.01% | 0.023 s | 104.121 mW | 7.290 mW | 98.788 mW |

The deficit is DC input minus direct load minus useful recovery. Lowering the bus setting reduces both source power and main load. No energy from the initial battery charge or an external harvester counts toward recovery.

### Resonant driver and impedance study

The 8 Hz low-loss pulse allocates 138 nJ to the thermal proxy and 1 nJ to each wave driver. Only residual reactive energy in the driver can be recycled. Even counting all wave and transport losses as eligible gives an upper bound of about 3.4 µW. Using 56% as a sensitivity point from a [low-frequency piezoelectric bimorph study](https://www3.ntu.edu.sg/home/d.campolo/pdf/2003_IEEE_UFFC.pdf#page=1) gives at most 1.91 µW before extra switching and idle losses. The live model credits zero additional recycling. The [study script](tools/loss_study.py) compares the possible savings with added overhead.

The wall impedance sweep models mechanical loading. An electrical matching network would require the loaded transducer impedance across the pulse spectrum, as described in this [ultrasonic transducer matching study](https://pmc.ncbi.nlm.nih.gov/articles/PMC9696025/). Compare signed supply energy through complete ring-down at equal delivered pressure before crediting a regenerative driver.

### What changed in the DC feed

The [default feeder diagram](docs/Feed.svg) follows J1, one common fuse, MON1 and the external harness from FAN1 to HUB1. The [conductor schedule](hardware/feeders.csv) gives both endpoints of each of the 16 bars. The [desktop study](docs/Feed.png) and the expandable web panel vary shared resistance from 0.5 to 30 mΩ without changing the live simulation. The following component losses use the [72 W reference](docs/Feed-72W.svg).

- **Copper** uses 100 mm long bars of 8 mm² cross section. At 60 °C the model uses 1.7241 × 10⁻⁸ Ω·m at 20 °C and a 0.00393 per °C temperature coefficient from the [NBS copper wire tables](https://nvlpubs.nist.gov/nistpubs/Legacy/circ/nbscircular31e2.pdf#page=52). Eight equal supply paths and eight equal return paths give 62.35 µΩ in total and 0.17711 mW of loss. Equal current sharing is an assumption.
- **Shared resistance** of 0.5 mΩ for the fuse, contacts and junctions costs 1.42035 mW. The [DC solver](electronics/distribution.py) accounts for current drawn by the monitor ahead of the parallel sections. Only the copper resistance is divided by eight. The shared allowance is an aggressive, unmeasured design target. At **1 mΩ shared**, total low-loss deficit rises to **3.682 mW** at 72 W. At 10 mΩ it reaches 29.270 mW. A four-terminal resistance measurement of the complete path, including protection and contacts at temperature, is the key missing input.
- **Monitoring** uses the adjustable 0.8 V [TI TPS37 data sheet, §7.5](https://www.ti.com/lit/ds/symlink/tps37.pdf#page=7) as a screening reference. The 9.9749 MΩ assumed divider, 2.6 µA supply current allowance, two 100 nA input allowances and output leakage give an estimated 305.6 µW. The simulation debits 310 µW plus a separate 50 µW assumed clamp leakage. The monitor is a voltage detector. A switch, fault handling, divider accuracy, transient response and fault-state consumption are unqualified.

### What the simulation counts

- **Source**. The calculation starts at an assumed compatible 42.72 V DC input. It debits the shared and parallel path losses, a 0.36 mW monitoring and leakage budget, seven control rails, a 10 µW power path and a 10% driver overhead. Generation and upstream regulation are outside this boundary.
- **Low loss** at 8 Hz uses a 33 µm equilibrium radius, 0.45 µs pressure width and 2,200 Pa·s/m wall impedance. The solver tests four radii and four impedances at a fixed 140 nJ per event. Six of 16 pass. The 256 Hz preset uses 52 µm, 0.8 µs, 340 nJ of thermal input and two 10 nJ acoustic inputs. Seven of 18 candidates pass. Both searches require 10% margin above the pooled startup power screen. The sub-millisecond cell trajectory assumes a fresh equilibrium gas fill for each independent event. Fill adjustment costs remain unmeasured.
- **High return** uses a 74 µm radius and 1.65 µJ per event. The best split funds preparation and compression with 0.05 µJ, a finite-bandwidth cosine train with 0.05 µJ and a thermal injection proxy with 1.55 µJ. Both studies solve radial motion under load, requiring at least 14% contraction and a maximum radius of 1.75 times equilibrium. Confinement, thermalization and pressure conversion are hypotheses. Plasma ignition and shocks are unresolved.
- **Recovery**. The wall impedance opposes wall motion. The receiver shell samples outgoing sound. Each tile gets a fraction of the same field. Only the two rectified streams enter a bank. The event audit lists the uncollected field, heat, damping, final internal state and signed numerical residual separately.
- **Startup** pools the seven isolated collector outputs through OR1 ahead of one CIN1, L1, PM1 and COUT1. The 2 Ω aggregation model is evaluated at the full pooled current. One PMIC bias and one startup reserve are charged, with all seven control rails and all event triggers still debited. The 8 Hz case provides 23.33 µW after resistance at an assumed 1 V. The 0.7 V and 15 µW startup screen and 5% startup efficiency estimate draw on the [TI BQ25570 data sheet, §§6.5, 7.4 and 8.1.1](https://www.ti.com/lit/ds/symlink/bq25570.pdf). The full input cost for both local capacitors is debited before any output reaches C1. Actual clamping, aggregation, reverse leakage and conversion efficiency require measurements.
- **Storage**. The shared 10 µF capacitor is integrated analytically up to 2.1 V. Both resistive paths dissipate power. At regulation, the model assumes 85% conversion to the 20 mAh, 3.7 V equivalent battery, then to a 10 mW maximum auxiliary demand. Initial charge receives zero credit. Cumulative recovery includes the shared capacitor's stored energy, the battery increase and accepted auxiliary delivery.

## Wiring and physical limits

This section covers the 224-cell reference. See [Expansion 96](docs/Expansion96.md) for its separate wiring, bank limits, chamber locations and timing. The [Return 5 board](hardware/return5/README.md) has its own isolated test sequence.

The [single sheet](hardware/BubbleForge.kicad_sch) and [routed carrier](hardware/BubbleForge.kicad_pcb) contain **1,187 functional components, 2,086 nets and 5,612 pins**. All seven 32-cell banks share J1 and the protected bus. The [pin map](hardware/connections.csv), [grouped BOM](hardware/BOM.csv), [placements](hardware/parts.csv) and [32,256 tile connections](hardware/tiles.csv) describe this installation. Each RX is a 144-channel module. Its internal tiles share the shell terminals. The old buck-converter studies and `circuits/BOM.csv` are historical.

The 448 mechanical paths appear on User.1 and in the 3D overlay. The corresponding isolated copper traces let KiCad check the endpoints. They carry no mechanical energy. Open the board in PCB Editor and choose **View → 3D Viewer**.

**This is a connectivity demonstrator. Do not fabricate or energize it as a qualified power design.** Symbols describe custom interfaces, including the supervisory and charger functions. The simulated 0.56235 mΩ path requires external distribution. The board traces demonstrate connectivity only. For scale, the 20 mm J1 to F1 demonstration trace alone is about 35 mΩ using 0.28 mm width, 35 µm copper and [standard annealed copper resistivity at 20 °C](https://nvlpubs.nist.gov/nistpubs/Legacy/circ/nbscircular31e2.pdf#page=13). No thermal, transient, isolation, power integrity or transducer performance is verified by the layout.

## Reproduce and check

The Python solver integrates each candidate event and the bank power budgets. The fixed-energy sweep accepts eight of 18 candidates at each rate. The Rust app embeds these trajectories plus the best low-loss case for each rate and computes its own time-dependent startup and storage ledger. Its self-test compares the two implementations at 0.05, 1, 10, 3,600 and 4,000,000 simulated seconds for every profile and validates the embedded pin and tile maps.

```sh
python3 -B tools/export_sim.py
python3 -B tools/energy_diagram.py
python3 -B tools/feed_diagram.py
python3 -B tools/loss_study.py
python3 -B tools/field_check.py
python3 -B tools/expansion_study.py
python3 -B tools/build_hardware.py --expansion96
python3 -B tools/expansion_diagram.py
python3 -B tools/return5.py
python3 -B tools/return5_sequence.py
python3 -B -m unittest discover -s tests -v
cargo test --release --locked
cargo clippy --release --locked --all-targets -- -D warnings
cargo run --release --locked -- --check
cargo run --release --locked -- --expansion study.json
cargo run --release --locked -- --return5 transfer.json
cargo run --release --locked -- --run 361.65 --load 72 --json reference.json
cargo run --release --locked -- --run 361.65 --json low.json
cargo run --release --locked -- --run 361.65 --load 4 --json light.json
cargo run --release --locked -- --run 640.81 --load 72 --baseline --json baseline.json
cargo run --release --locked -- --run 3600 --rate 256 --optimize --json result.json
```

Use `--no-default-features` before the Cargo argument separator for CLI-only builds. To edit the generated hardware, change `tools/forge_sheet.py`, `tools/build_hardware.py` or `tools/forge_models.py`. Running `python3 tools/build_hardware.py` replaces the generated design. Preserve any manual KiCad changes first.

Run `python3 tools/check_hardware.py` with KiCad 9. Set `KICAD_CLI` if needed. The checker compares exported nets to the manifest, removes all net labels in a temporary copy and checks continuity again. It checks ERC, DRC, schematic parity, 3D model assignments and mechanical guides, then exports the PDF. Use `sh tools/render_hardware.sh` to update the board render.

To include the separate Return 5 prototype archive, install KiCad 9 and its standard libraries. To reproduce the three desktop archives and KiCad bundle on an Intel Mac, install a current Rust toolchain, the GNU Linux and MinGW cross-linkers, and MinGW windres. Rebuild after changing embedded data.

```sh
rustup target add x86_64-unknown-linux-gnu x86_64-pc-windows-gnu
mkdir -p build
BUBBLEFORGE_PREVIEWS=build cargo test --release --locked --target x86_64-apple-darwin
cp build/Screenshot.png docs/Dashboard.png
cp build/Return5.png build/Expansion96.png build/Wiring96.png build/Simulator.png build/Expansion.png build/ExpansionCapillary.png build/Field.png build/Energy.png build/Feed.png build/Wiring.png docs/
sh tools/build.sh
python3 tools/package.py
(cd dist && shasum -a 256 -c SHA256SUMS)
```
