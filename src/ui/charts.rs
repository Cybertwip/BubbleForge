//! The same sampled radial solution drives the replay and both synchronized traces.
use super::{Profile, Snapshot, joules, reading, theme::*, watts};
use crate::sim::Sample;
use eframe::egui::*;
use std::f32::consts::TAU;

const GOLD: Color32 = Color32::from_rgb(255, 215, 135);
const VIOLET: Color32 = Color32::from_rgb(183, 166, 255);

fn text(p: &Painter, at: Pos2, align: Align2, s: impl ToString, color: Color32, size: f32) {
    p.text(at, align, s.to_string(), FontId::monospace(size), color);
}

fn sample(op: &Profile, time: f64) -> Sample {
    let i = op.samples.partition_point(|s| s.time_us < time);
    let a = &op.samples[i.saturating_sub(1)];
    let b = &op.samples[i.min(op.samples.len() - 1)];
    let alpha = if b.time_us > a.time_us {
        (time - a.time_us) / (b.time_us - a.time_us)
    } else {
        0.
    };
    let interp = |a: f64, b: f64| a + (b - a) * alpha;
    Sample {
        time_us: time,
        radius_um: interp(a.radius_um, b.radius_um),
        pressure_pa: interp(a.pressure_pa, b.pressure_pa),
        plasma_pa: interp(a.plasma_pa, b.plasma_pa),
    }
}

fn shell(p: &Painter, c: Pos2, r: f32) {
    // Twelve groups of twelve pickup marks depict the shell's 144 channels.
    for i in 0..144 {
        let d = Vec2::angled(TAU * i as f32 / 144.);
        let major = i % 12 == 0;
        p.line_segment(
            [c + d * (r - 5.), c + d * (r + if major { 5. } else { 0. })],
            Stroke::new(
                if major { 2_f32 } else { 1_f32 },
                if major {
                    MINT
                } else {
                    Color32::from_rgb(50, 134, 134)
                },
            ),
        );
    }
    p.circle_stroke(c, r - 10., Stroke::new(1_f32, LINE));
}

fn bubble(p: &Painter, c: Pos2, r: f32, pressure: f64) {
    // Offset nested circles give the liquid interface a smooth specular falloff.
    let tint = |t: f32| {
        Color32::from_rgb(
            (23. + t * 23.) as u8,
            (59. + t * 70.) as u8,
            (110. + t * 102.) as u8,
        )
    };
    for i in 0..32 {
        let t = i as f32 / 32.;
        p.circle_filled(c + vec2(-0.3, -0.32) * r * t, r * (1. - t), tint(t));
    }
    p.circle_stroke(c, r, Stroke::new(2_f32, BLUE));
    for (start, end, ratio, stroke) in [(3.75, 4.48, 0.78, 3.5_f32), (0.55, 1.35, 0.87, 1.5_f32)] {
        let arc = (0..=24)
            .map(|i| c + Vec2::angled(start + (end - start) * i as f32 / 24.) * r * ratio)
            .collect();
        p.add(Shape::line(arc, Stroke::new(stroke, BLUE)));
    }
    for i in 0..12 {
        let d = Vec2::angled(TAU * i as f32 / 12.);
        p.circle_filled(c + d * (r + 5.), 2.2, MINT);
    }
    if pressure.abs() > 1000. {
        let length = ((pressure.abs() / 5000.).sqrt() as f32 * 3.).clamp(5., 17.);
        for i in 0..8 {
            let dir = Vec2::angled(TAU * (i as f32 + 0.5) / 8.);
            let forward = if pressure > 0. { -dir } else { dir };
            let inner = c + dir * (r + 10.);
            let start = if pressure > 0. {
                inner + dir * length
            } else {
                inner
            };
            p.arrow(start, forward * length, Stroke::new(1.4_f32, PEACH));
        }
    }
}

fn path(p: &Painter, a: Pos2, b: Pos2, color: Color32, phase: f32) {
    let at = |t: f32| pos2(lerp(a.x..=b.x, t), lerp(a.y..=b.y, t * t * (3. - 2. * t)));
    let line = (0..=24).map(|i| at(i as f32 / 24.)).collect();
    p.add(Shape::line(
        line,
        Stroke::new(1.4_f32, color.gamma_multiply(0.6)),
    ));
    p.circle_filled(at(phase.fract()), 3., color);
}

