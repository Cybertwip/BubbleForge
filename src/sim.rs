//! Solved periodic events feed a continuous, independently integrated storage model.
//! Regenerate assets/profiles.json with tools/export_sim.py when physics changes.
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};
use serde_json::json;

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

#[derive(Deserialize, Serialize)]
pub struct Profile {
    pub rate_hz: u32,
    pub tuned: bool,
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
    pub samples: Vec<Sample>,
    #[serde(skip_serializing)]
    checkpoints: Vec<Reference>,
}

#[derive(Deserialize)]
struct Model {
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
        for hz in [8, 256] {
            let mut profiles = self.profiles.iter().filter(|p| p.rate_hz == hz);
            ensure!(
                profiles.clone().filter(|p| p.tuned).count() == 1,
                "Missing best profile"
            );
            ensure!(profiles.any(|p| !p.tuned), "Missing initial profile");
        }
        for p in &self.profiles {
            let raw = p.wall_w + p.shell_w;
            let draw = (p.pressure_uj + p.wave_uj + p.plasma_uj)
                * 1e-6
                * self.cells as f64
                * p.rate_hz as f64;
            let delivery =
                (p.managed_w - self.threshold() * self.decay()) * self.charger_efficiency;
            ensure!(
                p.startup_s > 0.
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
        Ok(Self {
            model,
            selected: 0,
            ledger: Ledger::default(),
            history: vec![(0., 0)],
        })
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
        let old = self.op();
        let best = self
            .profiles()
            .iter()
            .enumerate()
            .filter(|(_, p)| {
                p.rate_hz == old.rate_hz && p.loss_pct < old.loss_pct && p.useful_w > old.useful_w
            })
            .max_by(|(_, a), (_, b)| a.useful_w.total_cmp(&b.useful_w));
        if let Some((index, _)) = best {
            self.choose(index);
            return true;
        }
        false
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
                   "width_us":p.width_us,"wall_impedance":p.wall_impedance,"useful_w":p.useful_w})
            })
            .collect();
        serde_json::to_string_pretty(&json!({
            "version":env!("CARGO_PKG_VERSION"),"simulation_only":true,"hardware_validated":false,
            "boundary":"Compatible DC input terminals. Upstream supply excluded.",
            "profile":self.op(),"history":history,"cumulative":self.snapshot()
        }))
        .expect("validated finite ledger")
    }
    /// Check the native ledger against independently integrated Python snapshots.
    pub fn verify(mut self) -> Result<()> {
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
    fn python_parity() {
        Sim::new().unwrap().verify().unwrap();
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
