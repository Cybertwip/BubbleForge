//! Bubble Forge transfers from a finite precharge. The Rev B board carries both
//! capacitor voltages and its floating controller supply between pulses.
//! Only the theoretical continuous loops use a linear recurrence.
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
struct Board {
    initial_j: f64,
    external_replenishment_j: f64,
    ctrl_f: f64,
    cutoff_v: f64,
    next_control_v: f64,
    stop_reason: String,
    // The fourth interval is open-switch rest. C2 is never forcibly reset.
    reset_s: f64,
    events: Vec<BoardEvent>,
}

#[derive(Deserialize)]
struct BoardEvent {
    cycle: Cycle,
    control_v: Vec<f64>,
    clamp_j: f64,
    switching_j: f64,
    conduction_s: [f64; 2],
    load_j: f64,
    loss_j: f64,
    remaining_j: f64,
    control_loss_j: f64,
}

impl BoardEvent {
    // Sample the component solver, including short clamp transients, on its
    // own nonuniform time grid. The diode equations do not apply to Rev B.
    fn sample(&self, t: f64) -> (Sample, f64) {
        let trace = &self.cycle.trace;
        let k = trace.partition_point(|p| p[0] < t);
        if k == trace.len() {
            return (trace[k - 1], self.control_v[k - 1]);
        }
        if k == 0 || trace[k][0] == t {
            return (trace[k], self.control_v[k]);
        }
        let (a, b) = (trace[k - 1], trace[k]);
        let weight = (t - a[0]) / (b[0] - a[0]);
        let lerp = |x: f64, y: f64| x + weight * (y - x);
        let mut tank = lerp(a[1], b[1]);
        let mut load = lerp(a[2], b[2]);
        let mut amps = lerp(a[3], b[3]);
        // During conduction, linear interpolation of voltages and current
        // alone invents an energy dip between solver points. Keep interpolated
        // net charge, and scale the differential LC state to match interpolated
        // energy. The clamp tail instead has a linear ramp down to zero amps.
        if b[3] != 0. {
            let c = &self.cycle;
            let sum = c.tank_f + c.load_f;
            let diff = tank - load;
            let oscillating =
                c.tank_f * c.load_f / sum * diff.powi(2) + c.inductance_h * amps.powi(2);
            if oscillating > 0. {
                let gap = c.tank_f * (b[1] - a[1]).powi(2)
                    + c.load_f * (b[2] - a[2]).powi(2)
                    + c.inductance_h * (b[3] - a[3]).powi(2);
                let scale = (1. + weight * (1. - weight) * gap / oscillating).sqrt();
                tank += c.load_f / sum * (scale - 1.) * diff;
                load -= c.tank_f / sum * (scale - 1.) * diff;
                amps *= scale;
            }
        }
        (
            [t, tank, load, amps],
            lerp(self.control_v[k - 1], self.control_v[k]),
        )
    }
}

static BOARD: LazyLock<Board> = LazyLock::new(|| {
    serde_json::from_str(include_str!("../assets/bubbleforge.json"))
        .expect("Bubble Forge Rev B pulses")
});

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
    } = serde_json::from_str(include_str!("../assets/comparisons.json"))
        .expect("Bubble Forge cases");
    for mut c in delay_sweep {
        c.name = if c.hold_s >= 1. {
            format!("Hold {:.3} s", c.hold_s)
        } else {
            format!("Hold {:.2} ms", c.hold_s * 1e3)
        };
        cases.push(c);
    }
    let trains: Trains = serde_json::from_str(include_str!("../research/pulse_sequence.json"))
        .expect("Bubble Forge finite-reservoir pulses");
    Library {
        loops,
        singles: cases,
        trains: trains.cases,
    }
});