pub(super) fn chamber(ui: &mut Ui, op: &Profile, cell: u32, t: f64) -> Option<&'static str> {
    let (area, _) = ui.allocate_exact_size(vec2(ui.available_width(), 252.), Sense::hover());
    let p = ui.painter_at(area);
    p.rect_filled(area, 9, BACK);
    let c = area.center();
    let sample = sample(op, t);
    let radius = 47. * (sample.radius_um / op.radius_um) as f32;
    let r = 104.;
    let phase = (t / 13.) as f32;
    let width = (area.width() * 0.223).min(198.);
    let mut selected = None;
    let per_event = 1e9 / (224. * op.rate_hz as f64);

    for (i, (name, value, y, accent, part)) in [
        (
            "Preparation",
            format!("{:.0} nJ", op.pressure_uj * 1000.),
            -72.,
            PEACH,
            "DRV",
        ),
        (
            "Cosine wave",
            format!("{:.0} nJ", op.wave_uj * 1000.),
            0.,
            GOLD,
            "DRV",
        ),
        (
            "Thermal",
            format!("{:.0} nJ", op.plasma_uj * 1000.),
            72.,
            VIOLET,
            "DRV",
        ),
        (
            "Wall pickup",
            format!("{:.2} nJ", op.wall_w * per_event),
            -45.,
            MINT,
            "WALL",
        ),
        (
            "Shell",
            format!("{:.2} nJ", op.shell_w * per_event),
            45.,
            MINT,
            "RX",
        ),
    ]
    .into_iter()
    .enumerate()
    {
        let input = i < 3;
        let left = if input {
            area.left() + 16.
        } else {
            area.right() - width - 16.
        };
        let rect = Rect::from_min_size(pos2(left, c.y + y - 25.), vec2(width, 50.));
        let resp = ui
            .interact(rect, ui.id().with(("node", i)), Sense::click())
            .on_hover_cursor(CursorIcon::PointingHand)
            .on_hover_text(format!("Inspect {part}{cell} in Wiring"));
        if resp.clicked() {
            selected = Some(part);
        }
        let edge = c + vec2(if input { -1. } else { 1. }, y / 135.).normalized() * r;
        if input {
            path(&p, rect.right_center(), edge, accent, phase + i as f32 / 3.);
        } else {
            path(&p, edge, rect.left_center(), accent, phase + i as f32 / 2.);
        }
        p.rect_filled(rect, 7, if resp.hovered() { LINE } else { CARD });
        p.rect_stroke(
            rect,
            7,
            Stroke::new(1_f32, if resp.hovered() { accent } else { LINE }),
            StrokeKind::Inside,
        );
        let x = rect.left() + 12.;
        text(
            &p,
            pos2(x, rect.top() + 15.),
            Align2::LEFT_CENTER,
            name,
            GRAY,
            12.,
        );
        text(
            &p,
            pos2(x, rect.top() + 34.),
            Align2::LEFT_CENTER,
            value,
            accent,
            15.,
        );
    }
    shell(&p, c, r);
    p.circle_stroke(c, 47., Stroke::new(1_f32, LINE));
    bubble(&p, c, radius, sample.pressure_pa);
    let chamber = ui
        .interact(
            Rect::from_center_size(c, Vec2::splat(r * 2.)),
            ui.id().with("chamber"),
            Sense::click(),
        )
        .on_hover_cursor(CursorIcon::PointingHand)
        .on_hover_text("Probe this cell. The thin ring marks the equilibrium radius.");
    if chamber.clicked() {
        selected = Some("CELL");
    }
    if chamber.hovered() {
        p.circle_stroke(c, r + 6., Stroke::new(1_f32, MINT));
    }
    text(
        &p,
        pos2(c.x, area.bottom() - 10.),
        Align2::CENTER_CENTER,
        format!("{:.2} µm", sample.radius_um),
        BLUE,
        13.,
    );
    text(
        &p,
        pos2(area.right() - 16. - width / 2., area.top() + 21.),
        Align2::CENTER_CENTER,
        "RECTIFIED / EVENT",
        GRAY,
        11.,
    );
    text(
        &p,
        pos2(area.right() - 16. - width / 2., area.bottom() - 24.),
        Align2::CENTER_CENTER,
        format!("{:.2} nJ TOTAL", (op.wall_w + op.shell_w) * per_event),
        MINT,
        13.,
    );
    selected
}

