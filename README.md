# Bubble Forge SIM · 0.31

A 224-cell compression and recovery simulator with a native desktop app, a local web app and one wired KiCad project. Both apps follow the same DC source through the drivers, bubble motion, two passive receivers and finite storage.

[Desktop preview](docs/Simulator.png) · [Energy balance](docs/Energy.svg) · [DC distribution](docs/Feed.svg) · [Wiring explorer](docs/Wiring.png) · [Unified schematic](docs/BubbleForge.pdf) · [Board render](docs/BubbleForge-3D.png)

## Build the simulators

Run these commands from the repository root. The desktop UI uses Rust and eframe. The browser UI uses the Python server and the files in `assets/`.

| Goal | Command | Result |
| --- | --- | --- |
| Build and open the native UI on this computer | `cargo run --release --locked` | Opens the SIM window |
| Build the native UI without launching it | `cargo build --release --locked` | `target/release/bubbleforge`, with `.exe` on Windows |
| Refresh and serve the browser UI | `python3 make_ui.py && python3 server.py` | [Open the local simulator](http://127.0.0.1:8765/) |
| Build the three desktop packages on the configured Intel Mac | `sh tools/build.sh && python3 tools/package.py` | Archives and checksums in `dist/` |

The web app requires [the Python dependencies](#start-the-web-app). Use `make_ui.py` for the current template. The similarly named `build_ui.py` updates an archived UI. Edit `src/ui/` for desktop changes, or `index_template.html`, `assets/simulator.js` and `assets/simulator.css` for web changes. Rebuilding the apps after a UI-only change can reuse the checked-in profiles.

After changing the physics or energy model, run `python3 -B tools/export_sim.py`, `python3 -B tools/energy_diagram.py` and `python3 -B tools/feed_diagram.py` before compiling the desktop binaries. See [reproduction and platform setup](#reproduce-and-check) for the cross-compiler requirements.

## Start the desktop app

Extract the package for your platform from [dist](dist/). The three desktop builds target x86-64, matching Vision. They run offline without Python, a server or KiCad.

| Package | Launch |
| --- | --- |
| [Windows](dist/BubbleForge-Windows.zip) | Open `Bubble Forge SIM.exe`. The executable is unsigned. |
| [Linux](dist/BubbleForge-Linux.tar.gz) | Run `./BubbleForge-Linux/bubbleforge` with X11 or XWayland, OpenGL and glibc 2.28 or later. |
| [Intel macOS](dist/BubbleForge-macOS.zip) | Open `Bubble Forge SIM.app`. It has an ad hoc signature and no notarization. |
| [KiCad 9](dist/BubbleForge-KiCad.zip) | Extract the whole archive and open `hardware/BubbleForge.kicad_pro`. |

![Desktop cell simulator](docs/Simulator.png)

1. Watch **Delivered now**. The bank capacitors charge before energy reaches the shared buffer. **Space** pauses or resumes. **Step** advances the ledger by 0.1 s and the event replay by 1 µs.
2. Drag across **Event scope** to inspect a sample. Turn **Trace window** to see up to 420 µs of motion. Playback speed changes how fast simulation time passes. The event rate stays fixed.
3. **Low loss** starts automatically. **High return** trades greater drive power for faster charging. The menu also offers the original 1.40 µJ thermal baseline and other screened settings. The three setting values are electrical input to the thermal branch in µJ, pulse width σ in µs and wall sheet impedance in Pa·s/m. Changing settings at the same rate preserves energy history. Changing rate starts a fresh run.
4. Inspect **Energy** for the [power and storage ledger](docs/Energy.png). **Copy JSON** copies the selected profile, its event samples, the profile history and cumulative results.
5. Open **DC feed** to trace the eight supply and return pairs. Drag **Shared resistance** to estimate losses at another resistance. This separate calculation leaves the running ledger unchanged. Select **Probe FAN1** or **Probe HUB1** to inspect the actual pins.
6. Select a cell and **Probe pins**. In **Wiring**, search for `CELL224`, `=M_WALL224` or `T32256` to trace the last chamber, its wall connection or its last shell tile.

## Start the web app

With Python 3.10+ in the checkout, run

```sh
python3 -m pip install -r requirements-circuits.txt
python3 server.py
```

Open [8 Hz](http://127.0.0.1:8765/), [256 Hz](http://127.0.0.1:8765/?rate=256) or the [wiring explorer](http://127.0.0.1:8765/wiring). Each simulator tab owns its own timeline. Select a module and open **Pins** to follow its actual net. **Export JSON** saves the energy audit. The web app solves the selected event on demand. The export script runs both full sweeps and checks the selected presets. [Try the previous 8 Hz drive with the new feeder](http://127.0.0.1:8765/?baseline=1) in a separate tab.

## Recovery results

**At 361.65 s the revised 8 Hz model loses 1.13056 J, down 31.2% from 1.64370 J.** Both runs start cold at 50% battery and drive all 224 cells at 1,792 events per second in total. The 42.72 V source still supplies a 72 W bus. No independent energy source is added.

| 8 Hz cold run | Feed and monitor | Array deficit | Useful recovery | Total deficit |
| --- | ---: | ---: | ---: | ---: |
| Previous 1 mΩ feed and 630 nJ pulse | 1.20819 J | 0.43550 J | 28.580 mJ | 1.64370 J |
| Revised feed, same 630 nJ pulse | 0.70792 J | 0.43550 J | 28.580 mJ | 1.14342 J |
| Revised feed and 612 nJ pulse | 0.70792 J | 0.42264 J | 28.609 mJ | **1.13056 J** |

The revised feed accounts for 0.50027 J of the reduction. The smaller pulse saves another 0.01286 J. The difference in recovered energy is tiny compared with the uncertainty of the receiver assumptions. The model leaves more energy for the main load. The [matched-run test](tests/test_distribution.py) compares all three cases. The older 640.81 s run with the 1.65 µJ setting and original feed lost 4.13086 J. At that duration today's default loses 2.00245 J and recovers 51.485 mJ.

| Mode and diagram | Event input | Contraction | Bank startup | Pulse + controls | Useful return | Total steady deficit |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [8 Hz · Low loss](docs/Energy.svg) | 0.612 µJ | 20.92% | 12.574 s | 1.248 mW | 81.95 µW | **3.123 mW** |
| [8 Hz · High return](docs/EnergyHigh.svg) | 1.65 µJ | 25.01% | 4.984 s | 3.294 mW | 222.41 µW | 5.029 mW |
| [256 Hz · Low loss](docs/Energy256.svg) | 0.36 µJ | 14.22% | 0.934 s | 22.750 mW | 1.220 mW | **23.487 mW** |
| [256 Hz · High return](docs/Energy256High.svg) | 1.65 µJ | 25.01% | 0.156 s | 104.121 mW | 7.405 mW | 98.673 mW |

The deficit is DC input minus direct load minus useful recovery. Input is 72.001957 W in every mode. At 8 Hz in Low loss the main load receives 71.998752 W. Even perfect return of every pulse would leave 2.109 mW of feed, control and driver losses at that setting. Running longer accumulates those losses. A closed loop cannot return more energy than it receives, by [conservation of energy](https://www.nasa.gov/aeronautics/aeronautics-stem/bga/first-law-conservation-of-energy/).

The 8 Hz profiles meet the earlier 0.01% maximum loss target. Only 256 Hz High return meets the separate goal of returning 0.01% of terminal power through the receiver path. See the [sweeps and checkpoints](research/array_v031.json) and [historical README](README_v030.md).

### What changed in the DC feed

The [feeder diagram](docs/Feed.svg) follows J1, one common fuse, MON1 and the external harness from FAN1 to HUB1. The [conductor schedule](hardware/feeders.csv) gives both endpoints of each of the 16 bars. The [desktop study](docs/Feed.png) and the expandable web panel vary shared resistance from 0.5 to 10 mΩ without changing the live simulation.

- **Copper** uses 100 mm long bars of 8 mm² cross section. At 60 °C the model uses 1.7241 × 10⁻⁸ Ω·m at 20 °C and a 0.00393 per °C temperature coefficient from the [NBS copper wire tables](https://nvlpubs.nist.gov/nistpubs/Legacy/circ/nbscircular31e2.pdf#page=52). Eight equal supply paths and eight equal return paths give 62.35 µΩ in total and 0.17711 mW of loss. Equal current sharing is an assumption.
- **Shared resistance** of 0.5 mΩ for the fuse, contacts and junctions costs 1.42035 mW. The [DC solver](electronics/distribution.py) accounts for current drawn by the monitor ahead of the parallel sections. Only the copper resistance is divided by eight. The shared allowance is an aggressive, unmeasured design target. At **1 mΩ shared**, total low-loss deficit rises to **4.544 mW**. At 10 mΩ it reaches 30.131 mW. A four-terminal resistance measurement of the complete path, including protection and contacts at temperature, is the key missing input.
- **Monitoring** uses the adjustable 0.8 V [TI TPS37 data sheet, §7.5](https://www.ti.com/lit/ds/symlink/tps37.pdf#page=7) as a screening reference. The 9.9749 MΩ assumed divider, 2.6 µA supply current allowance, two 100 nA input allowances and output leakage give an estimated 305.6 µW. The simulation debits 310 µW plus a separate 50 µW assumed clamp leakage. The monitor is a voltage detector. A switch, fault handling, divider accuracy, transient response and fault-state consumption are unqualified.

### What the simulation counts

- **Source**. The calculation starts at an assumed compatible 42.72 V DC input. It debits the shared and parallel path losses, a 0.36 mW monitoring and leakage budget, seven control rails, a 10 µW power path and a 10% driver overhead. Generation and upstream regulation are outside this boundary.
- **Low loss** uses a smaller equilibrium gas volume and a 0.8 µs pulse width. The 8 Hz preset uses a 53 µm radius and 610 nJ thermal injection. The 256 Hz preset uses 52 µm and 340 nJ. Preparation and the cosine train each receive 1 nJ at 8 Hz and 10 nJ at 256 Hz. The search ranks 18 candidates at each rate by total loss, with a chosen 10% margin above the 15 µW startup threshold. Four pass at 8 Hz and seven at 256 Hz. This is a finite design study. A change in equilibrium radius assumes the next independent event can start at that gas fill. No dynamic resizing hardware is modeled.
- **High return** uses a 74 µm radius and 1.65 µJ per event. The best split funds preparation and compression with 0.05 µJ, a finite-bandwidth cosine train with 0.05 µJ and a thermal injection proxy with 1.55 µJ. Both studies solve radial motion under load, requiring at least 14% contraction and a maximum radius of 1.75 times equilibrium. Confinement, thermalization and pressure conversion are hypotheses. Plasma ignition and shocks are unresolved.
- **Recovery**. The wall impedance opposes wall motion. The receiver shell samples outgoing sound. Each tile gets a fraction of the same field. Only the two rectified streams enter a bank. The event audit lists the uncollected field, heat, damping, final internal state and signed numerical residual separately.
- **Startup**. Each bank must pass both the voltage and post-resistance power screens. The model uses 0.7 V and 15 µW with a 5% startup efficiency estimate, informed by the [TI BQ25570 data sheet, sections 6.5 and 8.1.1](https://www.ti.com/lit/ds/symlink/bq25570.pdf). It reserves the input cost for 4.7 µF each at the assumed 1 V input and 2.1 V storage rail. Average power and an assumed clamped source voltage cannot establish hardware startup.
- **Storage**. The shared 10 µF capacitor is integrated analytically up to 2.1 V. Both resistive paths dissipate power. At regulation, the model assumes 85% conversion to the 20 mAh, 3.7 V equivalent battery, then to a 10 mW maximum auxiliary demand. Initial charge receives zero credit. Cumulative recovery includes the shared capacitor's stored energy, the battery increase and accepted auxiliary delivery.

## Wiring and physical limits

The [single sheet](hardware/BubbleForge.kicad_sch) and [routed carrier](hardware/BubbleForge.kicad_pcb) contain **1,211 functional components, 2,097 nets and 5,671 pins**. All seven 32-cell banks share J1 and the protected bus. The [pin map](hardware/connections.csv), [grouped BOM](hardware/BOM.csv), [placements](hardware/parts.csv) and [32,256 tile connections](hardware/tiles.csv) describe this installation. Each RX is a 144-channel module. Its internal tiles share the shell terminals. The old buck-converter studies and `circuits/BOM.csv` are historical.

The 448 mechanical paths appear on User.1 and in the 3D overlay. The corresponding isolated copper traces let KiCad check the endpoints. They carry no mechanical energy. Open the board in PCB Editor and choose **View → 3D Viewer**.

**This is a connectivity demonstrator. Do not fabricate or energize it as a qualified power design.** Symbols describe custom interfaces, including the supervisory and charger functions. The simulated 0.56235 mΩ path requires external distribution. The board traces demonstrate connectivity only. For scale, the 20 mm J1 to F1 demonstration trace alone is about 35 mΩ using 0.28 mm width, 35 µm copper and [standard annealed copper resistivity at 20 °C](https://nvlpubs.nist.gov/nistpubs/Legacy/circ/nbscircular31e2.pdf#page=13). No thermal, transient, isolation, power integrity or transducer performance is verified by the layout.

## Reproduce and check

The Python solver integrates each candidate event and the bank power budgets. The fixed-energy sweep accepts eight of 18 candidates at each rate. The Rust app embeds these trajectories plus the best low-loss case for each rate and computes its own time-dependent startup and storage ledger. Its self-test compares the two implementations at 0.05, 1, 10, 3,600 and 4,000,000 simulated seconds for every profile and validates the embedded pin and tile maps.

```sh
python3 -B tools/export_sim.py
python3 -B tools/energy_diagram.py
python3 -B tools/feed_diagram.py
python3 -B -m unittest discover -s tests -v
cargo test --release --locked
cargo clippy --release --locked --all-targets -- -D warnings
cargo run --release --locked -- --check
cargo run --release --locked -- --run 361.65 --json low.json
cargo run --release --locked -- --run 640.81 --baseline --json baseline.json
cargo run --release --locked -- --run 3600 --rate 256 --optimize --json result.json
```

Use `--no-default-features` before the Cargo argument separator for CLI-only builds. To edit the generated hardware, change `tools/forge_sheet.py`, `tools/build_hardware.py` or `tools/forge_models.py`. Running `python3 tools/build_hardware.py` replaces the generated design. Preserve any manual KiCad changes first.

Run `python3 tools/check_hardware.py` with KiCad 9. Set `KICAD_CLI` if needed. The checker compares exported nets to the manifest, removes all net labels in a temporary copy and checks continuity again. It checks ERC, DRC, schematic parity, 3D model assignments and mechanical guides, then exports the PDF. Use `sh tools/render_hardware.sh` to update the board render.

To reproduce the three desktop archives and KiCad bundle on an Intel Mac, install a current Rust toolchain, the GNU Linux and MinGW cross-linkers, and MinGW windres. Rebuild after changing embedded data.

```sh
rustup target add x86_64-unknown-linux-gnu x86_64-pc-windows-gnu
mkdir -p build
BUBBLEFORGE_PREVIEWS=build cargo test --release --locked --target x86_64-apple-darwin
cp build/Simulator.png build/Energy.png build/Feed.png build/Wiring.png docs/
sh tools/build.sh
python3 tools/package.py
(cd dist && shasum -a 256 -c SHA256SUMS)
```
