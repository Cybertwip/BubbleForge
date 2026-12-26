//! Single-cell plasma sweeps. These cases never feed the live array ledger.
use super::{reading, theme::*, watts};
use crate::sim::DEFAULT_BUS_W;
use eframe::egui::*;
use serde::Deserialize;

const GOLD: Color32 = Color32::from_rgb(255, 215, 135);
const PROBE_M: f64 = 0.002;
const REFERENCE_W: f64 = DEFAULT_BUS_W as f64;

#[derive(Deserialize)]
struct Point {
    source_j: f64,
    heat_j: f64,
    pulse_s: f64,
    radius_m: f64,
    time_s: f64,
    stored_j: f64,
    volume_ratio: f64,
    bond: f64,
    zeta: f64,
    rise_m: f64,
    mach: f64,
    array_w: f64,
    peak: bool,
    status: String,
    trace: Vec<[f64; 2]>,
}

#[derive(Deserialize)]
struct Series {
    name: String,
    gravity_m_s2: f64,
    points: Vec<Point>,
}

#[derive(Deserialize)]
struct Sweep {
    initial_m: f64,
    capillary_m: f64,
    default_index: usize,
    studies: Vec<Series>,
}

pub(super) struct Study {
    data: Sweep,
    index: usize,
    shaped: bool,
    earth: bool,
    energy: bool,
}

impl Default for Study {
    fn default() -> Self {
        let data: Sweep = serde_json::from_str(include_str!("../../assets/expansion.json"))
            .expect("embedded plasma expansion sweep");
        Self {
            index: data.default_index,
            data,
            shaped: false,
            earth: true,
            energy: false,
        }
    }
}

// Use the same physical units on the controls, chart axes and readouts.
fn scale(x: f64, unit: &str, digits: usize) -> String {
    let (factor, prefix) = match x.abs() {
        0. => return format!("0 {unit}"),
        a if a >= 0.999999 => (1., ""),
        a if a >= 0.999999e-3 => (1e3, "m"),
        a if a >= 0.999999e-6 => (1e6, "µ"),
        a if a >= 0.999999e-9 => (1e9, "n"),
        _ => (1e12, "p"),
    };
    format!("{:.*} {prefix}{unit}", digits, factor * x)
}

impl Study {
    fn series(&self) -> &Series {
        &self.data.studies[usize::from(!self.earth) * 2 + usize::from(self.shaped)]
    }

    fn selected(&self) -> &Point {
        &self.series().points[self.index]
    }

    pub(super) fn capillary_scale(&mut self) {
        self.shaped = true;
        let distance = |p: &Point| (p.radius_m - self.data.capillary_m).abs();
        self.index = self
            .series()
            .points
            .iter()
            .enumerate()
            .filter(|(_, p)| p.peak)
            .min_by(|(_, a), (_, b)| distance(a).total_cmp(&distance(b)))
            .unwrap()
            .0;
    }

    pub(super) fn show(&mut self, ui: &mut Ui) {
        ui.horizontal_top(|ui| {
            ui.vertical(|ui| {
                ui.set_width(326.);
                card(ui, |ui| self.controls(ui));
                card(ui, |ui| self.gravity(ui));
            });
            ui.vertical(|ui| {
                ui.set_width(ui.available_width());
                card(ui, |ui| self.sweep(ui));
                card(ui, |ui| trajectory(ui, self.selected()));
            });
        });
    }

