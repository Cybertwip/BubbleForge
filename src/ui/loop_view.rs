//! Instrument views for the bidirectional transfer model.
use super::{
    recovery::{GOLD, duration, energy, position},
    theme::*,
};
use crate::recovery::Study;
use eframe::egui::*;
use std::f32::consts::{FRAC_PI_2, PI, TAU};

fn arc(center: Pos2, radius: f32, end: f32) -> Vec<Pos2> {
    let n = (128. * end).ceil().max(1.) as usize;
    (0..=n)
        .map(|i| center + Vec2::angled(TAU * end * i as f32 / n as f32 - FRAC_PI_2) * radius)
        .collect()
}

fn capacitor(
    p: &Painter,
    center: Pos2,
    radius: f32,
    color: Color32,
    name: &str,
    v: f64,
    joules: f64,
) {
    let amount = (joules / 100e-6).clamp(0., 1.) as f32;
    let scale = (radius / 65.).clamp(0.85, 1.16);
    // Both rings use the same 100 µJ scale, even when C2 rises above 5 V.
    for i in (1..=9).rev() {
        p.circle_stroke(
            center,
            radius,
            Stroke::new(
                3.8 + i as f32 * 2.4,
                color.gamma_multiply(0.016 + 0.013 * amount),
            ),
        );
    }
    p.circle_filled(center, radius, BACK);
    for k in 0..10 {
        let r = radius * (0.93 - 0.065 * k as f32);
        p.circle_filled(center, r, color.gamma_multiply(0.011 + 0.012 * amount));
    }
    for k in 0..60 {
        let u = k as f32 / 60.;
        let v = Vec2::angled(TAU * u - FRAC_PI_2);
        let major = k % 5 == 0;
        let ink = if u < amount {
            color.gamma_multiply(0.82)
        } else {
            LINE
        };
        p.line_segment(
            [
                center + v * (radius + 6.),
                center + v * (radius + if major { 12. } else { 8.5 }),
            ],
            Stroke::new(1.3_f32, ink),
        );
    }
    p.circle_stroke(center, radius, Stroke::new(4.5_f32, LINE));
    if amount > 0.00001 {
        let path = arc(center, radius, amount);
        let tip = *path.last().unwrap();
        p.add(Shape::line(path, Stroke::new(4.5_f32, color)));
        p.circle_filled(tip, 6., color.gamma_multiply(0.4));
        p.circle_filled(tip, 3.5, INK);
    }
    p.text(
        center - vec2(0., 24. * scale),
        Align2::CENTER_CENTER,
        name,
        FontId::monospace(12. * scale),
        GRAY,
    );
    p.text(
        center,
        Align2::CENTER_CENTER,
        format!("{v:.3} V"),
        FontId::proportional(23. * scale),
        color,
    );
    p.text(
        center + vec2(0., 24. * scale),
        Align2::CENTER_CENTER,
        energy(joules),
        FontId::monospace(12. * scale),
        INK,
    );
}

// Sample an evenly spaced sequence along the actual coil and wire polyline.
fn charge_markers(p: &Painter, points: &[Pos2], phase: f32, magnitude: f32, color: Color32) {
    let pitch = 48.;
    let mut distance = phase.rem_euclid(1.) * pitch;
    for segment in points.windows(2) {
        let delta = segment[1] - segment[0];
        let length = delta.length();
        while distance < length {
            let center = segment[0] + delta * (distance / length);
            let r = 1.5 + 1.65 * magnitude;
            p.circle_filled(center, 2.7 * r, color.gamma_multiply(0.12));
            p.circle_filled(center, 1.7 * r, color.gamma_multiply(0.25));
            p.circle_filled(center, r, INK);
            distance += pitch;
        }
        distance -= length;
    }
}

