//! One passive capacitor transfer cycle, isolated from the live array.
use super::{Panel, joules, reading, theme::*};
use eframe::egui::*;
use serde::Deserialize;

const GOLD: Color32 = Color32::from_rgb(255, 215, 135);
type Sample = [f64; 4]; // elapsed seconds, C1 volts, C2 volts, signed L1 amperes

#[derive(Deserialize)]
struct Case {
    name: String,
    resistance_ohm: f64,
    diode_v: f64,
    tank_f: f64,
    load_f: f64,
    inductance_h: f64,
    hold_s: f64,
    sent_j: f64,
    returned_j: f64,
    loss_j: f64,
    conduction_j: f64,
    diode_j: f64,
    hold_loss_j: f64,
    reset_j: f64,
    final_j: f64,
    fraction: f64,
    peak_a: f64,
    trace: Vec<Sample>,
}

impl Case {
    fn peak(&self, send: bool) -> usize {
        let score = |p: &Sample| if send { p[3] } else { -p[3] };
        self.trace
            .iter()
            .enumerate()
            .max_by(|(_, a), (_, b)| score(a).total_cmp(&score(b)))
            .unwrap()
            .0
    }
}

#[derive(Deserialize)]
struct Event {
    sent_j: f64,
    net_regained_j: f64,
    loss_j: f64,
    remaining_j: f64,
    fraction: f64,
}

#[derive(Deserialize)]
struct Sequence {
    hold_s: f64,
    initial_j: f64,
    first_missed_target: usize,
    events: Vec<Event>,
}

#[derive(Deserialize)]
struct Trains {
    #[serde(skip)]
    next_at: Option<f64>,
    cases: Vec<Sequence>,
    #[serde(skip)]
    active: usize,
    #[serde(skip)]
    cursor: usize,
}

impl Default for Trains {
    fn default() -> Self {
        serde_json::from_str(include_str!("../../research/return5_sequence.json"))
            .expect("embedded finite-reservoir sequences")
    }
}

impl Trains {
    fn show(&mut self, ui: &mut Ui) {
        ui.colored_label(GRAY, "Reference circuit only. C1 starts at 5 V. Each pulse reuses the remaining charge after a 10 ms reset. No top-up.");
        ui.horizontal_wrapped(|ui| {
            label(ui, "HOLD");
            for (i, case) in self.cases.iter().enumerate() {
                if ui
                    .selectable_value(&mut self.active, i, duration(case.hold_s))
                    .changed()
                {
                    self.cursor = 0;
                }
            }
        });
        let run = &self.cases[self.active];
        ui.horizontal(|ui| {
            label(ui, "PULSE");
            let mut shot = self.cursor + 1;
            ui.add(Slider::new(&mut shot, 1..=run.events.len()));
            self.cursor = shot - 1;
            let point = &run.events[self.cursor];
            ui.colored_label(
                if point.fraction > 0.5 { MINT } else { PEACH },
                format!("{:.2}% net return", point.fraction * 100.),
            );
        });
        let left = run.events[self.cursor].remaining_j;
        ui.add(
            ProgressBar::new((left / run.initial_j) as f32)
                .fill(BLUE.gamma_multiply(0.4))
                .text(format!(
                    "C1 remaining   {}     /     Total loss   {}",
                    joules(left),
                    joules(run.initial_j - left)
                )),
        );
        ui.colored_label(GRAY,format!("Return first falls to half or less on pulse {}. The series ends at nonpositive return.", run.first_missed_target));
    }
}

#[derive(Deserialize)]
pub(super) struct Study {
    #[serde(skip)]
    trains: Trains,
    cases: Vec<Case>,
    delay_sweep: Vec<Case>,
    #[serde(skip)]
    active: usize,
    #[serde(skip)]
    cursor: usize,
}

impl Default for Study {
    fn default() -> Self {
        let mut study: Self = serde_json::from_str(include_str!("../../assets/return5.json"))
            .expect("embedded 5 V resonant transfer study");
        for mut c in study.delay_sweep.drain(..) {
            c.name = format!("Hold {}", duration(c.hold_s));
            study.cases.push(c);
        }
        study.cursor = study.cases[0].peak(true);
        study
    }
}

