use super::*;
use std::collections::HashMap;

fn test_panel(ctx: &Context) -> Panel {
    Panel::new(
        ctx,
        Sim::new().unwrap(),
        Wiring::load().unwrap(),
        Wiring::load_expansion().unwrap(),
    )
}

fn frame(ctx: &Context, panel: &mut Panel, size: Vec2, events: Vec<Event>) -> FullOutput {
    ctx.run(
        RawInput {
            screen_rect: Some(Rect::from_min_size(Pos2::ZERO, size)),
            events,
            ..Default::default()
        },
        |ctx| panel.show(ctx),
    )
}

#[test]
fn transport_and_controls() {
    let ctx = Context::default();
    let mut panel = test_panel(&ctx);
    let pump = |p: &mut Panel, events| frame(&ctx, p, Vec2::from(SIZE), events);
    let locate = |p: &mut Panel, label: &str| {
        pump(p, vec![])
            .shapes
            .iter()
            .find_map(|s| match &s.shape {
                Shape::Text(t) if t.galley.text() == label => {
                    Some(t.pos + t.galley.rect.center().to_vec2())
                }
                _ => None,
            })
            .unwrap_or_else(|| panic!("Missing {label}"))
    };
    let click = |p: &mut Panel, label: &str| {
        let pos = locate(p, label);
        pump(p, vec![Event::PointerMoved(pos)]);
        for pressed in [true, false] {
            pump(
                p,
                vec![Event::PointerButton {
                    pos,
                    button: PointerButton::Primary,
                    pressed,
                    modifiers: Modifiers::NONE,
                }],
            );
        }
    };
    pump(&mut panel, vec![]);
    click(&mut panel, "Pause");
    assert!(!panel.running);
    click(&mut panel, "Reset");
    assert_eq!(panel.sim.snapshot().elapsed_s, 0.);
    click(&mut panel, "Step");
    assert_eq!(panel.sim.snapshot().elapsed_s, 0.1);
    assert_eq!(panel.cursor_us, 1.);
    assert_eq!(panel.sim.op().distribution.bus_w, 24);
    click(&mut panel, "4 W");
    click(&mut panel, "24 W");
    assert_eq!(panel.sim.op().distribution.bus_w, 24);
    assert!(panel.sim.op().deficit_w < 1e-3);
    let before_study = panel.sim.json();
    click(&mut panel, "Expansion");
    assert!(panel.page == Page::Expansion);
    locate(&mut panel, "First peak");
    click(&mut panel, "Near 24 W");
    locate(&mut panel, "224 cells use all 24 W before controls.");
    locate(&mut panel, "LAST RADIUS");
    click(&mut panel, "Capillary scale");
    locate(&mut panel, "Geometry exceeded");
    locate(&mut panel, "Reaches the 2 mm source position.");
    click(&mut panel, "0 g");
    locate(&mut panel, "Shaped pulse · 0 g");
    click(&mut panel, "Cavity energy");
    click(&mut panel, "Short pulse");
    click(&mut panel, "Reference");
    click(&mut panel, "1 g");
    locate(&mut panel, "First peak");
    click(&mut panel, "Expansion 96");
    assert!(panel.show_design);
    locate(&mut panel, "33.033 mm");
    locate(&mut panel, "18.244 W");
    locate(&mut panel, "39.97 %");
    click(&mut panel, "69.077 µs");
    locate(&mut panel, "Alternate pulse  ·  wiring unchanged");
    locate(&mut panel, "21.60 %");
    click(&mut panel, "Design point");
    locate(&mut panel, "Design point  ·  shaped plasma pulse");
    click(&mut panel, "Inspect 96-cell wiring");
    assert!(panel.page == Page::Wiring && panel.inspect_expansion);
    click(&mut panel, "Live reference · 224");
    assert!(!panel.inspect_expansion);
    click(&mut panel, "Expansion 96");
    assert!(panel.inspect_expansion);
    assert_eq!(panel.sim.json(), before_study);
    click(&mut panel, "Field");
    assert!(panel.page == Page::Field);
    assert_eq!(panel.field_probe, 2);
    click(&mut panel, "Peak pressure");
    assert!((panel.cursor_us - 22.643).abs() < 0.01);
    click(&mut panel, "2 mm");
    assert_eq!(panel.field_probe, 0);
    click(&mut panel, "Peak inward flux");
    assert!(panel.sim.op().acoustic_field.probes[0].at(panel.cursor_us * 1e-6)[3] < -2.);
    click(&mut panel, "Cell model");
    click(&mut panel, "72 W");
    click(&mut panel, "256 Hz");
    assert_eq!(panel.sim.op().rate_hz, 256);
    assert_eq!(panel.sim.snapshot().elapsed_s, 0.);
    assert!(panel.sim.op().low_loss);
    click(&mut panel, "High return");
    assert!(panel.sim.op().tuned);
    click(&mut panel, "Low loss");
    assert!(panel.sim.op().low_loss);
    let pos = locate(&mut panel, "PLAYBACK") + vec2(0., 47.);
    pump(&mut panel, vec![Event::PointerMoved(pos)]);
    let mouse = |pos, pressed| Event::PointerButton {
        pos,
        pressed,
        button: PointerButton::Primary,
        modifiers: Modifiers::NONE,
    };
    pump(&mut panel, vec![mouse(pos, true)]);
    let end = pos - vec2(0., 20.);
    pump(&mut panel, vec![Event::PointerMoved(end)]);
    pump(&mut panel, vec![mouse(end, false)]);
    assert!(panel.speed > 1.);
    click(&mut panel, "Probe pins");
    assert!(panel.page == Page::Wiring);
    assert!(!panel.inspect_expansion);
    click(&mut panel, "Expansion 96");
    assert!(panel.inspect_expansion);
    click(&mut panel, "Energy");
    assert!(panel.page == Page::Energy);
    click(&mut panel, "DC feed");
    assert!(panel.page == Page::Feed);
    click(&mut panel, "Fuse study");
    assert_eq!(panel.study_milliohm, 23.2);
    click(&mut panel, "Probe HUB1");
    assert!(panel.page == Page::Wiring);
    assert!(!panel.inspect_expansion);
    click(&mut panel, "Cell model");
    assert!(panel.page == Page::Cell);
}