/// Settled result for the selected pulse. Sent and returned energies refer
/// to C1. On Rev B, losses and remaining energy include C2 and the control
/// reservoir. The initial energy and cumulative loss refer to the entire run.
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
    Board,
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
    pub fn select_board(&mut self) {
        *self = Self::default();
    }

    pub fn is_board(&self) -> bool {
        self.mode == Mode::Board
    }

    /// The solver ends at the last full pulse above the controller cutoff.
    pub fn is_idle(&self) -> bool {
        self.is_board() && self.finished()
    }

    fn board_event(&self) -> Option<&'static BoardEvent> {
        self.is_board().then(|| &BOARD.events[self.pulse])
    }

    pub fn control_v(&self) -> f64 {
        self.board_event()
            .map_or(0., |event| event.sample(self.time).1)
    }

    pub fn control_f(&self) -> f64 {
        if self.is_board() { BOARD.ctrl_f } else { 0. }
    }

    pub fn cutoff_v(&self) -> f64 {
        if self.is_board() { BOARD.cutoff_v } else { 0. }
    }

    /// Total drawn from the floating supply up to the cursor.
    pub fn control_loss_j(&self) -> f64 {
        if !self.is_board() {
            return 0.;
        }
        let start = BOARD.events[0].control_v[0];
        0.5 * BOARD.ctrl_f * (start.powi(2) - self.control_v().powi(2))
    }

    /// Draw for the entire selected pulse, including both gate closures.
    pub fn pulse_control_loss_j(&self) -> f64 {
        self.board_event().map_or(0., |event| event.control_loss_j)
    }

    /// Loss in the clamp path and switch capacitance over the full pulse.
    pub fn commutation_loss_j(&self) -> f64 {
        self.board_event()
            .map_or(0., |event| event.clamp_j + event.switching_j)
    }

    /// The gate crosses its switching threshold after the U1 edge. The first
    /// stored point after each rising edge marks the start of conduction.
    pub fn switch_closed(&self) -> bool {
        let Some(event) = self.board_event() else {
            return matches!(self.phase(), "Send" | "Reclaim");
        };
        let c = &event.cycle;
        let period = c.half_s + c.hold_s;
        let phase = usize::from(self.time >= period);
        let edge = phase as f64 * period;
        let index = c.trace.partition_point(|sample| sample[0] <= edge);
        let on = c.trace[index][0];
        (on..on + event.conduction_s[phase]).contains(&self.time)
    }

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
            Mode::Board => &BOARD.events[self.pulse].cycle,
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
            Mode::Board => BOARD.events.len(),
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
            Mode::Board => BOARD.reset_s,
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
        let t = self.time + seconds;
        // Preserve exact boundaries when seconds was formed as N * period.
        let ratio = t / duration;
        let nearest = ratio.round();
        let whole = if nearest * duration == t {
            nearest
        } else {
            ratio.floor()
        };
        let pulse = self.pulse.saturating_add(whole as usize);
        if !self.is_loop()
            && (pulse >= self.shot_count() || self.elapsed_s() + seconds >= self.total_duration_s())
        {
            self.pulse = self.shot_count() - 1;
            self.time = duration;
            return;
        }
        self.pulse = pulse.min(usize::MAX - 1);
        self.time = (t - whole * duration).clamp(0., duration);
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
        } else if self.is_idle() {
            "Idle"
        } else if self.is_board() {
            "Rest"
        } else if self.time < self.duration_s() {
            "Reset"
        } else {
            "Complete"
        }
    }

    pub fn sample(&self) -> Sample {
        if let Some(event) = self.board_event() {
            return event.sample(self.time).0;
        }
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
        let (initial, returned, loss, left, fraction) = if let Some(e) = cursor.board_event() {
            (
                BOARD.initial_j,
                c.returned_j,
                e.loss_j,
                e.remaining_j,
                c.fraction,
            )
        } else if let Some(run) = cursor.sequence() {
            let e = &run.events[cursor.pulse];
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
        } else if !self.is_board() && t >= self.duration_s() {
            settled.remaining_j
        } else {
            0.5 * c.tank_f * v1.powi(2)
        };
        let load = 0.5 * c.load_f * v2.powi(2);
        let inductor = 0.5 * c.inductance_h * i.powi(2);
        let control_v = self.control_v();
        let control = 0.5 * self.control_f() * control_v.powi(2);
        let remaining = if self.is_ideal() || self.elapsed_s() == 0. {
            // The sum of three rounded, independently sampled field energies
            // can differ from the conserved energy by a few ULPs.
            settled.initial_j
        } else {
            tank + load + inductor + control
        };
        let mode = match self.mode {
            Mode::Board => "board",
            Mode::Loop => "loop",
            Mode::Train => "train",
            Mode::Single => "single",
        };
        serde_json::to_string_pretty(&json!({
            "version":env!("CARGO_PKG_VERSION"), "model":"bubbleforge",
            "mode":mode, "target_fraction":1.,
            "board":self.board_event().map(|e| json!({
                "ctrl_f":BOARD.ctrl_f,"cutoff_v":BOARD.cutoff_v,
                "control_v":e.control_v,"control_loss_j":e.control_loss_j,
                "clamp_j":e.clamp_j, "switching_j":e.switching_j,
                "conduction_s":e.conduction_s,"next_control_v":BOARD.next_control_v,
                "stop_reason":BOARD.stop_reason,"reset_s":BOARD.reset_s
            })),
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
                "switch_closed":self.switch_closed(),
                "tank_v":v1, "load_v":v2, "current_a":i,
                "tank_j":tank, "load_j":load, "inductor_j":inductor,
                "control_v":control_v, "control_j":control,
                "control_loss_j":self.control_loss_j()
            }
        }))
        .expect("finite Bubble Forge state")
    }
}

