//! Return 5 transfers from one finite precharge. Continuous synchronous loops
//! use a linear recurrence. Fixed-drop diode cases need individual solutions.
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use serde_json::json;
use std::sync::LazyLock;

/// Pulse-local time (s), C1 and C2 voltages (V), signed L1 current (A).
pub type Sample = [f64; 4];

#[derive(Clone, Deserialize, Serialize)]
pub struct Cycle {
    pub name: String,
    pub resistance_ohm: f64,
    pub diode_v: f64,
    pub tank_f: f64,
    pub load_f: f64,
    pub inductance_h: f64,
    pub hold_s: f64,
    pub leakage_ohm: Option<f64>,
    pub half_s: f64,
    pub initial_j: f64,
    pub final_j: f64,
    pub sent_j: f64,
    pub returned_j: f64,
    pub loss_j: f64,
    pub fraction: f64,
    pub peak_a: f64,
    pub tank_final_v: f64,
    pub conduction_j: f64,
    pub diode_j: f64,
    pub hold_loss_j: f64,
    pub reset_j: f64,
    pub reset_tau_s: f64,
    pub trace: Vec<Sample>,
}

#[derive(Deserialize, Serialize)]
struct Event {
    shot: usize,
    initial_v: f64,
    initial_j: f64,
    sent_j: f64,
    net_regained_j: f64,
    loss_j: f64,
    remaining_j: f64,
    recovered_more_than_lost: bool,
    fraction: f64,
    #[serde(skip_serializing)]
    cycle: Cycle,
}

#[derive(Deserialize)]
struct Sequence {
    initial_j: f64,
    hold_s: f64,
    reset_s: f64,
    final_j: f64,
    first_missed_target: Option<usize>,
    external_replenishment_j: f64,
    cumulative_losses_j: f64,
    events: Vec<Event>,
}

#[derive(Deserialize)]
struct Loop {
    name: String,
    ideal: bool,
    cycle: Cycle,
    reset_s: f64,
    /// Fraction of starting C1 energy still in C1 after the entire cycle.
    retention: f64,
    /// Net return divided by energy sent, including reset leakage.
    fraction: f64,
}

struct Library {
    loops: Vec<Loop>,
    singles: Vec<Cycle>,
    trains: Vec<Sequence>,
}

static LIBRARY: LazyLock<Library> = LazyLock::new(|| {
    #[derive(Deserialize)]
    struct Singles {
        loops: Vec<Loop>,
        cases: Vec<Cycle>,
        delay_sweep: Vec<Cycle>,
    }
    #[derive(Deserialize)]
    struct Trains {
        cases: Vec<Sequence>,
    }
    let Singles {
        loops,
        mut cases,
        delay_sweep,
    } = serde_json::from_str(include_str!("../assets/return5.json")).expect("Return 5 cases");
    for mut c in delay_sweep {
        c.name = if c.hold_s >= 1. {
            format!("Hold {:.3} s", c.hold_s)
        } else {
            format!("Hold {:.2} ms", c.hold_s * 1e3)
        };
        cases.push(c);
    }
    let trains: Trains = serde_json::from_str(include_str!("../research/return5_sequence.json"))
        .expect("Return 5 finite-reservoir pulses");
    Library {
        loops,
        singles: cases,
        trains: trains.cases,
    }
});

/// Settled result for the selected pulse, including C2 clearing. The initial
/// energy and cumulative loss refer to the entire run, not just this pulse.
#[derive(Clone, Copy, Serialize)]
pub struct Summary {
    pub sent_j: f64,
    pub returned_j: f64,
    pub loss_j: f64,
    pub fraction: f64,
    pub remaining_j: f64,
    pub initial_j: f64,
    pub cumulative_loss_j: f64,
}

impl Cycle {
    fn end_s(&self) -> f64 {
        self.half_s + self.hold_s + self.half_s
    }

    // The ideal limit omits the leakage branch entirely.
    fn leakage_factor(&self, t: f64, capacitance: f64) -> f64 {
        self.leakage_ohm
            .map_or(1., |r| (-t / (capacitance * r)).exp())
    }

