//! Return 5 instrument views. Horizontal distance is a fraction of a
//! switching phase, keeping both LC transfers visible even for long holds.
use super::{dashboard::compact_card, theme::*};
use crate::return5::{Cycle, Study};
use eframe::egui::*;
use std::collections::BTreeMap;

pub(super) const GOLD: Color32 = Color32::from_rgb(255, 215, 135);

pub(super) fn energy(j: f64) -> String {
    if j.abs() < 1e-15 {
        "0.00 µJ".into()
    } else if j.abs() < 1e-6 {
        format!("{:.2} nJ", j * 1e9)
    } else {
        format!("{:.2} µJ", j * 1e6)
    }
}

pub(super) fn duration(s: f64) -> String {
    if s >= 1. {
        format!("{s:.4} s")
    } else if s >= 1e-3 {
        format!("{:.3} ms", s * 1e3)
    } else {
        format!("{:.2} µs", s * 1e6)
    }
}

fn boundaries(sim: &Study) -> [f64; 5] {
    let c = sim.cycle();
    let start = c.half_s + c.hold_s;
    [0., c.half_s, start, start + c.half_s, sim.duration_s()]
}

fn width(sim: &Study) -> usize {
    if sim.is_train() || sim.is_loop() || sim.is_board() {
        4
    } else {
        3
    }
}

pub(super) fn position(sim: &Study) -> f64 {
    let t = sim.time_s();
    for (i, span) in boundaries(sim).windows(2).take(width(sim)).enumerate() {
        if t < span[1] {
            return i as f64 + (t - span[0]) / (span[1] - span[0]);
        }
    }
    width(sim) as f64
}

pub(super) fn seek(sim: &mut Study, p: f64) {
    let p = p.clamp(0., width(sim) as f64);
    let k = p.floor() as usize;
    let edges = boundaries(sim);
    sim.seek_s(if k >= width(sim) {
        sim.duration_s()
    } else {
        edges[k] + (p - k as f64) * (edges[k + 1] - edges[k])
    });
}

// Playback seconds are deliberately independent of physical seconds.
pub(super) fn advance_replay(sim: &mut Study, dt: f64) {
    let phases = width(sim) as f64;
    let p = position(sim)
        + dt / if sim.is_train() || sim.is_loop() || sim.is_board() {
            0.48
        } else {
            1.6
        };
    let advance = (p / phases).floor() as usize;
    if advance > sim.shot_count() - sim.shot() {
        sim.set_shot(sim.shot_count()).unwrap();
        sim.seek_s(sim.duration_s());
    } else {
        if advance > 0 {
            sim.set_shot(sim.shot() + advance).unwrap();
        }
        seek(sim, p.rem_euclid(phases));
    }
}

pub(super) fn losses(ui: &mut Ui, sim: &Study) {
    let c = sim.cycle();
    let s = sim.summary();
    heading(ui, "Pulse loss", &energy(s.loss_j));
    let items = if sim.is_board() {
        [
            ("Path", c.conduction_j, GOLD),
            ("Switch + TVS", sim.commutation_loss_j(), PEACH),
            ("Control", sim.pulse_control_loss_j(), BLUE),
            ("Bleeders", c.hold_loss_j, MINT),
        ]
    } else {
        [
            ("Diodes", c.diode_j, PEACH),
            ("Resistance", c.conduction_j, GOLD),
            ("C2 reset", c.reset_j, BLUE),
            ("Leakage", c.hold_loss_j + (c.final_j - s.remaining_j), MINT),
        ]
    };
    let (bar, _) = ui.allocate_exact_size(vec2(ui.available_width(), 8.), Sense::hover());
    let mut left = bar.left();
    for (_, v, color) in items {
        let right = left + bar.width() * (v / s.loss_j) as f32;
        ui.painter()
            .rect_filled(Rect::from_x_y_ranges(left..=right, bar.y_range()), 1, color);
        left = right;
    }
    let count = if ui.available_width() > 580. { 4 } else { 2 };
    for chunk in items.chunks(count) {
        ui.columns(count, |cols| {
            for (col, (name, v, color)) in cols.iter_mut().zip(chunk) {
                col.spacing_mut().item_spacing.y = 0.;
                col.label(RichText::new(*name).size(13.).color(GRAY));
                col.label(
                    RichText::new(energy(*v))
                        .size(14.)
                        .monospace()
                        .color(*color),
                );
            }
        });
    }
}