pub(super) fn scope(ui: &mut Ui, op: &Profile, span: f64, cursor: f64) -> Option<f64> {
    let (area, response) =
        ui.allocate_exact_size(vec2(ui.available_width(), 221.), Sense::click_and_drag());
    let p = ui.painter_at(area);
    p.rect_filled(area, 9, BACK);
    let graph = Rect::from_min_max(area.min + vec2(60., 16.), area.max - vec2(24., 26.));
    let x = |t: f64| graph.left() + (t / span) as f32 * graph.width();
    let hit = response
        .interact_pointer_pos()
        .filter(|_| response.clicked() || response.dragged())
        .map(|pos| ((pos.x - graph.left()) / graph.width()).clamp(0., 1.) as f64 * span);
    response.on_hover_cursor(CursorIcon::Crosshair);
    let cursor = hit.unwrap_or(cursor);
    let sample = sample(op, cursor);
    let mut low = 0.0_f64;
    let mut high = 1.0_f64;
    for s in &op.samples {
        low = low.min(s.pressure_pa).min(s.plasma_pa);
        high = high.max(s.pressure_pa).max(s.plasma_pa);
    }
    let top = Rect::from_min_max(graph.min, pos2(graph.right(), graph.center().y - 9.));
    let bottom = Rect::from_min_max(pos2(graph.left(), graph.center().y + 9.), graph.max);
    let tmax = (op.max_um / 10.).ceil() * 10.;
    let tmin = (op.min_um / 10.).floor() * 10.;
    let r_y = |r: f64| top.bottom() - ((r - tmin) / (tmax - tmin)) as f32 * top.height();
    let p_y = |pa: f64| bottom.bottom() - ((pa - low) / (high - low)) as f32 * bottom.height();
    for i in 0..=5 {
        let time = i as f64 * span / 5.;
        let xx = x(time);
        p.vline(xx, graph.y_range(), Stroke::new(0.8_f32, LINE));
        text(
            &p,
            pos2(xx, graph.bottom() + 13.),
            Align2::CENTER_CENTER,
            format!("{time:.0}"),
            GRAY,
            11.,
        );
    }
    for (y, v) in [
        (top.top(), format!("{tmax:.0}")),
        (top.bottom(), format!("{tmin:.0}")),
        (bottom.top(), format!("{:.0}", high * 0.001)),
        (bottom.bottom(), format!("{:.0}", low * 0.001)),
    ] {
        p.hline(graph.x_range(), y, Stroke::new(0.8_f32, LINE));
        text(
            &p,
            pos2(graph.left() - 9., y),
            Align2::RIGHT_CENTER,
            v,
            GRAY,
            11.,
        );
    }
    text(
        &p,
        pos2(graph.left() - 9., top.center().y),
        Align2::RIGHT_CENTER,
        "µm",
        BLUE,
        12.,
    );
    text(
        &p,
        pos2(graph.left() - 9., bottom.center().y),
        Align2::RIGHT_CENTER,
        "kPa",
        PEACH,
        12.,
    );
    text(
        &p,
        pos2(graph.left() - 9., graph.bottom() + 13.),
        Align2::RIGHT_CENTER,
        "µs",
        GRAY,
        12.,
    );
    for y in [r_y(op.radius_um), p_y(0.)] {
        let row = [pos2(graph.left(), y), pos2(graph.right(), y)];
        p.extend(Shape::dashed_line(
            &row,
            Stroke::new(1_f32, GRAY.gamma_multiply(0.5)),
            4.,
            5.,
        ));
    }
    let data = p.with_clip_rect(p.clip_rect().intersect(graph.expand(1.)));
    let count = (op.samples.partition_point(|s| s.time_us < span) + 1).min(op.samples.len());
    for (i, (y, value, color)) in [
        (
            r_y(sample.radius_um),
            format!("{:.1} µm", sample.radius_um),
            BLUE,
        ),
        (
            p_y(sample.pressure_pa),
            format!("{:.1} kPa", sample.pressure_pa * 0.001),
            PEACH,
        ),
        (
            p_y(sample.plasma_pa),
            format!("{:.1} kPa", sample.plasma_pa * 0.001),
            MINT,
        ),
    ]
    .into_iter()
    .enumerate()
    {
        let points = op.samples[..count]
            .iter()
            .map(|s| {
                pos2(
                    x(s.time_us),
                    match i {
                        0 => r_y(s.radius_um),
                        1 => p_y(s.pressure_pa),
                        _ => p_y(s.plasma_pa),
                    },
                )
            })
            .collect();
        data.add(Shape::line(points, Stroke::new(1.9_f32, color)));
        p.circle_filled(pos2(x(cursor), y), 3.4, color);
        let px = if cursor < span * 0.6 {
            graph.right() - 8.
        } else {
            graph.left() + 104.
        };
        let py = if i == 0 {
            top.top() + 13.
        } else {
            bottom.top() + 13. + (i - 1) as f32 * 17.
        };
        p.rect_filled(
            Rect::from_min_size(pos2(px - 91., py - 8.), vec2(95., 16.)),
            3,
            BACK.gamma_multiply(0.88),
        );
        text(&p, pos2(px, py), Align2::RIGHT_CENTER, value, color, 12.);
    }
    p.vline(x(cursor), graph.y_range(), Stroke::new(1_f32, GOLD));
    hit
}