/// CPU rasterizer for CI previews. Uses egui's real meshes and font atlas
/// so this also catches clipping and first-frame layout regressions.
#[test]
fn previews() {
    let Some(dest) = std::env::var_os("BUBBLEFORGE_PREVIEWS") else {
        return;
    };
    let dest = std::path::PathBuf::from(dest);
    std::fs::create_dir_all(&dest).unwrap();
    for (page, file, w, h) in [
        (Page::Cell, "Simulator", 1280, 880),
        (Page::Cell, "Screenshot", 1466, 782),
        (Page::Cell, "MainTrain", 1100, 655),
        (Page::Cell, "LowLoss", 1466, 782),
        (Page::Cell, "Diode", 1280, 880),
        (Page::Cell, "BubbleForgeWiring", 1280, 880),
        (Page::Expansion, "Expansion", 1280, 880),
        (Page::Expansion, "ExpansionCapillary", 1280, 880),
        (Page::Expansion, "ExpansionCompact", 1100, 655),
        (Page::Expansion, "Expansion96", 1280, 880),
        (Page::Expansion, "Expansion96Compact", 1100, 655),
        (Page::Field, "Field", 1280, 880),
        (Page::Field, "FieldCompact", 1100, 655),
        (Page::Energy, "Energy", 1280, 880),
        (Page::Feed, "Feed", 1280, 880),
        (Page::Cell, "PulseTrain", 1280, 880),
        (Page::Cell, "PulseTrainCompact", 1100, 655),
        (Page::Wiring, "Wiring", 1280, 880),
        (Page::Wiring, "Wiring96", 1280, 880),
        (Page::Cell, "Compact", 1100, 655),
    ] {
        let ctx = Context::default();
        let mut panel = test_panel(&ctx);
        panel.page = page;
        let mut board = dashboard::App::new(&ctx);
        let primary = matches!(
            file,
            "Simulator"
                | "Screenshot"
                | "LowLoss"
                | "Diode"
                | "MainTrain"
                | "PulseTrain"
                | "PulseTrainCompact"
                | "BubbleForgeWiring"
        );
        board.wiring = file == "BubbleForgeWiring";
        if file == "Diode" {
            board.running = false;
            board.sim.select(false, 0).unwrap();
        } else if file == "LowLoss" {
            board.sim.select_loop(1).unwrap();
            board.sim.set_shot(49).unwrap();
        } else if file == "Screenshot" {
            board.sim.set_shot(3).unwrap();
        }
        if matches!(file, "MainTrain" | "PulseTrain") {
            board.running = false;
            board.sim.select(true, 0).unwrap();
            board.sim.set_shot(5).unwrap();
        }
        recovery::seek(
            &mut board.sim,
            if file == "Simulator" { 0.49 } else { 2.49 },
        );
        panel.show_design = file.starts_with("Expansion96");
        panel.inspect_expansion = file == "Wiring96";
        if file == "ExpansionCapillary" {
            panel.expansion.capillary_scale();
        }
        panel.sim.advance(48.0);
        panel.cursor_us = if page == Page::Field { 22.643 } else { 7.2 };
        let mut textures = HashMap::<TextureId, ColorImage>::new();
        let mut shapes = Vec::new();
        for _ in 0..3 {
            panel.last_frame = Instant::now() + Duration::from_secs(30);
            board.last_frame = panel.last_frame;
            let size = vec2(w as f32, h as f32);
            let result = if primary {
                sim_frame(&ctx, &mut board, size, vec![])
            } else {
                frame(&ctx, &mut panel, size, vec![])
            };
            shapes = result.shapes;
            for (id, delta) in result.textures_delta.set {
                let image = match delta.image {
                    ImageData::Font(f) => ColorImage {
                        size: f.size,
                        pixels: f.srgba_pixels(None).collect(),
                    },
                    ImageData::Color(c) => (*c).clone(),
                };
                if let Some([ox, oy]) = delta.pos {
                    let dest = textures.get_mut(&id).unwrap();
                    for y in 0..image.height() {
                        for x in 0..image.width() {
                            dest[(x + ox, y + oy)] = image[(x, y)];
                        }
                    }
                } else {
                    textures.insert(id, image);
                }
            }
        }
        let mut pixels = vec![0u8; w * h * 3];
        for command in ctx.tessellate(shapes, 1.0) {
            let epaint::Primitive::Mesh(mesh) = command.primitive else {
                continue;
            };
            let tex = &textures[&mesh.texture_id];
            for face in mesh.indices.as_chunks::<3>().0 {
                let [a, b, c] = [0, 1, 2].map(|i| mesh.vertices[face[i] as usize]);
                let e = b.pos - a.pos;
                let f = c.pos - a.pos;
                let determinant = e.x * f.y - e.y * f.x;
                if determinant.abs() < 1e-6 {
                    continue;
                }
                let r = Rect::from_points(&[a.pos, b.pos, c.pos]).intersect(command.clip_rect);
                for y in (r.min.y.floor() as usize)..(r.max.y.ceil() as usize).min(h) {
                    for x in (r.min.x.floor() as usize)..(r.max.x.ceil() as usize).min(w) {
                        let rel = pos2(x as f32 + 0.5, y as f32 + 0.5) - a.pos;
                        let u = (rel.x * f.y - rel.y * f.x) / determinant;
                        let v = (rel.y * e.x - rel.x * e.y) / determinant;
                        if u < 0. || v < 0. || u + v > 1. {
                            continue;
                        }
                        let uv = a.uv + (b.uv - a.uv) * u + (c.uv - a.uv) * v;
                        let t = tex[(
                            (uv.x * tex.width() as f32) as usize % tex.width(),
                            (uv.y * tex.height() as f32) as usize % tex.height(),
                        )];
                        let rgba = |i: usize| {
                            (a.color[i] as f32 * (1. - u - v)
                                + b.color[i] as f32 * u
                                + c.color[i] as f32 * v)
                                * t[i] as f32
                                / 255.
                        };
                        let ix = (w * y + x) * 3;
                        for i in 0..3 {
                            pixels[ix + i] =
                                (rgba(i) + pixels[ix + i] as f32 * (1. - rgba(3) / 255.)) as u8;
                        }
                    }
                }
            }
        }
        let png = std::fs::File::create(dest.join(format!("{file}.png"))).unwrap();
        let mut encoder = png::Encoder::new(png, w as u32, h as u32);
        encoder.set_color(png::ColorType::Rgb);
        encoder
            .write_header()
            .unwrap()
            .write_image_data(&pixels)
            .unwrap();
    }
}

