//! What a real flight does to every page, and what the camera and settings pages do, by real clicks and keys.
//! Nothing here puts a state into the app: the state comes from the engine, the app only gets its snapshots.
//!
//! 1. A1 proof: why a jump of the scene once left a page unlocked.
//! 2. Lock flow, for each page: open it idle, start a flight with Home, check what is locked (and that a click or a
//!    key on it sends nothing), check what stays usable, stop with F10, check it all works again. Then the same with
//!    the page opened during the flight.
//! 3. Camera page, settings page, the copy button, a restart on the same folder, the first-time setup.

use super::{Ctx, Live, Res, Step, at, clear_field, expect, ok, route_names, step, type_text};
use acetrainer_app::{Target, strings as s};
use acetrainer_core::{Command, Engine, MainButton, Overlay, Phase, Snapshot};
use acetrainer_sim::{Scene, SimEngine};
use slint::LogicalPosition;
use slint::platform::{Key, PointerEventButton, WindowEvent};
use std::path::Path;
use std::rc::Rc;

const PAGES: [&str; 5] = ["train", "routes", "trips", "camera", "settings"];
const OVERLAYS: [Overlay; 7] = [
    Overlay::Off,
    Overlay::TopLeft,
    Overlay::TopCentre,
    Overlay::TopRight,
    Overlay::BottomLeft,
    Overlay::BottomCentre,
    Overlay::BottomRight,
];

pub fn steps() -> Vec<Step> {
    let mut v = Vec::new();
    v.push(step(
        "flow: size, and a route is chosen (by a click on its row)",
        |c| {
            c.app.with_window(|w| w.set_size(slint::LogicalSize::new(720.0, 520.0)));
            c.scene(Scene::Idle)?;
            c.click(Target::Nav(1))?;
            if c.snap().settings.route.is_none() {
                c.click(at(1, "row", 0))?;
            }
            ok()
        },
        |c| {
            expect(
                c.snap().settings.route.is_some() && c.app.page() == 1,
                "no route chosen",
            )
        },
        None,
    ));
    // The folder may have no city trip left (an earlier step forgot it): one is recorded, as a player does (F7).
    let mut trip = step(
        "flow: a city trip exists (recorded with F7 if there is none)",
        |c| {
            c.click(Target::Nav(2))?;
            if c.snap().trips.iter().all(|t| t.count == 0) {
                c.key(Key::F7);
            }
            ok()
        },
        |c| {
            expect(
                c.snap().trips.iter().any(|t| t.count > 0) && c.snap().phase == Phase::Idle,
                "no trip yet",
            )
        },
        None,
    );
    trip.limit = std::time::Duration::from_secs(12);
    v.push(trip);
    a1_proof(&mut v);
    for page in [1, 2, 3, 4] {
        lock_flow(&mut v, page, false);
    }
    for page in [1, 2, 3, 4] {
        lock_flow(&mut v, page, true);
    }
    camera(&mut v);
    settings(&mut v);
    clipboard(&mut v);
    restart(&mut v);
    first_setup(&mut v);
    v
}

// ---- helpers ----

/// Starts the story again from idle (the engine's own scene, not held), and shows `page`.
fn idle_on(c: &Ctx, page: i32) -> Res {
    c.engine().scene(Scene::Idle, false);
    c.click(Target::Nav(page))
}

fn running(snap: &Snapshot) -> bool {
    snap.training && snap.main_button() == MainButton::Stop
}

/// What a locked click must leave as it was.
fn guarded(snap: &Snapshot) -> String {
    format!("{:?}|{:?}|{:?}", snap.settings, snap.routes, snap.trips)
}

/// Back to the top of the page, by the mouse wheel (the ID step scrolled it down to the field).
fn to_top(c: &Ctx) {
    let position = LogicalPosition::new(400.0, 200.0);
    c.event(WindowEvent::PointerMoved { position });
    for _ in 0..100 {
        c.event(WindowEvent::PointerScrolled {
            position,
            delta_x: 0.0,
            delta_y: 60.0,
        });
    }
    c.event(WindowEvent::PointerExited);
}

fn clicks_if_there(c: &Ctx, targets: &[Target]) -> Res {
    c.render();
    for t in targets {
        if c.app.center(*t).is_some() {
            c.click(*t)?;
        }
    }
    ok()
}

/// Clicks the field, empties it, types `text`, and presses Enter.
fn enter(c: &Ctx, field: Target, text: &str) -> Res {
    c.click(field)?;
    clear_field(c);
    type_text(c, text);
    c.key(Key::Return);
    ok()
}

// ---- A1 ----

/// The cause of the old fault: `change()` in look.rs gives the app a snapshot the engine does not know. The engine's
/// `Publisher` rightly sends nothing when its own value is the same as its last, so the app keeps the given one.
/// The app and the engine skip nothing: the next real change arrives.
fn a1_proof(v: &mut Vec<Step>) {
    v.push(step(
        "A1 proof: the engine is at a flying scene",
        |c| c.scene(Scene::Flying),
        |c| expect(matches!(c.snap().phase, Phase::Flying { .. }), "not flying"),
        None,
    ));
    v.push(step(
        "A1 proof: the app is given an idle snapshot behind the engine's back; the same scene again sends nothing",
        |c| {
            let mut snap = c.snap();
            snap.phase = Phase::Idle;
            snap.training = false;
            c.app.apply(snap);
            *c.note.borrow_mut() = c.app.applied().to_string();
            c.scene(Scene::Flying)
        },
        |c| {
            // The check starts 250 ms after the action; the engine answers within 100 ms if it has anything to say.
            let before: u64 = c.note.borrow().parse().unwrap_or(0);
            expect(
                c.app.applied() == before && matches!(c.snap().phase, Phase::Idle),
                "the app got a snapshot after all",
            )
        },
        None,
    ));
    v.push(step(
        "A1 proof: a real change arrives at once",
        |c| c.scene(Scene::Waiting),
        |c| {
            expect(
                matches!(c.snap().phase, Phase::WaitingForGame),
                "the app did not follow the engine",
            )
        },
        None,
    ));
}

