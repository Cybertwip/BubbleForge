//! Pressure map and synchronized hydrophone traces in observer time.
use super::{Panel, reading, theme::*};
use crate::field::AcousticField;
use eframe::egui::*;

const GOLD: Color32 = Color32::from_rgb(255, 215, 135);
const LILAC: Color32 = Color32::from_rgb(195, 170, 255);

pub(super) struct Map {
    profile: usize,
    span_us: f64,
    texture: TextureHandle,
}

impl Map {
    fn render(ctx: &Context, profile: usize, f: &AcousticField, span_us: f64) -> Self {
        let (width, height) = (1024, 160);
        let mut image = ColorImage::new([width, height], BACK);
        let first = &f.probes[0];
        for y in 0..height {
            let r = f.shell_m - (f.shell_m - first.radius_m) * y as f64 / (height - 1) as f64;
            for x in 0..width {
                let p = f.pressure(r, x as f64 * span_us * 1e-6 / (width - 1) as f64);
                let color = if p > 0. { PEACH } else { BLUE };
                // Signed square root makes the weaker shell front visible.
                let w = (p.abs() / first.peak_pa).sqrt().min(1.) as f32;
                let channel = |base: u8, tint: u8| lerp(base as f32..=tint as f32, w) as u8;
                image[(x, y)] = Color32::from_rgb(
                    channel(BACK.r(), color.r()),
                    channel(BACK.g(), color.g()),
                    channel(BACK.b(), color.b()),
                );
            }
        }
        Self {
            profile,
            span_us,
            texture: ctx.load_texture("radiated pressure", image, TextureOptions::LINEAR),
        }
    }
}

