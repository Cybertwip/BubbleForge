//! Solved periodic events feed a continuous, independently integrated storage model.
//! Regenerate assets/profiles.json with tools/export_sim.py when physics changes.
use crate::field::AcousticField;
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use serde_json::json;

pub const DEFAULT_BUS_W: u32 = 24;

#[derive(Deserialize, Serialize)]
pub struct Sample {
    pub time_us: f64,
    pub radius_um: f64,
    pub pressure_pa: f64,
    pub plasma_pa: f64,
}

#[derive(Deserialize)]
struct Reference {
    elapsed_s: f64,
    source_j: f64,
    recovered_j: f64,
    battery_delta_j: f64,
    buffer_v: f64,
    auxiliary_j: f64,
    deficit_j: f64,
    delivery_w: f64,
    full: bool,
}

#[derive(Clone, Deserialize, Serialize)]
pub struct Distribution {
    pub bus_w: u32,
    #[serde(rename = "source_W")]
    pub source_w: f64,
    #[serde(rename = "loss_W")]
    pub loss_w: f64,
    pub pairs: usize,
    pub length_mm: f64,
    pub area_mm2: f64,
    #[serde(rename = "copper_degC")]
    pub copper_c: f64,
    pub common_ohm: f64,
    pub single_bar_ohm: f64,
    pub parallel_ohm: f64,
    pub path_ohm: f64,
    #[serde(rename = "common_W")]
    pub common_w: f64,
    #[serde(rename = "parallel_W")]
    pub parallel_w: f64,
    #[serde(rename = "bias_W")]
    pub bias_w: f64,
    #[serde(rename = "lane_A")]
    pub lane_a: f64,
    #[serde(flatten)]
    details: serde_json::Map<String, serde_json::Value>,
}

impl Distribution {
    /// Solve the hypothetical common drop ahead of the monitor while the
    /// protected bus supplies the selected load. This never alters the live ledger.
    pub fn study_loss_w(&self, shared_milliohm: f64) -> f64 {
        let common = shared_milliohm * 1e-3;
        let mut fused: f64 = 42.72;
        let mut loss = self.bias_w;
        for _ in 0..12 {
            let watts = f64::from(self.bus_w);
            let i = 2. * watts / (fused + (fused * fused - 4. * watts * self.parallel_ohm).sqrt());
            let supplied = i + self.bias_w / fused;
            loss = common * supplied.powi(2) + self.parallel_ohm * i.powi(2) + self.bias_w;
            fused = 42.72 - common * supplied;
        }
        loss
    }
}

#[derive(Deserialize, Serialize)]
pub struct Profile {
    pub rate_hz: u32,
    pub tuned: bool,
    pub low_loss: bool,
    pub distribution: Distribution,
    pub pmic_count: usize,
    pub pooled_input_w: f64,
    pub source_w: f64,
    pub main_load_w: f64,
    pub feed_loss_w: f64,
    pub pulse_w: f64,
    pub controls_w: f64,
    pub wall_w: f64,
    pub shell_w: f64,
    pub managed_w: f64,
    pub useful_w: f64,
    pub loss_pct: f64,
    pub deficit_w: f64,
    pub contraction_pct: f64,
    pub radius_um: f64,
    pub min_um: f64,
    pub max_um: f64,
    pub plasma_uj: f64,
    pub pressure_uj: f64,
    pub wave_uj: f64,
    pub width_us: f64,
    pub wall_impedance: f64,
    pub startup_s: f64,
    pub acoustic_field: AcousticField,
    pub samples: Vec<Sample>,
    #[serde(skip_serializing)]
    checkpoints: Vec<Reference>,
}

impl Profile {
    pub fn event_uj(&self) -> f64 {
        self.pressure_uj + self.wave_uj + self.plasma_uj
    }
}

#[derive(Deserialize)]
struct Model {
    loads: Vec<Distribution>,
    cells: usize,
    battery_j: f64,
    initial_j: f64,
    cap_f: f64,
    sense_ohm: f64,
    leak_ohm: f64,
    charger_efficiency: f64,
    auxiliary_w: f64,
    hold_v: f64,
    profiles: Vec<Profile>,
}

