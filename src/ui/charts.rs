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

pub(super) fn chamber(
    ui: &mut Ui,
    op: &Profile,
    cell: u32,
    t: f64,
    height: f32,
) -> Option<&'static str> {
    let (area, _) = ui.allocate_exact_size(vec2(ui.available_width(), height), Sense::hover());
    let p = ui.painter_at(area);
    p.rect_filled(area, 9, BACK);
    let c = area.center();
    let sample = sample(op, t);
    let r = height / 2. - 22.;
    let equilibrium = r * 47. / 104.;
    let radius = equilibrium * (sample.radius_um / op.radius_um) as f32;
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
        let y = y * height / 252.;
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
    p.circle_stroke(c, equilibrium, Stroke::new(1_f32, LINE));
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

pub(super) fn scope(ui: &mut Ui, op: &Profile, span: f64, cursor: f64, height: f32) -> Option<f64> {
    let (area, response) =
        ui.allocate_exact_size(vec2(ui.available_width(), height), Sense::click_and_drag());
    let p = ui.painter_at(area);
    p.rect_filled(area, 9, BACK);
    let graph = Rect::from_min_max(area.min + vec2(54., 12.), area.max - vec2(98., 28.));
    let x = |t: f64| graph.left() + (t / span) as f32 * graph.width();
    let hit = response
        .interact_pointer_pos()
        .filter(|_| response.clicked() || response.dragged())
        .map(|pos| ((pos.x - graph.left()) / graph.width()).clamp(0., 1.) as f64 * span);
    response.on_hover_cursor(CursorIcon::Crosshair);
    let cursor = hit.unwrap_or(cursor);
    let current = sample(op, cursor);
    for i in 0..=5 {
        let time = i as f64 * span / 5.;
        let xx = x(time);
        p.vline(xx, graph.y_range(), Stroke::new(0.8_f32, LINE));
        text(
            &p,
            pos2(xx, graph.bottom() + 15.),
            Align2::CENTER_CENTER,
            format!("{time:.0}"),
            GRAY,
            11.,
        );
    }
    text(
        &p,
        pos2(graph.left() - 10., graph.bottom() + 15.),
        Align2::RIGHT_CENTER,
        "µs",
        GRAY,
        12.,
    );

    // A shared pressure scale would hide the weaker incident wave under
    // the thermal peak. Each trace has its own labelled vertical range.
    let count = (op.samples.partition_point(|s| s.time_us < span) + 1).min(op.samples.len());
    let height = (graph.height() - 34.) / 3.;
    for (i, (color, unit, baseline)) in [
        (BLUE, "µm", op.radius_um),
        (PEACH, "kPa", 0.),
        (MINT, "kPa", 0.),
    ]
    .into_iter()
    .enumerate()
    {
        let value = |s: &Sample| match i {
            0 => s.radius_um,
            1 => s.pressure_pa * 0.001,
            _ => s.plasma_pa * 0.001,
        };
        let step = if i == 1 { 5. } else { 10. };
        let (low, high) = op
            .samples
            .iter()
            .map(value)
            .fold((baseline, baseline), |(lo, hi), v| (lo.min(v), hi.max(v)));
        let min = (low / step).floor() * step;
        let max = ((high / step).ceil() * step).max(min + step);
        let top = graph.top() + i as f32 * (height + 17.);
        let y = |v: f64| top + height * ((max - v) / (max - min)) as f32;
        for v in [min, max] {
            p.hline(graph.x_range(), y(v), Stroke::new(0.8_f32, LINE));
            text(
                &p,
                pos2(graph.left() - 9., y(v)),
                Align2::RIGHT_CENTER,
                format!("{v:.0}"),
                GRAY,
                11.,
            );
        }
        text(
            &p,
            pos2(graph.left() - 9., top + height / 2.),
            Align2::RIGHT_CENTER,
            unit,
            color,
            12.,
        );
        if baseline > min && baseline < max {
            let row = [
                pos2(graph.left(), y(baseline)),
                pos2(graph.right(), y(baseline)),
            ];
            p.extend(Shape::dashed_line(
                &row,
                Stroke::new(1_f32, GRAY.gamma_multiply(0.5)),
                4.,
                5.,
            ));
        }
        let data = p.with_clip_rect(p.clip_rect().intersect(graph.expand(1.)));
        let points = op.samples[..count]
            .iter()
            .map(|s| pos2(x(s.time_us), y(value(s))))
            .collect();
        data.add(Shape::line(points, Stroke::new(1.9_f32, color)));
        let reading = value(&current);
        p.circle_filled(pos2(x(cursor), y(reading)), 3.4, color);
        let reading = if reading.abs() < 0.05 { 0. } else { reading };
        text(
            &p,
            pos2(area.right() - 11., top + height / 2.),
            Align2::RIGHT_CENTER,
            format!("{reading:.1} {unit}"),
            color,
            12.,
        );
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
    ui.spacing_mut().interact_size.y = 23.;
    ui.spacing_mut().item_spacing = vec2(44., 6.);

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
                "Loss is {:.5}% of input. Even perfect pulse recovery leaves {} of feed and control losses.",
                op.loss_pct, watts(op.feed_loss_w + op.controls_w)
            ),
        );
    });
    card(ui, |ui| {
        heading(
            ui,
            "Recovery path",
            &format!(
                "{:.0} µm RADIUS    /    {:.3} µJ PER EVENT",
                op.radius_um,
                op.event_uj()
            ),
        );
        let raw = op.wall_w + op.shell_w;
        ui.columns(2, |cols| {
            reading(&mut cols[0], "Wall", watts(op.wall_w), BLUE);
            reading(&mut cols[1], "Shell", watts(op.shell_w), BLUE);
        });
        bar(ui, "Rectified", raw, raw, BLUE);
        bar(ui, "Shared PM1", op.managed_w, raw, MINT);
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

/// Vary contact resistance independently of the running simulation.
pub(super) fn feed(ui: &mut Ui, op: &Profile, study_milliohm: &mut f64) -> Option<&'static str> {
    let f = &op.distribution;
    let mut probe = None;
    ui.spacing_mut().interact_size.y = 23.;
    ui.spacing_mut().item_spacing.y = 6.;
    card(ui, |ui| {
        heading(
            ui,
            "External copper feed",
            "J1    /    F1    /    MON1    /    FAN1    /    HUB1",
        );
        ui.horizontal(|ui| {
            if ui.button("Probe FAN1").clicked() {
                probe = Some("FAN1");
            }
            ui.label(
                RichText::new(format!(
                    "{} pairs     {:.0} mm × {:.0} mm² per bar     {:.0} °C",
                    f.pairs, f.length_mm, f.area_mm2, f.copper_c
                ))
                .color(GRAY),
            );
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                if ui.button("Probe HUB1").clicked() {
                    probe = Some("HUB1");
                }
            });
        });
        let (area, _) = ui.allocate_exact_size(vec2(ui.available_width(), 186.), Sense::hover());
        let p = ui.painter_at(area);
        p.rect_filled(area, 9, BACK);
        let l = area.left() + 91.;
        let r = area.right() - 91.;
        for i in 0..f.pairs {
            let y = area.top() + 16. + (area.height() - 32.) * i as f32 / (f.pairs - 1) as f32;
            for (forward, color, base, offset) in
                [(true, MINT, "SUP", -3.), (false, BLUE, "RET", 3.)]
            {
                let y = y + offset;
                let (start, end, dir) = if forward { (l, r, 1.) } else { (r, l, -1.) };
                p.line_segment(
                    [pos2(start, y), pos2(end, y)],
                    Stroke::new(1.2_f32, color.gamma_multiply(0.7)),
                );
                let middle = area.center().x + dir * 34.;
                p.arrow(
                    pos2(middle - dir * 23., y),
                    vec2(dir * 23., 0.),
                    Stroke::new(1.6_f32, color),
                );
                for x in [start, end] {
                    p.circle_filled(pos2(x, y), 2.1, color);
                }
                text(
                    &p,
                    pos2(start - dir * 40., y - offset),
                    Align2::CENTER_CENTER,
                    format!("{base}{}", i + 1),
                    color,
                    12.,
                );
            }
        }
        ui.horizontal(|ui| {
            ui.colored_label(MINT, "Supply");
            ui.colored_label(BLUE, "Return");
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                label(
                    ui,
                    &format!(
                        "{:.2} mA PER PAIR    /    {:.2} µΩ PER BAR",
                        f.lane_a * 1e3,
                        f.single_bar_ohm * 1e6
                    ),
                );
            });
        });
    });
    card(ui, |ui| {
        heading(
            ui,
            "Feed loss",
            &format!("MODEL    /    {:.5} mΩ TOTAL", f.path_ohm * 1e3),
        );
        bar(ui, "Shared path", f.common_w, op.feed_loss_w, PEACH);
        bar(ui, "Copper pairs", f.parallel_w, op.feed_loss_w, BLUE);
        bar(ui, "Monitor + leakage", f.bias_w, op.feed_loss_w, GOLD);
        reading(ui, "Total feed loss", watts(op.feed_loss_w), PEACH);
    });
    card(ui, |ui| {
        heading(ui, "Shared resistance", "WHAT IF    /    LEDGER UNCHANGED");
        ui.colored_label(GRAY, "All eight pairs share the fuse, contacts and junctions. The assumed 0.50 mΩ needs measurement.");
        ui.horizontal(|ui| {
            ui.spacing_mut().slider_width = ui.available_width() - 322.;
            ui.add(
                Slider::new(study_milliohm, 0.5..=30.)
                    .step_by(0.01)
                    .fixed_decimals(2)
                    .suffix(" mΩ"),
            );
            if ui.button("Fuse study").on_hover_text("Add a published 22.7 mΩ cold fuse to a 0.5 mΩ contact budget. This is a sensitivity example.").clicked(){
                *study_milliohm = 23.2;
            }
            if ui.button("Use model").clicked() {
                *study_milliohm = f.common_ohm * 1e3;
            }
        });
        let loss = f.study_loss_w(*study_milliohm);
        let total = loss + op.deficit_w - op.feed_loss_w;
        ui.separator();
        ui.columns(2, |cols| {
            reading(&mut cols[0], "Feed loss", watts(loss), GOLD);
            reading(&mut cols[1], "System deficit", watts(total), PEACH);
        });
        ui.colored_label(
            GRAY,
            format!(
                "The bus still supplies {} W. Useful recovery stays at {}.",
                f.bus_w,
                watts(op.useful_w)
            ),
        );
    });
    probe
}