    // Only export needs a full scaled copy. Interactive samples use a single
    // amplitude multiplication, keeping memory fixed as the pulse count grows.
    fn scaled(&self, amplitude: f64) -> Self {
        let mut c = self.clone();
        for joules in [
            &mut c.initial_j,
            &mut c.final_j,
            &mut c.sent_j,
            &mut c.returned_j,
            &mut c.loss_j,
            &mut c.conduction_j,
            &mut c.diode_j,
            &mut c.hold_loss_j,
            &mut c.reset_j,
        ] {
            *joules *= amplitude * amplitude;
        }
        c.peak_a *= amplitude;
        c.tank_final_v *= amplitude;
        for point in &mut c.trace {
            for value in &mut point[1..] {
                *value *= amplitude;
            }
        }
        c
    }

    // Charge exchange for one diode-selected direction until first current
    // zero. A low residual drive can leave the reclaim diode off throughout.
    fn transfer(&self, v1: f64, v2: f64, sign: f64, t: f64) -> (f64, f64, f64) {
        let drive = sign * (sign * (v1 - v2) - self.diode_v).max(0.);
        let series = self.tank_f * self.load_f / (self.tank_f + self.load_f);
        let alpha = self.resistance_ohm / (2. * self.inductance_h);
        let omega = (1. / (series * self.inductance_h) - alpha * alpha).sqrt();
        let decay = (-alpha * t).exp();
        let (s, c) = (omega * t).sin_cos();
        let q = series * drive * (1. - decay * (c + alpha / omega * s));
        let amps = if t >= self.half_s {
            0.
        } else {
            drive * decay * s / (self.inductance_h * omega)
        };
        (v1 - q / self.tank_f, v2 + q / self.load_f, amps)
    }

    /// Includes the residual C2 voltage at current zero. The accounting
    /// boundary that clears it depends on whether this is a train.
    fn until_reclaim(&self, t: f64) -> Sample {
        let (v1, v2, i) = self.transfer(self.trace[0][1], 0., 1., t.min(self.half_s));
        if t <= self.half_s {
            return [t, v1, v2, i];
        }
        let held = (t - self.half_s).min(self.hold_s);
        let v1 = v1 * self.leakage_factor(held, self.tank_f);
        let v2 = v2 * self.leakage_factor(held, self.load_f);
        let reclaim = self.half_s + self.hold_s;
        if t <= reclaim {
            return [t, v1, v2, 0.];
        }
        let dt = if t >= self.end_s() {
            self.half_s
        } else {
            t - reclaim
        };
        let (v1, v2, i) = self.transfer(v1, v2, -1., dt);
        [t, v1, v2, i]
    }
}

#[derive(Clone, Copy, Default, PartialEq)]
enum Mode {
    #[default]
    Loop,
    Single,
    Train,
}

/// Selecting a case or resetting starts a new run with one precharge.
/// Advancing never reconnects the supply.
#[derive(Default, Clone)]
pub struct Study {
    mode: Mode,
    index: usize,
    pulse: usize,
    time: f64,
}

impl Study {
    pub fn loop_count(&self) -> usize {
        LIBRARY.loops.len()
    }

