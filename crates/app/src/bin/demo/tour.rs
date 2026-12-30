//! The scripted run (`demo --tour <folder>`). It sends real pointer and key events to the live windows, waits for
//! the outcome of each action (never longer than `LIMIT`), saves PNGs of what the software renderer drew, prints
//! one line per check, and quits. A step is: an action, then a check that is tried again until it holds.
//!
//! To add a step: push a `Step` in `steps()`. Find what to click with `Target` (the elements say where they are),
//! never with numbers.

use acetrainer_app::{App, DemoBar, Target, strings as s, view};
use acetrainer_core::{Command, Engine, MainButton, Phase, Snapshot};
use acetrainer_sim::{Scene, SimEngine};
use slint::platform::{Key, PointerEventButton, WindowEvent};
use slint::{ComponentHandle, LogicalPosition, LogicalSize, Timer, TimerMode};
use std::cell::{Cell, RefCell};
use std::collections::VecDeque;
use std::path::PathBuf;
use std::rc::Rc;
use std::time::{Duration, Instant};

/// The longest a check may wait.
const LIMIT: Duration = Duration::from_secs(4);
/// The engine sends a snapshot at most every 100 ms, so a check starts after this.
const DELAY: Duration = Duration::from_millis(250);
/// After a check holds, the look settles (hover fades) before the picture is taken.
const SETTLE: Duration = Duration::from_millis(200);
/// The whole run.
const TOTAL: Duration = Duration::from_secs(180);
const LONG_NAME: &str = "Đường bay rất dài từ bãi huấn luyện phía đông đến đảo cuối cùng";

type Res = Result<(), String>;

struct Step {
    name: String,
    act: Box<dyn Fn(&Ctx) -> Res>,
    check: Box<dyn Fn(&Ctx) -> Res>,
    shot: Option<String>,
    /// The action should end the whole app (a close request). The runner then waits for the loop to end, not for a check.
    ends_app: bool,
}

pub struct Ctx {
    app: App,
    engine: Rc<SimEngine>,
    bar: DemoBar,
    out: PathBuf,
    /// A note one step leaves for the next.
    note: RefCell<String>,
}

fn ok() -> Res {
    Ok(())
}

fn expect(cond: bool, what: impl Into<String>) -> Res {
    if cond { Ok(()) } else { Err(what.into()) }
}

impl Ctx {
    fn snap(&self) -> Snapshot {
        self.app.snapshot()
    }

    fn event(&self, event: WindowEvent) {
        self.app.with_window(|w| w.dispatch_event(event));
    }

    fn click(&self, target: Target) -> Res {
        let (x, y) = self.app.center(target).ok_or(format!("{target:?} is not on screen"))?;
        let position = LogicalPosition::new(x, y);
        self.event(WindowEvent::PointerMoved { position });
        self.event(WindowEvent::PointerPressed {
            position,
            button: PointerEventButton::Left,
        });
        self.event(WindowEvent::PointerReleased {
            position,
            button: PointerEventButton::Left,
        });
        // Leave, so no hover look is left in the next picture. A click that opens a list keeps it open.
        self.event(WindowEvent::PointerExited);
        ok()
    }

    /// A key held down: one press, then repeats, then release.
    fn hold(&self, key: impl Into<slint::SharedString>) {
        let text = key.into();
        self.event(WindowEvent::KeyPressed { text: text.clone() });
        for _ in 0..6 {
            self.event(WindowEvent::KeyPressRepeated { text: text.clone() });
        }
        self.event(WindowEvent::KeyReleased { text });
    }

    fn hover(&self, target: Target) -> Res {
        let (x, y) = self.app.center(target).ok_or(format!("{target:?} is not on screen"))?;
        self.event(WindowEvent::PointerMoved {
            position: LogicalPosition::new(x, y),
        });
        ok()
    }

    fn press(&self, target: Target) -> Res {
        self.hover(target)?;
        let (x, y) = self.app.center(target).ok_or("gone")?;
        self.event(WindowEvent::PointerPressed {
            position: LogicalPosition::new(x, y),
            button: PointerEventButton::Left,
        });
        ok()
    }

    /// Lets go of the button somewhere else, so the press is not a click.
    fn release_away(&self) -> Res {
        let position = LogicalPosition::new(2.0, 2.0);
        self.event(WindowEvent::PointerMoved { position });
        self.event(WindowEvent::PointerReleased {
            position,
            button: PointerEventButton::Left,
        });
        self.event(WindowEvent::PointerExited);
        ok()
    }

