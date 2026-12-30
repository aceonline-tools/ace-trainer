//! The scripted run (`demo --tour <folder>`). It sends real pointer and key events to the live windows, waits for
//! the outcome of each action (never longer than `LIMIT`), saves PNGs of what the software renderer drew, prints
//! one line per check, and quits. A step is: an action, then a check that is tried again until it holds.
//!
//! To add a step: push a `Step` in `steps()`. Find what to click with `Target` (the elements say where they are),
//! never with numbers.

mod flow;
mod look;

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
const TOTAL: Duration = Duration::from_secs(420);
const LONG_NAME: &str = "Đường bay rất dài từ bãi huấn luyện phía đông đến đảo cuối cùng";

type Res = Result<(), String>;
/// The engine that runs now. The tour can end it and start another (a restart), so it is behind a cell.
pub type Live = Rc<RefCell<Option<Rc<SimEngine>>>>;

struct Step {
    name: String,
    act: Box<dyn Fn(&Ctx) -> Res>,
    check: Box<dyn Fn(&Ctx) -> Res>,
    shot: Option<String>,
    /// How long the check may be tried again.
    limit: Duration,
    /// The action should end the whole app (a close request). The runner then waits for the loop to end, not for a check.
    ends_app: bool,
}

pub struct Ctx {
    app: App,
    engine: Live,
    bar: DemoBar,
    out: PathBuf,
    /// The folder of the engine's files.
    data: PathBuf,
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

    /// Draws the window once, so what a page changed is laid out (elements that come and go, and where things are)
    /// before the tour reads or clicks. The window is not redrawn by itself while nothing asks for it.
    fn render(&self) {
        self.app.with_window(|w| {
            let _ = w.take_snapshot();
        });
    }

