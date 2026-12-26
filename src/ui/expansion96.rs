//! Independent, larger-chamber design trials at the Earth capillary length.
use super::{reading, theme::*};
use crate::sim::DEFAULT_BUS_W;
use eframe::egui::*;
use serde::Deserialize;

#[derive(Deserialize)]
struct Peak {
    source_j: f64,
    pulse_s: f64,
    heat_j: f64,
    radius_m: f64,
    time_s: f64,
    stored_j: f64,
    mach: f64,
    bond: f64,
    rise_m: f64,
}

#[derive(Deserialize)]
struct Trial {
    scale_m_s: f64,
    first_peak: Peak,
    drive_w_96: f64,
    drive_w_224: f64,
}

#[derive(Deserialize)]
struct Report {
    source_distance_m: f64,
    shell_radius_m: f64,
    trials: Vec<Trial>,
    selected_scale_m_s: f64,
}

#[derive(Deserialize)]
struct Power {
    receiver_bounds: Vec<ReceiverBound>,
}

#[derive(Deserialize)]
struct ReceiverBound {
    scale_m_s: f64,
    receiver_fraction_max: f64,
}

pub(super) struct Design {
    report: Report,
    ceilings: Vec<f64>,
    active: usize,
    nominal: usize,
}

impl Default for Design {
    fn default() -> Self {
        let report: Report =
            serde_json::from_str(include_str!("../../research/expansion_targets.json"))
                .expect("expanded chamber report");
        let power: Power =
            serde_json::from_str(include_str!("../../hardware/expansion96/power.json"))
                .expect("expanded chamber power budget");
        let ceilings = report
            .trials
            .iter()
            .map(|t| {
                power
                    .receiver_bounds
                    .iter()
                    .find(|b| b.scale_m_s == t.scale_m_s)
                    .expect("recovery bound for this pulse")
                    .receiver_fraction_max
            })
            .collect();
        let nominal = report
            .trials
            .iter()
            .position(|t| t.scale_m_s == report.selected_scale_m_s)
            .expect("selected expansion design");
        Self {
            report,
            ceilings,
            active: nominal,
            nominal,
        }
    }
}

fn power_color(watts: f64) -> Color32 {
    if watts >= f64::from(DEFAULT_BUS_W) {
        PEACH
    } else {
        INK
    }
}

impl Design {
    pub(super) fn select_window(&mut self, ui: &mut Ui) {
        let window = |trial: &Trial| format!("{:.3} µs", trial.first_peak.pulse_s * 1e6);
        ComboBox::from_id_salt("rack-window")
            .width(164.)
            .selected_text(window(&self.report.trials[self.active]))
            .show_ui(ui, |ui| {
                for (i, t) in self.report.trials.iter().enumerate() {
                    let label = if i == self.nominal {
                        format!("{}  ·  design", window(t))
                    } else {
                        window(t)
                    };
                    ui.selectable_value(&mut self.active, i, label);
                }
            });
    }

    pub(super) fn comparison(&self) -> super::dashboard::Comparison {
        let trial = &self.report.trials[self.active];
        let fraction = self.ceilings[self.active];
        let drive = trial.drive_w_96;
        super::dashboard::Comparison {
            fraction,
            values: [
                (
                    "PLASMA / CELL",
                    format!("{:.3} mJ", trial.first_peak.source_j * 1e3),
                    BLUE,
                ),
                ("DRIVE", format!("{drive:.3} W"), power_color(drive)),
                ("MAX RETURN", format!("{:.3} W", drive * fraction), INK),
                (
                    "MIN LOSS",
                    format!("{:.3} W", drive * (1. - fraction)),
                    PEACH,
                ),
            ],
        }
    }

