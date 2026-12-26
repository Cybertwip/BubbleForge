# Bubble Forge SIM · 0.38.1

The desktop app, web dashboard and CLI open on **Bubble Forge Rev B**, the only active PCB. The [component model](hardware/README.md) uses the board's pin map and BOM. It starts with 100 µJ in C1 and 15 µJ in a floating controller reservoir. Both charging connections are open throughout the run.

The first pulse returns **37.511 µJ of 38.941 µJ sent from C1**. That is **96.33%** transfer recovery. The whole circuit loses 1.580 µJ during this pulse. Under the nominal assumptions, the last complete cycle before the controller cutoff is pulse 79 at 9.2272 ms. The 93.697 µJ still stored at that point includes energy in the load and control capacitors. Physical measurements are pending.

[Web preview](docs/DashboardWeb.png) · [Desktop preview](docs/Dashboard.png) · [Wiring](docs/BubbleForgeWiring.png) · [Schematic](docs/BubbleForge.pdf) · [Board](docs/BubbleForge-3D.png) · [KiCad project](hardware/Bubble%20Forge.kicad_pro) · [Model comparisons](docs/BubbleForge.md)

![Rev B on the desktop simulator](docs/Simulator.png)

## Build the simulators

From the repository root, use one of these commands.

| Goal | Command |
| --- | --- |
| Build and open the native desktop app | `cargo run --release --locked` |
| Compile the desktop executable without opening it | `cargo build --release --locked` |
| Serve the local web app | `python3 make_ui.py && python3 server.py` |
| Build the release packages on the configured Intel Mac | `sh tools/build.sh && python3 tools/package.py` |