impl Study {
    pub(super) fn select_condition(&mut self, ui: &mut Ui, train: bool) {
        if train {
            let t = &mut self.trains;
            let hold = |r: &Sequence| format!("Hold  {}", duration(r.hold_s));
            ComboBox::from_id_salt("board-hold")
                .width(164.)
                .selected_text(hold(&t.cases[t.active]))
                .show_ui(ui, |ui| {
                    for (i, run) in t.cases.iter().enumerate() {
                        if ui.selectable_value(&mut t.active, i, hold(run)).changed() {
                            t.cursor = 0;
                            t.next_at = None;
                        }
                    }
                });
        } else {
            ComboBox::from_id_salt("board-case")
                .width(164.)
                .selected_text(&self.cases[self.active].name)
                .show_ui(ui, |ui| {
                    for (i, c) in self.cases.iter().enumerate() {
                        if ui
                            .selectable_value(&mut self.active, i, &c.name)
                            .on_hover_text(format!(
                                "{:.2} Ω series   ·   {:.2} V diode",
                                c.resistance_ohm, c.diode_v
                            ))
                            .changed()
                        {
                            self.cursor = c.peak(true);
                        }
                    }
                });
        }
    }

    pub(super) fn pause_train(&mut self) {
        self.trains.next_at = None;
    }

    pub(super) fn reset_train(&mut self) {
        self.pause_train();
        self.trains.cursor = 0;
    }