    pub fn loop_name(&self, index: usize) -> &'static str {
        &LIBRARY.loops[index].name
    }

    pub fn select_loop(&mut self, index: usize) -> Result<()> {
        ensure!(
            index < self.loop_count(),
            "Expected loop index 0..={}",
            self.loop_count() - 1
        );
        self.mode = Mode::Loop;
        self.index = index;
        self.reset();
        Ok(())
    }

    pub fn is_loop(&self) -> bool {
        self.mode == Mode::Loop
    }

    fn continuous(&self) -> Option<&'static Loop> {
        self.is_loop().then(|| &LIBRARY.loops[self.index])
    }

    pub fn is_ideal(&self) -> bool {
        self.continuous().is_some_and(|run| run.ideal)
    }

    pub fn retention(&self) -> Option<f64> {
        self.continuous().map(|run| run.retention)
    }

    /// With no fixed diode drop and an empty C2 at each start, every
    /// voltage and current is proportional to the new starting C1 voltage.
    pub fn amplitude(&self) -> f64 {
        self.retention()
            .map_or(1., |r| r.powf(self.pulse as f64 / 2.))
    }

    pub fn case_count(&self, train: bool) -> usize {
        if train {
            LIBRARY.trains.len()
        } else {
            LIBRARY.singles.len()
        }
    }

    /// First cycle of a case, for selectors. The case index is zero based.
    pub fn case_cycle(&self, train: bool, index: usize) -> &'static Cycle {
        if train {
            &LIBRARY.trains[index].events[0].cycle
        } else {
            &LIBRARY.singles[index]
        }
    }

    pub fn select(&mut self, train: bool, case_index: usize) -> Result<()> {
        let count = self.case_count(train);
        ensure!(
            case_index < count,
            "Expected {} index 0..={}",
            if train { "train" } else { "case" },
            count - 1
        );
        self.mode = if train { Mode::Train } else { Mode::Single };
        self.index = case_index;
        self.reset();
        Ok(())
    }

    pub fn reset(&mut self) {
        self.pulse = 0;
        self.time = 0.;
    }

    fn sequence(&self) -> Option<&'static Sequence> {
        self.is_train().then(|| &LIBRARY.trains[self.index])
    }

    /// A loop uses the initial pulse as a template. Use sample() and
    /// summary() for readings at the selected pulse.
    pub fn cycle(&self) -> &'static Cycle {
        match self.mode {
            Mode::Loop => &LIBRARY.loops[self.index].cycle,
            Mode::Train => &LIBRARY.trains[self.index].events[self.pulse].cycle,
            Mode::Single => &LIBRARY.singles[self.index],
        }
    }

    pub fn case_index(&self) -> usize {
        self.index
    }
    pub fn is_train(&self) -> bool {
        self.mode == Mode::Train
    }
    pub fn shot(&self) -> usize {
        self.pulse + 1
    }
    pub fn shot_count(&self) -> usize {
        match self.mode {
            Mode::Loop => usize::MAX,
            Mode::Single => 1,
            Mode::Train => LIBRARY.trains[self.index].events.len(),
        }
    }
    pub fn first_missed_target(&self) -> Option<usize> {
        self.sequence()?.first_missed_target
    }

    /// Seek to the start of a one-based shot without changing its initial charge.
    pub fn set_shot(&mut self, shot: usize) -> Result<()> {
        ensure!(
            (1..=self.shot_count()).contains(&shot),
            "Invalid pulse {shot}"
        );
        self.pulse = shot - 1;
        self.time = 0.;
        Ok(())
    }

    pub fn reset_s(&self) -> f64 {
        match self.mode {
            Mode::Loop => LIBRARY.loops[self.index].reset_s,
            Mode::Train => LIBRARY.trains[self.index].reset_s,
            Mode::Single => 0.,
        }
    }

    pub fn time_s(&self) -> f64 {
        self.time
    }
    pub fn duration_s(&self) -> f64 {
        self.cycle().end_s() + self.reset_s()
    }

    // The component and timing parameters remain fixed within each train.
    pub fn total_duration_s(&self) -> f64 {
        if self.is_loop() {
            f64::INFINITY
        } else {
            self.shot_count() as f64 * self.duration_s()
        }
    }
    pub fn elapsed_s(&self) -> f64 {
        self.pulse as f64 * self.duration_s() + self.time
    }

    pub fn seek_s(&mut self, t: f64) {
        if t.is_finite() {
            self.time = t.clamp(0., self.duration_s());
        }
    }

    pub fn advance(&mut self, seconds: f64) {
        if !seconds.is_finite() || seconds <= 0. || self.finished() {
            return;
        }
        let duration = self.duration_s();
        let mut t = self.time + seconds;
        if self.is_loop() {
            // Split an arbitrarily long interval without replaying each pulse.
            // Preserve exact boundaries when seconds was formed as N * period.
            let ratio = t / duration;
            let nearest = ratio.round();
            let whole = if nearest * duration == t {
                nearest
            } else {
                ratio.floor()
            };
            self.pulse = self
                .pulse
                .saturating_add(whole as usize)
                .min(usize::MAX - 1);
            self.time = (t - whole * duration).clamp(0., duration);
            return;
        }
        if self.elapsed_s() + seconds >= self.total_duration_s() {
            self.pulse = self.shot_count() - 1;
            self.time = duration;
            return;
        }
        while t >= duration && self.shot() < self.shot_count() {
            t -= duration;
            self.pulse += 1;
        }
        self.time = t.min(duration);
    }

    pub fn finished(&self) -> bool {
        !self.is_loop() && self.shot() == self.shot_count() && self.time >= self.duration_s()
    }

    pub fn phase(&self) -> &'static str {
        let c = self.cycle();
        if self.time < c.half_s {
            "Send"
        } else if self.time < c.half_s + c.hold_s {
            "Hold"
        } else if self.time < c.end_s() {
            "Reclaim"
        } else if self.time < self.duration_s() {
            "Reset"
        } else {
            "Complete"
        }
    }

    pub fn sample(&self) -> Sample {
        let c = self.cycle();
        let scale = self.amplitude();
        if self.time < c.end_s() {
            let [t, tank, load, current] = c.until_reclaim(self.time);
            return [t, scale * tank, scale * load, scale * current];
        }
        // A single shot books all residual load energy as dissipated at the
        // end of reclaim. A train models C1 leakage and C2's RC decay for
        // the additional reset interval and discards the tiny remainder.
        let dt = (self.time - c.end_s()).min(self.reset_s());
        let [_, v1, v2, _] = c.until_reclaim(c.end_s());
        let tank = v1 * c.leakage_factor(dt, c.tank_f);
        let load = if self.time >= self.duration_s() {
            0.
        } else {
            v2 * (-dt / c.reset_tau_s).exp()
        };
        [self.time, scale * tank, scale * load, 0.]
    }

    pub fn summary(&self) -> Summary {
        self.summary_at(self.shot())
    }

    /// Settled values for a one-based shot in the current case.
    pub fn summary_at(&self, shot: usize) -> Summary {
        let mut cursor = self.clone();
        cursor.set_shot(shot).expect("shot within selected case");
        let c = cursor.cycle();
        if let Some(run) = cursor.continuous() {
            let scale = cursor.amplitude().powi(2);
            let start = c.initial_j * scale;
            let sent = c.sent_j * scale;
            let loss = start * (1. - run.retention);
            let left = start * run.retention;
            return Summary {
                sent_j: sent,
                returned_j: sent - loss,
                loss_j: loss,
                // Transfer efficiency is independent of voltage for this
                // linear model, even below floating-point energy resolution.
                fraction: run.fraction,
                remaining_j: left,
                initial_j: c.initial_j,
                cumulative_loss_j: c.initial_j - left,
            };
        }
        let (initial, returned, loss, left, fraction) = if let Some(run) = self.sequence() {
            let e = &run.events[shot - 1];
            (
                run.initial_j,
                e.net_regained_j,
                e.loss_j,
                e.remaining_j,
                e.fraction,
            )
        } else {
            (c.initial_j, c.returned_j, c.loss_j, c.final_j, c.fraction)
        };
        Summary {
            sent_j: c.sent_j,
            returned_j: returned,
            loss_j: loss,
            remaining_j: left,
            fraction,
            initial_j: initial,
            cumulative_loss_j: initial - left,
        }
    }

    pub fn json(&self) -> String {
        let c = self.cycle().scaled(self.amplitude());
        let event = self.sequence().map(|run| &run.events[self.pulse]);
        let settled = self.summary();
        let [t, v1, v2, i] = self.sample();
        // At a known boundary use the stored energy directly. Re-squaring
        // the rounded voltage can otherwise report loss before the first shot.
        let tank = if t == 0. {
            c.initial_j
        } else if t >= self.duration_s() {
            settled.remaining_j
        } else {
            0.5 * c.tank_f * v1.powi(2)
        };
        let load = 0.5 * c.load_f * v2.powi(2);
        let inductor = 0.5 * c.inductance_h * i.powi(2);
        let remaining = if self.is_ideal() {
            // The sum of three rounded, independently sampled field energies
            // can differ from the conserved energy by a few ULPs.
            settled.initial_j
        } else {
            tank + load + inductor
        };
        let mode = match self.mode {
            Mode::Loop => "loop",
            Mode::Train => "train",
            Mode::Single => "single",
        };
        serde_json::to_string_pretty(&json!({
            "version":env!("CARGO_PKG_VERSION"), "model":"return5",
            "mode":mode, "target_fraction":1.,
            "loop":self.continuous().map(|run| json!({
                "name":run.name,"ideal":run.ideal,"retention":run.retention
            })),
            "case_index":self.index, "pulse":self.shot(),
            "pulse_count":(!self.is_loop()).then(|| self.shot_count()),
            "cycle":c, "event":event, "settled_pulse":settled,
            "initial_j":settled.initial_j, "remaining_j":remaining,
            "cumulative_loss_j":(settled.initial_j - remaining).max(0.),
            "external_replenishment_j":0., "hardware_validated":false,
            "cursor":{
                "time_s":t, "elapsed_s":self.elapsed_s(), "duration_s":self.duration_s(),
                "total_duration_s":(!self.is_loop()).then(|| self.total_duration_s()),
                "phase":self.phase(), "finished":self.finished(),
                "tank_v":v1, "load_v":v2, "current_a":i,
                "tank_j":tank, "load_j":load, "inductor_j":inductor
            }
        }))
        .expect("finite Return 5 state")
    }
}