Open [Bubble Forge](http://127.0.0.1:8765/) after starting the web server. The [reference train](http://127.0.0.1:8765/?train=0&pulse=1) and [pin map](http://127.0.0.1:8765/#wiring) have direct links. The `/bubbleforge` route opens the same dashboard.

## Run the simulation

1. **Rev B** starts automatically. **Step** pauses at the next pulse. Use the pulse slider to jump anywhere in the run. **Reset** restores both precharges and pauses.
2. Drag the scope or select a peak to inspect voltage and signed current. The top strip gives the pulse totals. The storage panel follows the cursor. Playback speed does not change physical time or the energy calculation.
3. The four intervals are send, hold, reclaim and rest. Both capacitors retain charge across cycles. The floating drive voltage falls with each switch operation. The simulator stops before the next complete cycle would cross the nominal cutoff.
4. **Wiring** always displays the Rev B assembly and its 56 pins. **Copy JSON** on desktop or **Export JSON** on the web saves the waveform, instantaneous energy and settled result. Check the balance with `remaining_j + cumulative_loss_j`. Summing energy returned over many pulses would count recirculated energy repeatedly.
5. **Theory** compares the [ideal limit](http://127.0.0.1:8765/?loop=0), [50 mΩ](http://127.0.0.1:8765/?loop=1) and [550 mΩ](http://127.0.0.1:8765/?loop=2) paths. Only the ideal calculation can keep circulating the full precharge indefinitely. **Single pulse** and **Pulse train** reproduce previous diode simulations. The superseded layouts are retired.

## Batch runs

```sh
cargo run --release --locked -- --run 0.000015 --json during-send.json
cargo run --release --locked -- --run 1 --board --json board-end.json
cargo run --release --locked -- --run 407.47 --loop 0 --json ideal.json
cargo run --release --locked -- --run 2 --loop 1 --json low-loss.json
cargo run --release --locked -- --run 1 --case 0 --json reference.json
cargo run --release --locked -- --run 1 --train 0 --json train.json
```

`--run` accepts physical seconds. The default `--board` run stops at the last full modeled cycle. `--bubbleforge FILE` exports the whole Rev B dataset. The optional `--loop 0..2` comparisons support long time jumps. `--case 0` through `--case 10` select single-pulse conditions and `--train 0` through `--train 3` select holds of 50 µs, 250 ms, 1 s and 2 s. The `cursor` fields describe the selected time and `settled_pulse` describes that complete pulse. All energies are in joules.

## Downloads

Extract the package for your platform from [dist](dist/). The three desktop builds target x86-64, matching Vision. They run offline without Python, a server or KiCad.

| Package | Launch |
| --- | --- |
| [Windows](dist/BubbleForge-Windows.zip) | Open `Bubble Forge SIM.exe`. The executable is unsigned. |
| [Linux](dist/BubbleForge-Linux.tar.gz) | Run `./BubbleForge-Linux/bubbleforge` with X11 or XWayland, OpenGL and glibc 2.28 or later. |
| [Intel macOS](dist/BubbleForge-macOS.zip) | Open `Bubble Forge SIM.app`. It has an ad hoc signature and no notarization. |
| [Web](dist/BubbleForge-Web.zip) | Run `python3 server.py` or `py server.py` in the extracted directory and open [Bubble Forge](http://127.0.0.1:8765/). Python 3.10+ suffices. |
| [KiCad 9](dist/BubbleForge-KiCad.zip) | Extract the whole archive. Open `hardware/Bubble Forge.kicad_pro` with its local symbol library. |
| [Rev B prototype review](dist/BubbleForge-Prototype.zip) | Includes the KiCad source, BOM, Gerbers, drill files, STEP, placements and reports. Read the [design limits](hardware/README.md) before considering fabrication. |

## Reproduce and check

Edit `index_template.html`, `assets/bubbleforge.js` and `assets/bubbleforge.css` for the web UI. The desktop app and CLI share [the Bubble Forge model](src/recovery.rs). Rebuild the binaries after regenerating the embedded data. The self-test checks the waveforms, losses, tank continuity and stop condition for the Rev B run, three theoretical models, 11 single cases and 55 pulses across four trains.

```sh
python3 -B tools/bubbleforge.py
python3 -B tools/comparisons.py
python3 -B tools/pulse_sequence.py
python3 -B make_ui.py
python3 -B -m unittest discover -s tests -p 'test_bubbleforge.py' -v
python3 -B -m unittest discover -s tests -p 'test_comparisons.py' -v
python3 -B -m unittest discover -s tests -p 'test_primary_ui.py' -v
cargo test --release --locked
cargo clippy --release --locked --all-targets -- -D warnings
cargo run --release --locked -- --check
```

For the independent ngspice comparison, KiCad checks and prototype exports, see [Rev B verification](hardware/README.md#accounting-and-verification).

## Array archive

The original 224-cell and 96-cell studies remain available via `--array` or [the archive route](http://127.0.0.1:8765/array) in a full checkout. Neither runs in the Bubble Forge dashboard. The legacy `--load`, `--rate`, `--baseline` and `--optimize` switches also select the archive. See [the array guide](docs/Array.md) for the plasma, acoustic, energy, distribution and wiring studies.

The Python solver integrates each candidate event and the bank power budgets. The fixed-energy sweep accepts eight of 18 candidates at each rate. The Rust app embeds these trajectories plus the best low-loss case for each rate and computes its own time-dependent startup and storage ledger. Its self-test compares the two implementations at 0.05, 1, 10, 3,600 and 4,000,000 simulated seconds for every profile and validates the embedded pin and tile maps.

```sh
python3 -B tools/export_sim.py
python3 -B tools/energy_diagram.py
python3 -B tools/feed_diagram.py
python3 -B tools/loss_study.py
python3 -B tools/field_check.py
python3 -B tools/expansion_study.py
python3 -B tools/array_maps.py --expansion96
python3 -B tools/expansion_diagram.py
python3 -B tools/comparisons.py
python3 -B tools/pulse_sequence.py
python3 -B -m unittest discover -s tests -v
cargo test --release --locked
cargo clippy --release --locked --all-targets -- -D warnings
cargo run --release --locked -- --check
cargo run --release --locked -- --expansion study.json
cargo run --release --locked -- --comparisons transfer.json
cargo run --release --locked -- --run 361.65 --load 72 --json reference.json
cargo run --release --locked -- --run 361.65 --array --json low.json
cargo run --release --locked -- --run 361.65 --load 4 --json light.json
cargo run --release --locked -- --run 640.81 --load 72 --baseline --json baseline.json
cargo run --release --locked -- --run 3600 --rate 256 --optimize --json result.json
```

Use `--no-default-features` before the Cargo argument separator for CLI-only builds. The old array studies now use data tables in [research/arrays](research/arrays). To rebuild their maps run `python3 -B tools/array_maps.py` and `python3 -B tools/array_maps.py --expansion96`. Only the [Bubble Forge generator](tools/bubbleforge_board.py) creates a KiCad project.

## Package all platforms

To include the Bubble Forge prototype archive, install KiCad 9 and its standard libraries. To reproduce the three desktop archives and KiCad bundle on an Intel Mac, install a current Rust toolchain, the GNU Linux and MinGW cross-linkers, and MinGW windres. Rebuild after changing embedded data.

```sh
rustup target add x86_64-unknown-linux-gnu x86_64-pc-windows-gnu
mkdir -p build
BUBBLEFORGE_PREVIEWS=build cargo test --release --locked --target x86_64-apple-darwin
cp build/Screenshot.png docs/Dashboard.png
cp build/LowLoss.png docs/LowLoss.png
cp build/Diode.png docs/Diode.png
cp build/PulseTrain.png build/BubbleForgeWiring.png build/Expansion96.png build/Wiring96.png build/Simulator.png build/Expansion.png build/ExpansionCapillary.png build/Field.png build/Energy.png build/Feed.png build/Wiring.png docs/
sh tools/build.sh
python3 tools/package.py
(cd dist && shasum -a 256 -c SHA256SUMS)
```
