//! Native Bubble Forge SIM instrument panel, using Vision's desktop controls.
mod charts;
mod dashboard;
mod expansion;
mod expansion96;
mod field_view;
mod knob;
mod return5;
#[cfg(test)]
mod tests;
pub(crate) mod theme;

use crate::{
    sim::{Profile, Sim, Snapshot},
    wiring::Wiring,
};
use eframe::egui::*;
use std::{
    sync::{Arc, LazyLock},
    time::{Duration, Instant},
};
use theme::*;

static ICON: LazyLock<Arc<IconData>> = LazyLock::new(|| {
    Arc::new(
        eframe::icon_data::from_png_bytes(include_bytes!("../../assets/bubbleforge.png"))
            .expect("Bubble Forge SIM icon"),
    )
});

const SIZE: [f32; 2] = [1280., 880.];
const MIN_SIZE: [f32; 2] = [1100., 655.];

#[derive(PartialEq, Eq, Clone, Copy)]
enum Page {
    Cell,
    Expansion,
    Field,
    Energy,
    Feed,
    Return5,
    Wiring,
}

struct Panel {
    logo: TextureHandle,
    sim: Sim,
    wiring: Wiring,
    expansion_wiring: Wiring,
    inspect_expansion: bool,
    page: Page,
    mode: dashboard::Mode,
    running: bool,
    last_frame: Instant,
    speed: f64,
    cell: u32,
    window_us: f64,
    cursor_us: f64,
    expansion: expansion::Study,
    design: expansion96::Design,
    show_design: bool,
    return5: return5::Study,
    map: Option<field_view::Map>,
    field_probe: usize,
    study_milliohm: f64,
    copied: Option<Instant>,
}

fn watts(w: f64) -> String {
    if w.abs() >= 1. {
        format!("{w:.5} W")
    } else if w.abs() >= 0.001 {
        format!("{:.3} mW", w * 1e3)
    } else {
        format!("{:.2} µW", w * 1e6)
    }
}

fn joules(j: f64) -> String {
    if j.abs() >= 1. {
        format!("{j:.4} J")
    } else if j.abs() >= 0.001 {
        format!("{:.3} mJ", j * 1e3)
    } else {
        format!("{:.2} µJ", j * 1e6)
    }
}

fn reading(ui: &mut Ui, name: &str, value: String, color: Color32) {
    ui.horizontal(|ui| {
        ui.colored_label(GRAY, name);
        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            ui.label(RichText::new(value).monospace().color(color));
        });
    });
}

fn side_card(ui: &mut Ui, compact: bool, body: impl FnOnce(&mut Ui)) {
    if compact {
        dashboard::compact_card(ui, body);
    } else {
        card(ui, body);
    }
}

impl Panel {
    fn new(ctx: &Context, sim: Sim, wiring: Wiring, expansion_wiring: Wiring) -> Self {
        configure(ctx);
        let logo = ctx.load_texture(
            "bubbleforge",
            ColorImage::from_rgba_unmultiplied(
                [ICON.width as usize, ICON.height as usize],
                &ICON.rgba,
            ),
            TextureOptions::LINEAR.with_mipmap_mode(Some(TextureFilter::Linear)),
        );
        let study_milliohm = sim.op().distribution.common_ohm * 1e3;
        Self {
            logo,
            sim,
            wiring,
            expansion_wiring,
            inspect_expansion: false,
            page: Page::Cell,
            mode: dashboard::Mode::default(),
            running: true,
            last_frame: Instant::now(),
            speed: 1.,
            cell: 1,
            window_us: 80.,
            cursor_us: 0.,
            expansion: expansion::Study::default(),
            design: expansion96::Design::default(),
            show_design: false,
            return5: return5::Study::default(),
            map: None,
            field_probe: 2,
            study_milliohm,
            copied: None,
        }
    }

    fn reset(&mut self) {
        self.sim.reset();
        self.return5.reset_train();
        self.cursor_us = 0.;
    }

    fn advance(&mut self, seconds: f64) {
        self.sim.advance(seconds);
        // The scope replays one solved event in slow motion. The ledger clock
        // advances in actual simulated seconds, including quiet intervals.
        self.cursor_us = (self.cursor_us + seconds * 10.).rem_euclid(self.window_us);
    }