    pub(super) fn show(&mut self, ui: &mut Ui) {
        ui.horizontal_top(|ui| {
            ui.vertical(|ui| {
                ui.set_width(326.);
                let t = &self.report.trials[self.active];
                let peak = &t.first_peak;
                card(ui, |ui| {
                    heading(ui, "Expansion 96", "3 × 32 CELLS");
                    ui.colored_label(GRAY, if self.active == self.nominal {
                        "Design point  ·  shaped plasma pulse"
                    } else { "Alternate pulse  ·  wiring unchanged" });
                    ui.spacing_mut().item_spacing.y = 4.;
                    ui.spacing_mut().interact_size.y = 24.;
                    reading(ui, "Plasma input", format!("{:.3} mJ", peak.source_j * 1e3), BLUE);
                    reading(ui, "Injection window", format!("{:.3} µs", peak.pulse_s * 1e6), INK);
                    reading(ui, "Heat injected", format!("{:.3} mJ", peak.heat_j * 1e3), INK);
                    ui.separator();
                    label(ui, "DRIVE POWER   /   8 Hz PER CELL");
                    for (name, watts) in [("96 cells", t.drive_w_96), ("224 cells", t.drive_w_224)] {
                        reading(ui, name, format!("{watts:.3} W"), power_color(watts));
                    }
                    ui.colored_label(GRAY, "Compared with a 24 W bus. Includes driver overhead. Controls, feed and main load are excluded.");
                });
                card(ui, |ui| {
                    heading(ui, "First peak", "1 g   /   ONE CELL");
                    ui.spacing_mut().item_spacing.y = 4.;
                    ui.spacing_mut().interact_size.y = 24.;
                    reading(ui, "Radius", format!("{:.3} mm", peak.radius_m * 1e3), BLUE);
                    reading(ui, "Time to peak", format!("{:.2} µs", peak.time_s * 1e6), INK);
                    reading(ui, "Cavity potential gain", format!("{:.3} mJ", peak.stored_j * 1e3), BLUE);
                    reading(ui, "Bond number", format!("{:.4}", peak.bond), INK);
                    reading(ui, "Center rise", format!("{:.2} nm", peak.rise_m * 1e9), INK);
                    reading(ui, "Max wall Mach", format!("{:.4}", peak.mach), INK);
                    ui.scope(|ui| {
                        reading(ui, "Recovery ceiling", format!("{:.2} %", self.ceilings[self.active] * 100.), PEACH);
                    }).response.on_hover_text(
                        "Upper bound on the fraction of drive energy returned. Driver overhead, incomplete coupling, cooling and viscosity are losses. The ceiling assumes all remaining energy is recoverable."
                    );
                    ui.separator();
                    ui.colored_label(PEACH, "Unvalidated chamber. The study ends before collapse and credits no electrical recovery.");
                });
            });
            ui.vertical(|ui| {
                ui.set_width(ui.available_width());
                card(ui, |ui| {
                    heading(ui, "Chamber section", "RADII TO SCALE   /   FIRST PEAK");
                    self.chamber(ui);
                });
                card(ui, |ui| self.trials(ui));
            });
        });
    }

