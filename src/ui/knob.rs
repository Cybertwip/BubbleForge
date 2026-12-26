// Rotary control adapted from the Magnos panel.
use super::theme::*;
use eframe::egui::*;
use std::{f32::consts::PI, ops::RangeInclusive};
pub fn show(
    ui: &mut Ui,
    name: &str,
    value: &mut f64,
    range: RangeInclusive<f64>,
    suffix: &str,
    accent: Color32,
) {
    let (lo, hi) = (*range.start(), *range.end());
    ui.vertical_centered(|ui| {
        ui.spacing_mut().item_spacing.y = 3.;
        label(ui, name);
        let (rect, response) = ui.allocate_exact_size(vec2(84., 78.), Sense::click_and_drag());
        if response.clicked() || response.drag_started() {
            response.request_focus();
        }
        let delta = response.drag_delta();
        let fine = if ui.input(|i| i.modifiers.shift) {
            0.1
        } else {
            1.
        };
        *value = (*value + f64::from(delta.x - delta.y) * fine * (hi - lo) / 200.).clamp(lo, hi);
        if response.has_focus() {
            let step = ui.input(|i| {
                i32::from(i.key_pressed(Key::ArrowUp) || i.key_pressed(Key::ArrowRight))
                    - i32::from(i.key_pressed(Key::ArrowDown) || i.key_pressed(Key::ArrowLeft))
            });
            *value = (*value + step as f64 * fine).clamp(lo, hi);
        }
        paint(
            ui.painter(),
            rect,
            ((*value - lo) / (hi - lo)) as f32,
            accent,
            response.hovered() || response.has_focus(),
        );
        response
            .on_hover_cursor(CursorIcon::ResizeVertical)
            .on_hover_text("Drag vertically. Shift for fine control. Arrow keys adjust by one.");
        ui.spacing_mut().interact_size.x = 108.;
        ui.add(
            DragValue::new(value)
                .range(range)
                .fixed_decimals(2)
                .speed(0.05)
                .suffix(suffix)
                .update_while_editing(false),
        );
    });
}
fn paint(p: &Painter, rect: Rect, t: f32, accent: Color32, highlight: bool) {
    let center = rect.min + vec2(42.0, 41.0);
    let direction = |fraction: f32| Vec2::angled(PI * (0.75 + 1.5 * fraction));
    for n in 0..=20 {
        let mark = n as f32 / 20.0;
        let dir = direction(mark);
        let major = n % 5 == 0;
        p.line_segment(
            [
                center + dir * 36.0,
                center + dir * if major { 41.0 } else { 38.0 },
            ],
            Stroke::new(1.0_f32, if mark <= t { accent } else { GRAY }),
        );
    }
    let arc = |end: f32, color| {
        let points = (0..=64)
            .map(|n| center + direction(end * n as f32 / 64.0) * 31.0)
            .collect();
        p.add(Shape::line(points, Stroke::new(3.5_f32, color)));
    };
    arc(1.0, LINE);
    if t > 0.0 {
        arc(t, accent);
    }
    p.circle(
        center,
        25.0,
        BACK,
        Stroke::new(1.5_f32, if highlight { accent } else { LINE }),
    );
    p.circle_filled(center, 21.0, LINE);
    let dir = direction(t);
    p.line_segment(
        [center + dir * 9.0, center + dir * 22.0],
        Stroke::new(3.0_f32, INK),
    );
    p.circle_filled(center + dir * 31.0, 3.0, accent);
}