const ENERGY_EPS: f64 = 1e-15;

impl Cycle {
    fn verify(&self) -> Result<()> {
        ensure!(
            self.trace.len() >= 4 && self.trace[0][0] == 0. && self.half_s > 0.,
            "Missing transfer samples"
        );
        let energy = |[_, v1, v2, i]: Sample| {
            0.5 * (self.tank_f * v1.powi(2)
                + self.load_f * v2.powi(2)
                + self.inductance_h * i.powi(2))
        };
        let mut previous = self.initial_j;
        let mut time = -1.;
        for &point in &self.trace {
            let expected = self.until_reclaim(point[0]);
            // A long hold can cost a few digits when subtracting the start
            // time of the second, microsecond-scale, transfer.
            ensure!(
                point[0] > time
                    && expected
                        .iter()
                        .zip(point)
                        .all(|(a, b)| (a - b).abs() < 2e-9),
                "Transfer trace differs from analytical solution at {} s",
                point[0]
            );
            let current = energy(point);
            ensure!(current <= previous + ENERGY_EPS, "Stored energy increased");
            previous = current;
            time = point[0];
        }
        let trough = self.until_reclaim(self.half_s)[1];
        let [_, tank, load, _] = self.until_reclaim(self.end_s());
        let losses = self.conduction_j + self.diode_j + self.hold_loss_j + self.reset_j;
        ensure!(
            (time - self.end_s()).abs() < 1e-14
                && self.sent_j > 0.
                && self.loss_j >= 0.
                && (self.returned_j / self.sent_j - self.fraction).abs() < 1e-12
                && (self.tank_final_v - tank).abs() < 1e-12,
            "Invalid transfer boundary"
        );
        for residual in [
            energy(self.trace[0]) - self.initial_j,
            self.initial_j - 0.5 * self.tank_f * trough.powi(2) - self.sent_j,
            self.final_j - 0.5 * self.tank_f * tank.powi(2),
            self.reset_j - 0.5 * self.load_f * load.powi(2),
            self.loss_j - losses,
            self.initial_j - self.final_j - losses,
            self.sent_j - self.returned_j - losses,
        ] {
            ensure!(
                residual.abs() < ENERGY_EPS,
                "Cycle imbalance of {residual} J"
            );
        }
        Ok(())
    }
}

