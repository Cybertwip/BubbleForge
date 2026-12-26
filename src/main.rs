#![cfg_attr(all(windows, not(test)), windows_subsystem = "windows")]

use anyhow::{Context, Result, bail, ensure};
use bubbleforge::{
    recovery::Study,
    sim::{DEFAULT_BUS_W, Sim},
    wiring::Wiring,
};
use std::{env, fs};

const HELP: &str = "Bubble Forge SIM
  bubbleforge [--board]                            Open the Bubble Forge Rev B model
  bubbleforge --array                              Open the 224-cell array
  bubbleforge --run SECONDS [--board | --loop 0..2 | --case 0..10 | --train 0..3] [--json FILE]
                                                   Run Bubble Forge from precharge
  bubbleforge --run SECONDS --array [--rate 8|256] [--load 72|24|4] [--optimize|--baseline] [--json FILE]
                                                   Run the array from cold start
  bubbleforge --expansion FILE                     Export plasma growth studies
  bubbleforge --bubbleforge FILE                   Export the Rev B component simulation
  bubbleforge --comparisons FILE                   Export isolated 5 V transfer trials
  bubbleforge --check                              Check embedded studies and wiring

Bubble Forge defaults to --board. Rev B includes the initially charged C1 and
floating control supply. It stops at the last full pulse above control cutoff.
--loop 0 selects the ideal lossless limit. Loops 1 and 2 model 50 mΩ and 550 mΩ
synchronous paths with leakage. No mode recharges from an external supply.
Finite single cases 0–4 select component conditions and 5–10 select hold delays.
Train indices 0–3 select holds of 50 µs, 250 ms, 1 s and 2 s.
Array controls also select --array. The array defaults to Low loss, 8 Hz and 24 W.
Without --json, the batch report is printed to stdout.";

fn check() -> Result<()> {
    let study = Study::default();
    study.verify()?;
    println!(
        "Bubble Forge checked. {} Rev B pulses, {} continuous loops, {} single cases and {} pulses across {} finite trains.",
        study.shot_count(),
        study.loop_count(),
        study.case_count(false),
        study.train_event_count(),
        study.case_count(true)
    );
    let (parts, nets, pins, tiles) = Wiring::load()?.counts();
    let (ep, en, ei, et) = Wiring::load_expansion()?.counts();
    println!("Expansion 96 checked. {ep} components, {en} nets, {ei} pins, {et} tiles.");
    let sim = Sim::new()?;
    let count = sim.profiles().len();
    sim.verify()?;
    println!(
        "{count} profiles verified against Python. {parts} components, {nets} nets, {pins} pins, {tiles} tiles."
    );
    Ok(())
}

fn main() -> Result<()> {
    let mut args = env::args().skip(1).peekable();
    if args.len() == 0
        || (args.len() == 1
            && args
                .peek()
                .is_some_and(|s| matches!(s.as_str(), "--array" | "--board")))
    {
        #[cfg(feature = "desktop")]
        return if args.peek().is_some_and(|s| s == "--array") {
            bubbleforge::ui::run_array()
        } else {
            bubbleforge::ui::run()
        };
        #[cfg(not(feature = "desktop"))]
        bail!("{HELP}");
    }
    let mut run = None;
    let mut study_case = None;
    let mut array = false;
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
            "--expansion" | "--comparisons" | "--bubbleforge" => {
                let path = next()?;
                ensure!(env::args().len() == 3, "Use {arg} FILE alone");
                let data: &[u8] = match arg.as_str() {
                    "--comparisons" => include_bytes!("../assets/comparisons.json"),
                    "--bubbleforge" => include_bytes!("../assets/bubbleforge.json"),
                    _ => include_bytes!("../assets/expansion.json"),
                };
                fs::write(path, data)?;
                return Ok(());
            }
            "--check" => {
                ensure!(env::args().len() == 2, "Use --check alone");
                return check();
            }
            "-h" | "--help" => {
                println!("{HELP}");
                return Ok(());
            }
            "--board" | "--case" | "--train" | "--loop" => {
                ensure!(
                    study_case.is_none(),
                    "Select one --board, --loop, --case or --train"
                );
                let index = if arg == "--board" {
                    0
                } else {
                    next()?.parse::<usize>()?
                };
                study_case = Some((arg, index));
            }
            "--array" => array = true,
            "--load" => {
                array = true;
                load = next()?.parse()?;
            }
            "--rate" => {
                array = true;
                rate = next()?.parse()?;
            }
            "--optimize" => {
                array = true;
                optimize = true;
            }
            "--baseline" => {
                array = true;
                baseline = true;
            }
            "--json" => json_file = Some(next()?),
            "--run" => run = Some(next()?.parse::<f64>()?),
            _ => bail!("Unknown option {arg}\n{HELP}"),
        }
    }
    let seconds = run.context("Supply --run SECONDS for a batch simulation")?;
    ensure!(
        (0.0..=f64::MAX / 100.).contains(&seconds),
        "Invalid duration"
    );
    let report = if array {
        ensure!(
            study_case.is_none(),
            "Circuit options conflict with array controls"
        );
        ensure!(
            matches!(rate, 8 | 256),
            "Supported rates are 8 and 256 Hz per cell"
        );
        ensure!(
            !(baseline && optimize),
            "Select either --baseline or --optimize"
        );
        let mut sim = Sim::new()?;
        sim.set_rate(rate);
        sim.set_load(load)?;
        if baseline {
            sim.baseline();
        } else if optimize {
            sim.optimize();
        }
        sim.advance(seconds);
        sim.json()
    } else {
        let mut study = Study::default();
        if let Some((mode, index)) = study_case {
            match mode.as_str() {
                "--board" => study.select_board(),
                "--loop" => study.select_loop(index)?,
                _ => study.select(mode == "--train", index)?,
            }
        }
        ensure!(
            !study.is_loop() || seconds / study.duration_s() < usize::MAX as f64,
            "Duration exceeds the pulse counter range"
        );
        study.advance(seconds);
        study.json()
    };
    if let Some(file) = json_file {
        fs::write(file, report)?;
    } else {
        println!("{report}");
    }
    Ok(())
}