    fn key(&self, key: impl Into<slint::SharedString>) {
        let text = key.into();
        self.event(WindowEvent::KeyPressed { text: text.clone() });
        self.event(WindowEvent::KeyReleased { text });
    }

    fn scene(&self, scene: Scene) -> Res {
        self.engine.scene(scene, true);
        ok()
    }

    fn save(&self, window: &slint::Window, name: &str) -> Res {
        let image = window
            .take_snapshot()
            .map_err(|e| format!("the renderer cannot take a snapshot: {e}"))?;
        let path = self.out.join(format!("{name}.png"));
        let file = std::fs::File::create(&path).map_err(|e| format!("{}: {e}", path.display()))?;
        let mut encoder = png::Encoder::new(std::io::BufWriter::new(file), image.width(), image.height());
        encoder.set_color(png::ColorType::Rgba);
        encoder.set_depth(png::BitDepth::Eight);
        encoder
            .write_header()
            .and_then(|mut w| w.write_image_data(image.as_bytes()))
            .map_err(|e| e.to_string())
    }

    fn size(&self) -> (f32, f32) {
        self.app.with_window(|w| {
            let size = w.size().to_logical(w.scale_factor());
            (size.width, size.height)
        })
    }
}

fn step(
    name: &str,
    act: impl Fn(&Ctx) -> Res + 'static,
    check: impl Fn(&Ctx) -> Res + 'static,
    shot: Option<&str>,
) -> Step {
    Step {
        name: name.into(),
        act: Box::new(act),
        check: Box::new(check),
        shot: shot.map(Into::into),
        ends_app: false,
    }
}

/// What the view of a scene must show. One line per scene; a scene that shows the wrong thing fails the tour.
fn scene_check(scene: Scene, c: &Ctx) -> Res {
    let (snap, v) = (c.snap(), c.app.view());
    let phase = &snap.phase;
    let button = snap.main_button();
    // What the window really shows (read from its elements) is what the snapshot says.
    check_shown(c, &snap)?;
    expect(!c.app.text_cut(), "a headline or a figure is cut with \"...\"")?;
    match scene {
        Scene::NoId => expect(
            !v.connected && v.link_why == s::NEED_ID && !v.button_enabled && v.reason == s::NEED_ID,
            "no ID",
        ),
        Scene::NoGame => expect(
            !v.connected && v.link_why == s::GAME_NOT_FOUND && !v.button_enabled,
            "no game",
        ),
        Scene::Idle => expect(
            v.connected && button == MainButton::Start && v.button_enabled && !v.running,
            "idle",
        ),
        Scene::IdleTraining => expect(
            button == MainButton::Stop && v.running && !v.route_enabled,
            "idle, training",
        ),
        Scene::Waiting => expect(
            matches!(phase, Phase::WaitingForGame) && v.running,
            "waiting for the game",
        ),
        Scene::Flying | Scene::FlyingBack => expect(
            v.has_progress && v.progress_text.ends_with('%') && v.button == s::STOP,
            "flying",
        ),
        Scene::Arrived => expect(matches!(phase, Phase::Arrived), "arrived"),
        Scene::MissileOne => expect(v.missile_count == 1 && !v.nearest.is_empty(), "one missile"),
        Scene::MissilesSeveral => expect(v.missile_count > 1 && !v.nearest.is_empty(), "several missiles"),
        Scene::Respawning => expect(matches!(phase, Phase::Respawning), "respawning"),
        Scene::CityPanel | Scene::CityCard | Scene::CityWalking | Scene::CityMap | Scene::CityBack => expect(
            matches!(phase, Phase::CityTrip { .. }) && !v.detail.is_empty(),
            "in the city",
        ),
        Scene::RecordingRoute => expect(v.button == s::SAVE_ROUTE && v.hotkey == "F8", "recording a route"),
        Scene::RecordingTrip => expect(v.button == s::GIVE_UP_TRIP && v.hotkey == "F7", "recording a trip"),
        Scene::Stopped => expect(
            matches!(phase, Phase::Stopped { .. }) && !v.error.is_empty(),
            "stopped with a reason",
        ),
        Scene::NoCards => expect(v.cards == s::CARDS_NONE && !v.error.is_empty(), "no cards"),
    }
}