impl Study {
    /// Cross-check every embedded waveform, settled pulse and train boundary.
    pub fn verify(&self) -> Result<()> {
        use anyhow::Context;
        let mut cursor = self.clone();
        for (i, c) in LIBRARY.singles.iter().enumerate() {
            ensure!(
                c.loss_j > 0. && c.leakage_ohm.is_some_and(|r| r > 0.),
                "Unexpected lossless single pulse"
            );
            c.verify().with_context(|| format!("Return 5 case {i}"))?;
        }
        for (i, run) in LIBRARY.loops.iter().enumerate() {
            cursor.select_loop(i)?;
            let c = cursor.cycle();
            c.verify().with_context(|| format!("Return 5 loop {i}"))?;
            ensure!(
                c.diode_v == 0.
                    && c.trace[0][2] == 0.
                    && run.reset_s > 0.
                    && run.retention > 0.
                    && run.retention <= 1.
                    && run.fraction > 0.
                    && run.fraction <= 1.
                    && run.ideal == (c.resistance_ohm == 0. && c.leakage_ohm.is_none())
                    && run.ideal == (run.retention == 1.)
                    && run.ideal == (run.fraction == 1.),
                "Invalid synchronous loop assumptions"
            );
            cursor.seek_s(cursor.duration_s());
            let [_, tank, load, amps] = cursor.sample();
            let remaining = 0.5 * c.tank_f * tank.powi(2);
            let leakage_j = c.final_j - remaining;
            ensure!(
                amps == 0.
                    && load == 0.
                    && (remaining - c.initial_j * run.retention).abs() < ENERGY_EPS
                    && (c.returned_j - leakage_j - c.sent_j * run.fraction).abs() < ENERGY_EPS
                    && (c.loss_j + leakage_j - cursor.summary().loss_j).abs() < ENERGY_EPS,
                "Invalid loop retention or recovery"
            );
            cursor.set_shot(2)?;
            ensure!(
                (cursor.sample()[1] - tank).abs() < 1e-12,
                "Tank discontinuity"
            );
        }
        for (i, run) in LIBRARY.trains.iter().enumerate() {
            cursor.select(true, i)?;
            let duration = cursor.duration_s();
            let mut left = run.initial_j;
            let mut losses = 0.;
            ensure!(
                run.external_replenishment_j == 0. && !run.events.is_empty(),
                "Invalid precharge"
            );
            for (n, e) in run.events.iter().enumerate() {
                cursor.set_shot(n + 1)?;
                let c = cursor.cycle();
                c.verify()
                    .with_context(|| format!("Return 5 train {i} pulse {}", n + 1))?;
                ensure!(
                    duration == cursor.duration_s()
                        && c.hold_s == run.hold_s
                        && e.shot == n + 1
                        && (c.trace[0][1] - e.initial_v).abs() < 1e-12,
                    "Unexpected pulse ordering"
                );
                cursor.seek_s(duration);
                let [_, v, load, amps] = cursor.sample();
                let after = 0.5 * c.tank_f * v.powi(2);
                losses += e.loss_j;
                ensure!(
                    load == 0.
                        && amps == 0.
                        && e.loss_j > 0.
                        && (e.net_regained_j > e.loss_j) == e.recovered_more_than_lost
                        && (e.net_regained_j / e.sent_j - e.fraction).abs() < 1e-12
                        && (e.net_regained_j <= 0.) == cursor.finished(),
                    "Invalid train stop or signed return"
                );
                for residual in [
                    left - c.initial_j,
                    left - e.initial_j,
                    c.sent_j - e.sent_j,
                    after - e.remaining_j,
                    left - after - e.loss_j,
                    e.sent_j - e.net_regained_j - e.loss_j,
                    run.initial_j - losses - after,
                ] {
                    ensure!(
                        residual.abs() < ENERGY_EPS,
                        "Train {i} pulse {} imbalance of {residual} J",
                        n + 1
                    );
                }
                left = after;
            }
            ensure!(
                (run.final_j - left).abs() < ENERGY_EPS
                    && (run.cumulative_losses_j - losses).abs() < ENERGY_EPS
                    && run.first_missed_target
                        == run
                            .events
                            .iter()
                            .find(|e| !e.recovered_more_than_lost)
                            .map(|e| e.shot),
                "Incorrect totals for train {i}"
            );
        }
        Ok(())
    }