pub(super) fn circuit(ui: &mut Ui, sim: &Study, room: f32) {
    if sim.is_loop() || sim.is_board() {
        super::loop_view::transfer(ui, sim, room);
        return;
    }
    let c = sim.cycle();
    let [_, v1, v2, a] = sim.sample();
    let phase = sim.phase();
    let send = phase == "Send";
    let reclaim = phase == "Reclaim";
    let title = match phase {
        "Send" => "J2  1–2    /    SEND",
        "Hold" => "J2  OPEN    /    HOLD",
        "Reclaim" if a == 0. && peak(c, false).is_none() => "J2  2–3    /    D2 OFF",
        "Reclaim" => "J2  2–3    /    RECLAIM",
        "Reset" => "J3  1–2    /    RESET",
        _ => "J2  OPEN    /    COMPLETE",
    };
    ui.horizontal(|ui| {
        ui.label(RichText::new("Charge transfer").size(19.).strong());
        label(ui, title);
        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            label(ui, &format!("ELAPSED   {}", duration(sim.elapsed_s())));
        });
    });
    let (area, _) = ui.allocate_exact_size(
        vec2(ui.available_width(), 132. + room * 0.37),
        Sense::hover(),
    );
    let p = ui.painter_at(area);
    p.rect_filled(area, 8, BACK);
    let y = area.center().y;
    let text = |x, y, s: &str, size, color| {
        p.text(
            pos2(x, y),
            Align2::CENTER_CENTER,
            s,
            FontId::monospace(size),
            color,
        );
    };
    let pad = (area.width() * 0.17).clamp(112., 166.);
    for (x, name, cap, v, color) in [
        (area.left() + pad * 0.5 + 14., "C1", c.tank_f, v1, BLUE),
        (area.right() - pad * 0.5 - 14., "C2", c.load_f, v2, MINT),
    ] {
        let r = Rect::from_center_size(pos2(x, y), vec2(pad, area.height().min(154.) - 32.));
        p.rect_filled(r, 8, CARD);
        p.rect_stroke(
            r,
            8,
            Stroke::new(1_f32, color.gamma_multiply(0.55)),
            StrokeKind::Inside,
        );
        text(
            x,
            y - 26.,
            &format!("{name}  {:.1} µF", cap * 1e6),
            13.,
            GRAY,
        );
        text(x, y + 1., &format!("{v:.3} V"), 19., color);
        let bar = Rect::from_center_size(pos2(x, y + 27.), vec2(pad - 30., 7.));
        p.rect_filled(bar, 3, LINE);
        // Same energy scale for both reservoirs, including higher C2 voltages.
        let amount = 0.5 * cap * v * v / sim.summary().initial_j;
        p.rect_filled(
            Rect::from_min_size(bar.min, vec2(bar.width() * amount as f32, bar.height())),
            3,
            color,
        );
    }
    let x0 = area.left() + pad + 14.;
    let x1 = area.right() - pad - 14.;
    let x = |f: f32| x0 + (x1 - x0) * f;
    let line = |a, b, color| {
        p.line_segment([a, b], Stroke::new(2_f32, color));
    };
    let live = if send {
        BLUE
    } else if reclaim {
        MINT
    } else {
        GRAY
    };
    let center = x(0.205);
    let mut coil = vec![pos2(x0, y)];
    for turn in 0..4 {
        for j in 0..=16 {
            let th = std::f32::consts::PI * j as f32 / 16.;
            coil.push(pos2(
                center + (turn as f32 * 2. - 3. - th.cos()) * 10.,
                y - th.sin() * 13.,
            ));
        }
    }
    let pivot = pos2(x(0.407), y);
    coil.push(pivot);
    p.add(Shape::line(coil, Stroke::new(2.2_f32, live)));
    text(
        center,
        y - 35.,
        &format!("L1  {:.0} µH", c.inductance_h * 1e6),
        13.,
        GRAY,
    );
    text(center, y + 24., &format!("{:.2} mA", a * 1e3), 15., GOLD);
    p.circle_filled(pivot, 4., live);
    let offset = area.height().min(175.) * 0.206;
    let dy = if send {
        -offset
    } else if reclaim {
        offset
    } else {
        0.
    };
    line(pivot, pos2(x(0.515), y + dy), live);
    if !(send || reclaim) {
        text(x(0.456), y - 16., "J2", 12., GRAY);
    }
    for (d, name, active, accent) in [
        (1., "D1   SEND", send, BLUE),
        (-1., "D2   RECLAIM", reclaim, MINT),
    ] {
        let color = if active { accent } else { LINE };
        let sy = y - d * offset;
        let start = pos2(x(0.515), sy);
        let diode = pos2(x(0.71), sy);
        p.circle_filled(start, 4., if active { accent } else { GRAY });
        line(start, diode - vec2(10., 0.), color);
        line(diode + vec2(10., 0.), pos2(x(0.9), sy), color);
        line(pos2(x(0.9), sy), pos2(x(0.9), y), color);
        p.add(Shape::convex_polygon(
            vec![
                diode - vec2(d * 10., 11.),
                diode - vec2(d * 10., -11.),
                diode + vec2(d * 10., 0.),
            ],
            color,
            Stroke::NONE,
        ));
        line(
            diode + vec2(d * 10., 11.),
            diode + vec2(d * 10., -11.),
            color,
        );
        text(
            diode.x,
            sy - 20. * d,
            name,
            12.,
            if active { accent } else { GRAY },
        );
        if active && a.abs() > 1e-9 {
            // Travelling markers stop when the diode is cut off.
            let f = position(sim).fract() as f32;
            for j in 0..3 {
                let t = (f * 2. + j as f32 / 3.).fract();
                let point = pos2(x(0.71 + (t - 0.5) * 0.36 * d), sy);
                if (point.x - diode.x).abs() > 13. {
                    p.circle_filled(point, 3., INK);
                }
            }
        }
    }
    p.circle_filled(pos2(x(0.9), y), 3., live);
    line(pos2(x(0.9), y), pos2(x1, y), live);
    ui.horizontal(|ui| {
        let s = sim.summary();
        let margin = s.returned_j - s.loss_j;
        let message = if margin > 0. {
            "Return exceeds loss by"
        } else {
            "Loss exceeds return by"
        };
        ui.colored_label(
            if margin > 0. { MINT } else { PEACH },
            format!("{message} {}", energy(margin.abs())),
        );
        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            if let Some(miss) = sim.first_missed_target() {
                label(ui, &format!("FIRST ≤ 50%   /   PULSE {miss}"));
            } else {
                label(ui, "ENERGY BARS   /   SHARE OF PRECHARGE");
            }
        });
    });
}