/// Compares the texts the live window shows with what the last snapshot should make it show.
fn check_shown(c: &Ctx, snap: &Snapshot) -> Res {
    let v = view::view(snap);
    let shown = c.app.shown().ok_or("no window")?;
    let mini = c.app.is_mini();
    let nearest = if !v.nearest.is_empty() {
        v.nearest.to_string()
    } else if mini && !v.error.is_empty() {
        v.error.to_string()
    } else if mini && !v.reason.is_empty() {
        v.reason.to_string()
    } else if mini {
        s::NO_MISSILES.to_string()
    } else {
        String::new()
    };
    let headline = if mini && v.has_progress {
        format!("{}  {}", v.state, v.progress_text)
    } else {
        v.state.to_string()
    };
    let mut want = vec![
        ("headline", shown.headline.to_string(), headline),
        ("button", shown.button.to_string(), v.button.to_string()),
        ("cards", shown.cards.to_string(), v.cards.to_string()),
        ("nearest", shown.nearest.to_string(), nearest),
    ];
    if mini {
        want.push((
            "returns",
            shown.returns.to_string(),
            format!("{} {}", s::RETURNS, v.returns),
        ));
    } else {
        let detail = if v.detail.is_empty() {
            v.link_why.to_string()
        } else {
            v.detail.to_string()
        };
        let progress = if v.has_progress {
            v.progress_text.to_string()
        } else {
            String::new()
        };
        want.push(("returns", shown.returns.to_string(), v.returns.to_string()));
        want.push(("detail", shown.detail.to_string(), detail));
        want.push(("progress", shown.progress.to_string(), progress));
    }
    for (name, got, expected) in want {
        expect(
            got == expected,
            format!("the window shows {name} {got:?}, the snapshot says {expected:?}"),
        )?;
    }
    Ok(())
}

fn scene_step(scene: Scene, prefix: &str) -> Step {
    step(
        &format!("{prefix} scene {}", scene.name()),
        move |c| c.scene(scene),
        move |c| scene_check(scene, c),
        Some(&format!("{prefix}-{}", scene.name())),
    )
}

