use eframe::egui::*;
pub(crate) const BACK: Color32 = Color32::from_rgb(14, 21, 30);
pub(crate) const CARD: Color32 = Color32::from_rgb(23, 33, 46);
pub(crate) const LINE: Color32 = Color32::from_rgb(48, 64, 81);
pub(crate) const INK: Color32 = Color32::from_rgb(231, 240, 247);
pub(crate) const GRAY: Color32 = Color32::from_rgb(161, 180, 199);
pub(crate) const MINT: Color32 = Color32::from_rgb(97, 231, 190);
pub(crate) const BLUE: Color32 = Color32::from_rgb(135, 193, 255);
pub(crate) const PEACH: Color32 = Color32::from_rgb(255, 161, 126);
pub(crate) fn card(ui: &mut Ui, body: impl FnOnce(&mut Ui)) {
    Frame::new()
        .fill(CARD)
        .stroke(Stroke::new(1.0_f32, LINE))
        .corner_radius(12)
        .inner_margin(18)
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            body(ui);
        });
}

pub(crate) fn button(label: &str, color: Color32, width: f32) -> Button<'static> {
    let foreground = if color == LINE { INK } else { BACK };
    Button::new(
        RichText::new(label.to_owned())
            .size(15.0)
            .strong()
            .color(foreground),
    )
    .min_size(vec2(width, 36.0))
    .fill(color)
    .corner_radius(7)
}

pub(crate) fn label(ui: &mut Ui, title: &str) {
    ui.label(RichText::new(title).monospace().color(GRAY).size(12.0));
}

pub(crate) fn configure(ctx: &Context) {
    let mut style = (*ctx.style()).clone();
    style.visuals = Visuals::dark();
    style.visuals.override_text_color = Some(INK);
    style.visuals.panel_fill = BACK;
    style.visuals.window_fill = CARD;
    style.visuals.extreme_bg_color = BACK;
    style.visuals.widgets.inactive.bg_fill = LINE;
    style.visuals.widgets.inactive.weak_bg_fill = LINE;
    style.visuals.widgets.hovered.bg_stroke = Stroke::new(1.0_f32, BLUE);
    style.visuals.selection.bg_fill = Color32::from_rgb(35, 86, 126);
    style.spacing.item_spacing = vec2(10.0, 8.0);
    style.spacing.button_padding = vec2(12.0, 7.0);
    style.spacing.interact_size.y = 30.0;
    style
        .text_styles
        .insert(TextStyle::Body, FontId::proportional(15.0));
    style
        .text_styles
        .insert(TextStyle::Button, FontId::proportional(15.0));
    ctx.set_style(style);
}
pub(crate) fn heading(ui: &mut Ui, title: &str, detail: &str) {
    ui.horizontal(|ui| {
        ui.label(RichText::new(title).size(19.).strong());
        ui.with_layout(Layout::right_to_left(Align::Center), |ui| label(ui, detail));
    });
}
