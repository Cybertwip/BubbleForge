//! Offline KiCad inspector. References, pin directions and tile paths are the
//! same generated records used for schematic and board parity checks.
use anyhow::{Context, Result, ensure};
use std::collections::BTreeMap;

const CONNECTIONS: &str = include_str!("../research/arrays/224/connections.csv");
const TILES: &str = include_str!("../research/arrays/224/tiles.csv");
const EXPANSION_CONNECTIONS: &str = include_str!("../research/arrays/96/connections.csv");
const EXPANSION_TILES: &str = include_str!("../research/arrays/96/tiles.csv");
const TILES_PER_SHELL: usize = 144;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct Pin {
    reference: &'static str,
    number: usize,
    function: &'static str,
    kind: &'static str,
    net: &'static str,
}

impl Pin {
    fn output(self) -> bool {
        matches!(self.kind, "output" | "power_out")
    }
}

struct Part {
    model: &'static str,
    value: &'static str,
    pins: Vec<Pin>,
}

pub struct Wiring {
    parts: BTreeMap<&'static str, Part>,
    nets: BTreeMap<&'static str, Vec<Pin>>,
    // Tile number minus one indexes the receiver module. Internal tile
    // terminals share its three nets and do not add carrier pins.
    shells: Vec<&'static str>,
    active: Pin,
    results: Vec<Pin>,
    query: String,
    #[cfg(feature = "desktop")]
    terminal_filter: String,
}

// The generator produces unquoted, comma-free fields in both pin maps.
fn fields<const N: usize>(line: &'static str) -> Result<[&'static str; N]> {
    let mut split = line.split(',');
    let row = std::array::from_fn(|_| split.next().unwrap_or_default());
    ensure!(
        split.next().is_none() && row.iter().all(|field| !field.is_empty()),
        "Expected {N} fields in {line}"
    );
    Ok(row)
}

fn ref_key(reference: &str) -> (&str, usize) {
    let prefix = reference.trim_end_matches(|c: char| c.is_ascii_digit());
    (
        prefix,
        reference[prefix.len()..].parse().unwrap_or_default(),
    )
}

impl Wiring {
    pub fn load() -> Result<Self> {
        Self::parse(CONNECTIONS, TILES, 224)
    }

    pub fn load_expansion() -> Result<Self> {
        Self::parse(EXPANSION_CONNECTIONS, EXPANSION_TILES, 96)
    }

