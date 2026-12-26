//! The default desktop app owns one Return 5 simulation. Playback uses
//! separate time scales for the LC transients and the slow leakage intervals.
use super::{Panel, knob, load_logo, loop_view::retention_plot, reading, return5::*, theme::*};
use crate::return5::Study;
use eframe::egui::*;
use std::time::{Duration, Instant};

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

pub(super) struct App {
    pub(super) sim: Study,
    logo: TextureHandle,
    boards: [Option<TextureHandle>; 2],
    pub(super) wiring: bool,
    pub(super) running: bool,
    pub(super) last_frame: Instant,
    speed: f64,
    copied: Option<Instant>,
}

impl App {
    pub(super) fn new(ctx: &Context) -> Self {
        configure(ctx);
        Self {
            sim: Study::default(),
            logo: load_logo(ctx),
            boards: [None, None],
            wiring: false,
            running: true,
            last_frame: Instant::now(),
            speed: 1.,
            copied: None,
        }
    }

    fn toggle(&mut self) {
        if self.sim.finished() {
            self.sim.reset();
        }
        self.running = !self.running;
    }

    fn step(&mut self) {
        self.running = false;
        if self.sim.is_board() || self.sim.is_loop() || self.sim.is_train() {
            if self.sim.shot() < self.sim.shot_count() {
                self.sim.set_shot(self.sim.shot() + 1).unwrap();
            } else {
                self.sim.seek_s(self.sim.duration_s());
            }
        } else {
            let next = (position(&self.sim) + 0.15).min(3.);
            seek(&mut self.sim, next);
        }
    }