    fn controls(&mut self, ui: &mut Ui) {
        ui.spacing_mut().interact_size.y = 24.;
        heading(
            ui,
            "Plasma expansion",
            &format!("{:.0} µm SEED", self.data.initial_m * 1e6),
        );
        ui.columns(2, |cols| {
            for (i, title) in ["Short pulse", "Shaped pulse"].into_iter().enumerate() {
                let active = usize::from(self.shaped) == i;
                let color = if active { [BLUE, MINT][i] } else { LINE };
                let width = cols[i].available_width();
                if cols[i].add(button(title, color, width)).clicked() {
                    self.shaped = i == 1;
                }
            }
        });
        ui.horizontal(|ui| {
            label(ui, "GRAVITY");
            ui.selectable_value(&mut self.earth, true, "1 g");
            ui.selectable_value(&mut self.earth, false, "0 g");
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                if ui
                    .button("Reference")
                    .on_hover_text("Reset the plasma source energy, keeping pulse and gravity")
                    .clicked()
                {
                    self.index = self.data.default_index;
                }
            });
        });
        ui.spacing_mut().item_spacing.y = 4.;
        reading(
            ui,
            "Plasma source",
            scale(self.selected().source_j, "J", 3),
            GOLD,
        );
        let last = self.data.studies[0].points.len() - 1;
        ui.horizontal(|ui| {
            if ui.add_enabled(self.index > 0, Button::new("−")).clicked() {
                self.index -= 1;
            }
            ui.spacing_mut().slider_width = ui.available_width() - 50.;
            ui.add(Slider::new(&mut self.index, 0..=last).show_value(false))
                .on_hover_text("Select a solved plasma energy per cell");
            if ui
                .add_enabled(self.index < last, Button::new("+"))
                .clicked()
            {
                self.index += 1;
            }
        });
        ui.horizontal(|ui| {
            if ui
                .button("Near 24 W")
                .on_hover_text("The drive alone consumes the entire reference bus before controls")
                .clicked()
            {
                let gap = |p: &Point| (p.array_w - REFERENCE_W).abs();
                self.index = self
                    .series()
                    .points
                    .iter()
                    .enumerate()
                    .min_by(|(_, a), (_, b)| gap(a).total_cmp(&gap(b)))
                    .unwrap()
                    .0;
            }
            if ui
                .button("Capillary scale")
                .on_hover_text("Shaped pulse with a peak nearest the Earth capillary length")
                .clicked()
            {
                self.capillary_scale();
            }
        });
        let p = self.selected();
        reading(ui, "Injection window", scale(p.pulse_s, "s", 2), INK);
        reading(ui, "Heat injected", scale(p.heat_j, "J", 3), INK);
        ui.separator();
        let warning = !p.peak || p.status != "First peak";
        reading(
            ui,
            "Model screen",
            p.status.clone(),
            if warning { PEACH } else { MINT },
        );
        let full_bus = (p.array_w - REFERENCE_W).abs() < 1e-8;
        let over = p.array_w > REFERENCE_W;
        ui.columns(2, |cols| {
            for (col, cells) in cols.iter_mut().zip([224, 96]) {
                let power = p.array_w * cells as f64 / 224.;
                col.spacing_mut().item_spacing.y = 1.;
                label(col, &format!("{cells} CELLS × 8 Hz"));
                let color = if power >= REFERENCE_W - 1e-8 {
                    PEACH
                } else {
                    INK
                };
                col.colored_label(color, watts(power));
            }
        });
        ui.colored_label(
            if full_bus || over { PEACH } else { GRAY },
            if full_bus {
                "224 cells use all 24 W before controls."
            } else if p.array_w * 96. / 224. >= REFERENCE_W {
                "Both drives exceed the 24 W bus."
            } else if over {
                "224 cells exceed the 24 W bus."
            } else {
                "Drive includes 10% overhead."
            },
        )
        .on_hover_text(
            "Same 2 mm source sweep at two cell counts. Plasma and wave inputs plus 10% driver overhead. Feed and control losses excluded.",
        );
        if p.radius_m + p.rise_m.abs() >= PROBE_M {
            ui.colored_label(PEACH, "Reaches the 2 mm source position.");
        }
    }

    fn gravity(&self, ui: &mut Ui) {
        let p = self.selected();
        let g = self.series().gravity_m_s2;
        heading(ui, "Gravity", &format!("{g:.3} m/s²"));
        ui.spacing_mut().item_spacing.y = 4.;
        ui.spacing_mut().interact_size.y = 21.;
        reading(
            ui,
            "Bond number",
            format!("{:.5}", p.bond),
            if p.bond >= 1. { GOLD } else { BLUE },
        );
        reading(ui, "Hydrostatic ratio", format!("{:.2e}", p.zeta), INK);
        reading(ui, "Center rise", scale(p.rise_m, "m", 3), BLUE);
        reading(
            ui,
            "Max wall Mach",
            format!("{:.4}", p.mach),
            if p.peak { INK } else { PEACH },
        );
        ui.add_space(3.);
        ui.colored_label(GRAY, format!(
            "At 1 g, gravity and surface tension are comparable at {:.2} mm (Bo = 1). Center rise assumes no drag.",
            self.data.capillary_m * 1e3))
            .on_hover_text("The hydrostatic ratio compares the pressure change across one radius with ambient minus vapor pressure.");
    }

    fn sweep(&mut self, ui: &mut Ui) {
        ui.horizontal(|ui| {
            ui.label(RichText::new("Plasma energy sweep").size(19.).strong());
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                ui.selectable_value(&mut self.energy, true, "Cavity energy");
                ui.selectable_value(&mut self.energy, false, "Radius");
            });
        });
        let pair = &self.data.studies[if self.earth { 0..2 } else { 2..4 }];
        ui.horizontal(|ui| {
            for (series, color) in pair.iter().zip([BLUE, MINT]) {
                ui.colored_label(color, &series.name);
            }
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                label(ui, "OPEN CIRCLES  /  STOPPED BEFORE PEAK");
            });
        });
        sweep_chart(
            ui,
            pair,
            &mut self.index,
            self.shaped,
            self.energy,
            self.data.capillary_m,
        );
        let p = self.selected();
        ui.columns(3, |cols| {
            for (col, (title, value, color)) in cols.iter_mut().zip([
                (
                    if p.peak { "FIRST PEAK" } else { "LAST RADIUS" },
                    scale(p.radius_m, "m", 3),
                    if p.peak { BLUE } else { PEACH },
                ),
                (
                    "VOLUME / INITIAL  (R³)",
                    format!("{:.2} ×", p.volume_ratio),
                    INK,
                ),
                ("CAVITY ENERGY GAIN", scale(p.stored_j, "J", 3), MINT),
            ]) {
                col.spacing_mut().item_spacing.y = 2.;
                label(col, title);
                col.label(RichText::new(value).size(19.).color(color).strong());
            }
        });
    }
}