fn bar(ui: &mut Ui, name: &str, value: f64, max: f64, color: Color32) {
    let (rect, _) = ui.allocate_exact_size(vec2(ui.available_width(), 24.), Sense::hover());
    let p = ui.painter_at(rect);
    let l = rect.left() + 166.;
    let r = rect.right() - 133.;
    let y = rect.center().y;
    p.text(
        rect.left_center(),
        Align2::LEFT_CENTER,
        name,
        FontId::proportional(15.),
        INK,
    );
    text(
        &p,
        rect.right_center(),
        Align2::RIGHT_CENTER,
        watts(value),
        color,
        13.,
    );
    let track = Rect::from_min_max(pos2(l, y - 5.), pos2(r, y + 5.));
    p.rect_filled(track, 3, LINE);
    let fraction = (value / max.max(f64::EPSILON)).clamp(0., 1.) as f32;
    if fraction > 0. {
        p.rect_filled(
            Rect::from_min_size(track.min, vec2(track.width() * fraction, track.height())),
            3,
            color,
        );
    }
}

pub(super) fn ledger(ui: &mut Ui, op: &Profile, state: &Snapshot) {
    card(ui, |ui| {
        heading(ui, "Power balance", "DC TERMINALS    /    STEADY STATE");
        ui.columns(2, |columns| {
            reading(&mut columns[0], "Input", watts(op.source_w), INK);
            reading(&mut columns[1], "Main load", watts(op.main_load_w), INK);
        });
        ui.separator();
        let debit = op.pulse_w + op.controls_w + op.feed_loss_w;
        for (name, value, color) in [
            ("Distribution", op.feed_loss_w, PEACH),
            ("Drive + control loss", op.controls_w, PEACH),
            ("Cell excitation", op.pulse_w, GOLD),
            ("Useful return", op.useful_w, MINT),
            ("Remaining deficit", op.deficit_w, PEACH),
        ] {
            bar(ui, name, value, debit, color);
        }
        ui.separator();
        ui.colored_label(
            GRAY,
            format!(
                "Full scale is {}. The main load draws power directly from the bus.",
                watts(debit)
            ),
        );
    });
    card(ui, |ui| {
        heading(ui, "Recovery path", "224 CELLS    /    7 BANKS");
        let raw = op.wall_w + op.shell_w;
        ui.columns(2, |cols| {
            reading(&mut cols[0], "Wall", watts(op.wall_w), BLUE);
            reading(&mut cols[1], "Shell", watts(op.shell_w), BLUE);
        });
        bar(ui, "Rectified", raw, raw, BLUE);
        bar(ui, "After PMIC", op.managed_w, raw, MINT);
        bar(ui, "Steady return", op.useful_w, raw, MINT);
        reading(
            ui,
            "Useful share of cell input",
            format!("{:.3} %", 100. * op.useful_w / op.pulse_w),
            MINT,
        );
    });
    card(ui, |ui| {
        heading(
            ui,
            "Cumulative energy",
            &format!("COLD START    /    {:.2} s", op.startup_s),
        );
        ui.columns(2, |cols| {
            reading(&mut cols[0], "Input", joules(state.source_j), INK);
            reading(&mut cols[1], "Main load", joules(state.main_load_j), INK);
            reading(
                &mut cols[0],
                "Battery added",
                joules(state.battery_delta_j),
                MINT,
            );
            reading(&mut cols[1], "Auxiliary", joules(state.auxiliary_j), MINT);
            reading(&mut cols[0], "Net deficit", joules(state.deficit_j), PEACH);
            reading(
                &mut cols[1],
                "Residual",
                format!("{:.2e} J", state.residual_j),
                GRAY,
            );
        });
        ui.colored_label(
            GRAY,
            "The simulation excludes upstream generation and the initial battery charge.",
        );
    });
}