// ---- Lock flow ----

/// What Python locks while something runs, as clicks. Rows that are not drawn (no trip to forget) are skipped.
fn locked_targets(page: i32) -> Vec<Target> {
    match page {
        1 => vec![
            at(1, "record", 0),
            at(1, "row", 1),
            at(1, "rename", 0),
            at(1, "delete", 0),
        ],
        2 => vec![at(2, "record", 0), at(2, "forget", 0), at(2, "forget", 1)],
        4 => vec![at(4, "id", 0), at(4, "limit", 0), at(4, "cards", 0)],
        _ => vec![],
    }
}

/// The reading that says the page is locked (or not), with the reason once.
fn lock_state(c: &Ctx, page: i32, locked: bool) -> Res {
    // The banner is an element that comes and goes: it exists once the window has been drawn.
    c.render();
    let flag = if locked { "1" } else { "0" };
    let usable = if locked { "0" } else { "1" };
    let reads: &[&str] = match page {
        1 => &["record-enabled", "delete-enabled"],
        2 => &["record-enabled", "forget-enabled"],
        4 => &["id-enabled", "limit-enabled", "cards-enabled"],
        _ => &[],
    };
    if !reads.is_empty() {
        expect(c.app.read(page, "locked", 0) == flag, format!("page {page}: lock flag"))?;
    }
    for id in reads {
        expect(
            c.app.read(page, id, 0) == usable,
            format!("page {page}: {id} is {}", c.app.read(page, id, 0)),
        )?;
    }
    if matches!(page, 1 | 2 | 4) {
        let banner = c.app.read(page, "banner", 0);
        expect(
            if locked {
                banner == s::BUSY_WHY
            } else {
                banner.is_empty()
            },
            format!("page {page}: banner {banner:?}"),
        )?;
        if page != 4 {
            // The record card keeps its normal hint: the reason is said once.
            expect(c.app.read(page, "hint", 0) != s::BUSY_WHY, "the reason is said twice")?;
        }
    }
    if page == 3 {
        expect(
            c.app.read(3, "normal-enabled", 0) == "1",
            "camera: back to normal is not usable",
        )?;
    }
    ok()
}

fn lock_flow(v: &mut Vec<Step>, page: i32, in_flight: bool) {
    let name = |what: &str| {
        let how = if in_flight {
            "opened during the flight"
        } else {
            "open while idle"
        };
        format!("lock flow, {} page, {how}: {what}", PAGES[page as usize])
    };
    // Idle, and the page is open (or the train page, when the flight starts first).
    v.push(step(
        &name("idle, the page is not locked"),
        move |c| idle_on(c, if in_flight { 0 } else { page }),
        move |c| {
            let snap = c.snap();
            expect(
                snap.main_button() == MainButton::Start && snap.settings.route.is_some(),
                "not idle",
            )?;
            expect(c.app.page() == if in_flight { 0 } else { page }, "page")?;
            if !in_flight {
                lock_state(c, page, false)?;
            }
            ok()
        },
        None,
    ));
    v.push(step(
        &name("the Home key starts a flight"),
        |c| {
            c.key(Key::Home);
            ok()
        },
        |c| expect(running(&c.snap()), "Home did not start a flight"),
        None,
    ));
    if in_flight {
        v.push(step(
            &name("the page opens"),
            move |c| c.click(Target::Nav(page)),
            move |c| expect(c.app.page() == page, "page"),
            None,
        ));
    }
    v.push(step(
        &name("the page stays open, is locked, says why"),
        move |c| {
            expect(c.app.page() == page, "the page changed")?;
            Ok(())
        },
        move |c| {
            expect(running(&c.snap()) && c.app.page() == page, "page or flight")?;
            lock_state(c, page, true)
        },
        Some(&format!(
            "lock-{}-{}",
            PAGES[page as usize],
            if in_flight {
                "opened-in-flight"
            } else {
                "flight-started"
            }
        )),
    ));
    // A real click or key on each locked control sends nothing.
    if page != 3 {
        v.push(step(
            &name("a click or a key on each locked control sends nothing"),
            move |c| {
                *c.note.borrow_mut() = format!("{}|{}", c.app.commands_sent(), guarded(&c.snap()));
                clicks_if_there(c, &locked_targets(page))?;
                match page {
                    1 => c.key(Key::F8),
                    2 => c.key(Key::F7),
                    _ => {
                        // Typing into the ID field that cannot take the keyboard goes nowhere.
                        type_text(c, "55");
                        c.key(Key::Return);
                    }
                }
                ok()
            },
            move |c| {
                let note = c.note.borrow().clone();
                let (sent, state) = note.split_once('|').unwrap_or_default();
                expect(c.app.commands_sent().to_string() == sent, "a command was sent")?;
                expect(
                    guarded(&c.snap()) == state,
                    "the engine's settings, routes or trips changed",
                )?;
                expect(running(&c.snap()), "the flight ended")?;
                lock_state(c, page, true)
            },
            None,
        ));
    }
    // What stays usable sends its command.
    match page {
        3 => {
            v.push(step(
                &name("a camera switch stays usable and sends its command"),
                |c| {
                    *c.note.borrow_mut() = c.snap().settings.camera.fov.on.to_string();
                    c.click(at(3, "toggle", 0))
                },
                |c| {
                    let was: bool = c.note.borrow().parse().unwrap_or(false);
                    expect(
                        c.snap().settings.camera.fov.on != was && running(&c.snap()),
                        "no command came",
                    )
                },
                None,
            ));
        }
        4 => {
            v.push(step(
                &name("the overlay place opens"),
                |c| {
                    let now = OVERLAYS
                        .iter()
                        .position(|o| *o == c.snap().settings.overlay)
                        .unwrap_or(0);
                    *c.note.borrow_mut() = now.to_string();
                    c.click(at(4, "overlay", 0))
                },
                |_| ok(),
                None,
            ));
            v.push(step(
                &name("the overlay place stays usable and sends its command"),
                |c| {
                    let now: usize = c.note.borrow().parse().unwrap_or(0);
                    c.click(Target::At(4, "overlay-item", ((now + 1) % 7) as i32))
                },
                |c| {
                    let now: usize = c.note.borrow().parse().unwrap_or(0);
                    expect(
                        c.snap().settings.overlay == OVERLAYS[(now + 1) % 7] && running(&c.snap()),
                        "the overlay did not change",
                    )
                },
                None,
            ));
        }
        _ => {}
    }
    // F10 stops; the page stays open; everything works again.
    v.push(step(
        &name("F10 stops, the page stays open and unlocks"),
        |c| {
            c.key(Key::F10);
            ok()
        },
        move |c| {
            let snap = c.snap();
            expect(
                snap.main_button() == MainButton::Start && !snap.training,
                "F10 did not stop",
            )?;
            expect(c.app.page() == page, "the page changed")?;
            lock_state(c, page, false)
        },
        None,
    ));
    if !in_flight {
        works_again(v, page, &name);
    }
}