fn caption(p: &Painter, at: Pos2, align: Align2, s: &str, color: Color32) {
    p.text(at, align, s, FontId::monospace(12.), color);
}

fn chart_frame(ui: &mut Ui, height: f32, sense: Sense) -> (Painter, Rect, Response) {
    let (rect, response) = ui.allocate_exact_size(vec2(ui.available_width(), height), sense);
    let paint = ui.painter_at(rect);
    paint.rect_filled(rect, 8, BACK);
    let graph = Rect::from_min_max(rect.min + vec2(82., 18.), rect.max - vec2(38., 30.));
    (paint, graph, response)
}

fn sweep_chart(
    ui: &mut Ui,
    pair: &[Series],
    index: &mut usize,
    shaped: bool,
    energy: bool,
    capillary_m: f64,
) {
    let (paint, graph, response) = chart_frame(ui, 218., Sense::click_and_drag());
    let y_value = |p: &Point| if energy { p.stored_j } else { p.radius_m };
    let selected = &pair[usize::from(shaped)].points;
    let x_min = selected[0].source_j.log10();
    let x_max = selected.last().unwrap().source_j.log10();
    let x = |value: f64| {
        graph.left() + graph.width() * ((value.log10() - x_min) / (x_max - x_min)) as f32
    };
    let (lo, hi) = pair
        .iter()
        .flat_map(|s| &s.points)
        .map(y_value)
        .fold((f64::INFINITY, 0_f64), |(lo, hi), y| (lo.min(y), hi.max(y)));
    let y_min = lo.log10() - 0.1;
    let y_max = hi.log10() + 0.1;
    let y = |value: f64| {
        graph.bottom() - graph.height() * ((value.log10() - y_min) / (y_max - y_min)) as f32
    };

    if let Some(pos) = response.interact_pointer_pos() {
        let distance = |p: &Point| (x(p.source_j) - pos.x).abs();
        *index = selected
            .iter()
            .enumerate()
            .min_by(|(_, a), (_, b)| distance(a).total_cmp(&distance(b)))
            .unwrap()
            .0;
    }
    response
        .on_hover_cursor(CursorIcon::Crosshair)
        .on_hover_text("Drag to compare solved events at the same plasma source energy.");
    let grid = Stroke::new(0.75_f32, LINE);
    let stride = ((x_max - x_min) / 8.).ceil() as usize;
    for tick in (x_min.ceil() as i32..=x_max.floor() as i32).step_by(stride.max(1)) {
        let value = 10_f64.powi(tick);
        let at = x(value);
        paint.vline(at, graph.y_range(), grid);
        caption(
            &paint,
            pos2(at, graph.bottom() + 16.),
            Align2::CENTER_CENTER,
            &scale(value, "J", 0),
            GRAY,
        );
    }
    caption(
        &paint,
        pos2(graph.left() - 10., graph.bottom() + 16.),
        Align2::RIGHT_CENTER,
        "LOG / LOG",
        GOLD,
    );
    let stride = ((y_max - y_min) / 6.).ceil() as usize;
    for tick in (y_min.ceil() as i32..=y_max.floor() as i32).step_by(stride.max(1)) {
        let value = 10_f64.powi(tick);
        let at = y(value);
        paint.hline(graph.x_range(), at, grid);
        caption(
            &paint,
            pos2(graph.left() - 10., at),
            Align2::RIGHT_CENTER,
            &scale(value, if energy { "J" } else { "m" }, 0),
            GRAY,
        );
    }
    if !energy {
        for (level, offset, title, tint) in [
            (PROBE_M, 4., "2 mm SRC", PEACH),
            (capillary_m, -4., "1 g Bo=1", GOLD),
        ] {
            let at = y(level);
            paint.extend(Shape::dashed_line(
                &[pos2(graph.left(), at), pos2(graph.right(), at)],
                Stroke::new(1_f32, tint.gamma_multiply(0.75)),
                5.,
                5.,
            ));
            caption(
                &paint,
                pos2(graph.left() - 10., at + offset),
                Align2::RIGHT_CENTER,
                title,
                tint,
            );
        }
    }
    paint.vline(
        x(selected[*index].source_j),
        graph.y_range(),
        Stroke::new(1_f32, GOLD),
    );
    // Draw the active pulse last. A stopped integration gives one sampled
    // lower bound and must never be connected to the peak-radius curve.
    for active in [false, true] {
        let i = usize::from(shaped == active);
        let series = &pair[i];
        let tint = [BLUE, MINT][i];
        let color = if active {
            tint
        } else {
            tint.gamma_multiply(0.65)
        };
        let at = |p: &Point| pos2(x(p.source_j), y(y_value(p)));
        for points in series.points.windows(2) {
            if points.iter().all(|p| p.peak) {
                paint.line_segment(
                    [at(&points[0]), at(&points[1])],
                    Stroke::new(if active { 2.4_f32 } else { 1.5 }, color),
                );
            }
        }
        for point in &series.points {
            let r = if active { 3. } else { 2. };
            paint.circle_filled(at(point), r, if point.peak { color } else { BACK });
            if !point.peak {
                paint.circle_stroke(at(point), r, Stroke::new(1.4_f32, color));
            }
        }
    }
    let p = &selected[*index];
    paint.circle_stroke(
        pos2(x(p.source_j), y(y_value(p))),
        7.,
        Stroke::new(2_f32, GOLD),
    );
}

