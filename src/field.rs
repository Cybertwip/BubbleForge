//! Diagnostic pressure and flux of one bubble, outside the incident field.
//! Values are SI. Source motion and field integration live in physics/acoustic_field.py.
use anyhow::{Result, ensure};
use serde::{Deserialize, Serialize};

#[derive(Deserialize, Serialize)]
pub struct AcousticField {
    pub model: String,
    pub columns: [String; 5],
    pub c: f64,
    pub rho: f64,
    pub shell_m: f64,
    pub radiation_j: f64,
    pub extra_recovery_j: f64,
    pub flux_error_fraction: f64,
    pub spectrum: Spectrum,
    pub probes: [Probe; 3],
}

#[derive(Deserialize, Serialize)]
pub struct Spectrum {
    pub peak_hz: f64,
    pub f95_hz: f64,
    pub ka95: f64,
    pub bin_width_hz: f64,
    pub nyquist_hz: f64,
    pub integrated_j: f64,
}

#[derive(Deserialize, Serialize)]
pub struct Probe {
    pub radius_m: f64,
    pub delay_s: f64,
    pub peak_pa: f64,
    pub peak_intensity_w_m2: f64,
    pub signed_j: f64,
    pub reactive_delta_j: f64,
    pub outgoing_j: f64,
    pub samples: Vec<[f64; 5]>,
}

impl Probe {
    /// Interpolation for display only. The energy integral uses the full solution.
    pub fn at(&self, t: f64) -> [f64; 5] {
        if t < self.delay_s || t > self.samples.last().unwrap()[0] {
            return [t, 0., 0., 0., 0.];
        }
        let i = self.samples.partition_point(|s| s[0] < t);
        if i == 0 {
            return self.samples[0];
        }
        let [a, b] = [self.samples[i - 1], self.samples[i]];
        let alpha = (t - a[0]) / (b[0] - a[0]);
        std::array::from_fn(|j| a[j] + alpha * (b[j] - a[j]))
    }
}

impl AcousticField {
    /// Reconstruct pressure in the space between probes at a common observer time.
    pub fn pressure(&self, radius_m: f64, time_s: f64) -> f64 {
        let near = &self.probes[0];
        let t = time_s - (radius_m - near.radius_m) / self.c;
        near.at(t)[1] * near.radius_m / radius_m
    }

    pub fn validate(&self) -> Result<()> {
        let spec = &self.spectrum;
        ensure!(
            self.c > 0.
                && self.rho > 0.
                && self.radiation_j > 0.
                && self.extra_recovery_j == 0.
                && (0.0..1e-4).contains(&self.flux_error_fraction)
                && self.shell_m == self.probes[2].radius_m
                && self
                    .probes
                    .windows(2)
                    .all(|a| a[0].radius_m < a[1].radius_m)
                && spec.peak_hz > 0.
                && spec.f95_hz < spec.nyquist_hz
                && (spec.integrated_j / self.radiation_j - 1.).abs() < 1e-4,
            "Invalid acoustic field or radiated spectrum"
        );
        let invariant = self.probes[0].peak_pa * self.probes[0].radius_m;
        for p in &self.probes {
            ensure!(
                p.radius_m > 0.
                    && p.peak_pa > 0.
                    && p.peak_intensity_w_m2 > 0.
                    && (p.delay_s - p.radius_m / self.c).abs() < 1e-14
                    && (p.peak_pa * p.radius_m - invariant).abs() < 1e-9
                    && (p.outgoing_j - p.signed_j + p.reactive_delta_j).abs() < 1e-19
                    && (p.outgoing_j / self.radiation_j - 1.).abs()
                        <= self.flux_error_fraction + 1e-12
                    && p.samples.len() >= 2
                    && p.samples[0][0] == p.delay_s
                    && p.samples.windows(2).all(|a| a[0][0] < a[1][0])
                    && p.samples
                        .iter()
                        .all(|s| (s[1] * s[2] - s[3]).abs() < 1e-10 && s[4] >= 0.),
                "Acoustic probe fails propagation or energy check"
            );
        }
        Ok(())
    }
}