    fn parse(connections: &'static str, tiles: &'static str, cells: usize) -> Result<Self> {
        let mut parts = BTreeMap::new();
        let mut nets: BTreeMap<_, Vec<Pin>> = BTreeMap::new();
        let mut rows = connections.lines();
        ensure!(
            rows.next() == Some("reference,model,value,pin,function,type,net"),
            "Invalid pin map header"
        );
        for row in rows {
            let [reference, model, value, number, function, kind, net] = fields(row)?;
            let number = number
                .parse()
                .with_context(|| format!("Pin number on {reference}"))?;
            ensure!(
                matches!(kind, "input" | "output" | "power_in" | "power_out"),
                "Invalid pin type on {reference}.{number}"
            );
            let part = parts.entry(reference).or_insert_with(|| Part {
                model,
                value,
                pins: Vec::new(),
            });
            ensure!(
                (part.model, part.value) == (model, value)
                    && number == part.pins.len() + 1
                    && !part.pins.iter().any(|p| p.function == function),
                "Inconsistent or duplicate pin on {reference}.{number}"
            );
            let pin = Pin {
                reference,
                number,
                function,
                kind,
                net,
            };
            part.pins.push(pin);
            nets.entry(net).or_default().push(pin);
        }
        for (net, pins) in &mut nets {
            pins.sort_by_key(|p| (!p.output(), ref_key(p.reference), p.number));
            let drivers = pins.iter().filter(|p| p.output()).count();
            ensure!(
                drivers == 1 && pins.len() > 1,
                "{net} needs one driver and a sink"
            );
            let sink = if pins[0].kind == "power_out" {
                "power_in"
            } else {
                "input"
            };
            ensure!(
                pins[1..].iter().all(|p| p.kind == sink),
                "Mixed signal and power on {net}"
            );
        }

        let mut rows = tiles.lines();
        ensure!(
            rows.next() == Some("tile,shell,index,acoustic,positive,negative"),
            "Invalid tile map header"
        );
        let mut shells = Vec::new();
        for (i, row) in rows.enumerate() {
            let [tile, shell, index, sound, ac, ground] = fields(row)?;
            let part = parts
                .get(shell)
                .with_context(|| format!("{tile} has no shell"))?;
            let cell = i / TILES_PER_SHELL + 1;
            ensure!(
                tile == format!("T{}", i + 1)
                    && ref_key(shell) == ("RX", cell)
                    && index.parse::<usize>()? == i % TILES_PER_SHELL + 1
                    && part.model == "Shell"
                    && part.pins.len() == 3
                    && [sound, ac, ground]
                        == [part.pins[0].net, part.pins[1].net, part.pins[2].net]
                    && sound == format!("M_SHELL{cell}")
                    && ac == format!("AC_S{cell}")
                    && ground == "GND",
                "Invalid internal wiring for {tile}"
            );
            shells.push(shell);
        }
        let receivers = parts.values().filter(|p| p.model == "Shell").count();
        ensure!(
            receivers == cells && shells.len() == cells * TILES_PER_SHELL,
            "Incomplete array or internal tile map"
        );
        let active = *parts
            .get("CELL1")
            .context("Missing first chamber")?
            .pins
            .iter()
            .find(|p| p.output())
            .context("Missing chamber outputs")?;
        let mut wiring = Self {
            parts,
            nets,
            shells,
            active,
            results: Vec::new(),
            query: String::new(),
            #[cfg(feature = "desktop")]
            terminal_filter: String::new(),
        };
        wiring.refresh();
        Ok(wiring)
    }

    /// Component, net, carrier pin and internal tile counts.
    pub fn counts(&self) -> (usize, usize, usize, usize) {
        (
            self.parts.len(),
            self.nets.len(),
            self.nets.values().map(Vec::len).sum(),
            self.shells.len(),
        )
    }

    /// Select a reference, a tile number such as T145 or an exact net such as =DC33.
    pub fn select(&mut self, reference: &str) {
        self.query = reference.into();
        self.refresh();
    }

    fn tile_number(&self) -> Option<usize> {
        let query = self.query.trim();
        let number = query.strip_prefix(['T', 't'])?.parse().ok()?;
        (1..=self.shells.len()).contains(&number).then_some(number)
    }

    // Rebuild only on filter changes. Store the matching pin, so a net search
    // opens the correct channel even on the 32-input collector.
    fn refresh(&mut self) {
        self.results.clear();
        #[cfg(feature = "desktop")]
        self.terminal_filter.clear();
        let query = self.query.trim().to_ascii_uppercase();
        if let Some(net) = query.strip_prefix('=') {
            if let Some(pins) = self.nets.get(net) {
                self.results.extend_from_slice(pins);
            }
        } else if let Some(index) = self.tile_number() {
            self.results
                .push(self.parts[self.shells[index - 1]].pins[0]);
        } else {
            for (reference, part) in &self.parts {
                let pin = if reference.contains(&query)
                    || part.model.to_ascii_uppercase().contains(&query)
                    || part.value.to_ascii_uppercase().contains(&query)
                {
                    part.pins.iter().find(|p| p.output()).or(part.pins.first())
                } else {
                    part.pins.iter().find(|p| p.net.contains(&query))
                };
                if let Some(pin) = pin {
                    self.results.push(*pin);
                }
            }
            let first = if query.is_empty() {
                self.active.reference
            } else {
                &query
            };
            self.results.sort_by_key(|p| {
                (
                    p.reference != first,
                    p.net != query,
                    p.net == query && !p.output(),
                    ref_key(p.reference),
                )
            });
        }
        if let Some(pin) = self.results.first().filter(|_| !query.is_empty()) {
            self.active = *pin;
        }
    }
}