    fn click(&self, target: Target) -> Res {
        self.render();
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
        self.render();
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

    fn engine(&self) -> Rc<SimEngine> {
        self.engine.borrow().clone().expect("an engine runs")
    }

    fn scene(&self, scene: Scene) -> Res {
        self.engine().scene(scene, true);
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
        limit: LIMIT,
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

/// Types `text` into the field that has the keyboard, one key at a time.
fn type_text(c: &Ctx, text: &str) {
    for ch in text.chars() {
        c.key(ch.to_string());
    }
}

/// Empties the field that has the keyboard.
fn clear_field(c: &Ctx) {
    for _ in 0..80 {
        c.key(Key::Backspace);
        c.key(Key::Delete);
    }
}

fn at(page: i32, id: &'static str, row: i32) -> Target {
    Target::At(page, id, row)
}

fn route_names(c: &Ctx) -> Vec<String> {
    c.snap().routes.iter().map(|r| r.name.clone()).collect()
}

/// The routes and trips pages (and a picture of the camera and settings pages): real clicks and keys, then the engine's
/// snapshot is checked after each.
fn page_steps() -> Vec<Step> {
    let mut v = Vec::new();
    v.push(step(
        "back to the normal size",
        |c| {
            c.app.with_window(|w| w.set_size(LogicalSize::new(720.0, 520.0)));
            ok()
        },
        |c| expect(c.size() == (720.0, 520.0), "size"),
        None,
    ));
    v.push(step(
        "routes page: list, chosen one marked, drawing",
        |c| {
            c.scene(Scene::Idle)?;
            c.click(Target::Nav(1))
        },
        |c| {
            expect(c.app.page() == 1 && !c.app.text_cut(), "page, or cut text")?;
            expect(c.app.read(1, "record-enabled", 0) == "1", "record is locked")
        },
        Some("routes-1-list"),
    ));
    v.push(step(
        "routes page: choose the second route from the list",
        |c| {
            *c.note.borrow_mut() = c.snap().settings.route.clone().unwrap_or_default();
            let second = c.snap().routes[1].id.clone();
            if second == *c.note.borrow() {
                *c.note.borrow_mut() = String::new();
            }
            c.click(at(1, "row", 1))
        },
        |c| {
            let snap = c.snap();
            expect(
                snap.settings.route == Some(snap.routes[1].id.clone()),
                "the second route is not chosen",
            )
        },
        Some("routes-2-chosen"),
    ));
    v.push(step(
        "routes page: record a route (button)",
        |c| c.click(at(1, "record", 0)),
        |c| {
            let snap = c.snap();
            expect(
                matches!(snap.phase, Phase::RecordingRoute { points, .. } if points >= 3),
                "not recording, or fewer than 3 points",
            )?;
            expect(
                c.app.read(1, "record-button", 0) == s::SAVE_ROUTE,
                "the button is not Save",
            )?;
            expect(c.app.ship_marker().is_some(), "no ship on the drawing")
        },
        Some("routes-3-recording"),
    ));
    v.push(step(
        "routes page: the ship moves on the drawing while recording",
        |c| {
            *c.note.borrow_mut() = format!("{:?}", c.app.ship_marker());
            ok()
        },
        |c| {
            expect(
                format!("{:?}", c.app.ship_marker()) != *c.note.borrow(),
                "the ship did not move",
            )
        },
        None,
    ));
    v.push(step(
        "routes page: type a Vietnamese name; snapshots do not overwrite it",
        |c| {
            c.click(at(1, "name", 0))?;
            type_text(c, "Đường thử nghiệm ơ ả");
            *c.note.borrow_mut() = c.app.applied().to_string();
            ok()
        },
        |c| {
            let before: u64 = c.note.borrow().parse().unwrap_or(0);
            expect(c.app.applied() >= before + 3, "waiting for snapshots")?;
            let typed = c.app.read(1, "name-text", 0);
            expect(typed == "Đường thử nghiệm ơ ả", format!("typed text is {typed:?}"))
        },
        Some("routes-4-name-typed"),
    ));
    v.push(step(
        "routes page: save with the typed name (button)",
        |c| c.click(at(1, "record", 0)),
        |c| {
            expect(
                route_names(c).contains(&"Đường thử nghiệm ơ ả".to_string()),
                "the route was not saved",
            )?;
            expect(c.snap().phase == Phase::Idle, "still recording")
        },
        Some("routes-5-saved"),
    ));
    v.push(step(
        "routes page: F8 records, F8 saves; an empty name gets the default",
        |c| {
            *c.note.borrow_mut() = s::new_route_name(c.snap().routes.len() + 1);
            c.key(Key::F8);
            ok()
        },
        |c| {
            expect(
                matches!(c.snap().phase, Phase::RecordingRoute { points, .. } if points >= 3),
                "F8 did not record",
            )
        },
        None,
    ));
    v.push(step(
        "routes page: F8 inside the name field saves, and types nothing",
        |c| {
            c.click(at(1, "name", 0))?;
            type_text(c, "Thử F8");
            c.key(Key::F8);
            ok()
        },
        |c| {
            expect(
                route_names(c).contains(&"Thử F8".to_string()),
                "F8 did not save with the typed name",
            )
        },
        None,
    ));
    v.push(step(
        "routes page: F8 then F8 with no name uses the default name",
        |c| {
            *c.note.borrow_mut() = s::new_route_name(c.snap().routes.len() + 1);
            c.key(Key::F8);
            ok()
        },
        |c| {
            expect(
                matches!(c.snap().phase, Phase::RecordingRoute { points, .. } if points >= 3),
                "F8 did not record",
            )
        },
        None,
    ));
    v.push(step(
        "routes page: save with an empty name",
        |c| {
            c.key(Key::F8);
            ok()
        },
        |c| {
            let want = c.note.borrow().clone();
            expect(route_names(c).contains(&want), format!("no route named {want:?}"))
        },
        None,
    ));
    v.push(step(
        "routes page: rename in place (typed Vietnamese name, Enter)",
        |c| {
            c.click(at(1, "rename", 0))?;
            Ok(())
        },
        |c| expect(c.app.read(1, "rename-open", 0) == "1", "the rename field is not open"),
        Some("routes-6-rename"),
    ));
    v.push(step(
        "routes page: a rename to nothing is refused next to the field",
        |c| {
            let before = c.app.commands_sent();
            clear_field(c);
            c.key(Key::Return);
            *c.note.borrow_mut() = before.to_string();
            ok()
        },
        |c| {
            expect(c.app.read(1, "rename-error", 0) == s::NAME_EMPTY, "no reason shown")?;
            expect(
                c.app.commands_sent().to_string() == *c.note.borrow(),
                "a command was sent",
            )
        },
        Some("routes-7-rename-error"),
    ));
    v.push(step(
        "routes page: rename accepted",
        |c| {
            type_text(c, "Tên mới ữ");
            c.key(Key::Return);
            ok()
        },
        |c| expect(route_names(c).contains(&"Tên mới ữ".to_string()), "not renamed"),
        None,
    ));
    v.push(step(
        "routes page: delete asks first; keep cancels",
        |c| {
            *c.note.borrow_mut() = route_names(c).len().to_string();
            c.click(at(1, "delete", 0))?;
            ok()
        },
        |c| {
            expect(
                c.app.read(1, "confirm-open", 0) == "1" && c.app.read(1, "ask", 0).contains("Tên mới ữ"),
                "no confirm step",
            )
        },
        Some("routes-8-confirm"),
    ));
    v.push(step(
        "routes page: keep",
        |c| c.click(at(1, "confirm-no", 0)),
        |c| {
            expect(c.app.read(1, "confirm-open", 0) == "0", "confirm still open")?;
            expect(
                route_names(c).len().to_string() == *c.note.borrow(),
                "a route was deleted",
            )
        },
        None,
    ));
    v.push(step(
        "routes page: delete confirmed",
        |c| {
            c.click(at(1, "delete", 0))?;
            Ok(())
        },
        |c| expect(c.app.read(1, "confirm-open", 0) == "1", "no confirm step"),
        None,
    ));
    v.push(step(
        "routes page: yes",
        |c| c.click(at(1, "confirm-yes", 0)),
        |c| expect(!route_names(c).contains(&"Tên mới ữ".to_string()), "not deleted"),
        None,
    ));
    v.push(step(
        "routes page: locked while flying, and says why",
        |c| {
            *c.note.borrow_mut() = c.app.commands_sent().to_string();
            c.scene(Scene::Flying)
        },
        |c| {
            c.render();
            expect(
                c.app.read(1, "banner", 0) == s::BUSY_WHY && c.app.read(1, "hint", 0) != s::BUSY_WHY,
                format!("reason not shown once: {:?}", c.app.read(1, "hint", 0)),
            )?;
            expect(
                c.app.read(1, "record-enabled", 0) == "0" && c.app.read(1, "delete-enabled", 0) == "0",
                "not locked",
            )
        },
        Some("routes-9-locked"),
    ));
    v.push(step(
        "routes page: a click on a row while locked sends nothing",
        |c| c.click(at(1, "row", 0)),
        |c| {
            expect(
                c.app.commands_sent().to_string() == *c.note.borrow(),
                "a command was sent",
            )
        },
        None,
    ));

    // City trips.
    v.push(step(
        "trips page: both cities, counts, purpose line",
        |c| {
            c.scene(Scene::Idle)?;
            c.click(Target::Nav(2))
        },
        |c| {
            expect(c.app.page() == 2, "page")?;
            expect(c.app.read(2, "purpose", 0).contains("thẻ ra vào"), "no purpose line")?;
            expect(
                c.snap().trips.len() == 2 && !c.app.read(2, "count", 0).is_empty(),
                "rows",
            )
        },
        Some("trips-1-list"),
    ));
    v.push(step(
        "trips page: F7 records a trip",
        |c| {
            c.key(Key::F7);
            ok()
        },
        |c| {
            expect(
                c.snap().phase == Phase::RecordingTrip && c.app.read(2, "record-button", 0) == s::GIVE_UP_TRIP,
                "not recording",
            )
        },
        Some("trips-2-recording"),
    ));
    v.push(step(
        "trips page: give up (button)",
        |c| c.click(at(2, "record", 0)),
        |c| expect(c.snap().phase == Phase::Idle, "still recording"),
        None,
    ));
    v.push(step(
        "trips page: forget asks first; keep cancels",
        |c| c.click(at(2, "forget", 0)),
        |c| {
            expect(
                c.app.read(2, "confirm-open", 0) == "1" && c.app.read(2, "ask", 0).contains("1051"),
                "no confirm",
            )
        },
        Some("trips-3-confirm"),
    ));
    v.push(step(
        "trips page: keep",
        |c| c.click(at(2, "confirm-no", 0)),
        |c| {
            expect(
                c.snap().trips[0].count > 0 && c.app.read(2, "confirm-open", 0) == "0",
                "trip lost",
            )
        },
        None,
    ));
    v.push(step(
        "trips page: forget a city's trips",
        |c| {
            c.click(at(2, "forget", 0))?;
            Ok(())
        },
        |c| expect(c.app.read(2, "confirm-open", 0) == "1", "no confirm"),
        None,
    ));
    v.push(step(
        "trips page: yes",
        |c| c.click(at(2, "confirm-yes", 0)),
        |c| {
            expect(
                c.snap().trips[0].count == 0 && c.app.read(2, "forget-enabled", 0) == "0",
                "trips still there",
            )
        },
        Some("trips-4-forgotten"),
    ));
    v.push(step(
        "trips page: locked while flying",
        |c| c.scene(Scene::Flying),
        |c| {
            c.render();
            expect(
                c.app.read(2, "banner", 0) == s::BUSY_WHY
                    && c.app.read(2, "hint", 0) != s::BUSY_WHY
                    && c.app.read(2, "record-enabled", 0) == "0",
                "not locked",
            )
        },
        Some("trips-5-locked"),
    ));

    // The other two pages, in a picture.
    v.push(step(
        "camera page",
        |c| {
            c.scene(Scene::Idle)?;
            c.click(Target::Nav(3))
        },
        |c| expect(c.app.page() == 3 && !c.app.text_cut(), "page"),
        Some("camera-1"),
    ));
    v.push(step(
        "settings page",
        |c| c.click(Target::Nav(4)),
        |c| expect(c.app.page() == 4 && !c.app.text_cut(), "page"),
        Some("settings-1"),
    ));
    v.push(step(
        "back to the train view",
        |c| c.click(Target::Nav(0)),
        |c| expect(c.app.page() == 0, "page"),
        None,
    ));
    v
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
            c.engine().send(Command::RenameRoute {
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
            c.engine().send(Command::ChooseRoute(id));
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

    v.extend(page_steps());
    v.extend(flow::steps());
    v.extend(look::steps());
    v.push(step(
        "back to the train view and the normal size",
        |c| {
            c.app.with_window(|w| w.set_size(LogicalSize::new(720.0, 520.0)));
            c.scene(Scene::Idle)?;
            c.click(Target::Nav(0))
        },
        |c| expect(c.app.page() == 0 && c.size() == (720.0, 520.0), "page or size"),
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
pub fn start(app: App, engine: Live, bar: DemoBar, out: PathBuf, data: PathBuf, failed: Rc<Cell<bool>>) -> Timer {
    // The tour never touches the system clipboard: the app's copy goes to a held text, put in before the first step.
    app.use_fake_clipboard();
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
            data,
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
    // A tour never reaches the system clipboard: without the stand-in it stops.
    if !r.ctx.app.clipboard_is_fake() {
        println!("FAIL  the clipboard stand-in is not in; the tour stops (it must not touch the system clipboard)");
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
        Err(e) if now - started > step.limit => fail(&mut r, number, &e),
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