fn steps() -> Vec<Step> {
    let mut v = Vec::new();

    // Start and stop with the main button.
    v.push(step(
        "big window: idle, ready",
        |c| c.scene(Scene::Idle),
        |c| scene_check(Scene::Idle, c),
        Some("01-idle"),
    ));
    v.push(step(
        "main button starts",
        |c| c.click(Target::MainButton),
        |c| {
            let (snap, view) = (c.snap(), c.app.view());
            expect(
                snap.training && view.button == s::STOP && view.running,
                "not running, or the button did not change to Stop",
            )
        },
        Some("02-running"),
    ));
    v.push(step(
        "main button stops",
        |c| c.click(Target::MainButton),
        |c| expect(!c.snap().training && c.app.view().button == s::START, "still running"),
        Some("03-stopped"),
    ));

    // How the controls look: hover, pressed, keyboard focus, disabled.
    v.push(step(
        "hover: main button",
        |c| c.hover(Target::MainButton),
        |_| ok(),
        Some("look-1-hover-main"),
    ));
    v.push(step(
        "pressed: main button",
        |c| c.press(Target::MainButton),
        |_| ok(),
        Some("look-2-pressed-main"),
    ));
    v.push(step(
        "letting go elsewhere is not a click",
        |c| c.release_away(),
        |c| expect(!c.snap().training, "it started"),
        None,
    ));
    v.push(step(
        "hover: nav item",
        |c| c.hover(Target::Nav(2)),
        |_| ok(),
        Some("look-3-hover-nav"),
    ));
    v.push(step(
        "hover: select",
        |c| c.hover(Target::Select),
        |_| ok(),
        Some("look-4-hover-select"),
    ));
    v.push(step(
        "focus: first Tab",
        |c| {
            c.event(WindowEvent::PointerExited);
            c.key(Key::Tab);
            ok()
        },
        |c| expect(!c.app.main_focused(), "focus should be on the navigation"),
        Some("look-5-focus-nav"),
    ));
    v.push(step(
        "disabled button, hovered",
        |c| {
            c.scene(Scene::NoId)?;
            c.event(WindowEvent::PointerExited);
            ok()
        },
        |c| scene_check(Scene::NoId, c),
        Some("look-6-disabled"),
    ));
    v.push(step(
        "hover: stop button",
        |c| c.scene(Scene::IdleTraining),
        |c| scene_check(Scene::IdleTraining, c),
        None,
    ));
    v.push(step(
        "hover: stop button (look)",
        |c| c.hover(Target::MainButton),
        |_| ok(),
        Some("look-7-hover-stop"),
    ));
    v.push(step(
        "back to idle",
        |c| {
            c.event(WindowEvent::PointerExited);
            c.scene(Scene::Idle)
        },
        |c| scene_check(Scene::Idle, c),
        None,
    ));

    // The select.
    v.push(step(
        "select opens",
        |c| {
            *c.note.borrow_mut() = c.snap().settings.route.clone().unwrap_or_default();
            c.click(Target::Select)
        },
        |_| ok(),
        Some("04-select-open"),
    ));
    v.push(step(
        "select chooses another route",
        |c| {
            let snap = c.snap();
            let now = snap
                .routes
                .iter()
                .position(|r| Some(&r.id) == snap.settings.route.as_ref());
            let other = if now == Some(0) { 1 } else { 0 };
            c.click(Target::SelectItem(other))
        },
        |c| {
            let snap = c.snap();
            expect(
                snap.settings.route.is_some() && snap.settings.route.as_deref() != Some(c.note.borrow().as_str()),
                "the route did not change",
            )?;
            let chosen = snap
                .routes
                .iter()
                .position(|r| Some(&r.id) == snap.settings.route.as_ref());
            expect(
                chosen.map(|i| i as i32) == Some(c.app.view().route_index),
                "the select shows another route",
            )
        },
        Some("05-select-changed"),
    ));

    // Keyboard.
    v.push(step(
        "Tab reaches the main button",
        |c| {
            for _ in 0..16 {
                if c.app.main_focused() {
                    break;
                }
                c.key(Key::Tab);
            }
            ok()
        },
        |c| expect(c.app.main_focused(), "Tab never reached the main button"),
        Some("06-focus"),
    ));
    v.push(step(
        "Enter presses it (start)",
        |c| {
            c.key(Key::Return);
            ok()
        },
        |c| expect(c.snap().training, "Enter did not start"),
        None,
    ));
    v.push(step(
        "F10 stops",
        |c| {
            c.key(Key::F10);
            ok()
        },
        |c| expect(!c.snap().training, "F10 did not stop"),
        None,
    ));
    v.push(step(
        "Space presses it (start)",
        |c| {
            c.key(" ");
            ok()
        },
        |c| expect(c.snap().training, "Space did not start"),
        None,
    ));
    v.push(step(
        "Home does nothing while running, main button stops",
        |c| {
            c.key(Key::Home);
            c.click(Target::MainButton)
        },
        |c| expect(!c.snap().training, "still running"),
        None,
    ));

    // One press, one action: holding a key does not repeat it.
    v.push(step(
        "held keys: idle",
        |c| c.scene(Scene::Idle),
        |c| scene_check(Scene::Idle, c),
        None,
    ));
    v.push(step(
        "held Enter on the main button presses once",
        |c| {
            for _ in 0..16 {
                if c.app.main_focused() {
                    break;
                }
                c.key(Key::Tab);
            }
            *c.note.borrow_mut() = c.app.commands_sent().to_string();
            c.hold(Key::Return);
            ok()
        },
        |c| {
            let before: u32 = c.note.borrow().parse().unwrap_or(0);
            expect(
                c.app.commands_sent() == before + 1,
                format!("{} commands for one held press", c.app.commands_sent() - before),
            )?;
            expect(c.snap().training, "did not start")
        },
        None,
    ));
    v.push(step(
        "held keys: back to idle",
        |c| c.scene(Scene::Idle),
        |c| scene_check(Scene::Idle, c),
        None,
    ));
    v.push(step(
        "held Home (hotkey) presses once",
        |c| {
            *c.note.borrow_mut() = c.app.commands_sent().to_string();
            c.hold(Key::Home);
            ok()
        },
        |c| {
            let before: u32 = c.note.borrow().parse().unwrap_or(0);
            expect(
                c.app.commands_sent() == before + 1,
                format!("{} commands for one held key", c.app.commands_sent() - before),
            )?;
            expect(c.snap().training, "did not start")
        },
        None,
    ));
    v.push(step(
        "held keys: stop by scene",
        |c| c.scene(Scene::Idle),
        |c| scene_check(Scene::Idle, c),
        None,
    ));

    // The action is the one shown when the press began.
    v.push(step(
        "press on Stop: training scene",
        |c| c.scene(Scene::IdleTraining),
        |c| scene_check(Scene::IdleTraining, c),
        None,
    ));
    v.push(step(
        "press on Stop: pointer goes down",
        |c| {
            *c.note.borrow_mut() = c.app.commands_sent().to_string();
            c.press(Target::MainButton)
        },
        |_| ok(),
        None,
    ));
    v.push(step(
        "press on Stop: the button turns into Start",
        |c| c.scene(Scene::Idle),
        |c| scene_check(Scene::Idle, c),
        None,
    ));
    v.push(step(
        "press on Stop: release does nothing",
        |c| {
            let (x, y) = c.app.center(Target::MainButton).ok_or("no button")?;
            let position = LogicalPosition::new(x, y);
            c.event(WindowEvent::PointerReleased {
                position,
                button: PointerEventButton::Left,
            });
            c.event(WindowEvent::PointerExited);
            ok()
        },
        |c| {
            let before: u32 = c.note.borrow().parse().unwrap_or(0);
            expect(
                c.app.commands_sent() == before && !c.snap().training,
                "the release started training",
            )
        },
        None,
    ));

    // Mini mode.
    v.push(step(
        "mini mode opens, big window is gone",
        |c| {
            c.scene(Scene::Idle)?;
            c.click(Target::EnterMini)
        },
        |c| expect(c.app.is_mini() && c.app.view().button == s::START, "no mini window"),
        Some("07-mini"),
    ));
    v.push(step(
        "mini: start",
        |c| c.click(Target::MainButton),
        |c| expect(c.snap().training && c.app.view().button == s::STOP, "not running"),
        Some("08-mini-running"),
    ));
    v.push(step(
        "mini: stop",
        |c| c.click(Target::MainButton),
        |c| expect(!c.snap().training, "still running"),
        None,
    ));
    v.push(step(
        "mini: drag moves the window",
        |c| {
            let (x, y) = c.app.center(Target::MiniDrag).ok_or("no mini strip")?;
            *c.note.borrow_mut() = c.app.with_window(|w| format!("{:?}", w.position()));
            let at = |dx: f32, dy: f32| LogicalPosition::new(x + dx, y + dy);
            c.event(WindowEvent::PointerMoved { position: at(0.0, 0.0) });
            c.event(WindowEvent::PointerPressed {
                position: at(0.0, 0.0),
                button: PointerEventButton::Left,
            });
            c.event(WindowEvent::PointerMoved {
                position: at(30.0, 20.0),
            });
            c.event(WindowEvent::PointerReleased {
                position: at(30.0, 20.0),
                button: PointerEventButton::Left,
            });
            ok()
        },
        |c| {
            let now = c.app.with_window(|w| format!("{:?}", w.position()));
            expect(now != *c.note.borrow(), "the window did not move")
        },
        None,
    ));
    v.push(step(
        "mini: back to the big window",
        |c| c.click(Target::LeaveMini),
        |c| expect(!c.app.is_mini(), "still mini"),
        Some("09-back"),
    ));

    // Every nav item.
    for i in 0..5 {
        v.push(step(
            &format!("nav item {i}"),
            move |c| c.click(Target::Nav(i)),
            move |c| {
                expect(
                    c.app.page() == i && !c.app.page_title().is_empty(),
                    "the page did not change",
                )
            },
            Some(&format!("10-nav-{i}")),
        ));
    }
    v.push(step(
        "nav back to the train view",
        |c| c.click(Target::Nav(0)),
        |c| expect(c.app.page() == 0, "the page did not change"),
        None,
    ));

    // All scenes in the big window.
    for scene in Scene::ALL {
        v.push(scene_step(scene, "scene"));
    }

    // The main states in mini mode.
    v.push(step(
        "mini for the states",
        |c| c.click(Target::EnterMini),
        |c| expect(c.app.is_mini(), "no mini window"),
        None,
    ));
    for scene in Scene::ALL {
        v.push(scene_step(scene, "mini"));
    }
    v.push(step(
        "mini closes again",
        |c| c.click(Target::LeaveMini),
        |c| expect(!c.app.is_mini(), "still mini"),
        None,
    ));

    // A very long route name.
    v.push(step(
        "long route name is set",
        |c| {
            c.scene(Scene::Idle)?;
            let id = c.snap().routes.first().ok_or("no route")?.id.clone();
            c.engine.send(Command::RenameRoute {
                id,
                name: LONG_NAME.into(),
            });
            ok()
        },
        |c| {
            expect(
                c.snap().routes.iter().any(|r| r.name == LONG_NAME),
                "the route was not renamed",
            )
        },
        None,
    ));
    v.push(step(
        "long route name is chosen",
        |c| {
            let id = c
                .snap()
                .routes
                .iter()
                .find(|r| r.name == LONG_NAME)
                .map(|r| r.id.clone());
            c.engine.send(Command::ChooseRoute(id));
            ok()
        },
        |c| {
            let snap = c.snap();
            let chosen = snap.routes.iter().find(|r| Some(&r.id) == snap.settings.route.as_ref());
            expect(chosen.is_some_and(|r| r.name == LONG_NAME), "not chosen")
        },
        Some("long-1-idle"),
    ));
    v.push(step(
        "long route name in the open select",
        |c| c.click(Target::Select),
        |_| ok(),
        Some("long-2-select"),
    ));
    v.push(step(
        "long route name: close the select",
        |c| c.click(Target::Select),
        |_| ok(),
        None,
    ));
    v.push(step(
        "long route name while flying",
        |c| c.scene(Scene::Flying),
        |c| {
            scene_check(Scene::Flying, c)
                .and_then(|()| expect(c.app.view().detail.contains(LONG_NAME), "the name is not in the detail"))
        },
        Some("long-3-flying"),
    ));

    // The smallest size.
    v.push(step(
        "smallest size: states",
        |c| {
            c.scene(Scene::MissilesSeveral)?;
            let (w, h) = c.app.min_size().ok_or("no big window")?;
            c.app.with_window(|win| win.set_size(LogicalSize::new(w, h)));
            ok()
        },
        |c| {
            let min = c.app.min_size().ok_or("no big window")?;
            let size = c.size();
            expect(size == min, format!("size is {size:?}, not {min:?}"))?;
            scene_check(Scene::MissilesSeveral, c)
        },
        Some("min-1-missiles"),
    ));
    for scene in [Scene::Stopped, Scene::Idle, Scene::NoId] {
        v.push(scene_step(scene, "min"));
    }
    v.push(step(
        "smallest size: long name, flying",
        |c| c.scene(Scene::Flying),
        |c| scene_check(Scene::Flying, c),
        Some("min-flying-long"),
    ));
    for scene in Scene::ALL {
        v.push(step(
            &format!("smallest size: scene {}", scene.name()),
            move |c| c.scene(scene),
            move |c| scene_check(scene, c),
            None,
        ));
    }
    v.push(step(
        "smallest size: other pages",
        |c| c.click(Target::Nav(3)),
        |c| expect(c.app.page() == 3, "the page did not change"),
        Some("min-page"),
    ));
    v.push(step(
        "back to the train view",
        |c| c.click(Target::Nav(0)),
        |c| expect(c.app.page() == 0, "the page did not change"),
        None,
    ));

    // The demo strip, once.
    v.push(step(
        "demo strip",
        |c| c.save(c.bar.window(), "demo-bar"),
        |_| ok(),
        None,
    ));
    // The last step: a close request in mini mode ends the app.
    v.push(step(
        "mini mode, to close it",
        |c| c.click(Target::EnterMini),
        |c| expect(c.app.is_mini(), "no mini window"),
        None,
    ));
    let mut last = step(
        "a close request in mini mode ends the app",
        |c| {
            c.event(WindowEvent::CloseRequested);
            ok()
        },
        |_| ok(),
        None,
    );
    last.ends_app = true;
    v.push(last);
    v
}