const ENERGY_EPS: f64 = 1e-15;

impl Board {
    fn verify(&self) -> Result<()> {
        ensure!(
            !self.events.is_empty()
                && self.ctrl_f > 0.
                && self.cutoff_v > 0.
                && self.reset_s > 0.
                && self.external_replenishment_j == 0.
                && self.next_control_v <= self.cutoff_v,
            "Missing Rev B supply or pulses"
        );
        let base = &self.events[0].cycle;
        let mut previous_end = [5., 0., 0., 5.];
        let mut remaining = self.initial_j;
        for (index, event) in self.events.iter().enumerate() {
            let shot = index + 1;
            let c = &event.cycle;
            ensure!(
                c.trace.len() >= 4
                    && c.trace.len() == event.control_v.len()
                    && c.trace[0][0] == 0.
                    && c.half_s == base.half_s
                    && c.hold_s == base.hold_s
                    && c.half_s > 0.
                    && c.hold_s > 0.
                    && c.tank_f == base.tank_f
                    && c.tank_f > 0.
                    && c.load_f == base.load_f
                    && c.load_f > 0.
                    && c.inductance_h == base.inductance_h
                    && c.inductance_h > 0.
                    && c.resistance_ohm > 0.
                    && c.diode_v == 0.
                    && c.reset_j == 0.,
                "Invalid Rev B components or trace on pulse {shot}"
            );
            let [_, tank, load, amps] = c.trace[0];
            let start = event.control_v[0];
            ensure!(
                [tank, load, amps, start]
                    .into_iter()
                    .zip(previous_end)
                    .all(|(a, b)| (a - b).abs() < 1e-12),
                "Discontinuous Rev B state on pulse {shot}"
            );
            let mut previous_time = -1.;
            let mut previous_ctrl = start;
            let mut stored = remaining;
            for (&[time, v1, v2, i], &ctrl) in c.trace.iter().zip(&event.control_v) {
                let energy = 0.5
                    * (c.tank_f * v1.powi(2)
                        + c.load_f * v2.powi(2)
                        + c.inductance_h * i.powi(2)
                        + self.ctrl_f * ctrl.powi(2));
                ensure!(
                    time > previous_time
                        && ctrl <= previous_ctrl
                        && ctrl >= self.cutoff_v
                        && energy <= stored + ENERGY_EPS,
                    "Invalid time, voltage or energy on Rev B pulse {shot} at {time} s"
                );
                previous_time = time;
                previous_ctrl = ctrl;
                stored = energy;
                previous_end = [v1, v2, i, ctrl];
            }
            let [end, end_load, amps, control] = previous_end;
            let sent_tank = event.sample(c.half_s + c.hold_s).0[1];
            ensure!(
                (previous_time - c.end_s() - self.reset_s).abs() < 1e-14
                    && amps == 0.
                    && (end - c.tank_final_v).abs() < 1e-12
                    && event.loss_j > event.control_loss_j
                    && event.control_loss_j > 0.
                    && event.clamp_j >= 0.
                    && event.switching_j >= 0.
                    && event
                        .conduction_s
                        .iter()
                        .all(|&s| s > 0. && s < c.half_s + c.hold_s)
                    && c.sent_j > 0.
                    && (c.returned_j / c.sent_j - c.fraction).abs() < 1e-12,
                "Invalid Rev B result for pulse {shot}"
            );
            for residual in [
                remaining
                    - 0.5
                        * (c.tank_f * tank.powi(2)
                            + c.load_f * load.powi(2)
                            + self.ctrl_f * start.powi(2)),
                c.initial_j - 0.5 * c.tank_f * tank.powi(2),
                c.initial_j - c.sent_j - 0.5 * c.tank_f * sent_tank.powi(2),
                c.final_j - 0.5 * c.tank_f * end.powi(2),
                c.initial_j - c.final_j - c.sent_j + c.returned_j,
                c.loss_j - c.conduction_j - c.hold_loss_j - event.clamp_j - event.switching_j,
                event.loss_j - c.loss_j - event.control_loss_j,
                event.load_j - 0.5 * c.load_f * end_load.powi(2),
                event.control_loss_j - 0.5 * self.ctrl_f * (start.powi(2) - control.powi(2)),
                event.remaining_j - stored,
                remaining - event.loss_j - stored,
            ] {
                ensure!(
                    residual.abs() < ENERGY_EPS,
                    "Rev B pulse {shot} imbalance of {residual} J"
                );
            }
            remaining = stored;
        }
        Ok(())
    }
}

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
        BOARD.verify()?;
        let mut cursor = self.clone();
        for (i, c) in LIBRARY.singles.iter().enumerate() {
            ensure!(
                c.loss_j > 0. && c.leakage_ohm.is_some_and(|r| r > 0.),
                "Unexpected lossless single pulse"
            );
            c.verify()
                .with_context(|| format!("Bubble Forge case {i}"))?;
        }
        for (i, run) in LIBRARY.loops.iter().enumerate() {
            cursor.select_loop(i)?;
            let c = cursor.cycle();
            c.verify()
                .with_context(|| format!("Bubble Forge loop {i}"))?;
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
                    .with_context(|| format!("Bubble Forge train {i} pulse {}", n + 1))?;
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
    fn board_is_default_and_keeps_all_three_capacitor_states() -> Result<()> {
        let mut s = Study::default();
        assert!(s.is_board() && !s.is_ideal() && !s.is_loop());
        let start = snapshot(&s);
        assert_eq!(start["model"], "bubbleforge");
        assert_eq!(start["mode"], "board");
        assert_eq!(start["cumulative_loss_j"], 0.);
        assert_eq!(start["cursor"]["control_v"], 5.);
        assert_eq!(start["hardware_validated"], false);
        let summary = s.summary();
        let c = s.cycle();
        assert!((summary.initial_j - c.initial_j - 0.5 * s.control_f() * 25.).abs() < ENERGY_EPS);
        assert!(summary.fraction < 1. && summary.loss_j > 0.);
        assert!((summary.loss_j - c.loss_j - s.pulse_control_loss_j()).abs() < ENERGY_EPS);
        assert!(
            (c.loss_j - c.conduction_j - c.hold_loss_j - s.commutation_loss_j()).abs() < ENERGY_EPS
        );
        assert!(!s.switch_closed());
        for t in [c.half_s / 2., c.half_s + c.hold_s + c.half_s / 2.] {
            s.seek_s(t);
            assert!(s.switch_closed());
            assert_eq!(s.sample()[3].is_sign_positive(), t < c.half_s);
            assert!(s.control_loss_j() > 0.);
        }
        s.seek_s(c.half_s + c.hold_s);
        assert!(!s.switch_closed());
        assert_eq!(s.phase(), "Reclaim");
        s.seek_s(s.duration_s());
        let [_, v1, v2, i] = s.sample();
        let ctrl = s.control_v();
        assert_eq!(s.phase(), "Rest");
        assert!(v2 > 0. && i == 0. && ctrl < 5.);
        assert!((s.control_loss_j() - s.pulse_control_loss_j()).abs() < ENERGY_EPS);
        s.set_shot(2)?;
        assert_eq!(s.sample(), [0., v1, v2, i]);
        assert_eq!(s.control_v(), ctrl);
        let next = snapshot(&s);
        assert!((next["remaining_j"].as_f64().unwrap() - summary.remaining_j).abs() < ENERGY_EPS);
        assert!((next["cumulative_loss_j"].as_f64().unwrap() - summary.loss_j).abs() < ENERGY_EPS);
        Ok(())
    }

    #[test]
    fn board_interpolation_preserves_charge_and_monotonic_energy() {
        let mut previous = BOARD.initial_j;
        for event in &BOARD.events {
            let c = &event.cycle;
            let charge = |[_, v1, v2, _]: Sample| c.tank_f * v1 + c.load_f * v2;
            for pair in c.trace.windows(2) {
                let (a, b) = (pair[0], pair[1]);
                for w in [0., 0.25, 0.5, 0.75, 1.] {
                    let t = a[0] + w * (b[0] - a[0]);
                    let (point, ctrl) = event.sample(t);
                    let [_, tank, load, amps] = point;
                    let expected = (1. - w) * charge(a) + w * charge(b);
                    assert!((charge(point) - expected).abs() < 1e-18);
                    let stored = 0.5
                        * (c.tank_f * tank.powi(2)
                            + c.load_f * load.powi(2)
                            + c.inductance_h * amps.powi(2)
                            + BOARD.ctrl_f * ctrl.powi(2));
                    assert!(stored <= previous + ENERGY_EPS);
                    previous = stored;
                }
            }
        }
    }

    #[test]
    fn board_stops_before_supervisor_threshold_without_restarting() -> Result<()> {
        let mut s = Study::default();
        let count = s.shot_count();
        assert!(count > 1);
        assert!(s.set_shot(count + 1).is_err());
        s.advance(s.duration_s() * (count - 1) as f64);
        assert_eq!((s.shot(), s.time_s()), (count, 0.));
        assert!(!s.finished());
        s.advance(s.duration_s());
        assert!(s.finished() && s.is_idle() && !s.switch_closed());
        assert_eq!(s.phase(), "Idle");
        assert!(s.control_v() >= s.cutoff_v() && BOARD.next_control_v < s.cutoff_v());
        let end = snapshot(&s);
        assert_eq!(end["external_replenishment_j"], 0.);
        assert!(
            (end["remaining_j"].as_f64().unwrap() - s.summary().remaining_j).abs() < ENERGY_EPS
        );
        let loss: f64 = (1..=count).map(|shot| s.summary_at(shot).loss_j).sum();
        // The RK4 integral and endpoint energies accumulate separate roundoff.
        assert!((loss - s.summary().cumulative_loss_j).abs() < 1e-14);
        s.advance(1e9);
        assert_eq!(snapshot(&s), end);
        s.select_loop(0)?;
        assert!(s.is_ideal() && !s.is_board() && s.control_v() == 0.);
        s.select_board();
        assert_eq!(s.control_v(), 5.);
        assert_eq!(s.elapsed_s(), 0.);
        Ok(())
    }

    #[test]
    fn ideal_loop_conserves_field_energy_without_resetting_the_clock() -> Result<()> {
        let mut s = Study::default();
        s.select_loop(0)?;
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