pub(super) fn transfer(ui: &mut Ui, sim: &Study, room: f32) {
    let c = sim.cycle();
    let [_, v1, v2, current] = sim.sample();
    let phase = sim.phase();
    let connected = sim.switch_closed();
    let live = match phase {
        "Send" => BLUE,
        "Reclaim" => MINT,
        "Reset" => PEACH,
        _ => GRAY,
    };
    ui.horizontal(|ui| {
        ui.label(RichText::new("Charge transfer").size(19.).strong());
        ui.add_space(4.);
        ui.label(RichText::new(phase.to_uppercase()).monospace().color(live));
        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            label(ui, &format!("ELAPSED    {}", duration(sim.elapsed_s())));
        });
    });
    let (area, res) = ui.allocate_exact_size(
        vec2(ui.available_width(), 157. + room * 0.415),
        Sense::hover(),
    );
    res.on_hover_text("Each ring shows capacitor energy on a 100 µJ scale. L1 stores magnetic energy during transfer.");
    let p = ui.painter_at(area);
    p.rect_filled(area, 9, BACK);
    let y = area.center().y;
    for i in 0..=(area.width() / 20.) as i32 {
        for j in 0..=(area.height() / 20.) as i32 {
            p.circle_filled(
                pos2(
                    area.left() + 10. + 20. * i as f32,
                    area.top() + 10. + 20. * j as f32,
                ),
                0.8,
                LINE.gamma_multiply(0.48),
            );
        }
    }
    let r = (area.height() * 0.5 - 21.)
        .min(90.)
        .min(area.width() * 0.116);
    let inset = (area.width() * 0.164).max(r + 26.);
    let left = pos2(area.left() + inset, y);
    let right = pos2(area.right() - inset, y);
    let start = left.x + r + 16.;
    let end = right.x - r - 16.;
    let x = |u: f32| start + (end - start) * u;
    let coil = x(0.34);
    let gate = x(0.72);
    let span = ((end - start) * 0.085).clamp(23., 42.);
    let mut path = vec![pos2(start, y)];
    for turn in 0..5 {
        for j in 0..=20 {
            let angle = PI * j as f32 / 20.;
            path.push(pos2(
                coil + (turn as f32 * 2. - 4. - angle.cos()) * 10.,
                y - angle.sin() * 16.,
            ));
        }
    }
    let pivot = pos2(gate - span, y);
    let tail = pos2(gate + span, y);
    let mut wire = path;
    wire.push(pivot);
    if connected {
        wire.extend([tail, pos2(end, y)]);
    } else {
        wire.push(pos2(tail.x - 5., y - 21.));
        p.line_segment([tail, pos2(end, y)], Stroke::new(2_f32, LINE));
    }
    let tint = if connected {
        live
    } else {
        GRAY.gamma_multiply(0.62)
    };
    for (width, opacity) in [(10., 0.04), (5., 0.11), (2., 1.)] {
        p.add(Shape::line(
            wire.clone(),
            Stroke::new(width as f32, tint.gamma_multiply(opacity)),
        ));
    }
    if connected && current.abs() > 1e-10 {
        let dir = if current > 0. { 1. } else { -1. };
        let progress = position(sim).fract() as f32;
        charge_markers(
            &p,
            &wire,
            dir * (1. - (PI * progress).cos()) * 1.65,
            (current.abs() / c.peak_a) as f32,
            live,
        );
    }
    for point in [pivot, tail] {
        p.circle(point, 3.8, BACK, Stroke::new(2_f32, tint));
    }
    capacitor(
        &p,
        left,
        r,
        BLUE,
        &format!("C1  {:.1} µF", c.tank_f * 1e6),
        v1,
        0.5 * c.tank_f * v1 * v1,
    );
    capacitor(
        &p,
        right,
        r,
        MINT,
        &format!("C2  {:.1} µF", c.load_f * 1e6),
        v2,
        0.5 * c.load_f * v2 * v2,
    );
    let offset = (area.height() * 0.22).min(53.);
    for (at, name, value, color) in [
        (
            coil,
            format!("L1   {:.0} µH", c.inductance_h * 1e6),
            format!("{:.2} mA", current * 1e3),
            GOLD,
        ),
        (
            gate,
            if sim.is_board() { "Q1 + Q2" } else { "SWITCH" }.into(),
            if connected { "Closed" } else { "Open" }.into(),
            tint,
        ),
    ] {
        p.text(
            pos2(at, y - offset),
            Align2::CENTER_CENTER,
            name,
            FontId::monospace(12.),
            GRAY,
        );
        p.text(
            pos2(at, y + offset - 7.),
            Align2::CENTER_CENTER,
            value,
            FontId::monospace(15.),
            color,
        );
    }
    ui.horizontal(|ui| {
        if sim.is_board() {
            ui.colored_label(
                if sim.is_idle() { PEACH } else { BLUE },
                format!(
                    "Control   {:.3} V    /    {:.2} V cutoff",
                    sim.control_v(),
                    sim.cutoff_v()
                ),
            );
        } else if sim.summary().sent_j < 1e-12 {
            ui.colored_label(PEACH, "Tank depleted   ·   Less than 1 pJ sent per pulse");
        } else if sim.is_ideal() {
            ui.colored_label(MINT, "Ideal limit   ·   Zero resistance and leakage");
        } else {
            let retention = sim.retention().unwrap();
            let half = (0.5_f64.ln() / retention.ln()).ceil();
            ui.colored_label(
                BLUE,
                format!("Half the initial energy remains by pulse {half:.0}"),
            );
        }
        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            label(
                ui,
                if sim.is_board() {
                    "J1 + J2 OPEN    /    C2 RETAINED"
                } else {
                    "5 V PRECHARGE    /    J1 OPEN"
                },
            );
        });
    });
}