    pub(super) fn train_controls(&mut self, ui: &mut Ui) {
        let train = &mut self.trains;
        let run = &train.cases[train.active];
        let last = run.events.len() - 1;
        let now = ui.input(|i| i.time);
        const PERIOD: f64 = 0.5;
        if train.next_at.is_some_and(|due| now >= due) {
            train.cursor = (train.cursor + 1).min(last);
            train.next_at = (train.cursor < last).then_some(now + PERIOD);
        }
        ui.horizontal(|ui| {
            let playing = train.next_at.is_some();
            let action = if playing {
                "Stop train"
            } else if train.cursor == last {
                "Replay train"
            } else {
                "Play train"
            };
            if ui.add_sized([106., 25.], Button::new(action)).clicked() {
                if train.cursor == last {
                    train.cursor = 0;
                }
                train.next_at = (!playing).then_some(now + PERIOD);
            }
            if ui
                .add_enabled(train.cursor < last, Button::new("Next"))
                .clicked()
            {
                train.cursor += 1;
                train.next_at = None;
            }
            label(ui, "PULSE");
            ui.spacing_mut().slider_width = (ui.available_width() - 300.).clamp(115., 290.);
            let mut shot = train.cursor + 1;
            if ui
                .add(Slider::new(&mut shot, 1..=last + 1).show_value(false))
                .changed()
            {
                train.cursor = shot - 1;
                train.next_at = None;
            }
            ui.monospace(format!("{} / {}", train.cursor + 1, last + 1));
            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                label(ui, "REFERENCE   /   NO TOP-UP");
            });
        });
        if let Some(next) = train.next_at {
            ui.ctx()
                .request_repaint_after(std::time::Duration::from_secs_f64((next - now).max(0.)));
        }
    }

    pub(super) fn comparison(&self, train: bool) -> super::dashboard::Comparison {
        let (sent, returned, lost, remaining, fraction) = if train {
            let t = &self.trains;
            let p = &t.cases[t.active].events[t.cursor];
            (
                p.sent_j,
                p.net_regained_j,
                p.loss_j,
                p.remaining_j,
                p.fraction,
            )
        } else {
            let c = &self.cases[self.active];
            (c.sent_j, c.returned_j, c.loss_j, c.final_j, c.fraction)
        };
        super::dashboard::Comparison {
            fraction,
            values: [
                ("SENT", joules(sent), INK),
                (
                    "NET RETURN",
                    if returned.abs() < 1e-8 {
                        format!("{:.2} nJ", returned * 1e9)
                    } else {
                        joules(returned)
                    },
                    if returned < 0. { PEACH } else { MINT },
                ),
                ("PULSE LOSS", joules(lost), PEACH),
                ("C1 REMAINING", joules(remaining), BLUE),
            ],
        }
    }

    pub(super) fn metrics(&self, ui: &mut Ui, train_focus: bool) {
        if train_focus {
            let train = &self.trains;
            let run = &train.cases[train.active];
            let summary = self.comparison(true);
            let [sent, returned, lost, tank] = summary.values;
            Panel::metrics_row(
                ui,
                [
                    (
                        "PULSE",
                        format!("{} / {}", train.cursor + 1, run.events.len()),
                        INK,
                    ),
                    sent,
                    returned,
                    (
                        "RETURN / SENT",
                        format!("{:.2} %", 100. * summary.fraction),
                        if summary.fraction > 0.5 { MINT } else { PEACH },
                    ),
                    lost,
                    tank,
                ],
            );
            return;
        }
        let c = &self.cases[self.active];
        Panel::metrics_row(
            ui,
            [
                ("C1 START", format!("{:.2} V", c.trace[0][1]), INK),
                ("SENT FROM C1", joules(c.sent_j), BLUE),
                (
                    "NET RETURN",
                    joules(c.returned_j),
                    if c.returned_j < 0. { PEACH } else { MINT },
                ),
                (
                    "RETURN / SENT",
                    format!("{:.2} %", 100. * c.fraction),
                    if c.fraction > 0.5 { MINT } else { PEACH },
                ),
                ("CYCLE LOSS", joules(c.loss_j), PEACH),
                ("PEAK CURRENT", current(c.peak_a), GOLD),
            ],
        );
    }

    pub(super) fn show(&mut self, ui: &mut Ui, train_focus: bool) {
        if train_focus {
            card(ui, |ui| {
                heading(
                    ui,
                    "Repeated pulses after one precharge",
                    "REFERENCE   /   SEPARATE FROM SINGLE PULSE",
                );
                self.trains.show(ui);
            });
            heading(
                ui,
                "Single pulse comparison",
                "SEPARATE TEST   /   FRESH 5 V CHARGE",
            );
        }
        ui.horizontal_top(|ui| {
            let c = &self.cases[self.active];
            ui.vertical(|ui| {
                ui.set_width(326.);
                card(ui, |ui| circuit(ui, c));
                card(ui, |ui| ledger(ui, c));
            });
            ui.vertical(|ui| {
                ui.set_width(ui.available_width());
                card(ui, |ui| {
                    scope(ui, &self.cases, &mut self.active, &mut self.cursor)
                });
                card(ui, |ui| {
                    heading(ui, "Test conditions", "SELECT A CASE");
                    ui.spacing_mut().item_spacing.y = 4.;
                    ui.columns(4, |cols| {
                        for (col, title) in
                            cols.iter_mut()
                                .zip(["CONDITION", "RETURNED", "LOST", "RETURN / SENT"])
                        {
                            label(col, title);
                        }
                    });
                    for (i, case) in self.cases.iter().enumerate() {
                        ui.columns(4, |cols| {
                            if cols[0]
                                .selectable_value(&mut self.active, i, &case.name)
                                .on_hover_text(format!(
                                    "Series resistance {:.3} Ω  ·  diode drop {:.2} V",
                                    case.resistance_ohm, case.diode_v
                                ))
                                .changed()
                            {
                                self.cursor = case.peak(true);
                            }
                            cols[1].horizontal(|ui| {
                                ui.colored_label(
                                    if case.returned_j < 0. { PEACH } else { MINT },
                                    joules(case.returned_j),
                                );
                            });
                            cols[2].horizontal(|ui| {
                                ui.colored_label(PEACH, joules(case.loss_j));
                            });
                            cols[3].horizontal(|ui| {
                                ui.add(
                                    ProgressBar::new(case.fraction.clamp(0., 1.) as f32)
                                        .desired_height(18.)
                                        .fill(
                                            if case.fraction > 0.5 { MINT } else { PEACH }
                                                .gamma_multiply(0.36),
                                        )
                                        .text(format!("{:.2} %", case.fraction * 100.)),
                                );
                            });
                        });
                    }
                });
                if !train_focus {
                    card(ui, |ui| {
                        ui.collapsing("Repeated pulses after one precharge", |ui| {
                            self.trains.show(ui)
                        });
                    });
                }
            });
        });
    }
}