/// The controls that were locked do their work again, without leaving the page.
fn works_again(v: &mut Vec<Step>, page: i32, name: &dyn Fn(&str) -> String) {
    match page {
        1 => {
            v.push(step(
                &name("choose, rename and delete work again"),
                |c| {
                    let snap = c.snap();
                    let other = usize::from(snap.settings.route.as_ref() == Some(&snap.routes[0].id));
                    *c.note.borrow_mut() = snap.routes[other].id.clone();
                    c.click(at(1, "row", other as i32))?;
                    Ok(())
                },
                |c| {
                    expect(
                        c.snap().settings.route.as_ref() == Some(&*c.note.borrow()),
                        "not chosen",
                    )
                },
                None,
            ));
            v.push(step(
                &name("rename opens, delete asks"),
                |c| c.click(at(1, "rename", 0)),
                |c| expect(c.app.read(1, "rename-open", 0) == "1", "no rename field"),
                None,
            ));
            v.push(step(
                &name("cancel the rename, delete asks, keep"),
                |c| {
                    c.click(at(1, "rename-cancel", 0))?;
                    Ok(())
                },
                |c| expect(c.app.read(1, "rename-open", 0) == "0", "rename still open"),
                None,
            ));
            v.push(step(
                &name("delete asks first"),
                |c| c.click(at(1, "delete", 0)),
                |c| expect(c.app.read(1, "confirm-open", 0) == "1", "no question"),
                None,
            ));
            v.push(step(
                &name("keep"),
                |c| c.click(at(1, "confirm-no", 0)),
                |c| expect(c.app.read(1, "confirm-open", 0) == "0", "question still open"),
                None,
            ));
            v.push(step(
                &name("record and save work again"),
                |c| {
                    *c.note.borrow_mut() = c.snap().routes.len().to_string();
                    c.click(at(1, "record", 0))
                },
                |c| {
                    expect(
                        matches!(c.snap().phase, Phase::RecordingRoute { points, .. } if points >= 3),
                        "not recording",
                    )
                },
                None,
            ));
            v.push(step(
                &name("save (by F8)"),
                |c| {
                    c.key(Key::F8);
                    ok()
                },
                |c| {
                    let before: usize = c.note.borrow().parse().unwrap_or(0);
                    expect(
                        c.snap().routes.len() == before + 1 && c.snap().phase == Phase::Idle,
                        "not saved",
                    )
                },
                None,
            ));
        }
        2 => {
            v.push(step(
                &name("record a trip works again"),
                |c| c.click(at(2, "record", 0)),
                |c| expect(c.snap().phase == Phase::RecordingTrip, "not recording"),
                None,
            ));
            v.push(step(
                &name("give up works"),
                |c| c.click(at(2, "record", 0)),
                |c| expect(c.snap().phase == Phase::Idle, "still recording"),
                None,
            ));
            v.push(step(
                &name("forget asks first"),
                |c| c.click(at(2, "forget", 0)),
                |c| expect(c.app.read(2, "confirm-open", 0) == "1", "no question"),
                None,
            ));
            v.push(step(
                &name("keep"),
                |c| c.click(at(2, "confirm-no", 0)),
                |c| expect(c.app.read(2, "confirm-open", 0) == "0", "question still open"),
                None,
            ));
        }
        3 => {
            v.push(step(
                &name("the camera switch works again"),
                |c| {
                    *c.note.borrow_mut() = c.snap().settings.camera.fov.on.to_string();
                    c.click(at(3, "toggle", 0))
                },
                |c| {
                    let was: bool = c.note.borrow().parse().unwrap_or(false);
                    expect(c.snap().settings.camera.fov.on != was, "no command came")
                },
                None,
            ));
        }
        _ => {
            v.push(step(
                &name("the return limit works again"),
                |c| enter(c, at(4, "limit", 0), "8"),
                |c| expect(c.snap().settings.returns == 8, "limit"),
                None,
            ));
            v.push(step(
                &name("the cards switch works again"),
                |c| {
                    *c.note.borrow_mut() = c.snap().settings.use_cards.to_string();
                    c.click(at(4, "cards", 0))
                },
                |c| {
                    let was: bool = c.note.borrow().parse().unwrap_or(false);
                    expect(c.snap().settings.use_cards != was, "cards")
                },
                None,
            ));
            v.push(step(
                &name("the character ID works again"),
                |c| enter(c, at(4, "id", 0), "48210378"),
                |c| expect(c.snap().settings.id == 48_210_378, "id"),
                None,
            ));
        }
    }
}

