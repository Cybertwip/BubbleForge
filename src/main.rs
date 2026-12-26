#![cfg_attr(all(windows, not(test)), windows_subsystem = "windows")]

use anyhow::{Context, Result, bail, ensure};
use bubbleforge::{
    sim::{DEFAULT_BUS_W, Sim},
    wiring::Wiring,
};
use std::{env, fs};

const HELP: &str = "Bubble Forge SIM
  bubbleforge                                      Open the desktop simulator
  bubbleforge --expansion FILE                      Export all plasma growth studies as JSON
  bubbleforge --return5 FILE                        Export isolated 5 V return trials as JSON
  bubbleforge --check                              Check all embedded profiles and wiring
  bubbleforge --run SECONDS [--rate 8|256] [--load 72|24|4] [--optimize|--baseline] [--json FILE]
                                                   Simulate an interval starting cold
The default is Low loss at 8 Hz and 24 W total bus power. --optimize selects high return. --baseline uses the original 1.65 µJ setting.
Without --json, the batch report is printed to stdout.";

fn main() -> Result<()> {
    let mut args = env::args().skip(1).peekable();
    if args.peek().is_none() {
        #[cfg(feature = "desktop")]
        return bubbleforge::ui::run();
        #[cfg(not(feature = "desktop"))]
        bail!("{HELP}");
    }
    let mut run = None;
    let mut rate = 8u32;
    let mut load = DEFAULT_BUS_W;
    let mut optimize = false;
    let mut baseline = false;
    let mut json_file = None;
    while let Some(arg) = args.next() {
        let mut next = || {
            args.next()
                .with_context(|| format!("Missing value for {arg}"))
        };
        match arg.as_str() {
            "--expansion" | "--return5" => {
                let path = next()?;
                ensure!(
                    run.is_none() && args.peek().is_none() && env::args().len() == 3,
                    "Use {arg} FILE alone"
                );
                let data: &[u8] = if arg == "--return5" {
                    include_bytes!("../assets/return5.json")
                } else {
                    include_bytes!("../assets/expansion.json")
                };
                fs::write(path, data)?;
                return Ok(());
            }
            "--check" => {
                let wiring = Wiring::load()?;
                let (parts, nets, pins, tiles) = wiring.counts();
                let (ep, en, ei, et) = Wiring::load_expansion()?.counts();
                println!(
                    "Expansion 96 checked. {ep} components, {en} nets, {ei} pins, {et} tiles."
                );
                let sim = Sim::new()?;
                let count = sim.profiles().len();
                sim.verify()?;
                println!(
                    "{count} profiles verified against Python. {parts} components, {nets} nets, {pins} pins, {tiles} tiles."
                );
                return Ok(());
            }
            "-h" | "--help" => {
                println!("{HELP}");
                return Ok(());
            }
            "--load" => load = next()?.parse()?,
            "--rate" => rate = next()?.parse()?,
            "--optimize" => optimize = true,
            "--baseline" => baseline = true,
            "--json" => json_file = Some(next()?),
            "--run" => run = Some(next()?.parse::<f64>()?),
            _ => bail!("Unknown option {arg}\n{HELP}"),
        }
    }
    ensure!(
        matches!(rate, 8 | 256),
        "Supported rates are 8 and 256 Hz per cell"
    );
    let seconds = run.context("Supply --run SECONDS for a batch simulation")?;
    ensure!(
        (0.0..=f64::MAX / 100.).contains(&seconds),
        "Invalid duration"
    );
    let mut sim = Sim::new()?;
    sim.set_rate(rate);
    sim.set_load(load)?;
    ensure!(
        !(baseline && optimize),
        "Select either --baseline or --optimize"
    );
    if baseline {
        sim.baseline();
    } else if optimize {
        sim.optimize();
    }
    sim.advance(seconds);
    if let Some(file) = json_file {
        fs::write(file, sim.json())?;
    } else {
        println!("{}", sim.json());
    }
    Ok(())
}
