# Bubble Forge SIM · Return 5 · 0.37.0

The desktop app, web dashboard and batch runner start in **Continuous · Ideal limit**. The model starts with a single 5 V precharge storing 100 µJ. With zero resistance, no leakage and perfect switching, it sends and recovers **39.51 µJ per pulse**. It can keep circulating that energy with J1 disconnected. Any useful work taken out of this loop or energy dissipated in its components reduces the charge left for the next pulse.

Choose **Low loss** to see how a hypothetical 50 mΩ path and leakage change the result. The first pulse returns **99.11%** of the sent energy. By pulse 197 the tank holds less than half of its initial energy. The [switch model and calculations](docs/Return5.md#continuous-operation) are theoretical. The unbuilt [Rev A board](hardware/return5/README.md) uses diodes and corresponds to Single pulse and Pulse train.

[Web preview](docs/DashboardWeb.png) · [Desktop preview](docs/Dashboard.png) · [Wiring](docs/Return5Wiring.png) · [Schematic](docs/Return5.pdf) · [Board](docs/Return5-3D.png) · [KiCad project](hardware/return5/Return5.kicad_pro) · [Equations and measurements](docs/Return5.md)

![Continuous transfer on the desktop simulator](docs/Simulator.png)

## Build the simulators

From the repository root, use one of these commands.

| Goal | Command |
| --- | --- |
| Build and open the native desktop app | `cargo run --release --locked` |
| Compile the desktop executable without opening it | `cargo build --release --locked` |
| Serve the local web app | `python3 make_ui.py && python3 server.py` |
| Build the release packages on the configured Intel Mac | `sh tools/build.sh && python3 tools/package.py` |

Open [Return 5](http://127.0.0.1:8765/) after starting the web server. The [reference train](http://127.0.0.1:8765/?train=0&pulse=1) and [pin map](http://127.0.0.1:8765/#wiring) have direct links. The previous `/return5` address also works.

## Run the simulation

1. **Continuous** runs automatically. The two gauges show the share of the precharge in each capacitor. Use the model selector to switch between the [ideal limit](http://127.0.0.1:8765/), [50 mΩ](http://127.0.0.1:8765/?loop=1) and [550 mΩ](http://127.0.0.1:8765/?loop=2). The desktop tank retention chart compares their first 200 pulses. Changing models starts a fresh run. Step pauses at the next pulse. Reset returns to the first precharge and pauses.
2. **Single pulse** starts ready at 5 V. Select **Run**, **Pause**, **Step** or **Reset**. Choose among 11 component and hold-time cases. The top strip gives the selected pulse’s complete result. The storage panel follows the cursor and includes the inductor field.
3. Drag the scope or select a peak to inspect the voltages and signed current. Each phase has a separate horizontal time scale so the microsecond transfers remain visible during long holds. The clock shows physical time. The playback dial or speed menu changes the animation speed. The clock and exports stay in physical units.
4. **Pulse train** follows the same tank through successive pulses. Choose a hold time, step through the sequence or drag to a pulse. No energy is added between shots. The 50 µs case first returns less than half of the sent energy on pulse 13 and stops on pulse 19 with 3.71 µJ left. Its 10 ms reset includes C1 leakage, so the first pulse differs slightly from the single shot.
5. **Wiring** shows all 22 pins and the selector sequence. **Copy JSON** on desktop or **Export JSON** on the web saves the selected waveform, instantaneous energy and settled result. Use `remaining_j + cumulative_loss_j` to check the initial energy. Adding returns from multiple pulses would count recirculated energy repeatedly.

## Batch runs

```sh
cargo run --release --locked -- --run 0.000015 --json during-send.json
cargo run --release --locked -- --run 407.47 --json ideal.json
cargo run --release --locked -- --run 2 --loop 1 --json low-loss.json
cargo run --release --locked -- --run 1 --case 0 --json reference.json
cargo run --release --locked -- --run 1 --train 0 --json train.json
```

`--run` accepts physical seconds. The default `--loop 0` and alternatives `--loop 1` and `--loop 2` advance directly to the requested time. They store one waveform per model. The finite modes stop at completion. `--case 0` through `--case 10` select the single-pulse conditions in menu order. `--train 0` through `--train 3` select holds of 50 µs, 250 ms, 1 s and 2 s. The `cursor` fields describe the selected time. The `settled_pulse` fields describe that pulse after clearing C2. All energies are in joules.

## Downloads

Extract the package for your platform from [dist](dist/). The three desktop builds target x86-64, matching Vision. They run offline without Python, a server or KiCad.

| Package | Launch |
| --- | --- |
| [Windows](dist/BubbleForge-Windows.zip) | Open `Bubble Forge SIM.exe`. The executable is unsigned. |
| [Linux](dist/BubbleForge-Linux.tar.gz) | Run `./BubbleForge-Linux/bubbleforge` with X11 or XWayland, OpenGL and glibc 2.28 or later. |
| [Intel macOS](dist/BubbleForge-macOS.zip) | Open `Bubble Forge SIM.app`. It has an ad hoc signature and no notarization. |
| [Web](dist/BubbleForge-Web.zip) | Run `python3 server.py` or `py server.py` in the extracted directory and open [Return 5](http://127.0.0.1:8765/). Python 3.10+ suffices. |
| [KiCad 9](dist/BubbleForge-KiCad.zip) | Extract the whole archive. Open `hardware/return5/Return5.kicad_pro` for the 5 V circuit. Both array projects are archived alongside it. |
| [Return 5 prototype review](dist/Return5-Prototype.zip) | KiCad 9 component-level board, schematic, BOM, Gerbers, drills, positions and reports. Inspect the [test conditions](docs/Return5.md) before considering fabrication. |

## Reproduce and check

Edit `index_template.html`, `assets/return5.js` and `assets/return5.css` for the web UI. The desktop app and CLI share [the Return 5 model](src/return5.rs). Rebuild the binaries after regenerating the embedded data. The self-test checks the waveforms, losses, tank continuity and stop condition for three continuous models, 11 single cases and 55 pulses across four trains.

```sh
python3 -B tools/return5.py
python3 -B tools/return5_sequence.py
python3 -B make_ui.py
python3 -B -m unittest discover -s tests -p 'test_return5.py' -v
python3 -B -m unittest discover -s tests -p 'test_primary_ui.py' -v
cargo test --release --locked
cargo clippy --release --locked --all-targets -- -D warnings
cargo run --release --locked -- --check
```

For the independent ngspice comparison, KiCad checks and prototype exports, see [Return 5 verification](docs/Return5.md#verification-and-bench-readings).

## Array archive

The original 224-cell and 96-cell studies remain available via `--array` or [the archive route](http://127.0.0.1:8765/array) in a full checkout. Neither runs in the Return 5 dashboard. The legacy `--load`, `--rate`, `--baseline` and `--optimize` switches also select the archive. See [the array guide](docs/Array.md) for the plasma, acoustic, energy, distribution and wiring studies.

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
cargo run --release --locked -- --run 361.65 --array --json low.json
cargo run --release --locked -- --run 361.65 --load 4 --json light.json
cargo run --release --locked -- --run 640.81 --load 72 --baseline --json baseline.json
cargo run --release --locked -- --run 3600 --rate 256 --optimize --json result.json
```

Use `--no-default-features` before the Cargo argument separator for CLI-only builds. To edit the generated hardware, change `tools/forge_sheet.py`, `tools/build_hardware.py` or `tools/forge_models.py`. Running `python3 tools/build_hardware.py` replaces the generated design. Preserve any manual KiCad changes first.

Run `python3 tools/check_hardware.py` with KiCad 9. Set `KICAD_CLI` if needed. The checker compares exported nets to the manifest, removes all net labels in a temporary copy and checks continuity again. It checks ERC, DRC, schematic parity, 3D model assignments and mechanical guides, then exports the PDF. Use `sh tools/render_hardware.sh` to update the board render.

## Package all platforms

To include the Return 5 prototype archive, install KiCad 9 and its standard libraries. To reproduce the three desktop archives and KiCad bundle on an Intel Mac, install a current Rust toolchain, the GNU Linux and MinGW cross-linkers, and MinGW windres. Rebuild after changing embedded data.

```sh
rustup target add x86_64-unknown-linux-gnu x86_64-pc-windows-gnu
mkdir -p build
BUBBLEFORGE_PREVIEWS=build cargo test --release --locked --target x86_64-apple-darwin
cp build/Screenshot.png docs/Dashboard.png
cp build/LowLoss.png docs/Return5LowLoss.png
cp build/RevA.png docs/Return5RevA.png
cp build/Return5.png build/Return5Wiring.png build/Expansion96.png build/Wiring96.png build/Simulator.png build/Expansion.png build/ExpansionCapillary.png build/Field.png build/Energy.png build/Feed.png build/Wiring.png docs/
sh tools/build.sh
python3 tools/package.py
(cd dist && shasum -a 256 -c SHA256SUMS)
```