fn trajectory(ui: &mut Ui, p: &Point) {
    heading(
        ui,
        "Radius over time",
        &format!(
            "{}   /   {}",
            if p.peak { "FIRST PEAK" } else { "STOPPED" },
            scale(p.time_s, "s", 3)
        ),
    );
    let (paint, graph, _) = chart_frame(ui, 138., Sense::hover());
    let x = |time: f64| graph.left() + graph.width() * (time / p.time_s) as f32;
    let y = |radius: f64| graph.bottom() - graph.height() * (radius / p.radius_m) as f32;
    let grid = Stroke::new(0.75_f32, LINE);
    let heat = Rect::from_min_max(graph.min, pos2(x(p.pulse_s.min(p.time_s)), graph.bottom()));
    paint.rect_filled(heat, 0, Color32::from_rgb(48, 43, 42));
    for i in 0..=4 {
        let time = p.time_s * i as f64 / 4.;
        paint.vline(x(time), graph.y_range(), grid);
        caption(
            &paint,
            pos2(x(time), graph.bottom() + 16.),
            Align2::CENTER_CENTER,
            &scale(time, "s", 2),
            GRAY,
        );
    }
    for i in 0..=2 {
        let radius = p.radius_m * i as f64 / 2.;
        paint.hline(graph.x_range(), y(radius), grid);
        caption(
            &paint,
            pos2(graph.left() - 10., y(radius)),
            Align2::RIGHT_CENTER,
            &scale(radius, "m", 2),
            GRAY,
        );
    }
    paint.hline(heat.x_range(), heat.bottom(), Stroke::new(3_f32, GOLD));
    let points = p.trace.iter().map(|&[t, r]| pos2(x(t), y(r))).collect();
    paint.add(Shape::line(points, Stroke::new(2.5_f32, BLUE)));
    paint.circle_filled(graph.right_top(), 4., if p.peak { MINT } else { PEACH });
    ui.horizontal(|ui| {
        ui.colored_label(GOLD, "Injection window");
        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            label(ui, "POTENTIAL ONLY   /   NO ELECTRICAL RETURN CREDITED");
        });
    });
    ui.colored_label(
        GRAY,
        "Cavity potential includes pressure–volume work, surface energy and cold gas.",
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sweep_uses_a_common_energy_grid_and_real_trace_endpoints() {
        let study = Study::default();
        let data = &study.data;
        assert_eq!(data.studies.len(), 4);
        assert!(study.selected().peak && study.earth && !study.shaped);
        let grid = &study.series().points;
        assert!(grid.len() >= 2 && grid.windows(2).all(|p| p[0].source_j < p[1].source_j));
        for (i, series) in data.studies.iter().enumerate() {
            assert_eq!(series.gravity_m_s2 > 0., i < 2);
            assert_eq!(series.name.starts_with("Shaped"), i % 2 == 1);
            assert_eq!(series.points.len(), grid.len());
            for (p, reference) in series.points.iter().zip(grid) {
                assert_eq!(p.source_j, reference.source_j);
                assert!(p.source_j > 0. && p.stored_j > 0. && p.time_s > 0.);
                assert!(p.trace.len() > 1 && p.trace.windows(2).all(|w| w[0][0] < w[1][0]));
                let [t, r] = *p.trace.last().unwrap();
                assert!((t / p.time_s - 1.).abs() < 1e-9);
                assert!((r / p.radius_m - 1.).abs() < 1e-9);
                assert!(((r / data.initial_m).powi(3) / p.volume_ratio - 1.).abs() < 1e-9);
                if series.gravity_m_s2 == 0. {
                    assert_eq!((p.bond, p.rise_m, p.zeta), (0., 0., 0.));
                }
            }
        }
    }
}