impl Model {
    fn threshold(&self) -> f64 {
        0.5 * self.cap_f * self.hold_v.powi(2)
    }
    fn decay(&self) -> f64 {
        2. * (self.sense_ohm.recip() + self.leak_ohm.recip()) / self.cap_f
    }
    fn validate(&self) -> Result<()> {
        ensure!(
            self.cells == 224 && self.initial_j < self.battery_j,
            "Invalid installation"
        );
        for bus_w in [4, 24, 72] {
            let f = self
                .loads
                .iter()
                .find(|d| d.bus_w == bus_w)
                .ok_or_else(|| anyhow::anyhow!("Missing {bus_w} W load"))?;
            ensure!(
                (f.source_w - f64::from(bus_w) - f.loss_w).abs() < 1e-11
                    && (f.loss_w - f.study_loss_w(f.common_ohm * 1e3)).abs() < 1e-11,
                "Invalid load budget"
            );
        }
        for hz in [8, 256] {
            let mut profiles = self.profiles.iter().filter(|p| p.rate_hz == hz);
            ensure!(
                profiles.clone().filter(|p| p.tuned).count() == 1,
                "Missing best profile"
            );
            ensure!(
                profiles.clone().filter(|p| p.low_loss).count() == 1
                    && profiles.next().is_some_and(|p| p.low_loss && !p.tuned),
                "Missing low-loss default"
            );
            let low = self.profiles.iter().find(|p| p.rate_hz == hz).unwrap();
            ensure!(
                profiles.all(|p| p.deficit_w >= low.deficit_w),
                "Low-loss profile is stale"
            );
        }
        for p in &self.profiles {
            p.acoustic_field.validate()?;
            ensure!(
                p.shell_w
                    <= self.cells as f64 * f64::from(p.rate_hz) * p.acoustic_field.radiation_j,
                "Recovered shell power exceeds radiated power"
            );
            let feed = &p.distribution;
            ensure!(
                feed.pairs == 8
                    && feed.common_ohm > 0.
                    && feed.parallel_ohm > 0.
                    && feed.bias_w > 0.
                    && (2. * feed.single_bar_ohm / feed.pairs as f64 - feed.parallel_ohm).abs()
                        < 1e-13
                    && (p.feed_loss_w - feed.parallel_w - feed.common_w - feed.bias_w).abs()
                        < 1e-11
                    && (p.feed_loss_w - feed.study_loss_w(feed.common_ohm * 1e3)).abs() < 1e-11,
                "Feed geometry and power budget disagree"
            );
            let raw = p.wall_w + p.shell_w;
            let draw = p.event_uj() * 1e-6 * self.cells as f64 * p.rate_hz as f64;
            let delivery =
                (p.managed_w - self.threshold() * self.decay()) * self.charger_efficiency;
            ensure!(
                p.pmic_count == 1
                    && p.pooled_input_w >= 15e-6
                    && p.startup_s > 0.
                    && p.contraction_pct >= 14.
                    && p.max_um <= 1.75 * p.radius_um
                    && p.samples.len() > 2
                    && p.samples.windows(2).all(|s| s[0].time_us < s[1].time_us)
                    && p.checkpoints.len() >= 5,
                "Invalid event or startup"
            );
            ensure!(
                p.wall_w >= 0.
                    && p.shell_w >= 0.
                    && raw <= p.pulse_w
                    && p.managed_w <= raw
                    && p.useful_w <= p.managed_w
                    && p.useful_w > 0.
                    && p.deficit_w > 0.
                    && (p.pulse_w - draw).abs() < 1e-12
                    && (delivery - p.useful_w).abs() < 1e-12
                    && (p.source_w - p.main_load_w - p.feed_loss_w - p.controls_w - draw).abs()
                        < 1e-12
                    && (p.source_w - p.main_load_w - p.useful_w - p.deficit_w).abs() < 1e-12,
                "Profile fails energy conservation"
            );
        }
        Ok(())
    }
}

#[derive(Default)]
struct Ledger {
    elapsed: f64,
    started: f64,
    input: f64,
    load: f64,
    loss: f64,
    feed: f64,
    buffer: f64,
    charged: f64,
    auxiliary: f64,
}

#[derive(Serialize, Debug)]
pub struct Snapshot {
    pub elapsed_s: f64,
    pub source_j: f64,
    pub main_load_j: f64,
    pub recovered_j: f64,
    pub battery_delta_j: f64,
    pub auxiliary_j: f64,
    pub buffer_v: f64,
    pub soc_pct: f64,
    pub deficit_j: f64,
    pub feed_loss_j: f64,
    pub array_loss_j: f64,
    pub residual_j: f64,
    pub startup_remaining_s: f64,
    pub delivery_w: f64,
    pub full: bool,
}