fn sim_frame(
    ctx: &Context,
    app: &mut dashboard::App,
    size: Vec2,
    events: Vec<Event>,
) -> FullOutput {
    ctx.run(
        RawInput {
            screen_rect: Some(Rect::from_min_size(Pos2::ZERO, size)),
            events,
            ..Default::default()
        },
        |ctx| app.show(ctx),
    )
}

#[test]
fn primary_controls_and_ledger_follow_one_finite_tank() {
    for size in [Vec2::from(MIN_SIZE), vec2(1466., 782.), Vec2::from(SIZE)] {
        let ctx = Context::default();
        let mut panel = dashboard::App::new(&ctx);
        let pump = |app: &mut dashboard::App, events| sim_frame(&ctx, app, size, events);
        let locate = |p: &mut dashboard::App, title: &str| {
            pump(p, vec![])
                .shapes
                .iter()
                .find_map(|s| match &s.shape {
                    Shape::Text(t) if t.galley.text() == title => {
                        let rect = t.galley.rect.translate(t.pos.to_vec2());
                        assert!(
                            s.clip_rect.expand(1.).contains_rect(rect),
                            "{title} clipped at {size:?} in {rect:?}"
                        );
                        Some(rect.center())
                    }
                    _ => None,
                })
                .unwrap_or_else(|| panic!("Missing {title} at {size:?}"))
        };
        let click = |p: &mut dashboard::App, title: &str| {
            let pos = locate(p, title);
            pump(p, vec![Event::PointerMoved(pos)]);
            for pressed in [true, false] {
                pump(
                    p,
                    vec![Event::PointerButton {
                        pos,
                        button: PointerButton::Primary,
                        pressed,
                        modifiers: Modifiers::NONE,
                    }],
                );
            }
        };
        pump(&mut panel, vec![]);
        let start = pump(&mut panel, vec![]);
        let mut brand_labels = 0;
        for shape in &start.shapes {
            if let Shape::Text(t) = &shape.shape {
                if t.galley.text().contains("Bubble Forge") {
                    assert_eq!(t.galley.text(), "Bubble Forge SIM");
                    brand_labels += 1;
                }
                assert!(
                    ![
                        "Cell model",
                        "Deficit to date",
                        "DC INPUT",
                        "Low loss",
                        "Array archive"
                    ]
                    .contains(&t.galley.text())
                );
            }
        }
        assert_eq!(brand_labels, 1);
        for title in [
            "Rev B",
            "Theory",
            "96.33 %",
            "115.00 µJ",
            "C3–C5 control",
            "PLAYBACK",
            "PULSE CURSOR",
            "Pause",
            "Transfer scope",
            "Copy JSON",
        ] {
            locate(&mut panel, title);
        }
        assert!(panel.running && panel.sim.is_board() && !panel.sim.is_ideal());
        click(&mut panel, "Pause");
        click(&mut panel, "Step");
        assert_eq!(panel.sim.shot(), 2);
        assert!(panel.sim.control_v() < 5.);
        click(&mut panel, "Wiring");
        locate(&mut panel, "FRET");
        locate(&mut panel, "Q2.2 S");
        click(&mut panel, "Theory");
        locate(&mut panel, "100.00 %");
        click(&mut panel, "Ideal limit");
        pump(&mut panel, vec![]);
        click(&mut panel, "Low loss");
        locate(&mut panel, "99.11 %");
        click(&mut panel, "Step");
        assert!(panel.sim.sample()[1] < 5.);
        click(&mut panel, "Single pulse");
        for item in [
            "Bubble Forge SIM",
            "72.73 %",
            "35.43 µJ",
            "25.77 µJ",
            "9.66 µJ",
            "90.34 µJ",
            "Copy JSON",
            "Transfer scope",
            "Run",
        ] {
            locate(&mut panel, item);
        }
        click(&mut panel, "Run");
        click(&mut panel, "Pause");
        assert!(!panel.running);
        click(&mut panel, "Reset");
        assert_eq!(panel.sim.time_s(), 0.);
        click(&mut panel, "Step");
        assert!(panel.sim.time_s() > 0.);
        click(&mut panel, "Reclaim peak");
        assert!(panel.sim.sample()[3] < 0.);
        click(&mut panel, "Hold");
        assert_eq!(panel.sim.phase(), "Hold");
        click(&mut panel, "Reference");
        pump(&mut panel, vec![]);
        click(&mut panel, "Loss dominates");
        locate(&mut panel, "34.55 %");
        locate(&mut panel, "3.000 Ω");
        click(&mut panel, "Pulse train");
        locate(&mut panel, "1 / 19");
        click(&mut panel, "Step");
        locate(&mut panel, "2 / 19");
        assert!(panel.sim.sample()[1] < 5.);
        click(&mut panel, "Run");
        click(&mut panel, "Pause");
        for _ in 2..19 {
            click(&mut panel, "Step");
        }
        locate(&mut panel, "19 / 19");
        locate(&mut panel, "-0.93 nJ");
        click(&mut panel, "Step");
        assert!(panel.sim.finished());
        locate(&mut panel, "Replay");
        click(&mut panel, "Wiring");
        locate(&mut panel, "Board wiring");
        locate(&mut panel, "Q1.3 D");
        click(&mut panel, "Back to simulation");
        assert!(panel.sim.finished());
        click(&mut panel, "Hold  50.00 µs");
        pump(&mut panel, vec![]);
        click(&mut panel, "Hold  2.0000 s");
        locate(&mut panel, "1 / 8");
        click(&mut panel, "Single pulse");
        locate(&mut panel, "72.73 %");
    }
}