struct Runner {
    ctx: Ctx,
    steps: VecDeque<Step>,
    number: usize,
    /// When the current step started, and whether its action ran.
    started: Option<Instant>,
    /// When the check held (the picture is taken a little later).
    held_at: Option<Instant>,
    began: Instant,
    failures: usize,
    done: Rc<Cell<bool>>,
    /// The last step has run; only the end of the loop is awaited.
    ending: bool,
}

/// Starts the tour on a timer (the tour is the one place with a timer: it runs only for the tour). The returned timer
/// must be kept alive.
pub fn start(app: App, engine: Rc<SimEngine>, bar: DemoBar, out: PathBuf, failed: Rc<Cell<bool>>) -> Timer {
    std::fs::create_dir_all(&out).expect("cannot create the folder for the pictures");
    // Old pictures would hide a step that no longer saves one.
    for entry in std::fs::read_dir(&out).expect("cannot read the folder").flatten() {
        if entry.path().extension().is_some_and(|e| e == "png") {
            let _ = std::fs::remove_file(entry.path());
        }
    }
    let steps = steps();
    println!("tour: {} steps, pictures in {}", steps.len(), out.display());
    let runner = Rc::new(RefCell::new(Runner {
        ctx: Ctx {
            app,
            engine,
            bar,
            out,
            note: RefCell::default(),
        },
        steps: steps.into(),
        number: 0,
        started: None,
        held_at: None,
        began: Instant::now(),
        failures: 0,
        done: failed.clone(),
        ending: false,
    }));
    let timer = Timer::default();
    timer.start(TimerMode::Repeated, Duration::from_millis(25), move || tick(&runner));
    timer
}