    fn trials(&mut self, ui: &mut Ui) {
        ui.horizontal(|ui| {
            ui.label(RichText::new("Pulse duration trials").size(19.).strong());
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                if ui.button("Design point").clicked() {
                    self.active = self.nominal;
                }
                label(ui, "SELECT A WINDOW");
            });
        });
        ui.spacing_mut().item_spacing.y = 3.;
        ui.columns(5, |cols| {
            for (col, title) in cols.iter_mut().zip([
                "WINDOW",
                "PLASMA INPUT",
                "MAX MACH",
                "96 CELLS",
                "224 CELLS",
            ]) {
                label(col, title);
            }
        });
        for (i, t) in self.report.trials.iter().enumerate() {
            ui.columns(5, |cols| {
                let p = &t.first_peak;
                cols[0].selectable_value(&mut self.active, i, format!("{:.3} µs", p.pulse_s * 1e6));
                for (col, (value, color)) in cols[1..].iter_mut().zip([
                    (format!("{:.3} mJ", p.source_j * 1e3), INK),
                    (format!("{:.4}", p.mach), GRAY),
                    (format!("{:.3} W", t.drive_w_96), power_color(t.drive_w_96)),
                    (
                        format!("{:.3} W", t.drive_w_224),
                        power_color(t.drive_w_224),
                    ),
                ]) {
                    col.horizontal(|ui| {
                        ui.label(RichText::new(value).monospace().color(color));
                    });
                }
            });
        }
        ui.colored_label(
            GRAY,
            "All trials target the same radius. Alternate pulses may exceed bank or buffer limits.",
        );
    }

    fn chamber(&self, ui: &mut Ui) {
        let (rect, _) = ui.allocate_exact_size(vec2(ui.available_width(), 240.), Sense::hover());
        let paint = ui.painter_at(rect);
        paint.rect_filled(rect, 8, BACK);
        let center = rect.center();
        let shell = rect.height() * 0.43;
        let scale = shell / self.report.shell_radius_m as f32;
        let peak = &self.report.trials[self.active].first_peak;
        let radius = peak.radius_m as f32 * scale;
        let source = self.report.source_distance_m as f32 * scale;
        paint.circle_filled(center, shell, Color32::from_rgb(21, 45, 63));
        paint.circle_stroke(center, shell, Stroke::new(1.3_f32, MINT));
        for i in 0..144 {
            let ray = Vec2::angled(std::f32::consts::TAU * i as f32 / 144.);
            let extent = if i % 12 == 0 { 8. } else { 4. };
            paint.line_segment(
                [center + ray * shell, center + ray * (shell + extent)],
                Stroke::new(1.0_f32, MINT),
            );
        }
        let emitter = center - vec2(source, 0.);
        paint.extend(Shape::dashed_line(
            &[emitter, center],
            Stroke::new(1.4_f32, PEACH),
            5.,
            5.,
        ));
        paint.circle_filled(center, radius, Color32::from_rgb(50, 118, 195));
        paint.circle_stroke(center, radius, Stroke::new(1.6_f32, BLUE));
        paint.circle_filled(emitter, 4., PEACH);
        for (from, left, shift, title, metres, color) in [
            (
                emitter,
                true,
                0.,
                "Source distance",
                self.report.source_distance_m,
                PEACH,
            ),
            (
                center + Vec2::angled(-0.5) * shell,
                false,
                -54.,
                "Receiver shell",
                self.report.shell_radius_m,
                MINT,
            ),
            (
                center + Vec2::angled(0.7) * radius,
                false,
                54.,
                "Bubble at peak",
                peak.radius_m,
                BLUE,
            ),
        ] {
            let dir = if left { -1. } else { 1. };
            let place = center + vec2(dir * (shell + 59.), shift);
            let end = place - vec2(dir * 12., 0.);
            let elbow = end - vec2(dir * 32., 0.);
            paint.add(Shape::line(
                vec![from, elbow, end],
                Stroke::new(1.2_f32, color),
            ));
            let align = if left {
                Align2::RIGHT_CENTER
            } else {
                Align2::LEFT_CENTER
            };
            paint.text(
                place - vec2(0., 11.),
                align,
                title,
                FontId::proportional(15.),
                GRAY,
            );
            paint.text(
                place + vec2(0., 11.),
                align,
                format!("{:.3} mm", metres * 1e3),
                FontId::monospace(16.),
                color,
            );
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn selected_chamber_and_drive_match_the_trial_report() {
        let design = Design::default();
        let report = &design.report;
        let chosen = &report.trials[design.active];
        assert_eq!(design.ceilings.len(), report.trials.len());
        assert!(design.ceilings.iter().all(|f| (0.0..=1.0).contains(f)));
        assert!(chosen.drive_w_96 < f64::from(DEFAULT_BUS_W));
        assert!(chosen.drive_w_224 > f64::from(DEFAULT_BUS_W));
        assert!(report.shell_radius_m > report.source_distance_m);
        for t in &report.trials {
            let p = &t.first_peak;
            assert!(p.source_j >= chosen.first_peak.source_j);
            assert!(p.time_s > p.pulse_s && p.heat_j < p.source_j);
            assert!((p.bond - 1.).abs() < 1e-4);
            assert!(10. * (p.radius_m + p.rise_m.abs()) < report.source_distance_m);
            assert!((t.drive_w_224 * 96. / 224. - t.drive_w_96).abs() < 1e-9);
        }
    }
}