impl Panel {
    pub(super) fn field(&mut self, ui: &mut Ui) {
        let profile = self.sim.index();
        let f = &self.sim.op().acoustic_field;
        let span = self.window_us;
        if self
            .map
            .as_ref()
            .is_none_or(|m| m.profile != profile || m.span_us != span)
        {
            self.map = Some(Map::render(ui.ctx(), profile, f, span));
        }
        let texture = self.map.as_ref().unwrap().texture.id();
        card(ui, |ui| {
            ui.horizontal(|ui| {
                ui.label(RichText::new("Emitted field").size(20.).strong());
                ui.add_space(10.);
                label(ui, "PROBE");
                for (i, p) in f.probes.iter().enumerate() {
                    let name = if i == 2 {
                        format!("Shell  {:.3} mm", p.radius_m * 1e3)
                    } else {
                        format!("{:.0} mm", p.radius_m * 1e3)
                    };
                    ui.selectable_value(&mut self.field_probe, i, name);
                }
            });
            let probe = &f.probes[self.field_probe];
            ui.horizontal(|ui| {
                ui.colored_label(BLUE, format!("−{:.0} Pa", f.probes[0].peak_pa));
                label(ui, "0");
                ui.colored_label(PEACH, format!("+{:.0} Pa", f.probes[0].peak_pa));
                label(ui, "SQRT SCALE");
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    label(ui, &format!("TRAVEL   {:.3} µs", probe.delay_s * 1e6));
                });
            });
            let (area, response) =
                ui.allocate_exact_size(vec2(ui.available_width(), 304.), Sense::click_and_drag());
            let paint = ui.painter_at(area);
            paint.rect_filled(area, 8, BACK);
            let graph = Rect::from_min_max(area.min + vec2(76., 15.), area.max - vec2(22., 26.));
            let heat = Rect::from_min_size(graph.min, vec2(graph.width(), 92.));
            paint.image(
                texture,
                heat,
                Rect::from_min_max(Pos2::ZERO, pos2(1., 1.)),
                Color32::WHITE,
            );
            let x = |t: f64| graph.left() + graph.width() * (t / span) as f32;
            let text = |at: Pos2, align: Align2, s: String, color| {
                paint.text(at, align, s, FontId::monospace(11.5), color);
            };
            let tick =
                |y, s, color| text(pos2(graph.left() - 10., y), Align2::RIGHT_CENTER, s, color);
            for i in 0..=5 {
                let t = span * i as f64 / 5.;
                paint.vline(x(t), graph.y_range(), Stroke::new(0.8_f32, LINE));
                text(
                    pos2(x(t), graph.bottom() + 14.),
                    Align2::CENTER_CENTER,
                    format!("{t:.0}"),
                    GRAY,
                );
            }
            tick(graph.bottom() + 14., "µs".to_owned(), GRAY);
            for (i, p) in f.probes.iter().enumerate() {
                let y = heat.bottom()
                    - heat.height()
                        * ((p.radius_m - f.probes[0].radius_m) / (f.shell_m - f.probes[0].radius_m))
                            as f32;
                let active = i == self.field_probe;
                tick(
                    y,
                    format!("{:.2} mm", p.radius_m * 1e3),
                    if active { MINT } else { GRAY },
                );
                if active {
                    paint.extend(Shape::dashed_line(
                        &[pos2(heat.left(), y), pos2(heat.right(), y)],
                        Stroke::new(1_f32, MINT),
                        4.,
                        5.,
                    ));
                }
            }
            if let Some(pos) = response
                .interact_pointer_pos()
                .filter(|_| response.dragged() || response.clicked())
            {
                if heat.contains(pos) {
                    let r = f.shell_m
                        - (f.shell_m - f.probes[0].radius_m)
                            * f64::from((pos.y - heat.top()) / heat.height());
                    self.field_probe = f
                        .probes
                        .iter()
                        .enumerate()
                        .min_by(|(_, a), (_, b)| {
                            (a.radius_m - r).abs().total_cmp(&(b.radius_m - r).abs())
                        })
                        .unwrap()
                        .0;
                }
                self.cursor_us =
                    ((pos.x - graph.left()) / graph.width()).clamp(0., 1.) as f64 * span;
                self.running = false;
            }
            response.on_hover_cursor(CursorIcon::Crosshair);
            let now = probe.at(self.cursor_us * 1e-6);
            let data = paint.with_clip_rect(paint.clip_rect().intersect(graph.expand(1.)));
            for (i, (col, unit, color)) in [(1, "Pa", BLUE), (3, "W/m²", LILAC)]
                .into_iter()
                .enumerate()
            {
                let top = heat.bottom() + 16. + i as f32 * 84.;
                let (lo, hi) = probe
                    .samples
                    .iter()
                    .fold((0_f64, 0_f64), |(a, b), s| (a.min(s[col]), b.max(s[col])));
                let y = |v: f64| top + 64. * ((hi - v) / (hi - lo)) as f32;
                for v in [hi, lo] {
                    tick(
                        y(v),
                        if col == 1 {
                            format!("{v:.0}")
                        } else {
                            format!("{v:.3}")
                        },
                        GRAY,
                    );
                }
                tick(top + 32., unit.to_owned(), color);
                paint.hline(graph.x_range(), y(0.), Stroke::new(1_f32, LINE));
                let mut pts = vec![pos2(x(0.), y(0.)), pos2(x(probe.delay_s * 1e6), y(0.))];
                for row in &probe.samples {
                    pts.push(pos2(x(row[0] * 1e6), y(row[col])));
                    if row[0] * 1e6 > span {
                        break;
                    }
                }
                data.add(Shape::line(pts, Stroke::new(1.8_f32, color)));
                paint.circle_filled(pos2(x(self.cursor_us), y(now[col])), 3.3, color);
            }
            paint.vline(x(self.cursor_us), graph.y_range(), Stroke::new(1_f32, GOLD));
            ui.horizontal(|ui| {
                ui.colored_label(GOLD, format!("{:.2} µs", self.cursor_us));
                for (caption, col) in [("Peak pressure", 1), ("Peak inward flux", 3)] {
                    if ui.button(caption).clicked() {
                        let score = |row: &[f64; 5]| if col == 1 { row[1].abs() } else { -row[3] };
                        let peak = probe
                            .samples
                            .iter()
                            .max_by(|a, b| score(a).total_cmp(&score(b)))
                            .unwrap();
                        self.cursor_us = peak[0] * 1e6;
                        self.window_us = self.window_us.max(self.cursor_us * 1.2);
                        self.running = false;
                    }
                }
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    label(ui, "DRAG TO INSPECT")
                });
            });
            ui.spacing_mut().item_spacing.x = 36.;
            ui.columns(2, |cols| {
                reading(&mut cols[0], "Pressure", format!("{:.2} Pa", now[1]), BLUE);
                reading(
                    &mut cols[0],
                    "Signed flux",
                    format!("{:.5} W/m²", now[3]),
                    LILAC,
                );
                reading(
                    &mut cols[1],
                    "Radial velocity",
                    format!("{:.4} mm/s", now[2] * 1e3),
                    INK,
                );
                reading(
                    &mut cols[1],
                    "Energy density",
                    format!("{:.5} mJ/m³", now[4] * 1e3),
                    INK,
                );
            });
        });
        card(ui, |ui| {
            heading(
                ui,
                "Radiation per event",
                &format!("{:.4} nJ   /   ONE CELL", f.radiation_j * 1e9),
            );
            let spec = &f.spectrum;
            ui.spacing_mut().item_spacing.x = 36.;
            ui.columns(2, |cols| {
                reading(
                    &mut cols[0],
                    "Dominant frequency",
                    format!("{:.2} kHz", spec.peak_hz * 1e-3),
                    MINT,
                );
                reading(
                    &mut cols[0],
                    "95% below",
                    format!("{:.2} kHz", spec.f95_hz * 1e-3),
                    INK,
                );
                reading(
                    &mut cols[1],
                    "Compactness at 95%",
                    format!("ka = {:.3}", spec.ka95),
                    INK,
                );
                reading(
                    &mut cols[1],
                    "Flux mismatch",
                    format!("{:.2} ppm", f.flux_error_fraction * 1e6),
                    MINT,
                );
            });
            ui.colored_label(GRAY,"Local flux can reverse in lossless water. The receiver counts radiated energy once.");
        });
    }
}