pub struct Sim {
    model: Model,
    selected: usize,
    ledger: Ledger,
    history: Vec<(f64, usize)>,
}

impl Sim {
    pub fn new() -> Result<Self> {
        let model: Model = serde_json::from_str(include_str!("../assets/profiles.json"))?;
        model.validate()?;
        let mut sim = Self {
            model,
            selected: 0,
            ledger: Ledger::default(),
            history: vec![(0., 0)],
        };
        sim.set_load(DEFAULT_BUS_W)?;
        sim.set_rate(8);
        Ok(sim)
    }
    pub fn profiles(&self) -> &[Profile] {
        &self.model.profiles
    }
    pub fn op(&self) -> &Profile {
        &self.profiles()[self.selected]
    }
    pub fn index(&self) -> usize {
        self.selected
    }
    pub fn reset(&mut self) {
        self.ledger = Ledger::default();
        self.history = vec![(0., self.selected)];
    }
    /// The event and PM1 are unchanged. Recompute all references to the
    /// selected feed so a profile switch cannot silently restore the 72 W bus.
    pub fn set_load(&mut self, watts: u32) -> Result<()> {
        let feed = self
            .model
            .loads
            .iter()
            .find(|f| f.bus_w == watts)
            .ok_or_else(|| anyhow::anyhow!("Expected a 72, 24 or 4 W bus"))?;
        if self.op().distribution.bus_w != watts {
            for p in &mut self.model.profiles {
                p.distribution = feed.clone();
                p.source_w = feed.source_w;
                p.feed_loss_w = feed.loss_w;
                p.main_load_w = f64::from(watts) - p.pulse_w - p.controls_w;
                p.deficit_w = p.source_w - p.main_load_w - p.useful_w;
                p.loss_pct = 100. * p.deficit_w / p.source_w;
            }
            self.model.validate()?;
            self.reset();
        }
        Ok(())
    }
    pub fn set_rate(&mut self, hz: u32) {
        if hz != self.op().rate_hz
            && let Some(i) = self.profiles().iter().position(|p| p.rate_hz == hz)
        {
            self.selected = i;
            self.reset();
        }
    }
    pub fn choose(&mut self, index: usize) {
        if index != self.selected
            && self
                .profiles()
                .get(index)
                .is_some_and(|p| p.rate_hz == self.op().rate_hz)
        {
            self.selected = index;
            self.history.push((self.ledger.elapsed, index));
        }
    }
    pub fn optimize(&mut self) -> bool {
        self.select_profile(|p| p.tuned)
    }
    pub fn minimize_loss(&mut self) -> bool {
        self.select_profile(|p| p.low_loss)
    }
    pub fn baseline(&mut self) -> bool {
        self.select_profile(|p| !p.low_loss && !p.tuned)
    }
    fn select_profile(&mut self, accept: impl Fn(&Profile) -> bool) -> bool {
        let before = self.selected;
        if let Some(index) = self
            .profiles()
            .iter()
            .position(|p| p.rate_hz == self.op().rate_hz && accept(p))
        {
            self.choose(index);
        }
        self.selected != before
    }
    /// Integrate a constant-rate interval. Split analytically at cold-start,
    /// buffer regulation and battery saturation, even across multi-day steps.
    pub fn advance(&mut self, dt: f64) {
        if !dt.is_finite() || dt <= 0. {
            return;
        }
        let m = &self.model;
        let p = &m.profiles[self.selected];
        let l = &mut self.ledger;
        l.elapsed += dt;
        l.input += p.source_w * dt;
        l.load += p.main_load_w * dt;
        l.feed += p.feed_loss_w * dt;
        let starting = dt.min((1. - l.started) * p.startup_s);
        l.started = (l.started + starting / p.startup_s).min(1.);
        let active = dt - starting;
        let power = p.managed_w;
        l.loss += (p.feed_loss_w + p.controls_w + p.pulse_w) * dt - power * active;
        if active <= 0. {
            return;
        }

        // dE/dt = P - kE until OR1 reaches the hold voltage.
        let k = m.decay();
        let cap = m.threshold();
        let steady = power / k;
        let crossing = ((cap - l.buffer) / (steady - cap)).ln_1p() / k;
        let filling = crossing.min(active);
        let delta = (steady - l.buffer) * -(-k * filling).exp_m1();
        l.loss += power * filling - delta;
        l.buffer = if active >= crossing {
            cap
        } else {
            (l.buffer + delta).min(cap)
        };

        let regulated = active - filling;
        let delivered = p.useful_w * regulated;
        let to_battery = delivered.min((m.battery_j - m.initial_j - l.charged).max(0.));
        let to_aux = (delivered - to_battery).max(0.) * (m.auxiliary_w / p.useful_w).min(1.);
        l.charged += to_battery;
        l.auxiliary += to_aux;
        l.loss += power * regulated - to_battery - to_aux;
    }
    pub fn snapshot(&self) -> Snapshot {
        let m = &self.model;
        let l = &self.ledger;
        let p = self.op();
        let recovered = l.buffer + l.charged + l.auxiliary;
        let deficit = l.input - l.load - recovered;
        let full = l.charged + m.initial_j >= m.battery_j - 1e-12;
        let delivery_w = if l.buffer < m.threshold() {
            0.
        } else if full {
            p.useful_w.min(m.auxiliary_w)
        } else {
            p.useful_w
        };
        Snapshot {
            elapsed_s: l.elapsed,
            source_j: l.input,
            main_load_j: l.load,
            recovered_j: recovered,
            battery_delta_j: l.charged,
            auxiliary_j: l.auxiliary,
            buffer_v: (2. * l.buffer / m.cap_f).sqrt(),
            soc_pct: 100. * (m.initial_j + l.charged) / m.battery_j,
            deficit_j: deficit,
            feed_loss_j: l.feed,
            array_loss_j: l.loss - l.feed,
            residual_j: deficit - l.loss,
            startup_remaining_s: (1. - l.started) * p.startup_s,
            delivery_w,
            full,
        }
    }
    pub fn json(&self) -> String {
        let history: Vec<_> = self
            .history
            .iter()
            .map(|&(t, i)| {
                let p = &self.profiles()[i];
                json!({"time_s":t,"index":i,"rate_hz":p.rate_hz,"plasma_uj":p.plasma_uj,
                   "low_loss":p.low_loss,"radius_um":p.radius_um,"pulse_w":p.pulse_w,"deficit_w":p.deficit_w,
                   "width_us":p.width_us,"wall_impedance":p.wall_impedance,"useful_w":p.useful_w})
            })
            .collect();
        serde_json::to_string_pretty(&json!({
            "version":env!("CARGO_PKG_VERSION"),"simulation_only":true,"hardware_validated":false,
            "boundary":"Compatible DC input terminals. Upstream supply excluded.",
            "steady_below_1mW":self.op().deficit_w < 0.001,
            "profile":self.op(),"history":history,"cumulative":self.snapshot()
        }))
        .expect("validated finite ledger")
    }
    /// Check the native ledger against independently integrated Python snapshots.
    pub fn verify(mut self) -> Result<()> {
        self.set_load(72)?;
        for index in 0..self.profiles().len() {
            self.selected = index;
            self.reset();
            for j in 0..self.op().checkpoints.len() {
                self.advance(self.op().checkpoints[j].elapsed_s - self.ledger.elapsed);
                let r = &self.op().checkpoints[j];
                let s = self.snapshot();
                for (x, y) in [
                    (s.source_j, r.source_j),
                    (s.recovered_j, r.recovered_j),
                    (s.battery_delta_j, r.battery_delta_j),
                    (s.buffer_v, r.buffer_v),
                    (s.auxiliary_j, r.auxiliary_j),
                    (s.deficit_j, r.deficit_j),
                    (s.delivery_w, r.delivery_w),
                ] {
                    ensure!(
                        (x - y).abs() < 1e-10 + 2e-14 * s.source_j,
                        "Python mismatch in profile {index} at {} s: {x} vs {y}",
                        s.elapsed_s
                    );
                }
                ensure!(
                    s.full == r.full
                        && s.deficit_j > 0.
                        && s.residual_j.abs() < 1e-10 + 2e-14 * s.source_j,
                    "Invalid energy balance for profile {index}"
                );
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cold_default_and_retarded_field() {
        let mut sim = Sim::new().unwrap();
        let p = sim.op();
        assert!(p.low_loss && p.rate_hz == 8 && p.distribution.bus_w == 24);
        let f = &p.acoustic_field;
        let shell = &f.probes[2];
        assert_eq!(shell.at(0.99 * shell.delay_s)[1], 0.);
        assert!((shell.peak_pa - 751.33).abs() < 0.1);
        for sample in &shell.samples {
            assert!((f.pressure(f.shell_m, sample[0]) - sample[1]).abs() < 0.001 * shell.peak_pa);
        }
        sim.advance(361.65);
        assert!((sim.snapshot().deficit_j - 0.304436935).abs() < 1e-7);
    }
    #[test]
    fn python_parity() {
        Sim::new().unwrap().verify().unwrap();
    }
    #[test]
    fn lower_drive_reduces_real_loss_at_the_same_throughput() {
        for rate in [8, 256] {
            let mut s = Sim::new().unwrap();
            s.set_load(72).unwrap();
            s.set_rate(rate);
            assert!(s.op().low_loss);
            s.advance(640.81);
            let low = s.snapshot();
            assert!(s.baseline());
            s.reset();
            s.advance(640.81);
            let old = s.snapshot();
            assert_eq!(low.source_j, old.source_j);
            assert_eq!(low.feed_loss_j, old.feed_loss_j);
            assert!(low.deficit_j < old.deficit_j && low.array_loss_j < old.array_loss_j);
            assert!(low.recovered_j > 0. && low.recovered_j < old.recovered_j);
            if rate == 8 {
                assert!((old.deficit_j - 3.24019).abs() < 1e-5);
                assert!((low.deficit_j - 1.44928).abs() < 1e-5);
            }
            assert!(s.minimize_loss());
            assert_eq!(s.snapshot().deficit_j, old.deficit_j);
            s.advance(200.);
            let mixed = s.snapshot();
            assert!((mixed.feed_loss_j + mixed.array_loss_j - mixed.deficit_j).abs() < 1e-9);
        }
    }
    #[test]
    fn shared_resistance_study_preserves_ledger() {
        let mut sim = Sim::new().unwrap();
        sim.set_load(72).unwrap();
        sim.advance(361.65);
        let before = sim.snapshot();
        let f = &sim.op().distribution;
        assert!((before.deficit_j - 0.81797).abs() < 1e-5);
        assert!((before.recovered_j - 0.004718932).abs() < 1e-8);
        assert!(f.study_loss_w(1.) > f.study_loss_w(0.5));
        assert!(f.study_loss_w(10.) > 0.028);
        assert_eq!(before.deficit_j, sim.snapshot().deficit_j);
    }
    #[test]
    fn loads_share_one_receiver_trajectory_but_have_distinct_losses() {
        let mut sim = Sim::new().unwrap();
        for (load, expected) in [(24, 0.30443693), (4, 0.24202962), (72, 0.81796857)] {
            sim.set_load(load).unwrap();
            assert_eq!(sim.snapshot().elapsed_s, 0.);
            sim.advance(361.65);
            assert!((sim.snapshot().deficit_j - expected).abs() < 1e-7);
            assert!((sim.snapshot().recovered_j - 0.004718932).abs() < 1e-8);
            assert_eq!(sim.op().deficit_w < 1e-3, load != 72);
            sim.optimize();
            assert_eq!(sim.op().distribution.bus_w, load);
            sim.set_rate(256);
            assert_eq!(sim.op().distribution.bus_w, load);
            sim.set_rate(8);
        }
        assert!(sim.set_load(0).is_err());
    }
    #[test]
    fn same_rate_keeps_charge_and_time() {
        let mut s = Sim::new().unwrap();
        s.advance(40.);
        let before = s.snapshot();
        assert!(s.optimize() && s.op().tuned);
        assert!(!s.optimize());
        assert_eq!(before.recovered_j, s.snapshot().recovered_j);
        s.advance(40.);
        assert!(s.snapshot().recovered_j > before.recovered_j);
        assert!(s.snapshot().residual_j.abs() < 1e-9);
        s.set_rate(256);
        assert_eq!(s.snapshot().elapsed_s, 0.);
        assert!(s.optimize() && s.op().tuned);
        assert!(s.op().useful_w > 0.007);
    }
    #[test]
    fn startup_progress_is_preserved() {
        let mut s = Sim::new().unwrap();
        s.advance(s.op().startup_s * 0.5);
        s.optimize();
        assert!((s.snapshot().startup_remaining_s / s.op().startup_s - 0.5).abs() < 1e-12);
        assert_eq!(s.snapshot().recovered_j, 0.);
        for _ in 0..1000 {
            s.advance(0.01);
        }
        assert!(s.snapshot().delivery_w > 0.);
        assert!(s.snapshot().residual_j.abs() < 1e-8);
    }
}