fn tick(runner: &Rc<RefCell<Runner>>) {
    let mut r = runner.borrow_mut();
    let now = Instant::now();
    if r.ending {
        return;
    }
    if now - r.began > TOTAL {
        println!("FAIL  the tour took longer than {TOTAL:?}");
        return finish(&mut r, true);
    }
    let Some(step) = r.steps.front() else {
        let failed = r.failures > 0;
        return finish(&mut r, failed);
    };
    let number = r.number + 1;
    let Some(started) = r.started else {
        if step.ends_app {
            let step = r.steps.pop_front().expect("a step");
            // The action should end the loop. Report what came before, then give it 3 s to end.
            let failed = r.failures > 0;
            println!("tour: {} steps before the last one, {} failed", r.number, r.failures);
            r.done.set(failed);
            let done = r.done.clone();
            Timer::single_shot(Duration::from_secs(3), move || {
                println!("FAIL  the app did not end after the close request");
                done.set(true);
                let _ = slint::quit_event_loop();
            });
            r.ending = true;
            if let Err(e) = (step.act)(&r.ctx) {
                println!("FAIL  {number:02} {}: {e}", step.name);
                r.done.set(true);
            }
            return;
        }
        // Run the action; the check starts after DELAY.
        let result = (step.act)(&r.ctx);
        r.started = Some(now);
        if let Err(e) = result {
            return fail(&mut r, number, &e);
        }
        return;
    };
    if let Some(held) = r.held_at {
        if now - held >= SETTLE {
            let step = r.steps.front().expect("a step");
            let shot = step.shot.clone();
            let (name, took) = (step.name.clone(), (held - started).as_millis());
            let result = match &shot {
                Some(shot) => {
                    let ctx = &r.ctx;
                    ctx.app.with_window(|w| ctx.save(w, shot))
                }
                None => Ok(()),
            };
            match result {
                Ok(()) => {
                    let shot = shot.map(|s| format!("  -> {s}.png")).unwrap_or_default();
                    println!("ok    {number:02} {name} ({took} ms){shot}");
                    next(&mut r);
                }
                Err(e) => fail(&mut r, number, &e),
            }
        }
        return;
    }
    if now - started < DELAY {
        return;
    }
    match (step.check)(&r.ctx) {
        Ok(()) => r.held_at = Some(now),
        Err(e) if now - started > LIMIT => fail(&mut r, number, &e),
        Err(_) => {}
    }
}

fn next(r: &mut Runner) {
    r.steps.pop_front();
    r.number += 1;
    r.started = None;
    r.held_at = None;
}

fn fail(r: &mut Runner, number: usize, why: &str) {
    let name = r.steps.front().map(|s| s.name.clone()).unwrap_or_default();
    println!("FAIL  {number:02} {name}: {why}");
    r.failures += 1;
    next(r);
}

fn finish(r: &mut Runner, failed: bool) {
    println!(
        "tour: {} steps, {} failed, {:.1} s",
        r.number,
        r.failures + usize::from(failed && r.failures == 0),
        r.began.elapsed().as_secs_f32()
    );
    let pictures = std::fs::read_dir(&r.ctx.out)
        .map(|d| {
            d.flatten()
                .filter(|e| e.path().extension().is_some_and(|x| x == "png"))
                .count()
        })
        .unwrap_or(0);
    println!("tour: {pictures} pictures in {}", r.ctx.out.display());
    r.done.set(failed);
    let _ = slint::quit_event_loop();
}