    pub fn train_event_count(&self) -> usize {
        LIBRARY.trains.iter().map(|run| run.events.len()).sum()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn snapshot(study: &Study) -> serde_json::Value {
        serde_json::from_str(&study.json()).unwrap()
    }

    #[test]
    fn verify_all_cases_and_pulses() -> Result<()> {
        let s = Study::default();
        assert_eq!(
            (
                s.case_count(false),
                s.case_count(true),
                s.train_event_count()
            ),
            (11, 4, 55)
        );
        s.verify()
    }

    #[test]
    fn ideal_loop_conserves_field_energy_without_resetting_the_clock() -> Result<()> {
        let mut s = Study::default();
        assert!(s.is_loop() && s.is_ideal() && !s.is_train());
        assert_eq!(s.loop_count(), 3);
        assert!(s.select_loop(3).is_err());
        let c = s.cycle();
        let duration = s.duration_s();
        s.advance(duration * 1_000_000_000.);
        assert_eq!(s.shot(), 1_000_000_001);
        assert_eq!(s.sample(), [0., 5., 0., 0.]);
        for t in [
            c.half_s / 2.,
            c.half_s,
            c.hold_s + 1.5 * c.half_s,
            c.end_s(),
            duration,
        ] {
            s.seek_s(t);
            let [_, v1, v2, i] = s.sample();
            let stored = 0.5 * (c.tank_f * v1 * v1 + c.load_f * v2 * v2 + c.inductance_h * i * i);
            assert!((c.initial_j - stored).abs() < ENERGY_EPS);
            assert_eq!(s.summary().loss_j, 0.);
            assert_eq!(s.summary().fraction, 1.);
            assert!(!s.finished());
        }
        s.advance(c.half_s / 2.);
        assert_eq!(s.shot(), 1_000_000_002);
        let report = snapshot(&s);
        assert_eq!(report["mode"], "loop");
        assert_eq!(report["loop"]["ideal"], true);
        assert!(report["pulse_count"].is_null() && report["cursor"]["total_duration_s"].is_null());
        assert_eq!(report["cursor"]["finished"], false);
        assert_eq!(report["cumulative_loss_j"], 0.);
        assert_eq!(report["external_replenishment_j"], 0.);
        assert_eq!(report["remaining_j"], report["initial_j"]);
        Ok(())
    }

    #[test]
    fn lossy_loop_exports_scaled_samples_and_drains_without_replenishment() -> Result<()> {
        let mut s = Study::default();
        for index in 1..s.loop_count() {
            s.select_loop(index)?;
            assert!(!s.is_ideal());
            let c = s.cycle();
            let first = s.summary();
            assert!(first.fraction < 1. && first.returned_j > first.loss_j);
            s.advance(s.duration_s() * 99.);
            let last = s.summary();
            assert_eq!(s.shot(), 100);
            assert!(last.sent_j < first.sent_j);
            let scale = s.amplitude();
            assert!((last.loss_j - first.loss_j * scale * scale).abs() < ENERGY_EPS);
            assert!((last.sent_j - last.returned_j - last.loss_j).abs() < ENERGY_EPS);
            let [t, _, _, _] = c.trace[52];
            s.seek_s(t);
            let live = snapshot(&s);
            assert!(
                (live["cycle"]["trace"][52][3].as_f64().unwrap() - s.sample()[3]).abs() < 1e-12
            );
            assert!((live["cycle"]["sent_j"].as_f64().unwrap() - last.sent_j).abs() < ENERGY_EPS);
            assert_eq!(live["pulse"], 100);
            s.seek_s(s.duration_s());
            let end = s.sample()[1];
            s.set_shot(101)?;
            assert!((s.sample()[1] - end).abs() < 1e-12);
            s.advance(1e8);
            assert!(!s.finished());
            assert_eq!(s.amplitude(), 0.);
            assert_eq!(s.sample()[1], 0.);
            let depleted = snapshot(&s);
            assert_eq!(depleted["cumulative_loss_j"], depleted["initial_j"]);
            assert_eq!(depleted["remaining_j"], 0.);
            assert_eq!(depleted["external_replenishment_j"], 0.);
        }
        Ok(())
    }

    #[test]
    fn single_uses_only_precharge_and_never_loops() {
        let mut s = Study::default();
        s.select(false, 0).unwrap();
        assert_eq!(s.sample(), [0., 5., 0., 0.]);
        assert_eq!(snapshot(&s)["cumulative_loss_j"], 0.);
        s.advance(10e-6);
        let live = snapshot(&s);
        assert!(live["cursor"]["inductor_j"].as_f64().unwrap() > 0.);
        assert_eq!(live["cursor"]["phase"], "Send");
        assert!(live["event"].is_null());
        let c = s.cycle();
        s.seek_s(c.half_s);
        assert_eq!(s.phase(), "Hold");
        let trough = s.sample();
        s.advance(c.hold_s / 2.);
        assert!(s.sample()[1] < trough[1] && s.sample()[2] < trough[2]);
        s.seek_s(c.half_s * 1.5 + c.hold_s);
        assert_eq!(s.phase(), "Reclaim");
        assert!(s.sample()[3] < 0.);
        s.advance(3600.);
        assert!(s.finished());
        let end = s.sample();
        assert_eq!((end[2], end[3]), (0., 0.));
        assert!((s.summary().fraction - 0.7272867515).abs() < 1e-9);
        assert!((0.5 * c.tank_f * end[1].powi(2) - c.final_j).abs() < ENERGY_EPS);
        s.advance(1.);
        assert_eq!(s.sample(), end);
        s.reset();
        assert_eq!(s.time_s(), 0.);
        assert!(s.select(false, 11).is_err());
        assert!(s.set_shot(0).is_err());
        assert!(s.select(true, 4).is_err());
    }

    #[test]
    fn trains_carry_charge_and_stop_with_signed_loss() -> Result<()> {
        let mut s = Study::default();
        for (case, (count, miss)) in [(19, 13), (16, 10), (12, 2), (8, 1)]
            .into_iter()
            .enumerate()
        {
            s.select(true, case)?;
            assert_eq!(s.shot_count(), count);
            assert_eq!(s.first_missed_target(), Some(miss));
            assert!(s.set_shot(count + 1).is_err());
            let duration = s.duration_s();
            s.advance(duration - 0.005);
            assert_eq!(s.phase(), "Reset");
            let [_, tank, load, _] = s.sample();
            assert!(tank < s.cycle().tank_final_v && load > 0.);
            s.advance(0.005 + 1e-6);
            assert_eq!(s.shot(), 2);
            assert!((s.time_s() - 1e-6).abs() < 1e-14);
            assert!(s.sample()[1] < tank);
            s.advance(100.);
            assert_eq!(s.shot(), count);
            assert!(s.finished() && s.summary().returned_j <= 0.);
            let end = snapshot(&s);
            assert!(end["event"].get("cycle").is_none());
            assert_eq!(end["event"]["shot"], count);
            assert_eq!(end["cursor"]["finished"], true);
            assert!(
                (end["remaining_j"].as_f64().unwrap() - s.summary().remaining_j).abs() < ENERGY_EPS
            );
            assert!(s.summary().remaining_j < s.summary().initial_j);
            s.set_shot(count)?;
            s.seek_s(s.cycle().half_s * 1.5 + s.cycle().hold_s);
            if case < 3 {
                assert_eq!(s.sample()[3], 0.);
            } else {
                assert!(s.sample()[3] < 0.);
            }
        }
        Ok(())
    }
}