    fn probe(&mut self, prefix: &str) {
        self.probe_live(&format!("{prefix}{}", self.cell));
    }

    fn probe_live(&mut self, reference: &str) {
        self.inspect_expansion = false;
        self.wiring.select(reference);
        self.page = Page::Wiring;
    }

    fn inspector(&mut self, ui: &mut Ui) {
        ui.horizontal(|ui| {
            label(ui, "KICAD DESIGN");
            ui.selectable_value(&mut self.inspect_expansion, false, "Live reference · 224");
            ui.selectable_value(&mut self.inspect_expansion, true, "Expansion 96");
            ui.colored_label(
                GRAY,
                "Switching designs leaves the live simulation unchanged.",
            );
        });
        ui.push_id(self.inspect_expansion, |ui| {
            if self.inspect_expansion {
                self.expansion_wiring.show(ui);
            } else {
                self.wiring.show(ui);
            }
        });
    }

    fn expansion(&mut self, ui: &mut Ui) {
        ui.horizontal(|ui| {
            ui.selectable_value(&mut self.show_design, false, "Plasma sweep");
            ui.selectable_value(&mut self.show_design, true, "Expansion 96");
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                if ui.button("Inspect 96-cell wiring").clicked() {
                    self.inspect_expansion = true;
                    self.page = Page::Wiring;
                }
                label(ui, "FIRST EXPANSION ONLY   /   LIVE METRICS ABOVE");
            });
        });
        if self.show_design {
            self.design.show(ui);
        } else {
            self.expansion.show(ui);
        }
    }

    fn header(&mut self, ui: &mut Ui) {
        ui.horizontal(|ui| {
            let compact = ui.available_width() < 1230.;
            if compact {
                ui.spacing_mut().item_spacing.x = 5.;
                ui.spacing_mut().button_padding.x = 6.;
            }
            ui.image((self.logo.id(), vec2(48., 48.)));
            ui.label(
                RichText::new("Bubble Forge SIM")
                    .size(if compact { 23. } else { 27. })
                    .strong(),
            );
            if !compact {
                ui.add_space(13.);
            }
            for (page, title) in [
                (Page::Cell, "Cell model"),
                (Page::Expansion, "Expansion"),
                (Page::Field, "Field"),
                (Page::Energy, "Energy"),
                (Page::Feed, "DC feed"),
                (Page::Return5, "Return 5"),
                (Page::Wiring, "Wiring"),
            ] {
                let selected = self.page == page;
                if ui
                    .add(
                        Button::new(RichText::new(title).color(if selected { MINT } else { GRAY }))
                            .fill(if selected {
                                Color32::from_rgb(25, 56, 58)
                            } else {
                                BACK
                            })
                            .stroke(Stroke::NONE)
                            .corner_radius(7),
                    )
                    .clicked()
                {
                    self.return5.pause_train();
                    self.page = page;
                }
            }
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                if self.page == Page::Return5 {
                    label(ui, "5 V TEST PCB   /   INDEPENDENT SIMULATION");
                    return;
                }
                if ui
                    .add(button("Reset", LINE, 72.))
                    .on_hover_text("Clear the ledger and restart the event. Keep settings.")
                    .clicked()
                {
                    self.reset();
                }
                if ui
                    .add(button("Step", LINE, 68.))
                    .on_hover_text("Pause and advance the ledger 0.1 s and the event replay 1 µs")
                    .clicked()
                {
                    self.running = false;
                    self.advance(0.1);
                }
                if ui
                    .add(button(
                        if self.running { "Pause" } else { "Run" },
                        MINT,
                        92.,
                    ))
                    .on_hover_text("Space")
                    .clicked()
                {
                    self.running = !self.running;
                }
                let color = if self.running { MINT } else { PEACH };
                ui.label(
                    RichText::new(if self.running { "RUNNING" } else { "PAUSED" })
                        .monospace()
                        .color(color),
                );
                let (rect, _) = ui.allocate_exact_size(vec2(10., 10.), Sense::hover());
                ui.painter().circle_filled(rect.center(), 4., color);
            });
        });
    }

    fn metrics(ui: &mut Ui, op: &Profile, state: &Snapshot) {
        let values = [
            ("DC INPUT", watts(op.source_w), INK),
            ("CELL EVENTS", format!("{} / s", 224 * op.rate_hz), INK),
            ("CONTRACTION", format!("{:.2} %", op.contraction_pct), BLUE),
            ("RECTIFIED", watts(op.wall_w + op.shell_w), BLUE),
            ("DELIVERED NOW", watts(state.delivery_w), MINT),
            (
                if op.deficit_w < 0.001 {
                    "LOSS < 1 mW"
                } else {
                    "LOSS > 1 mW"
                },
                watts(op.deficit_w),
                if op.deficit_w < 0.001 { MINT } else { PEACH },
            ),
        ];
        Self::metrics_row(ui, values);
    }

    fn metrics_row(ui: &mut Ui, values: [(&str, String, Color32); 6]) {
        Frame::new()
            .fill(CARD)
            .inner_margin(Margin::symmetric(18, 10))
            .corner_radius(10)
            .stroke(Stroke::new(1_f32, LINE))
            .show(ui, |ui| {
                ui.set_width(ui.available_width());
                ui.columns(values.len(), |columns| {
                    for (ui, (name, value, color)) in columns.iter_mut().zip(values) {
                        ui.spacing_mut().item_spacing.y = 2.;
                        label(ui, name);
                        ui.label(RichText::new(value).size(21.).strong().color(color));
                    }
                });
            });
    }

    fn controls(&mut self, ui: &mut Ui) {
        let cell = self.page == Page::Cell;
        side_card(ui, cell, |ui| {
            heading(ui, "Operating point", "7 × 32 CELLS");
            ui.columns(2, |cols| {
                knob::show(
                    &mut cols[0],
                    "PLAYBACK",
                    &mut self.speed,
                    0.25..=32.,
                    " ×",
                    MINT,
                );
                knob::show(
                    &mut cols[1],
                    "TRACE WINDOW",
                    &mut self.window_us,
                    20.0..=if self.page == Page::Field {
                        self.sim.op().acoustic_field.probes[2]
                            .samples
                            .last()
                            .unwrap()[0]
                            * 1e6
                    } else {
                        420.
                    },
                    " µs",
                    BLUE,
                );
            });
            self.cursor_us = self.cursor_us.min(self.window_us);
            ui.horizontal(|ui| {
                label(ui, "PER CELL");
                for hz in [8, 256] {
                    if ui
                        .selectable_label(self.sim.op().rate_hz == hz, format!("{hz} Hz"))
                        .on_hover_text("Changing firing rate starts a new ledger and cold start.")
                        .clicked()
                        && self.sim.op().rate_hz != hz
                    {
                        self.sim.set_rate(hz);
                        self.cursor_us = 0.;
                    }
                }
            });
            ui.horizontal(|ui|{
                label(ui,"DC BUS");
                for bus in [72,24,4] {
                    let selected = self.sim.op().distribution.bus_w == bus;
                    if ui.selectable_label(selected, format!("{bus} W"))
                        .on_hover_text("Start a fresh run with this total bus power. Reducing bus power reduces main load service.")
                        .clicked() && !selected {
                        self.sim.set_load(bus).expect("validated load");
                        self.cursor_us = 0.;
                    }
                }
            });
            let current = self.sim.index();
            let mut selected = current;
            let caption = |p: &Profile| {
                format!(
                    "{:.3} µJ    {:.2} µs    {:.0}",
                    p.plasma_uj, p.width_us, p.wall_impedance
                )
            };
            label(ui, "THERMAL    /    WIDTH    /    WALL Z");
            ComboBox::from_id_salt("solved-cases")
                .width(ui.available_width())
                .selected_text(caption(self.sim.op()))
                .show_ui(ui, |ui| {
                    for (i, p) in self.sim.profiles().iter().enumerate() {
                        if p.rate_hz == self.sim.op().rate_hz {
                            ui.selectable_value(&mut selected, i, caption(p))
                                .on_hover_text(format!(
                                    "{:.0} µm equilibrium · {:.3} µJ per pulse\nWall impedance in Pa·s/m\n{} return · {} loss",
                                    p.radius_um, p.event_uj(), watts(p.useful_w), watts(p.deficit_w)
                                ));
                        }
                    }
                });
            if selected != current {
                self.sim.choose(selected);
                self.cursor_us = 0.;
            }
            ui.columns(2, |cols| {
                for (ui, low, name, help) in [
                    (0, true, "Low loss", "Use smaller bubbles and lower pulse energy. Less is lost and charging is slower."),
                    (1, false, "High return", "Maximize recovered watts at 1.65 µJ per shot. Charging is faster and total losses rise.")
                ] {
                    let ui = &mut cols[ui];
                    let selected = if low { self.sim.op().low_loss } else { self.sim.op().tuned };
                    let color = if selected { MINT } else { LINE };
                    if ui.add(button(name, color, ui.available_width())).on_hover_text(help).clicked() && !selected {
                        if low { self.sim.minimize_loss(); } else { self.sim.optimize(); }
                        self.cursor_us = 0.;
                    }
                }
            });
        });
    }

    fn storage(&mut self, ui: &mut Ui, state: &Snapshot) {
        side_card(ui, self.page == Page::Cell, |ui| {
            ui.spacing_mut().item_spacing.y = if ui.ctx().screen_rect().height() < 800. {
                3.
            } else {
                4.
            };
            heading(ui, "Storage", "ARRAY   /   C1 + BT1");
            reading(ui, "Elapsed", format!("{:.2} s", state.elapsed_s), INK);
            reading(ui, "Buffer", format!("{:.3} V", state.buffer_v), BLUE);
            let status = if state.startup_remaining_s > 0. {
                format!("Start in {:.2} s", state.startup_remaining_s)
            } else if state.delivery_w <= 0. {
                "Filling buffer".into()
            } else if state.full {
                "Auxiliary".into()
            } else {
                "Charging".into()
            };
            reading(ui, "Power path", status, MINT);
            ui.add(
                ProgressBar::new((state.soc_pct / 100.) as f32)
                    .fill(MINT.gamma_multiply(0.45))
                    .desired_height(20.)
                    .text(format!("Battery    {:.5} %", state.soc_pct)),
            );
            reading(ui, "Recovered", joules(state.recovered_j), MINT);
            reading(ui, "Deficit to date", joules(state.deficit_j), PEACH);
            ui.colored_label(
                GRAY,
                format!(
                    "Feed {}   +   array {}",
                    joules(state.feed_loss_j),
                    joules(state.array_loss_j)
                ),
            );
            ui.horizontal(|ui| {
                let copied = self
                    .copied
                    .is_some_and(|t| t.elapsed() < Duration::from_secs(2));
                if ui
                    .add(button(
                        if copied { "Copied" } else { "Copy JSON" },
                        LINE,
                        116.,
                    ))
                    .clicked()
                {
                    ui.ctx().copy_text(self.sim.json());
                    self.copied = Some(Instant::now());
                    ui.ctx().request_repaint_after(Duration::from_secs(2));
                }
                ui.colored_label(GRAY, "Simulation only");
            });
        });
    }

    fn model(&mut self, ui: &mut Ui) {
        self.comparison(ui);
        let extra = if self.mode == dashboard::Mode::Train {
            32.
        } else {
            0.
        };
        let room = (ui.ctx().screen_rect().height() - 766. - extra).clamp(0., 150.);
        dashboard::compact_card(ui, |ui| {
            ui.horizontal(|ui| {
                ui.label(RichText::new("Chamber").size(20.).strong());
                label(ui, &format!("BANK {:02}", (self.cell - 1) / 32 + 1));
                if self.mode == dashboard::Mode::Train && ui.ctx().screen_rect().height() < 800. {
                    ui.colored_label(
                        BLUE,
                        format!(
                            "{:.1} – {:.1} µm",
                            self.sim.op().min_um,
                            self.sim.op().max_um
                        ),
                    );
                    label(ui, "SCHEMATIC");
                }
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if ui.button("Probe pins").clicked() {
                        self.probe("CELL");
                    }
                    ui.add(DragValue::new(&mut self.cell).range(1..=224).prefix("CELL"));
                });
            });
            if let Some(part) = charts::chamber(
                ui,
                self.sim.op(),
                self.cell,
                self.cursor_us,
                184. + room * 0.46,
            ) {
                self.probe(part);
            }
            if self.mode == dashboard::Mode::Train && ui.ctx().screen_rect().height() < 800. {
                return;
            }
            ui.horizontal(|ui| {
                ui.colored_label(
                    BLUE,
                    format!(
                        "Radius   {:.1} – {:.1} µm",
                        self.sim.op().min_um,
                        self.sim.op().max_um
                    ),
                );
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    label(ui, "SCHEMATIC    /    SHELL SPACING COMPRESSED");
                });
            });
        });
        dashboard::compact_card(ui, |ui| {
            ui.horizontal(|ui| {
                ui.label(RichText::new("Event scope").size(19.).strong());
                ui.add_space(7.);
                ui.colored_label(BLUE, "Radius");
                ui.colored_label(PEACH, "Incident pressure");
                ui.colored_label(MINT, "Plasma pressure");
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    label(
                        ui,
                        &format!("DRAG TO INSPECT   /   {:.2} µs", self.cursor_us),
                    );
                });
            });
            if let Some(t) = charts::scope(
                ui,
                self.sim.op(),
                self.window_us,
                self.cursor_us,
                166. + room * 0.43,
            ) {
                self.cursor_us = t;
                self.running = false;
            }
        });
    }

    fn show(&mut self, ctx: &Context) {
        let now = Instant::now();
        if self.running {
            self.advance(now.saturating_duration_since(self.last_frame).as_secs_f64() * self.speed);
            ctx.request_repaint_after(Duration::from_millis(16));
        }
        self.last_frame = now;
        if self.page != Page::Return5
            && !ctx.wants_keyboard_input()
            && ctx.input(|i| i.key_pressed(Key::Space))
        {
            self.running = !self.running;
        }
        CentralPanel::default()
            .frame(Frame::new().fill(BACK).inner_margin(Margin::symmetric(
                18,
                if ctx.screen_rect().height() < 800. {
                    9
                } else {
                    18
                },
            )))
            .show(ctx, |ui| {
                self.header(ui);
                if self.page != Page::Cell {
                    self.return5.pause_train();
                }
                if self.page == Page::Return5 {
                    self.return5
                        .metrics(ui, self.mode == dashboard::Mode::Train);
                } else {
                    Self::metrics(ui, self.sim.op(), &self.sim.snapshot());
                }
                ScrollArea::vertical()
                    .id_salt(self.page as u8)
                    .auto_shrink([false, false])
                    .show(ui, |ui| {
                        ui.add_space(2.);
                        if self.page == Page::Wiring {
                            self.inspector(ui);
                        } else if self.page == Page::Expansion {
                            self.expansion(ui);
                        } else if self.page == Page::Return5 {
                            self.return5.show(ui, self.mode == dashboard::Mode::Train);
                        } else {
                            ui.horizontal_top(|ui| {
                                ui.vertical(|ui| {
                                    ui.set_width(316.);
                                    self.controls(ui);
                                    self.storage(ui, &self.sim.snapshot());
                                });
                                ui.vertical(|ui| {
                                    ui.set_width(ui.available_width());
                                    if self.page == Page::Cell {
                                        self.model(ui);
                                    } else if self.page == Page::Field {
                                        self.field(ui);
                                    } else if self.page == Page::Feed {
                                        if let Some(part) = charts::feed(
                                            ui,
                                            self.sim.op(),
                                            &mut self.study_milliohm,
                                        ) {
                                            self.probe_live(part);
                                        }
                                    } else {
                                        charts::ledger(ui, self.sim.op(), &self.sim.snapshot());
                                    }
                                });
                            });
                        }
                    });
            });
    }
}

impl eframe::App for Panel {
    fn update(&mut self, ctx: &Context, _: &mut eframe::Frame) {
        self.show(ctx);
    }
}

pub fn run() -> anyhow::Result<()> {
    let sim = Sim::new()?;
    let wiring = Wiring::load()?;
    let expansion_wiring = Wiring::load_expansion()?;
    let opts = eframe::NativeOptions {
        viewport: ViewportBuilder::default()
            .with_inner_size(SIZE)
            .with_min_inner_size(MIN_SIZE)
            .with_icon(ICON.clone()),
        ..Default::default()
    };
    eframe::run_native(
        "Bubble Forge SIM",
        opts,
        Box::new(move |cc| {
            Ok(Box::new(Panel::new(
                &cc.egui_ctx,
                sim,
                wiring,
                expansion_wiring,
            )))
        }),
    )
    .map_err(|e| anyhow::anyhow!("{e}"))
}