/// Predict tank energy at pulse boundaries, not the fraction sent back by C2.
pub(super) fn retention_plot(ui: &mut Ui, sim: &Study) {
    const END: f64 = 200.;
    let active = sim.case_index();
    let colors = [MINT, BLUE, GOLD];
    heading(ui, "Tank retention", "200 PULSES");
    let (rect, response) = ui.allocate_exact_size(vec2(ui.available_width(), 51.), Sense::hover());
    let p = ui.painter_at(rect);
    p.rect_filled(rect, 5, BACK);
    let graph = rect.shrink2(vec2(5., 6.));
    let x = |fraction: f32| graph.left() + graph.width() * fraction;
    p.hline(
        graph.x_range(),
        graph.center().y,
        Stroke::new(0.8_f32, LINE),
    );
    let mut probe = sim.clone();
    let mut series = Vec::new();
    for (i, color) in colors.iter().enumerate() {
        probe.select_loop(i).unwrap();
        let k = probe.retention().unwrap();
        let point = |u: f32| {
            pos2(
                x(u),
                graph.bottom() - graph.height() * k.powf(END * u as f64) as f32,
            )
        };
        let curve = (0..=100).map(|j| point(j as f32 / 100.)).collect();
        let stroke = if i == active {
            Stroke::new(2.3_f32, *color)
        } else {
            Stroke::new(1.4_f32, color.gamma_multiply(0.68))
        };
        p.add(Shape::line(curve, stroke));
        series.push((probe.loop_name(i), k, *color));
        if i == active {
            let u = ((sim.shot() - 1) as f64 / END) as f32;
            if u <= 1. {
                p.circle_filled(point(u), 3.4, INK);
            }
        }
    }
    let n = response
        .hover_pos()
        .map_or(END, |pos| {
            f64::from(((pos.x - graph.left()) / graph.width()).clamp(0., 1.)) * END
        })
        .round();
    if response.hovered() {
        p.vline(
            x((n / END) as f32),
            graph.y_range(),
            Stroke::new(1_f32, GRAY),
        );
        response.on_hover_ui(|ui| {
            label(ui, &format!("AFTER {n:.0} PULSES"));
            for (name, k, col) in &series {
                ui.colored_label(*col, format!("{name}   {:.2} %", k.powf(n) * 100.));
            }
        });
    }
    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = 13.;
        for ((_, _, color), title) in series.iter().zip(["Ideal", "50 mΩ", "550 mΩ"]) {
            ui.colored_label(*color, RichText::new(title).size(13.));
        }
    });
}