fn peak(c: &Cycle, send: bool) -> Option<f64> {
    let sign = if send { 1. } else { -1. };
    c.trace
        .iter()
        .filter(|s| s[3] * sign > 1e-12)
        .max_by(|a, b| (a[3] * sign).total_cmp(&(b[3] * sign)))
        .map(|s| s[0])
}

pub(super) fn scope(ui: &mut Ui, sim: &mut Study, room: f32) -> bool {
    let c = sim.cycle();
    let mut changed = false;
    ui.horizontal(|ui| {
        ui.label(RichText::new("Transfer scope").size(19.).strong());
        ui.colored_label(BLUE, "C1");
        ui.colored_label(MINT, "C2");
        ui.colored_label(GOLD, "L1");
        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            for (name, t) in [
                ("Reclaim peak", peak(c, false)),
                ("Hold", Some(c.half_s + c.hold_s / 2.)),
                ("Send peak", peak(c, true)),
            ] {
                if ui.add_enabled(t.is_some(), Button::new(name)).clicked() {
                    sim.seek_s(t.unwrap());
                    changed = true;
                }
            }
        });
    });
    let (area, response) = ui.allocate_exact_size(
        vec2(
            ui.available_width(),
            if sim.is_loop() || sim.is_board() {
                141. + room * 0.53
            } else {
                158. + room * 0.57
            },
        ),
        Sense::click_and_drag(),
    );
    let p = ui.painter_at(area);
    p.rect_filled(area, 8, BACK);
    let graph = Rect::from_min_max(area.min + vec2(91., 28.), area.max - vec2(22., 26.));
    let count = width(sim);
    let x = |at: f64| graph.left() + graph.width() * (at / count as f64) as f32;
    let yv = |v: f64| graph.top() + graph.height() * 0.445 * (1. - (v / 10.) as f32);
    let yi = |a: f64| graph.bottom() - graph.height() * 0.207 * (1. + (a / c.peak_a) as f32);
    let grid = Stroke::new(0.8_f32, LINE);
    let text = |at, align, s: &str, color| {
        p.text(at, align, s, FontId::monospace(12.), color);
    };
    for (y, s) in [
        (yv(10.), "10 V".to_string()),
        (yv(5.), "5 V".into()),
        (yv(0.), "0 V".into()),
        (yi(c.peak_a), format!("{:.1} mA", c.peak_a * 1e3)),
        (yi(0.), "0 mA".into()),
        (yi(-c.peak_a), format!("{:.1} mA", -c.peak_a * 1e3)),
    ] {
        if graph.height() < 124. && y == yv(5.) {
            continue;
        }
        text(pos2(graph.left() - 8., y), Align2::RIGHT_CENTER, &s, GRAY);
        p.hline(graph.x_range(), y, grid);
    }
    let cursor = position(sim);
    let mut probe = sim.clone();
    let edges = boundaries(sim);
    for k in 0..count {
        let left = x(k as f64);
        let right = x(k as f64 + 1.);
        let mid = (left + right) * 0.5;
        let color = [BLUE, GRAY, MINT, PEACH][k];
        if cursor.floor() as usize == k {
            p.rect_filled(
                Rect::from_x_y_ranges(left..=right, graph.y_range()),
                0,
                color.gamma_multiply(0.065),
            );
        }
        text(
            pos2(mid, area.top() + 13.),
            Align2::CENTER_CENTER,
            [
                "SEND",
                "HOLD",
                "RECLAIM",
                if sim.is_board() { "REST" } else { "RESET" },
            ][k],
            color,
        );
        text(
            pos2(mid, area.bottom() - 13.),
            Align2::CENTER_CENTER,
            &duration(edges[k + 1] - edges[k]),
            GRAY,
        );
        p.vline(left, graph.y_range(), grid);
        let mut lines: [Vec<Pos2>; 3] = std::array::from_fn(|_| Vec::with_capacity(129));
        for j in 0..=128 {
            let u = k as f64 + j as f64 / 128.;
            seek(&mut probe, u);
            let [_, v1, v2, a] = probe.sample();
            for (line, y) in lines.iter_mut().zip([yv(v1), yv(v2), yi(a)]) {
                line.push(pos2(x(u), y));
            }
        }
        for (line, ink) in lines.into_iter().zip([BLUE, MINT, GOLD]) {
            p.add(Shape::line(line, Stroke::new(1.8_f32, ink)));
        }
    }
    p.vline(graph.right(), graph.y_range(), grid);
    if let Some(pos) = response.interact_pointer_pos() {
        seek(
            sim,
            ((pos.x - graph.left()) / graph.width()) as f64 * count as f64,
        );
        changed = true;
    }
    response
        .on_hover_cursor(CursorIcon::Crosshair)
        .on_hover_text("Drag to inspect. Each phase has its own time scale.");
    let at = x(position(sim));
    let [t, v1, v2, a] = sim.sample();
    p.vline(at, graph.y_range(), Stroke::new(1_f32, INK));
    for (y, color) in [(yv(v1), BLUE), (yv(v2), MINT), (yi(a), GOLD)] {
        p.circle_filled(pos2(at, y), 3.7, color);
    }
    ui.horizontal(|ui| {
        label(ui, "SCALED PHASES");
        ui.add_space(3.);
        label(ui, "PULSE TIME");
        ui.monospace(duration(t));
        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            let mut pos = position(sim);
            ui.spacing_mut().slider_width = ui.available_width() - 8.;
            if ui
                .add(
                    Slider::new(&mut pos, 0.0..=count as f64)
                        .show_value(false)
                        .smart_aim(false),
                )
                .changed()
            {
                seek(sim, pos);
                changed = true;
            }
        });
    });
    changed
}