    fn header(&mut self, ui: &mut Ui) {
        ui.horizontal(|ui| {
            let compact = ui.available_width() < 1220.;
            if compact {
                ui.spacing_mut().item_spacing.x = 6.;
                ui.spacing_mut().button_padding.x = 8.;
            }
            ui.image((self.logo.id(), vec2(46., 46.)));
            ui.label(
                RichText::new("Bubble Forge SIM")
                    .size(if compact { 22. } else { 26. })
                    .strong(),
            );
            ui.label(RichText::new("Return 5").color(MINT).size(20.));
            ui.add_space(if compact { 6. } else { 18. });
            if ui
                .selectable_label(!self.wiring && self.sim.is_board(), "Rev B")
                .clicked()
            {
                if !self.sim.is_board() {
                    self.sim.select_board();
                    self.running = true;
                }
                self.wiring = false;
            }
            if ui
                .selectable_label(!self.wiring && self.sim.is_loop(), "Theory")
                .clicked()
            {
                if !self.sim.is_loop() {
                    self.sim.select_loop(0).unwrap();
                    self.running = true;
                }
                self.wiring = false;
            }
            for (train, title) in [(false, "Single pulse"), (true, "Pulse train")] {
                if ui
                    .selectable_label(
                        !self.wiring
                            && !self.sim.is_board()
                            && !self.sim.is_loop()
                            && self.sim.is_train() == train,
                        title,
                    )
                    .clicked()
                {
                    if self.sim.is_board() || self.sim.is_loop() || self.sim.is_train() != train {
                        self.sim.select(train, 0).unwrap();
                        self.running = false;
                    }
                    self.wiring = false;
                }
            }
            if ui.selectable_label(self.wiring, "Wiring").clicked() {
                self.wiring = !self.wiring;
                self.running = false;
            }
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                if self.wiring {
                    if ui.button("Back to simulation").clicked() {
                        self.wiring = false;
                    }
                    return;
                }
                if ui
                    .add(button("Reset", LINE, 69.))
                    .on_hover_text("Start again with a fresh 5 V precharge")
                    .clicked()
                {
                    self.sim.reset();
                    self.running = false;
                }
                if ui
                    .add_enabled(!self.sim.finished(), button("Step", LINE, 65.))
                    .on_hover_text(if self.sim.is_loop() || self.sim.is_board() {
                        "Pause at the start of the next pulse"
                    } else if self.sim.is_train() {
                        "Next pulse, or finish the last reset"
                    } else {
                        "Advance one twentieth of the displayed scope"
                    })
                    .clicked()
                {
                    self.step();
                }
                let (status, action) = if self.sim.is_idle() {
                    ("RUN LIMIT", "Replay")
                } else if self.sim.finished() {
                    ("COMPLETE", "Replay")
                } else if self.running {
                    ("RUNNING", "Pause")
                } else if self.sim.elapsed_s() == 0. {
                    ("READY", "Run")
                } else {
                    ("PAUSED", "Run")
                };
                if ui
                    .add(button(action, MINT, 85.))
                    .on_hover_text("Space")
                    .clicked()
                {
                    self.toggle();
                }
                ui.label(
                    RichText::new(status)
                        .monospace()
                        .color(if status == "PAUSED" { PEACH } else { MINT }),
                );
            });
        });
    }

    fn metrics(&self, ui: &mut Ui) {
        let sim = &self.sim;
        let s = sim.summary();
        let count = if sim.is_loop() {
            ("PULSE", sim.shot().to_string(), INK)
        } else if sim.is_train() || sim.is_board() {
            (
                "PULSE",
                format!("{} / {}", sim.shot(), sim.shot_count()),
                INK,
            )
        } else {
            ("C1 START", format!("{:.2} V", sim.cycle().trace[0][1]), INK)
        };
        Panel::metrics_row(
            ui,
            [
                count,
                ("SENT FROM C1", energy(s.sent_j), BLUE),
                (
                    "NET TO C1",
                    energy(s.returned_j),
                    if s.returned_j > 0. { MINT } else { PEACH },
                ),
                (
                    if sim.is_loop() {
                        "RECOVERY  /  100% GOAL"
                    } else {
                        "RETURN / SENT"
                    },
                    if s.sent_j < 1e-12 {
                        "Idle".into()
                    } else {
                        format!("{:.2} %", 100. * s.fraction)
                    },
                    if s.sent_j < 1e-12 {
                        GRAY
                    } else if s.fraction > 0.5 {
                        MINT
                    } else {
                        PEACH
                    },
                ),
                (
                    "PULSE LOSS",
                    energy(s.loss_j),
                    if sim.is_ideal() { INK } else { PEACH },
                ),
                (
                    if sim.is_board() {
                        "TOTAL AFTER PULSE"
                    } else {
                        "C1 AFTER PULSE"
                    },
                    energy(s.remaining_j),
                    BLUE,
                ),
            ],
        );
    }

    fn settings(&mut self, ui: &mut Ui) {
        if self.sim.is_loop() || self.sim.is_board() {
            self.loop_controls(ui);
            return;
        }
        let train = self.sim.is_train();
        compact_card(ui, |ui| {
            heading(
                ui,
                if train {
                    "Pulse train"
                } else {
                    "Pulse settings"
                },
                if train { "NO TOP-UP" } else { "J1 OPEN" },
            );
            let mut index = self.sim.case_index();
            let name = |i| {
                let c = self.sim.case_cycle(train, i);
                if train {
                    format!("Hold  {}", duration(c.hold_s))
                } else {
                    c.name.clone()
                }
            };
            ComboBox::from_id_salt(("return5-case", train))
                .width(ui.available_width())
                .selected_text(name(index))
                .show_ui(ui, |ui| {
                    for i in 0..self.sim.case_count(train) {
                        ui.selectable_value(&mut index, i, name(i));
                    }
                });
            if index != self.sim.case_index() {
                self.sim.select(train, index).unwrap();
                self.running = false;
            }
            if train {
                self.pulse_slider(ui);
            }
            let c = self.sim.cycle();
            reading(
                ui,
                "Loop resistance",
                format!("{:.3} Ω", c.resistance_ohm),
                INK,
            );
            reading(ui, "Diode drop", format!("{:.3} V", c.diode_v), INK);
            if train {
                reading(ui, "C2 reset", duration(self.sim.reset_s()), INK);
            } else {
                reading(ui, "Hold interval", duration(c.hold_s), INK);
            }
            ui.horizontal(|ui| {
                label(ui, "REPLAY");
                for rate in [0.5, 1., 2., 8.] {
                    ui.selectable_value(&mut self.speed, rate, format!("{rate}×"));
                }
            });
        });
    }

    fn pulse_slider(&mut self, ui: &mut Ui) {
        let mut pulse = self.sim.shot();
        ui.horizontal(|ui| {
            ui.spacing_mut().slider_width = ui.available_width() - 83.;
            if ui
                .add(Slider::new(&mut pulse, 1..=self.sim.shot_count()).show_value(false))
                .changed()
            {
                self.sim.set_shot(pulse).unwrap();
                self.running = false;
            }
            ui.monospace(format!("{} / {}", pulse, self.sim.shot_count()));
        });
    }

    fn loop_controls(&mut self, ui: &mut Ui) {
        compact_card(ui, |ui| {
            ui.spacing_mut().item_spacing.y = 3.;
            if self.sim.is_board() {
                heading(ui, "Rev B circuit", "LTC6990");
                self.pulse_slider(ui);
            } else {
                heading(
                    ui,
                    "Closed loop",
                    if self.sim.is_ideal() {
                        "IDEAL MODEL"
                    } else {
                        "SWITCH MODEL"
                    },
                );
                let mut index = self.sim.case_index();
                ComboBox::from_id_salt("loop-type")
                    .width(ui.available_width())
                    .selected_text(self.sim.loop_name(index))
                    .show_ui(ui, |ui| {
                        for i in 0..self.sim.loop_count() {
                            ui.selectable_value(&mut index, i, self.sim.loop_name(i));
                        }
                    });
                if index != self.sim.case_index() {
                    self.sim.select_loop(index).unwrap();
                    self.copied = None;
                }
            }
            ui.columns(2, |cols| {
                knob::show(
                    &mut cols[0],
                    "PLAYBACK",
                    &mut self.speed,
                    0.25..=16.,
                    " ×",
                    MINT,
                );
                let mut percent = position(&self.sim) * 25.;
                let before = percent;
                knob::show(
                    &mut cols[1],
                    "PULSE CURSOR",
                    &mut percent,
                    0.0..=100.,
                    " %",
                    BLUE,
                );
                if percent != before {
                    seek(&mut self.sim, percent / 25.);
                    self.running = false;
                }
            });
            ui.horizontal(|ui| {
                label(
                    ui,
                    &format!("R   {:.0} mΩ", self.sim.cycle().resistance_ohm * 1e3),
                );
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    label(
                        ui,
                        if self.sim.is_board() {
                            "BLEED   1 MΩ"
                        } else if self.sim.is_ideal() {
                            "LEAKAGE   OFF"
                        } else {
                            "LEAKAGE   10 MΩ"
                        },
                    );
                });
            });
        });
    }

    fn storage(&mut self, ui: &mut Ui) {
        compact_card(ui, |ui| {
            let sim = &self.sim;
            if sim.is_board() || (sim.is_loop() && ui.ctx().screen_rect().height() < 820.) {
                ui.spacing_mut().interact_size.y = 21.;
                ui.spacing_mut().item_spacing.y = 3.;
            }
            let c = sim.cycle();
            let s = sim.summary();
            let [_, v1, v2, i] = sim.sample();
            let [tank, load, coil] = [
                c.tank_f * v1 * v1 / 2.,
                c.load_f * v2 * v2 / 2.,
                c.inductance_h * i * i / 2.,
            ];
            let controller = 0.5 * sim.control_f() * sim.control_v().powi(2);
            let stored = if sim.is_ideal() {
                s.initial_j
            } else {
                tank + load + coil + controller
            };
            heading(ui, "Stored energy", "AT CURSOR");
            reading(ui, "Precharge", energy(s.initial_j), INK);
            reading(ui, "C1 tank", energy(tank), BLUE);
            reading(ui, "C2 load", energy(load), MINT);
            reading(ui, "L1 field", energy(coil), GOLD);
            if sim.is_board() {
                reading(ui, "C3–C5 control", energy(controller), INK);
            }
            let fraction = (stored / s.initial_j).clamp(0., 1.);
            ui.add(
                ProgressBar::new(fraction as f32)
                    .fill(BLUE.gamma_multiply(0.37))
                    .text(format!("{:.2} %   remaining", fraction * 100.)),
            );
            reading(
                ui,
                "Cumulative loss",
                energy((s.initial_j - stored).max(0.)),
                if sim.is_ideal() { INK } else { PEACH },
            );
            ui.horizontal(|ui| {
                let copied = self.copied.is_some_and(|t| t.elapsed().as_secs_f32() < 1.4);
                if ui
                    .button(if copied { "Copied" } else { "Copy JSON" })
                    .clicked()
                {
                    ui.ctx().copy_text(sim.json());
                    self.copied = Some(Instant::now());
                    ui.ctx().request_repaint_after(Duration::from_millis(1500));
                }
                ui.colored_label(GRAY, "Simulation only");
            });
        });
    }

    pub(super) fn show(&mut self, ctx: &Context) {
        let now = Instant::now();
        if self.running {
            let dt = now.saturating_duration_since(self.last_frame).as_secs_f64();
            advance_replay(&mut self.sim, dt * self.speed);
            self.running = !self.sim.finished();
            ctx.request_repaint_after(Duration::from_millis(16));
        }
        self.last_frame = now;
        if !self.wiring && !ctx.wants_keyboard_input() && ctx.input(|i| i.key_pressed(Key::Space)) {
            self.toggle();
        }
        let h = ctx.screen_rect().height();
        let margin = if h < 800. { 9 } else { 18 };
        CentralPanel::default().frame(Frame::new().fill(BACK).inner_margin(Margin::symmetric(16,margin)))
            .show(ctx,|ui|{
                self.header(ui);
                self.metrics(ui);
                ScrollArea::vertical().id_salt(self.wiring).auto_shrink([false,false]).show(ui,|ui|{
                    ui.add_space(2.);
                    if self.wiring {
                        if self.sim.is_loop(){
                            ui.colored_label(GOLD,"Rev A uses J2 and two diodes. The continuous study substitutes a timed bidirectional switch.");
                        }
                        let rev_b = self.sim.is_board();
                        wiring(ui,&mut self.boards[usize::from(rev_b)],rev_b);
                        return;
                    }
                    let room=(h-655.-if h>=800. {18.} else {0.}).clamp(0.,380.);
                    let show_detail = |ui:&mut Ui,study:&Study| {
                        if study.is_loop() { retention_plot(ui,study); } else { losses(ui,study); }
                    };
                    ui.horizontal_top(|ui|{
                        ui.vertical(|ui|{
                            ui.set_width(302.);
                            self.settings(ui);
                            self.storage(ui);
                            if room>=94. {
                                compact_card(ui,|ui|show_detail(ui,&self.sim));
                            }
                        });
                        ui.vertical(|ui|{
                            ui.set_width(ui.available_width());
                            compact_card(ui,|ui|circuit(ui,&self.sim,room));
                            compact_card(ui,|ui|{
                                if scope(ui,&mut self.sim,room){self.running=false;}
                            });
                        });
                    });
                    if room<94. {compact_card(ui,|ui|show_detail(ui,&self.sim));}
                    ui.colored_label(GRAY, if self.sim.is_board(){
                        "Rev B estimate. C1 and the floating controller start at 5 V. The run ends before the next pulse would cross the controller cutoff."
                    } else if self.sim.is_loop(){
                        "Theoretical switch model. One 5 V precharge, no added power. Controller and switch drive energy excluded."
                    } else {
                        "Rev A diode circuit. One 5 V precharge. Pulse totals include clearing C2. External charging and selector work are excluded."
                    });
                });
            });
    }
}

impl eframe::App for App {
    fn update(&mut self, ctx: &Context, _: &mut eframe::Frame) {
        self.show(ctx);
    }
}