fn current(amps: f64) -> String {
    format!("{:.2} mA", amps * 1e3)
}

fn duration(s: f64) -> String {
    if s >= 1. {
        format!("{s:.3} s")
    } else if s >= 0.001 {
        format!("{:.2} ms", s * 1e3)
    } else {
        format!("{:.2} µs", s * 1e6)
    }
}

fn circuit(ui: &mut Ui, c: &Case) {
    heading(ui, "Passive return", "5 V   /   PCB");
    ui.colored_label(GRAY, "J1 is disconnected after charging C1. C2 is a film load. Precharge and selector work are excluded.");
    let (area, _) = ui.allocate_exact_size(vec2(ui.available_width(), 112.), Sense::hover());
    let p = ui.painter_at(area);
    p.rect_filled(area, 8, BACK);
    for (x, title, cap, color) in [
        (area.left() + 40., "C1", c.tank_f, BLUE),
        (area.right() - 40., "C2", c.load_f, MINT),
    ] {
        let center = pos2(x, area.center().y);
        let r = Rect::from_center_size(center, vec2(69., 74.));
        p.rect_filled(r, 7, CARD);
        p.text(
            center - vec2(0., 11.),
            Align2::CENTER_CENTER,
            title,
            FontId::proportional(17.),
            color,
        );
        p.text(
            center + vec2(0., 11.),
            Align2::CENTER_CENTER,
            format!("{:.1} µF", cap * 1e6),
            FontId::monospace(12.),
            INK,
        );
    }
    let w = area.width() - 158.;
    let y = area.center().y;
    for (title, dir, color) in [
        ("SEND  ·  L1 + D1", 1., BLUE),
        ("RECLAIM  ·  L1 + D2", -1., MINT),
    ] {
        let tip = pos2(area.center().x + dir * w / 2., y - dir * 15.);
        p.line_segment([tip - vec2(dir * w, 0.), tip], Stroke::new(1.7_f32, color));
        p.add(Shape::convex_polygon(
            vec![tip, tip - vec2(dir * 9., 5.), tip - vec2(dir * 9., -5.)],
            color,
            Stroke::NONE,
        ));
        p.text(
            pos2(area.center().x, y - dir * 33.),
            Align2::CENTER_CENTER,
            title,
            FontId::monospace(11.),
            color,
        );
    }
    ui.spacing_mut().item_spacing.y = 4.;
    ui.spacing_mut().interact_size.y = 23.;
    reading(
        ui,
        "L1 inductance",
        format!("{:.1} µH", c.inductance_h * 1e6),
        INK,
    );
    reading(
        ui,
        "Loop resistance",
        format!("{:.3} Ω", c.resistance_ohm),
        INK,
    );
    reading(ui, "Diode drop", format!("{:.3} V", c.diode_v), INK);
    reading(ui, "Hold interval", duration(c.hold_s), INK);
    ui.colored_label(
        GRAY,
        "J2 selects the transfer direction. J3 resets C2 through 1 kΩ after reclaim.",
    );
}

fn ledger(ui: &mut Ui, c: &Case) {
    heading(ui, "Tank energy", "C1 ONLY");
    ui.spacing_mut().item_spacing.y = 4.;
    ui.spacing_mut().interact_size.y = 23.;
    let initial = 0.5 * c.tank_f * c.trace[0][1].powi(2);
    reading(ui, "Before send", joules(initial), INK);
    reading(ui, "After send", joules(initial - c.sent_j), BLUE);
    reading(ui, "After reclaim", joules(initial - c.loss_j), MINT);
    ui.separator();
    ui.colored_label(GRAY,"Return is the change in C1 energy from the end of send through reclaim. Loss includes the C2 reset.");
    let (area, response) = ui.allocate_exact_size(vec2(ui.available_width(), 16.), Sense::hover());
    let mut left = area.left();
    for (loss, color) in [
        (c.diode_j, PEACH),
        (c.conduction_j, GOLD),
        (c.reset_j, BLUE),
        (c.hold_loss_j, MINT),
    ] {
        let size = vec2(area.width() * (loss / c.loss_j) as f32, area.height());
        ui.painter()
            .rect_filled(Rect::from_min_size(pos2(left, area.top()), size), 0, color);
        left += size.x;
    }
    response.on_hover_ui(|ui| {
        label(ui, "LOSS PER CYCLE");
        ui.colored_label(PEACH, format!("Diode drops    {}", joules(c.diode_j)));
        ui.colored_label(
            GOLD,
            format!("Series resistance    {}", joules(c.conduction_j)),
        );
        ui.colored_label(BLUE, format!("C2 reset    {}", joules(c.reset_j)));
        ui.colored_label(
            MINT,
            format!("Hold leakage    {:.3} nJ", c.hold_loss_j * 1e9),
        );
    });
    label(ui, "HOVER OVER THE BAR FOR LOSS DETAILS");
    ui.colored_label(
        PEACH,
        "Simulated only. No plasma drive or credit to the live array.",
    );
}

