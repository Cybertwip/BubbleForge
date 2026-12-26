//! Independent hardware studies that stay in view with the live cell.
//! These widgets have no write access to the 224-cell energy accounting.
use super::{Page, Panel, theme::*};
use eframe::egui::*;

#[derive(Clone, Copy, PartialEq, Eq, Default)]
pub(super) enum Mode {
    #[default]
    Single,
    Train,
    Rack,
}

pub(super) struct Comparison {
    pub fraction: f64,
    pub values: [(&'static str, String, Color32); 4],
}

impl Comparison {
    fn show(&self, ui: &mut Ui, rack: bool) {
        let beats_loss = self.fraction > 0.5;
        let accent = if beats_loss { MINT } else { PEACH };
        let name = if rack {
            "RETURN CEILING"
        } else {
            "RETURN / SENT"
        };
        let text = if rack {
            "Upper bound at 8 Hz per cell. No electrical recovery is credited."
        } else if beats_loss {
            "More energy returns to the test capacitor than is lost on this pulse."
        } else {
            "Loss equals or exceeds the return on this pulse. A negative return includes tank leakage."
        };
        ui.columns(5, |cols| {
            for (i, col) in cols.iter_mut().enumerate() {
                let (key, value, color) = if i == 0 {
                    (name, format!("{:.2} %", self.fraction * 100.), accent)
                } else {
                    self.values[i - 1].clone()
                };
                col.spacing_mut().item_spacing.y = 1.;
                label(col, key);
                col.label(RichText::new(value).size(19.).strong().color(color));
            }
        });
        // The tick is the return=loss crossover. A signed net return can be
        // negative during long holds. Clamp only the painted extent.
        let (rect, response) =
            ui.allocate_exact_size(vec2(ui.available_width(), 8.), Sense::hover());
        let track = rect.shrink2(vec2(0., 1.5));
        ui.painter().rect_filled(track, 3, LINE);
        let width = track.width() * self.fraction.clamp(0., 1.) as f32;
        if width > 0. {
            ui.painter().rect_filled(
                Rect::from_min_size(track.min, vec2(width, track.height())),
                3,
                accent,
            );
        }
        ui.painter()
            .vline(rect.center().x, rect.y_range(), Stroke::new(2_f32, INK));
        response.on_hover_text(format!(
            "Center mark = 50%\n{text}\nIndependent of the live array ledger."
        ));
    }
}

pub(super) fn compact_card(ui: &mut Ui, body: impl FnOnce(&mut Ui)) {
    Frame::new()
        .fill(CARD)
        .stroke(Stroke::new(1_f32, LINE))
        .corner_radius(12)
        .inner_margin(Margin::symmetric(16, 10))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.spacing_mut().item_spacing.y = 5.;
            ui.spacing_mut().interact_size.y = 25.;
            ui.spacing_mut().button_padding = vec2(9., 5.);
            body(ui);
        });
}

impl Panel {
    pub(super) fn comparison(&mut self, ui: &mut Ui) {
        use Mode::*;
        compact_card(ui, |ui| {
            ui.horizontal(|ui| {
                let narrow = ui.available_width() < 822.;
                ui.spacing_mut().item_spacing.x = if narrow { 5. } else { 10. };
                ui.spacing_mut().button_padding.x = if narrow { 6. } else { 10. };
                let rack = self.mode == Rack;
                ui.label(
                    RichText::new(if rack { "Expansion" } else { "Return 5" })
                        .size(19.)
                        .strong(),
                );
                label(ui, if rack { "96 / 8 Hz" } else { "ISOLATED 5 V" });
                if !narrow {
                    ui.add_space(6.);
                }
                for (mode, title) in [
                    (Single, "Single pulse"),
                    (Train, "Pulse train"),
                    (Rack, "Expansion 96"),
                ] {
                    if ui.selectable_value(&mut self.mode, mode, title).changed() {
                        self.return5.pause_train();
                    }
                }
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if ui
                        .button("Details")
                        .on_hover_text("Open the selected study with these settings")
                        .clicked()
                    {
                        self.return5.pause_train();
                        if self.mode == Rack {
                            self.show_design = true;
                            self.page = Page::Expansion;
                        } else {
                            self.page = Page::Return5;
                        }
                    }
                    if self.mode == Rack {
                        self.design.select_window(ui);
                    } else {
                        self.return5.select_condition(ui, self.mode == Train);
                    }
                });
            });
            if self.mode == Train {
                self.return5.train_controls(ui);
            }
            let summary = match self.mode {
                Rack => self.design.comparison(),
                m => self.return5.comparison(m == Train),
            };
            summary.show(ui, self.mode == Rack);
        });
    }
}