// ---- Camera ----

/// The engine's note agrees with the switches: empty when all are off, else one part for each that is on.
fn note_agrees(c: &Ctx) -> Res {
    let snap = c.snap();
    let cam = &snap.settings.camera;
    let note = &snap.camera_note;
    let any = cam.fov.on || cam.distance.on || cam.angle.on;
    expect(
        note.is_empty() != any,
        format!("note {note:?} with the switches {cam:?}"),
    )?;
    for (held, word) in [
        (cam.fov, "góc rộng"),
        (cam.distance, "khoảng cách"),
        (cam.angle, "góc nghiêng"),
    ] {
        expect(
            note.contains(word) == held.on && (!held.on || note.contains(&format!("{:.0}", held.number))),
            format!("note {note:?} does not agree with {word}: {held:?}"),
        )?;
    }
    let shown = c.app.read(3, "note", 0);
    expect(
        shown == if any { note.clone() } else { s::CAM_NOT_HELD.to_owned() },
        format!("the page says {shown:?}"),
    )
}

fn drag(c: &Ctx, row: i32, through: &[&'static str]) -> Res {
    c.press(at(3, "slider", row))?;
    let mut last = (0.0, 0.0);
    for part in through {
        last = c.app.center(at(3, part, row)).ok_or("the slider is not on screen")?;
        c.event(WindowEvent::PointerMoved {
            position: LogicalPosition::new(last.0, last.1),
        });
    }
    c.event(WindowEvent::PointerReleased {
        position: LogicalPosition::new(last.0, last.1),
        button: PointerEventButton::Left,
    });
    c.event(WindowEvent::PointerExited);
    ok()
}

fn camera(v: &mut Vec<Step>) {
    let name = |what: &str| format!("camera page: {what}");
    v.push(step(
        &name("back to normal first (a click), all off, note empty"),
        |c| {
            idle_on(c, 3)?;
            c.click(at(3, "normal", 0))
        },
        |c| {
            let cam = c.snap().settings.camera;
            expect(!cam.fov.on && !cam.distance.on && !cam.angle.on, "still on")?;
            note_agrees(c)
        },
        Some("camera-flow-normal"),
    ));
    // Each value on and off. Distance takes the angle with it.
    for (row, label) in [(0usize, "field of view"), (1, "distance"), (2, "angle")] {
        v.push(step(
            &name(&format!("{label} on")),
            move |c| c.click(at(3, "toggle", row as i32)),
            move |c| {
                let cam = c.snap().settings.camera;
                let on = [cam.fov.on, cam.distance.on, cam.angle.on];
                let want = match row {
                    1 => [false, true, true],
                    r => std::array::from_fn(|i| i == r),
                };
                expect(on == want, format!("switches {on:?}, wanted {want:?}"))?;
                expect(c.app.read(3, "on", row as i32) == "1", "the page does not show it on")?;
                note_agrees(c)
            },
            Some(&format!("camera-flow-{row}-on")),
        ));
        v.push(step(
            &name(&format!("{label} off")),
            move |c| c.click(at(3, "toggle", row as i32)),
            |c| {
                let cam = c.snap().settings.camera;
                expect(!cam.fov.on && !cam.distance.on && !cam.angle.on, "still on")?;
                note_agrees(c)
            },
            None,
        ));
    }
    // A slider drag: the last value arrives, and no timer is left.
    for (row, label, top) in [
        (0usize, "field of view", 170.0),
        (1, "distance", 10_000_000.0),
        (2, "angle", 88.0),
    ] {
        v.push(step(
            &name(&format!("drag the {label} slider to the end")),
            move |c| {
                *c.note.borrow_mut() = c.app.commands_sent().to_string();
                drag(c, row as i32, &["slider-start", "slider", "slider-end"])
            },
            move |c| {
                let cam = c.snap().settings.camera;
                let held = [cam.fov, cam.distance, cam.angle][row];
                expect(
                    held.on && held.number == top,
                    format!("the last value did not arrive: {held:?}"),
                )?;
                let sent = c.app.commands_sent() - c.note.borrow().parse::<u32>().unwrap_or(0);
                expect(sent <= 5, format!("{sent} commands for one drag"))?;
                expect(!c.app.camera_busy(), "a slider timer is left")?;
                expect(
                    c.app.read(3, "text", row as i32) == format!("{top:.0}"),
                    "the field does not show it",
                )?;
                note_agrees(c)
            },
            Some(&format!("camera-flow-{row}-dragged")),
        ));
        v.push(step(
            &name(&format!("drag the {label} slider back to the start")),
            move |c| drag(c, row as i32, &["slider-end", "slider", "slider-start"]),
            move |c| {
                let cam = c.snap().settings.camera;
                let held = [cam.fov, cam.distance, cam.angle][row];
                let low = [20.0, 60.0, -88.0][row];
                expect(held.number == low, format!("the last value did not arrive: {held:?}"))?;
                expect(!c.app.camera_busy(), "a slider timer is left")?;
                note_agrees(c)
            },
            None,
        ));
    }
    v.push(step(
        &name("back to normal (button)"),
        |c| c.click(at(3, "normal", 0)),
        |c| {
            let cam = c.snap().settings.camera;
            expect(!cam.fov.on && !cam.distance.on && !cam.angle.on, "still on")?;
            note_agrees(c)
        },
        None,
    ));
    // A typed number turns the value on; distance turns the angle on too.
    v.push(step(
        &name("type a distance: it is on, and the angle with it"),
        |c| enter(c, at(3, "field", 1), "4700"),
        |c| {
            let cam = c.snap().settings.camera;
            expect(
                cam.distance.on && cam.distance.number == 4700.0 && cam.angle.on && !cam.fov.on,
                format!("{cam:?}"),
            )?;
            note_agrees(c)
        },
        Some("camera-flow-typed"),
    ));
    v.push(step(
        &name("type a field of view"),
        |c| enter(c, at(3, "field", 0), "95"),
        |c| {
            let cam = c.snap().settings.camera;
            expect(cam.fov.on && cam.fov.number == 95.0, format!("{cam:?}"))?;
            note_agrees(c)
        },
        None,
    ));
    // A refused number: a reason beside the field, nothing sent.
    v.push(step(
        &name("a number out of range is refused beside the field"),
        |c| {
            *c.note.borrow_mut() = format!("{}|{:?}", c.app.commands_sent(), c.snap().settings.camera);
            enter(c, at(3, "field", 0), "5000")
        },
        |c| {
            let note = c.note.borrow().clone();
            let (sent, cam) = note.split_once('|').unwrap_or_default();
            expect(
                c.app.read(3, "error", 0) == s::number_range(1.0, 1000.0),
                format!("reason: {:?}", c.app.read(3, "error", 0)),
            )?;
            let over = c.app.read(3, "overflow", 0);
            expect(over.is_empty(), format!("needs more room than it gets: {over}"))?;
            expect(c.app.commands_sent().to_string() == sent, "a command was sent")?;
            expect(format!("{:?}", c.snap().settings.camera) == cam, "the engine changed")
        },
        Some("camera-flow-refused"),
    ));
    v.push(step(
        &name("a word is refused too"),
        |c| enter(c, at(3, "field", 2), "abc"),
        |c| {
            expect(
                c.app.read(3, "error", 2) == s::NUMBER_BAD,
                format!("reason: {:?}", c.app.read(3, "error", 2)),
            )
        },
        None,
    ));
    v.push(step(
        &name("Esc drops what was typed"),
        |c| {
            c.key(Key::Escape);
            c.click(at(3, "field", 0))?;
            c.key(Key::Escape);
            ok()
        },
        |c| {
            expect(
                c.app.read(3, "error", 0).is_empty() && c.app.read(3, "text", 0) == "95",
                "typed text stays",
            )?;
            expect(c.app.read(3, "error", 2).is_empty(), "the second reason stays")
        },
        None,
    ));
    v.push(step(
        &name("back to normal at the end, note empty"),
        |c| c.click(at(3, "normal", 0)),
        note_agrees,
        None,
    ));
}

// ---- Settings ----

fn settings(v: &mut Vec<Step>) {
    let name = |what: &str| format!("settings page: {what}");
    v.push(step(
        &name("the character ID, typed"),
        |c| {
            idle_on(c, 4)?;
            enter(c, at(4, "id", 0), "123456")
        },
        |c| {
            expect(
                c.snap().settings.id == 123_456 && c.app.read(4, "id-text", 0) == "123456",
                "id",
            )
        },
        None,
    ));
    v.push(step(
        &name("a wrong ID is refused beside the field, nothing is sent"),
        |c| {
            *c.note.borrow_mut() = c.app.commands_sent().to_string();
            enter(c, at(4, "id", 0), "0")
        },
        |c| {
            expect(
                c.app.read(4, "id-error", 0) == s::ID_BAD,
                format!("reason {:?}", c.app.read(4, "id-error", 0)),
            )?;
            expect(
                c.app.commands_sent().to_string() == *c.note.borrow(),
                "a command was sent",
            )?;
            expect(c.snap().settings.id == 123_456, "the ID changed")
        },
        Some("settings-flow-id-refused"),
    ));
    v.push(step(
        &name("an empty ID is refused"),
        |c| enter(c, at(4, "id", 0), ""),
        |c| {
            expect(c.app.read(4, "id-error", 0) == s::ID_EMPTY, "reason")?;
            expect(
                c.app.commands_sent().to_string() == *c.note.borrow(),
                "a command was sent",
            )
        },
        None,
    ));
    v.push(step(
        &name("the ID is put back"),
        |c| enter(c, at(4, "id", 0), "48210377"),
        |c| {
            expect(
                c.snap().settings.id == 48_210_377 && c.app.read(4, "id-error", 0).is_empty(),
                "id",
            )
        },
        None,
    ));
    v.push(step(
        &name("the return limit, typed"),
        |c| enter(c, at(4, "limit", 0), "7"),
        |c| {
            expect(
                c.snap().settings.returns == 7 && c.app.read(4, "limit-text", 0) == "7",
                "limit",
            )
        },
        None,
    ));
    v.push(step(
        &name("a wrong limit is refused beside the field, nothing is sent"),
        |c| {
            *c.note.borrow_mut() = c.app.commands_sent().to_string();
            enter(c, at(4, "limit", 0), "100")
        },
        |c| {
            expect(
                c.app.read(4, "limit-error", 0) == s::LIMIT_BAD,
                format!("reason {:?}", c.app.read(4, "limit-error", 0)),
            )?;
            expect(
                c.app.commands_sent().to_string() == *c.note.borrow(),
                "a command was sent",
            )?;
            expect(c.snap().settings.returns == 7, "the limit changed")
        },
        Some("settings-flow-limit-refused"),
    ));
    v.push(step(
        &name("the limit is put back"),
        |c| enter(c, at(4, "limit", 0), "5"),
        |c| {
            expect(
                c.snap().settings.returns == 5 && c.app.read(4, "limit-error", 0).is_empty(),
                "limit",
            )
        },
        None,
    ));
    v.push(step(
        &name("the cards switch"),
        |c| {
            *c.note.borrow_mut() = c.snap().settings.use_cards.to_string();
            expect(c.app.read(4, "cards-enabled", 0) == "1", "cards are locked")?;
            c.click(at(4, "cards", 0))
        },
        |c| {
            let was: bool = c.note.borrow().parse().unwrap_or(false);
            expect(
                c.snap().settings.use_cards != was && c.app.read(4, "cards-on", 0) == (!was as u8).to_string(),
                "cards",
            )
        },
        None,
    ));
    v.push(step(
        &name("the overlay place opens"),
        |c| c.click(at(4, "overlay", 0)),
        |_| ok(),
        Some("settings-flow-overlay-open"),
    ));
    v.push(step(
        &name("the overlay place is chosen (bottom left)"),
        |c| c.click(Target::At(4, "overlay-item", 4)),
        |c| {
            expect(c.snap().settings.overlay == Overlay::BottomLeft, "overlay")?;
            expect(
                c.app.read(4, "overlay-text", 0) == s::OVERLAY_NAMES[4],
                "the select shows another place",
            )
        },
        None,
    ));
    // Typed text is not overwritten by snapshots that arrive while it is typed.
    v.push(step(
        &name("typed text survives arriving snapshots"),
        |c| {
            c.click(at(4, "id", 0))?;
            clear_field(c);
            type_text(c, "98");
            *c.note.borrow_mut() = c.app.applied().to_string();
            // Each of these makes the engine log a line, so a new snapshot comes each time (one every 100 ms at most).
            for _ in 0..3 {
                c.engine().send(Command::CameraNormal);
                std::thread::sleep(std::time::Duration::from_millis(150));
            }
            ok()
        },
        |c| {
            let before: u64 = c.note.borrow().parse().unwrap_or(0);
            expect(c.app.applied() >= before + 3, "waiting for snapshots")?;
            expect(
                c.app.read(4, "id-text", 0) == "98",
                format!("typed text is {:?}", c.app.read(4, "id-text", 0)),
            )
        },
        None,
    ));
    v.push(step(
        &name("Esc drops it, the engine's value shows again"),
        |c| {
            c.key(Key::Escape);
            ok()
        },
        |c| expect(c.app.read(4, "id-text", 0) == "48210377", "id"),
        None,
    ));
}

// ---- The copy button ----

/// Whether the clipboard holds something that is not text (macOS only; elsewhere it cannot be asked).
fn clipboard_has_other_things() -> bool {
    match std::process::Command::new("osascript")
        .args(["-e", "clipboard info"])
        .output()
    {
        Ok(out) if out.status.success() => !String::from_utf8_lossy(&out.stdout).trim().is_empty(),
        _ => true,
    }
}

/// Puts back the text that the clipboard held before the tour (nothing if the tour never took it).
pub fn restore_clipboard(c: &Ctx) {
    if let Some(text) = c.clip.borrow_mut().take() {
        c.app.clipboard_set(&text);
    }
}

fn clipboard(v: &mut Vec<Step>) {
    let name = |what: &str| format!("copy report: {what}");
    v.push(step(
        &name("the clipboard before is kept (text only)"),
        |c| {
            let text = c.app.clipboard_get();
            if text.is_empty() && clipboard_has_other_things() {
                println!(
                    "      skip: the clipboard holds something that is not text (or cannot be asked); it is left alone"
                );
                *c.note.borrow_mut() = "skip".into();
            } else {
                *c.clip.borrow_mut() = Some(text);
                *c.note.borrow_mut() = String::new();
            }
            ok()
        },
        |_| ok(),
        None,
    ));
    v.push(step(
        &name("rename a route to a secret name, so a log line holds it"),
        |c| {
            idle_on(c, 1)?;
            c.click(at(1, "rename", 0))
        },
        |c| expect(c.app.read(1, "rename-open", 0) == "1", "no rename field"),
        None,
    ));
    v.push(step(
        &name("the name is typed"),
        |c| {
            clear_field(c);
            type_text(c, "Bí mật QXZ");
            c.key(Key::Return);
            ok()
        },
        |c| {
            expect(
                route_names(c).contains(&"Bí mật QXZ".to_string()),
                format!(
                    "not renamed: {:?}, field {:?}",
                    route_names(c),
                    c.app.read(1, "rename-error", 0)
                ),
            )?;
            expect(
                c.snap().log.iter().any(|l| l.text.contains("Bí mật QXZ")),
                "no log line holds the name",
            )
        },
        None,
    ));
    v.push(step(
        &name("the button copies, and says so"),
        |c| {
            if *c.note.borrow() == "skip" {
                return ok();
            }
            // Something else is on the clipboard now, so the copy can be seen.
            c.app.clipboard_set("not the report");
            c.click(Target::Nav(4))?;
            c.click(at(4, "copy", 0))
        },
        |c| {
            if *c.note.borrow() == "skip" {
                return ok();
            }
            expect(
                c.app.read(4, "copy-button", 0) == s::COPIED,
                "the page does not say it worked",
            )?;
            let text = c.app.clipboard_get();
            let snap = c.snap();
            // After the copy and the read, the page is not wider than the window.
            c.render();
            let over = c.app.read(4, "overflow", 0);
            expect(over.is_empty(), format!("needs more room than it gets: {over}"))?;
            expect(text != "not the report" && !text.is_empty(), "nothing was copied")?;
            // Every log line and every report line is there, with route names left out.
            for l in snap.log.iter() {
                let want = hide_names(&l.text);
                expect(
                    text.lines().any(|line| line.ends_with(&want)),
                    format!("log line missing: {want}"),
                )?;
            }
            for l in snap.report.iter() {
                expect(
                    text.lines().any(|line| line == hide_names(l)),
                    format!("report line missing: {l}"),
                )?;
            }
            // No ID, route name or file path.
            expect(
                !text.contains(&snap.settings.id.to_string()),
                "the report holds the character ID",
            )?;
            for r in snap.routes.iter() {
                expect(
                    !text.contains(&r.name),
                    format!("the report holds the route name {:?}", r.name),
                )?;
            }
            expect(!text.contains("Bí mật QXZ"), "the secret name is in the report")?;
            let folder = c.data.to_string_lossy().to_string();
            expect(
                !text.contains(&folder) && !text.contains(".json"),
                "the report holds a file path",
            )
        },
        Some("settings-flow-copied"),
    ));
    v.push(step(
        &name("the clipboard is put back"),
        |c| {
            restore_clipboard(c);
            ok()
        },
        |c| expect(c.clip.borrow().is_none(), "not put back"),
        None,
    ));
}

/// A log line as the report shows it: what stands between « and » is hidden.
fn hide_names(line: &str) -> String {
    let (mut out, mut inside) = (String::new(), false);
    for ch in line.chars() {
        match ch {
            '«' if !inside => {
                inside = true;
                out.push_str("«…");
            }
            '»' if inside => {
                inside = false;
                out.push(ch);
            }
            _ if inside => {}
            _ => out.push(ch),
        }
    }
    out
}

// ---- Restart ----

/// Ends the app's state and the engine, then starts both again on `folder`.
fn restart_on(c: &Ctx, folder: &Path) {
    let live: &Live = &c.engine;
    c.app.restart(|| {
        // The app has let go of the old engine; this was the last hold on it, so its thread ends here.
        drop(live.borrow_mut().take());
        let engine = Rc::new(SimEngine::start(folder.to_path_buf(), acetrainer_app::sink()));
        *live.borrow_mut() = Some(engine.clone());
        engine
    });
}

/// What must come back after a restart.
fn fingerprint(s: &Snapshot) -> String {
    // The length is rounded: a route file keeps its points to a few digits, so the length is the same only to a metre.
    let routes: Vec<_> = s.routes.iter().map(|r| (&r.id, &r.name, r.metres.round())).collect();
    format!("{:?}|{routes:?}|{:?}|{}", s.settings, s.trips, s.camera_note)
}

fn restart(v: &mut Vec<Step>) {
    let name = |what: &str| format!("restart on the same folder: {what}");
    v.push(step(
        &name("camera values are set (clicks), to be found again"),
        |c| {
            idle_on(c, 3)?;
            c.click(at(3, "normal", 0))?;
            enter(c, at(3, "field", 1), "4700")?;
            enter(c, at(3, "field", 0), "95")
        },
        |c| {
            let cam = c.snap().settings.camera;
            expect(cam.distance.on && cam.fov.on && cam.angle.on, format!("{cam:?}"))
        },
        None,
    ));
    v.push(step(
        &name("what the engine holds is noted, then the app and the engine end and start again"),
        |c| {
            *c.note.borrow_mut() = fingerprint(&c.snap());
            let folder = c.data.clone();
            restart_on(c, &folder);
            ok()
        },
        |c| {
            let (now, was) = (fingerprint(&c.snap()), c.note.borrow().clone());
            expect(
                !c.snap().routes.is_empty() && now == was,
                format!("not the same:\n  was {was}\n  now {now}"),
            )
        },
        None,
    ));
    v.push(step(
        &name("the camera page shows the numbers again"),
        |c| c.click(Target::Nav(3)),
        |c| {
            expect(
                c.app.read(3, "text", 0) == "95" && c.app.read(3, "text", 1) == "4700" && c.app.read(3, "on", 1) == "1",
                "camera numbers",
            )?;
            note_agrees(c)
        },
        None,
    ));
    v.push(step(
        &name("the settings page shows ID, limit, cards and place again"),
        |c| c.click(Target::Nav(4)),
        |c| {
            let snap = c.snap();
            expect(
                c.app.read(4, "id-text", 0) == snap.settings.id.to_string()
                    && c.app.read(4, "limit-text", 0) == snap.settings.returns.to_string()
                    && snap.settings.overlay == Overlay::BottomLeft
                    && c.app.read(4, "overlay-text", 0) == s::OVERLAY_NAMES[4],
                "settings",
            )
        },
        None,
    ));
    v.push(step(
        &name("the routes page lists the renamed route"),
        |c| c.click(Target::Nav(1)),
        |c| {
            expect(
                route_names(c).contains(&"Bí mật QXZ".to_string()) && c.app.page() == 1,
                "routes",
            )
        },
        None,
    ));
    v.push(step(
        &name("the trips page lists the city trips"),
        |c| c.click(Target::Nav(2)),
        |c| {
            expect(
                c.snap().trips.iter().any(|t| t.count > 0) && c.app.read(2, "count", 0) != s::NO_TRIP,
                "trips",
            )
        },
        None,
    ));
}

// ---- First-time setup ----

fn first_setup(v: &mut Vec<Step>) {
    let name = |what: &str| format!("first-time setup: {what}");
    v.push(step(
        &name("an empty folder (no ID, no route, no trip), a new start"),
        |c| {
            let folder = c.data.with_file_name("acetrainer-demo-tour-empty");
            let _ = std::fs::remove_dir_all(&folder);
            std::fs::create_dir_all(&folder).map_err(|e| e.to_string())?;
            // The marker keeps the simulated engine from seeding sample data.
            std::fs::write(folder.join("sim-seeded"), "").map_err(|e| e.to_string())?;
            restart_on(c, &folder);
            ok()
        },
        |c| {
            let snap = c.snap();
            expect(
                snap.settings.id == 0 && snap.routes.is_empty() && snap.trips.iter().all(|t| t.count == 0),
                "not empty",
            )
        },
        None,
    ));
    v.push(step(
        &name("Start is not possible; the settings page shows the first step"),
        |c| c.click(Target::Nav(4)),
        |c| {
            expect(c.app.page() == 4 && c.app.read(4, "go-0", 0) == "1", "no first step")?;
            expect(!c.app.view().button_enabled, "Start is possible")
        },
        Some("setup-flow-1-empty"),
    ));
    v.push(step(
        &name("the first step's button takes us to the ID field, the ID is typed"),
        |c| {
            c.click(at(4, "go", 0))?;
            type_text(c, "48210377");
            c.key(Key::Return);
            ok()
        },
        |c| {
            expect(
                c.snap().settings.id == 48_210_377 && c.app.read(4, "go-0", 0) == "0",
                "ID not taken",
            )
        },
        Some("setup-flow-2-id"),
    ));
    v.push(step(
        &name("the second step's button opens the routes page"),
        |c| {
            to_top(c);
            c.click(at(4, "go", 1))
        },
        |c| expect(c.app.page() == 1, "page"),
        None,
    ));
    v.push(step(
        &name("a route is recorded (button)"),
        |c| c.click(at(1, "record", 0)),
        |c| {
            expect(
                matches!(c.snap().phase, Phase::RecordingRoute { points, .. } if points >= 3),
                "not recording",
            )
        },
        None,
    ));
    v.push(step(
        &name("and saved (button)"),
        |c| c.click(at(1, "record", 0)),
        |c| expect(c.snap().routes.len() == 1 && c.snap().phase == Phase::Idle, "not saved"),
        Some("setup-flow-3-route"),
    ));
    v.push(step(
        &name("the route is chosen (row)"),
        |c| {
            if c.snap().settings.route.is_none() {
                c.click(at(1, "row", 0))?;
            }
            ok()
        },
        |c| expect(c.snap().settings.route.is_some(), "no route chosen"),
        None,
    ));
    v.push(step(
        &name("the settings page: two steps done, the trip step is the next, and optional"),
        |c| c.click(Target::Nav(4)),
        |c| {
            expect(
                c.app.read(4, "go-0", 0) == "0" && c.app.read(4, "go-1", 0) == "0" && c.app.read(4, "go-2", 0) == "1",
                "steps",
            )
        },
        Some("setup-flow-4-done"),
    ));
    v.push(step(
        &name("Start works (Home), then F10"),
        |c| {
            c.key(Key::Home);
            ok()
        },
        |c| expect(running(&c.snap()), "Start did not run"),
        None,
    ));
    v.push(step(
        &name("stopped"),
        |c| {
            c.key(Key::F10);
            ok()
        },
        |c| expect(c.snap().main_button() == MainButton::Start, "not stopped"),
        None,
    ));
    v.push(step(
        &name("back to the demo's folder (a restart)"),
        |c| {
            let folder = c.data.clone();
            restart_on(c, &folder);
            ok()
        },
        |c| expect(c.snap().routes.len() >= 2, "the demo folder did not come back"),
        None,
    ));
    v.push(step(
        &name("the normal state again (a scene, the train page)"),
        |c| {
            c.scene(Scene::Idle)?;
            c.click(Target::Nav(0))
        },
        |c| expect(c.app.page() == 0, "page"),
        None,
    ));
}