// The long, current-free hold sits between the two transfer intervals.
// Expose separate local time axes so the LC transients remain legible.
fn phases(c: &Case) -> [(usize, usize); 2] {
    let epsilon = c.peak_a * 1e-8;
    let send_end = c.trace.iter().rposition(|s| s[3] > epsilon).unwrap() + 1;
    let reclaim_start = c.trace.iter().position(|s| s[3] < -epsilon).unwrap() - 1;
    [(0, send_end), (reclaim_start, c.trace.len() - 1)]
}

fn scope(ui: &mut Ui, cases: &[Case], active: &mut usize, cursor: &mut usize) {
    ui.horizontal(|ui| {
        ui.label(RichText::new("Transfer traces").size(19.).strong());
        ComboBox::from_id_salt("return5-case")
            .width(182.)
            .selected_text(&cases[*active].name)
            .show_ui(ui, |ui| {
                for (i, case) in cases.iter().enumerate() {
                    if ui.selectable_value(active, i, &case.name).changed() {
                        *cursor = case.peak(true);
                    }
                }
            });
        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            for (title, send) in [("Reclaim peak", false), ("Send peak", true)] {
                if ui
                    .button(title)
                    .on_hover_text("Locate the largest sampled current in this phase")
                    .clicked()
                {
                    *cursor = cases[*active].peak(send);
                }
            }
        });
    });
    let c = &cases[*active];
    let (area, response) =
        ui.allocate_exact_size(vec2(ui.available_width(), 276.), Sense::click_and_drag());
    let p = ui.painter_at(area);
    p.rect_filled(area, 8, BACK);
    let draw = |at, align, text: &str, color| {
        p.text(at, align, text, FontId::monospace(11.5), color);
    };
    let graph = Rect::from_min_max(area.min + vec2(88., 36.), area.max - vec2(40., 30.));
    let gap_width = 82.;
    let width = (graph.width() - gap_width) / 2.;
    let max_v = c
        .trace
        .iter()
        .fold(0_f64, |m, point| m.max(point[1]).max(point[2]))
        .ceil();
    let yv = |v: f64| graph.top() + 97. * (1. - v / max_v) as f32;
    let yi = |a: f64| graph.bottom() - 42. * (1. + a / c.peak_a) as f32;
    let grid = Stroke::new(0.75_f32, LINE);
    let marks = [
        (yv(max_v), format!("{max_v:.1} V")),
        (yv(max_v / 2.), format!("{:.1} V", max_v / 2.)),
        (yv(0.), "0 V".into()),
        (yi(c.peak_a), current(c.peak_a)),
        (yi(0.), "0 mA".into()),
        (yi(-c.peak_a), current(-c.peak_a)),
    ];
    for (y, value) in &marks {
        draw(
            pos2(graph.left() - 9., *y),
            Align2::RIGHT_CENTER,
            value,
            GRAY,
        );
    }
    for (i, (start, end)) in phases(c).into_iter().enumerate() {
        let left = graph.left() + i as f32 * (width + gap_width);
        let title = if i == 0 {
            "SEND   /   D1"
        } else {
            "RECLAIM   /   D2"
        };
        draw(
            pos2(left + width / 2., area.top() + 16.),
            Align2::CENTER_CENTER,
            title,
            if i == 0 { BLUE } else { MINT },
        );
        let origin = c.trace[start][0];
        let span = c.trace[end][0] - origin;
        let x = |t: f64| left + width * ((t - origin) / span) as f32;
        for j in 0..=2 {
            let t = span * j as f64 / 2.;
            let at = x(origin + t);
            p.vline(at, graph.y_range(), grid);
            draw(
                pos2(at, graph.bottom() + 16.),
                Align2::CENTER_CENTER,
                &duration(t),
                GRAY,
            );
        }
        for (y, _) in &marks {
            p.hline(left..=left + width, *y, grid);
        }
        for (k, color) in [(1, BLUE), (2, MINT), (3, GOLD)] {
            let at = |s: &Sample| pos2(x(s[0]), if k == 3 { yi(s[k]) } else { yv(s[k]) });
            let points = c.trace[start..=end].iter().map(at).collect();
            p.add(Shape::line(points, Stroke::new(2_f32, color)));
            if (start..=end).contains(cursor) {
                p.circle_filled(at(&c.trace[*cursor]), 3.6, color);
            }
        }
        if (start..=end).contains(cursor) {
            p.vline(
                x(c.trace[*cursor][0]),
                graph.y_range(),
                Stroke::new(1_f32, INK),
            );
        }
        if let Some(pos) = response
            .interact_pointer_pos()
            .filter(|pos| (left - 20.0..=left + width + 20.0).contains(&pos.x))
        {
            let gap = |s: &Sample| (x(s[0]) - pos.x).abs();
            *cursor = start
                + c.trace[start..=end]
                    .iter()
                    .enumerate()
                    .min_by(|(_, a), (_, b)| gap(a).total_cmp(&gap(b)))
                    .unwrap()
                    .0;
        }
    }
    response.on_hover_cursor(CursorIcon::Crosshair).on_hover_text(
        "Click or drag over a transfer to read the sampled voltages and signed inductor current.");
    let [t, v1, v2, a] = c.trace[*cursor];
    ui.horizontal(|ui| {
        ui.colored_label(BLUE, format!("C1   {v1:.4} V"));
        ui.colored_label(MINT, format!("C2   {v2:.4} V"));
        ui.colored_label(GOLD, format!("L1   {}", current(a)));
        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            label(ui, &format!("ELAPSED   {}", duration(t)));
        });
    });
    ui.colored_label(
        GRAY,
        format!(
            "Time starts at zero in each phase. The {} hold and final reset are omitted.",
            duration(c.hold_s)
        ),
    );
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn depleted_tank_has_no_hidden_recharge() {
        let trains = Trains::default();
        assert_eq!(trains.cases[0].first_missed_target, 13);
        for run in trains.cases {
            assert!(
                run.events
                    .windows(2)
                    .all(|e| e[0].remaining_j > e[1].remaining_j)
            );
            assert_eq!(
                run.events.iter().position(|e| e.fraction <= 0.5).unwrap() + 1,
                run.first_missed_target
            );
            assert!(run.events.last().unwrap().fraction <= 0.);
        }
    }

    #[test]
    fn charge_transfer_ledger_includes_hold_and_reset() {
        for c in Study::default().cases {
            let [(_, send_end), (reclaim_start, last)] = phases(&c);
            let e = |i: usize| 0.5 * c.tank_f * c.trace[i][1].powi(2);
            assert!(c.peak(true) < send_end && c.peak(false) > reclaim_start);
            assert!((c.trace[reclaim_start][0] - c.trace[send_end][0] - c.hold_s).abs() < 1e-15);
            assert!((e(0) - e(send_end) - c.sent_j).abs() < 1e-15);
            assert!((e(last) - e(send_end) - c.returned_j).abs() < 1e-15);
            assert!((0.5 * c.load_f * c.trace[last][2].powi(2) - c.reset_j).abs() < 1e-15);
            assert!(
                (c.diode_j + c.conduction_j + c.hold_loss_j + c.reset_j - c.loss_j).abs() < 1e-15
            );
            assert!((c.sent_j - c.returned_j - c.loss_j).abs() < 1e-15);
            assert!((c.returned_j / c.sent_j - c.fraction).abs() < 1e-12);
        }
    }
}