#[test]
fn scope_maps_each_phase_and_stops_after_last_pulse() {
    let mut sim = crate::recovery::Study::default();
    assert!(sim.is_board());
    for p in [0.1, 0.9, 1.5, 2.2, 3.4, 4.] {
        recovery::seek(&mut sim, p);
        assert!((recovery::position(&sim) - p).abs() < 1e-9);
    }
    recovery::advance_replay(&mut sim, 500.);
    assert!(sim.is_idle());
    let last = sim.sample();
    recovery::advance_replay(&mut sim, 500.);
    assert_eq!(sim.sample(), last);
    for train in [false, true] {
        for i in 0..sim.case_count(train) {
            sim.select(train, i).unwrap();
            for shot in 1..=sim.shot_count() {
                sim.set_shot(shot).unwrap();
                for p in [0.01, 0.52, 1., 1.5, 2., 2.98, 3.] {
                    recovery::seek(&mut sim, p);
                    assert!((recovery::position(&sim) - p).abs() < 1e-9);
                }
            }
            sim.reset();
            recovery::advance_replay(&mut sim, 1000.);
            assert!(sim.finished());
            let energy = sim.summary().remaining_j;
            recovery::advance_replay(&mut sim, 100.);
            assert_eq!(sim.summary().remaining_j, energy);
        }
    }
}

#[test]
fn continuous_replay_takes_large_steps_without_restarting() {
    let ctx = Context::default();
    let mut app = dashboard::App::new(&ctx);
    for mode in 0..app.sim.loop_count() {
        app.sim.select_loop(mode).unwrap();
        recovery::advance_replay(&mut app.sim, 1.92 * 1_000_000. + 0.24);
        assert_eq!(app.sim.shot(), 1_000_001);
        assert!((recovery::position(&app.sim) - 0.5).abs() < 1e-7);
        assert_eq!(app.sim.summary().sent_j == 0., mode != 0);
        for _ in 0..3 {
            app.last_frame = Instant::now() - Duration::from_millis(12);
            let frame = sim_frame(&ctx, &mut app, Vec2::from(SIZE), vec![]);
            assert!(app.running && !app.sim.finished());
            let labels: Vec<_> = frame
                .shapes
                .iter()
                .filter_map(|shape| match &shape.shape {
                    Shape::Text(t) => Some(t.galley.text()),
                    _ => None,
                })
                .collect();
            assert!(labels.contains(&if mode == 0 { "100.00 %" } else { "Idle" }));
            assert!(!labels.iter().any(|s| s.contains("NaN")));
        }
    }
}