#[cfg(feature = "desktop")]
mod desktop {
    use super::*;
    use crate::ui::theme::{BLUE, GRAY, MINT, PEACH, card, heading, label};
    use eframe::egui::{Color32, RichText, ScrollArea, TextEdit, Ui};

    fn color(pin: Pin) -> Color32 {
        if pin.net.starts_with("M_") {
            MINT
        } else if pin.kind.starts_with("power") {
            PEACH
        } else {
            BLUE
        }
    }

    fn endpoint(pin: Pin) -> String {
        format!(
            "{}.{:<2}   {:<8}   {}",
            pin.reference, pin.number, pin.function, pin.kind
        )
    }

    impl Wiring {
        pub fn show(&mut self, ui: &mut Ui) {
            let (parts, nets, pins, tiles) = self.counts();
            card(ui, |ui| {
                heading(
                    ui,
                    "KiCad pin inspector",
                    &format!(
                        "{parts} PARTS   /   {nets} NETS   /   {pins} PINS   /   {tiles} TILES"
                    ),
                );
                ui.horizontal(|ui| {
                    let changed = ui
                        .add(
                            TextEdit::singleline(&mut self.query)
                                .hint_text("Reference, model, net or tile")
                                .desired_width(275.),
                        )
                        .changed();
                    if ui.small_button("Clear").clicked() {
                        self.select("");
                    } else if changed {
                        self.refresh();
                    }
                    ui.colored_label(
                        GRAY,
                        "Try CELL33, =BUS or T145. Choose a pin, then follow a terminal.",
                    );
                });
                ui.separator();
                if self.results.is_empty() {
                    ui.colored_label(GRAY, "No matching components, nets or tiles.");
                    return;
                }

                let active = self.active;
                let part = &self.parts[active.reference];
                let ends = &self.nets[active.net];
                let mut next = None;
                let mut trace = false;
                let height = (ui.available_height() - 138.).clamp(235., 440.);
                let row_height = ui.spacing().interact_size.y.max(
                    ui.text_style_height(&eframe::egui::TextStyle::Monospace)
                        + 2. * ui.spacing().button_padding.y,
                );
                ui.columns(3, |columns| {
                    let ui = &mut columns[0];
                    label(ui, &format!("COMPONENTS   /   {}", self.results.len()));
                    ui.colored_label(GRAY, "Reference and model");
                    ScrollArea::vertical()
                        .id_salt(("references", &self.query))
                        .max_height(height)
                        .show_rows(ui, row_height, self.results.len(), |ui, range| {
                            for &pin in &self.results[range] {
                                let p = &self.parts[pin.reference];
                                let name = format!("{:<9} {}", pin.reference, p.model);
                                if ui
                                    .selectable_label(
                                        pin.reference == active.reference,
                                        RichText::new(name).monospace(),
                                    )
                                    .on_hover_text(p.value)
                                    .clicked()
                                {
                                    next = Some(pin);
                                }
                            }
                        });

                    let ui = &mut columns[1];
                    label(
                        ui,
                        &format!("{}   /   {} PINS", active.reference, part.pins.len()),
                    );
                    ui.colored_label(MINT, part.value);
                    ScrollArea::vertical()
                        .id_salt(("pins", active.reference))
                        .max_height(height)
                        .show(ui, |ui| {
                            for &pin in &part.pins {
                                let attached = &self.nets[pin.net];
                                let text = format!(
                                    "{:>2}   {:<8}  {:<11} {}",
                                    pin.number,
                                    pin.function,
                                    pin.net,
                                    if pin.output() { "OUT" } else { "IN" }
                                );
                                let response = ui.selectable_label(
                                    pin == active,
                                    RichText::new(text).monospace().color(color(pin)),
                                );
                                if response.clicked() {
                                    next = Some(pin);
                                }
                                response.on_hover_ui(|ui| {
                                    label(
                                        ui,
                                        &format!("{}   /   {} TERMINALS", pin.net, attached.len()),
                                    );
                                    for &peer in attached.iter().take(8) {
                                        ui.monospace(endpoint(peer));
                                    }
                                    if attached.len() > 8 {
                                        ui.colored_label(
                                            GRAY,
                                            "Select this pin to inspect the full list.",
                                        );
                                    }
                                });
                            }
                        });

                    let ui = &mut columns[2];
                    label(
                        ui,
                        &format!("{}   /   {} TERMINALS", active.net, ends.len()),
                    );
                    ui.horizontal(|ui| {
                        ui.add(
                            TextEdit::singleline(&mut self.terminal_filter)
                                .hint_text("Filter terminals")
                                .desired_width(145.),
                        );
                        trace = ui.small_button("Trace net").clicked();
                    });
                    let filter = self.terminal_filter.trim().to_ascii_uppercase();
                    let matches: Vec<_> = ends
                        .iter()
                        .filter(|p| p.reference.contains(&filter) || p.function.contains(&filter))
                        .collect();
                    if matches.is_empty() {
                        ui.colored_label(GRAY, "No matching terminals.");
                    }
                    ScrollArea::vertical()
                        .id_salt(("ends", active.net, &filter))
                        .max_height(height)
                        .show_rows(ui, row_height, matches.len(), |ui, range| {
                            for &&pin in &matches[range] {
                                if ui
                                    .selectable_label(
                                        pin == active,
                                        RichText::new(endpoint(pin)).monospace().color(color(pin)),
                                    )
                                    .on_hover_text(self.parts[pin.reference].value)
                                    .clicked()
                                {
                                    next = Some(pin);
                                    trace = true;
                                }
                            }
                        });
                });

                ui.separator();
                ui.horizontal(|ui| {
                    ui.colored_label(BLUE, "Signal");
                    ui.colored_label(PEACH, "Power");
                    ui.colored_label(MINT, "Mechanical coupling");
                    ui.separator();
                    let sinks = if ends.len() == 2 {
                        "1 sink".into()
                    } else {
                        format!("{} sinks", ends.len() - 1)
                    };
                    ui.monospace(format!(
                        "{}   ←   {}.{}   /   {sinks}",
                        active.net, ends[0].reference, ends[0].number
                    ));
                });
                if part.model == "Shell" {
                    let first = (ref_key(active.reference).1 - 1) * TILES_PER_SHELL + 1;
                    let last = first + TILES_PER_SHELL - 1;
                    let tile = self.tile_number().unwrap_or(first);
                    ui.colored_label(GRAY, format!(
                        "T{tile}   /   {} contains T{first}–T{last}   /   Sound {}   /   Positive {}   /   Return {}",
                        active.reference, part.pins[0].net, part.pins[1].net, part.pins[2].net));
                } else {
                    ui.colored_label(GRAY, "Functional module pins. Mechanical links represent cell coupling. Each RX shell contains 144 internal tiles.");
                }
                if trace {
                    self.select(&format!("={}", active.net));
                }
                if let Some(pin) = next {
                    if pin.net != active.net {
                        self.terminal_filter.clear();
                        if self.query.starts_with('=') {
                            self.select(&format!("={}", pin.net));
                        }
                    }
                    self.active = pin;
                }
            });
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn embedded_sheet_and_terminal_navigation() -> Result<()> {
        let mut view = Wiring::load()?;
        assert_eq!(view.counts(), (1187, 2086, 5612, 32256));
        view.select("cell33");
        assert_eq!(view.active.reference, "CELL33");
        view.select("=fire33");
        assert_eq!(view.active.reference, "SEQ2");
        assert_eq!(view.results[1].reference, "DRV33");
        view.select("=SRC_RET");
        assert_eq!(view.active.reference, "J1");
        for prefix in ["SUP", "RET"] {
            for lane in 1..=8 {
                let name = format!("{prefix}{lane}");
                view.select(&format!("={name}"));
                assert_eq!(view.results.len(), 2);
                assert_eq!(view.active.reference, "FAN1");
                assert_eq!(view.results[1].reference, "HUB1");
                assert!(view.results.iter().all(|p| p.function == name));
            }
        }
        view.select("=GND");
        assert_eq!(view.active.reference, "HUB1");
        assert!(view.results.len() > 1000);
        for bank in 1..=7 {
            view.select(&format!("=RAW{bank}"));
            assert_eq!(view.active.reference, format!("COL{bank}"));
            assert_eq!(view.results.len(), 2);
            assert_eq!(view.results[1].reference, "OR1");
            assert_eq!(view.results[1].function, format!("IN{bank}"));
        }
        view.select("=POOL");
        assert_eq!(view.active.reference, "OR1");
        assert_eq!(view.results.len(), 4);
        assert!(view.results.iter().any(|p| p.reference == "PM1"));
        view.select("=STORE1");
        assert_eq!(view.active.function, "VSTOR");
        assert_eq!(view.results[1].reference, "COUT1");
        view.select("=BUFFER");
        assert_eq!(view.active.reference, "PM1");
        assert_eq!(view.active.function, "GATED");
        view.select("T145");
        assert_eq!(view.active.reference, "RX2");
        assert_eq!(view.active.net, "M_SHELL2");
        view.select("t32256");
        assert_eq!(view.active.reference, "RX224");
        view.select("T32257");
        assert!(view.results.is_empty());
        Ok(())
    }

    #[test]
    fn expansion_sheet_and_terminal_navigation() -> Result<()> {
        let mut view = Wiring::load_expansion()?;
        assert_eq!(view.counts().3, 96 * 144);
        assert!(!view.parts.contains_key("CELL97"));
        for cell in 1..=96 {
            view.select(&format!("CELL{cell}"));
            assert_eq!(view.active.reference, format!("CELL{cell}"));
            view.select(&format!("T{}", cell * 144));
            assert_eq!(view.active.reference, format!("RX{cell}"));
            assert_eq!(view.active.net, format!("M_SHELL{cell}"));
        }
        view.select("T13825");
        assert!(view.results.is_empty());
        assert!(Wiring::parse(EXPANSION_CONNECTIONS, EXPANSION_TILES, 224).is_err());
        Ok(())
    }

    #[test]
    fn rejects_duplicate_pins_bad_nets_and_bad_tiles() {
        const HEADER: &str = "reference,model,value,pin,function,type,net\n";
        let bad = [
            ("J1,X,X,1,D,output,N\nJ1,X,X,1,R,input,N", "duplicate pin"),
            ("J1,X,X,1,D,output,N", "driver and a sink"),
            (
                "J1,X,X,1,D,input,N\nJ2,X,X,1,D,input,N",
                "driver and a sink",
            ),
            (
                "J1,X,X,1,D,output,N\nJ2,X,X,1,D,output,N",
                "driver and a sink",
            ),
        ];
        for (rows, reason) in bad {
            let pins = format!("{HEADER}{rows}").leak();
            let error = Wiring::parse(pins, TILES, 224).err().unwrap();
            assert!(error.to_string().contains(reason));
        }
        let tiles = "tile,shell,index,acoustic,positive,negative\nT1,RX1,1,M_SHELL1,AC_S2,GND";
        let error = Wiring::parse(CONNECTIONS, tiles, 224).err().unwrap();
        assert!(error.to_string().contains("Invalid internal wiring"));
    }
}