pub(super) fn wiring(ui: &mut Ui, board: &mut Option<TextureHandle>, rev_b: bool) {
    let mut nets = BTreeMap::<_, Vec<String>>::new();
    let pins = if rev_b {
        include_str!("../../hardware/return5b/connections.csv")
    } else {
        include_str!("../../hardware/return5/connections.csv")
    };
    for row in pins.lines().skip(1) {
        let pin: Vec<_> = row.split(',').collect();
        let suffix = match pin[4] {
            "K" => " K",
            "A" => " A",
            _ => "",
        };
        nets.entry(pin[6])
            .or_default()
            .push(format!("{}.{}{suffix}", pin[0], pin[3]));
    }
    ui.columns(2,|cols|{
        compact_card(&mut cols[0],|ui|{
            heading(ui,"Return 5 wiring",if rev_b {"REV B    /    27 PARTS    /    56 PINS"} else {"12 PARTS    /    22 PINS"});
            for (net,pins) in nets {
                ui.separator();
                ui.horizontal_wrapped(|ui|{
                    ui.label(RichText::new(net).monospace().color(MINT));
                    for pin in pins {ui.monospace(pin);}
                });
            }
            ui.colored_label(GRAY, if rev_b {"TP3 = GND   ·   TP4 = FRET   ·   Keep returns separate"} else {"A = anode     K = cathode     TP3 = common return"});
        });
        compact_card(&mut cols[1],|ui|{
            heading(ui,"Board assembly","KICAD    /    UNVERIFIED");
            let texture=board.get_or_insert_with(||{
                let bytes:&[u8]=if rev_b {include_bytes!("../../docs/Return5B-3D.png")} else {include_bytes!("../../docs/Return5-3D.png")};
                let data=eframe::icon_data::from_png_bytes(bytes).expect("Return 5 render");
                ui.ctx().load_texture("Return5-PCB",ColorImage::from_rgba_unmultiplied([data.width as usize,data.height as usize],&data.rgba),TextureOptions::LINEAR)
            });
            ui.vertical_centered(|ui|{
                let size=texture.size_vec2();
                let scale=(ui.available_width()/size.x).min(306./size.y);
                ui.image((texture.id(),size*scale));
            });
            ui.colored_label(GRAY,"C1 has a nominal capacitance of 10 µF. The simulation uses 8 µF under bias in the reference case.");
        });
    });
    compact_card(ui, |ui| {
        if rev_b {
            heading(ui, "Timed transfer", "REV B    /    NO RECHARGE");
            ui.columns(4, |cols| {
                for (col, (title, text)) in cols.iter_mut().zip([
                    (
                        "01  SEND",
                        "Q1 and Q2 close. C1 transfers charge through L1 to C2.",
                    ),
                    (
                        "02  HOLD",
                        "U1 drives the gates low. D1 limits the voltage across L1.",
                    ),
                    (
                        "03  RECLAIM",
                        "The next gate pulse connects C2 to C1 through the same switches.",
                    ),
                    (
                        "04  REST",
                        "C2 retains charge. U2 monitors the floating control reservoir.",
                    ),
                ]) {
                    label(col, title);
                    col.label(text);
                }
            });
            return;
        }
        heading(ui, "Selector sequence", "J1 DISCONNECTED AFTER PRECHARGE");
        ui.columns(4, |cols| {
            for (col, (title, description)) in cols.iter_mut().zip([
                (
                    "01  SEND",
                    "J2 pins 1–2. L1 and D1 carry charge to the C2 load.",
                ),
                (
                    "02  HOLD",
                    "Open J2 at zero current. The tank and load leak during the hold.",
                ),
                (
                    "03  RECLAIM",
                    "J2 pins 2–3. D2 allows charge back to C1 until current stops.",
                ),
                (
                    "04  RESET",
                    "Open J2. Close J3 to clear C2 through R1. Reopen J3 before sending.",
                ),
            ]) {
                label(col, title);
                col.label(description);
            }
        });
    });
}
