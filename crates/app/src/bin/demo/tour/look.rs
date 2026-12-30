//! The look of the four pages (routes, trips, camera, settings) in many states, at the largest and the smallest window.
//! Each state is two steps (720x520, then 560x420). Each step checks that nothing needs more room than it gets, and
//! that every slider is drawn right, and saves `<page>-<state>-<size>.png`.
//!
//! States the simulator cannot reach (huge numbers, 30 routes, an empty folder) are made by changing the last
//! snapshot and giving it to the window. Nothing is sent to the engine in between, so nothing replaces it.

use super::{Ctx, Res, Step, at, expect, ok, step};
use acetrainer_app::Target;
use acetrainer_core::{Camera, Held, LogLine, Overlay, Phase, RouteInfo, Shared, Snapshot, TripInfo};
use acetrainer_sim::Scene;
use slint::platform::WindowEvent;
use slint::{LogicalPosition, LogicalSize};

/// The two sizes: the one the window opens at, and the smallest it can be.
const SIZES: [(f32, f32, &str); 2] = [(720.0, 520.0, "720x520"), (560.0, 420.0, "560x420")];
/// A route name of 60 characters.
const NAME60: &str = "Đường bay rất dài từ bãi huấn luyện phía đông đến đảo cuối c";
const PAGES: [&str; 5] = ["train", "routes", "trips", "camera", "settings"];

/// Changes the last snapshot and gives it to the window.
fn change(c: &Ctx, f: impl FnOnce(&mut Snapshot)) -> Res {
    let mut snap = c.snap();
    f(&mut snap);
    // Training stays on after a scene that flew; an idle window is not training (else the pages would be locked).
    if matches!(snap.phase, Phase::Idle) {
        snap.training = false;
    }
    c.app.apply(snap);
    ok()
}

/// A flight is on, so the pages are locked. FOR LAYOUT PICTURES ONLY: it gives the app a snapshot the engine does not
/// know (asking the engine for a scene that it has shown last would send nothing, see the A1 proof in flow.rs). What
/// a real flight does to the pages is checked in flow.rs, where the state comes from the engine.
fn flying(c: &Ctx) -> Res {
    change(c, |s| {
        s.training = true;
        s.phase = Phase::Flying { progress: 0.4 };
    })
}

/// Nothing needs more room than it gets, no text is cut, and the sliders are right.
fn fits(c: &Ctx, page: i32) -> Res {
    let over = c.app.read(page, "overflow", 0);
    expect(over.is_empty(), format!("needs more room than it gets: {over}"))?;
    expect(!c.app.text_cut(), "a text is cut with \"...\"")?;
    if page == 3 {
        for i in 0..3 {
            let fill = c.app.read(3, "slider-fill", i);
            expect(fill == "ok", format!("slider {i}: {fill}"))?;
        }
    }
    ok()
}

fn set_size(c: &Ctx, (w, h, _): (f32, f32, &str)) {
    c.app.with_window(|win| win.set_size(LogicalSize::new(w, h)));
}

/// One state of a page, at both sizes. `arrange` puts the app in the state; `ready` waits until the window shows it.
fn look(
    v: &mut Vec<Step>,
    page: i32,
    state: &str,
    arrange: impl Fn(&Ctx) -> Res + 'static,
    ready: impl Fn(&Ctx) -> Res + Clone + 'static,
) {
    look_at(v, page, state, None, arrange, ready);
}

/// Like `look`, and the page is scrolled `scroll` (0 to 1) of the way down first (at both sizes).
fn look_at(
    v: &mut Vec<Step>,
    page: i32,
    state: &str,
    scroll: Option<f32>,
    arrange: impl Fn(&Ctx) -> Res + 'static,
    ready: impl Fn(&Ctx) -> Res + Clone + 'static,
) {
    let (ready_big, ready_small) = (ready.clone(), ready);
    let name = |size: &str| format!("{}-{state}-{size}", PAGES[page as usize]);
    v.push(step(
        &format!("{} page, {state}, {}", PAGES[page as usize], SIZES[0].2),
        move |c| {
            set_size(c, SIZES[0]);
            if c.app.page() != page {
                c.click(Target::Nav(page))?;
            }
            arrange(c)?;
            place(c, page, scroll)
        },
        move |c| {
            expect(
                c.size() == (SIZES[0].0, SIZES[0].1) && c.app.page() == page,
                "size or page",
            )?;
            ready_big(c)?;
            at_start(c, page, scroll)?;
            fits(c, page)
        },
        Some(&name(SIZES[0].2)),
    ));
    v.push(step(
        &format!("{} page, {state}, {}", PAGES[page as usize], SIZES[1].2),
        move |c| {
            set_size(c, SIZES[1]);
            place(c, page, scroll)
        },
        move |c| {
            expect(c.size() == (SIZES[1].0, SIZES[1].1), "size")?;
            ready_small(c)?;
            at_start(c, page, scroll)?;
            fits(c, page)
        },
        Some(&name(SIZES[1].2)),
    ));
}

fn route(i: usize, name: &str, metres: f64, like: &RouteInfo) -> RouteInfo {
    RouteInfo {
        id: format!("route-{i}.json"),
        name: name.into(),
        metres,
        ..like.clone()
    }
}

/// A page that is not meant to be scrolled shows its top (the settings page is the one that can be read back).
fn at_start(c: &Ctx, page: i32, scroll: Option<f32>) -> Res {
    if page != 4 || scroll.is_some() {
        return ok();
    }
    let y: f32 = c.app.read(4, "scroll", 0).parse().map_err(|_| "no scroll")?;
    expect(y.abs() < 0.5, format!("the page is scrolled by {y}"))
}

/// Back to the top of the page, then down `scroll` of the way if it is given.
fn place(c: &Ctx, page: i32, scroll: Option<f32>) -> Res {
    c.app.with_window(|w| {
        let position = LogicalPosition::new(400.0, 200.0);
        w.dispatch_event(WindowEvent::PointerMoved { position });
        for _ in 0..200 {
            w.dispatch_event(WindowEvent::PointerScrolled {
                position,
                delta_x: 0.0,
                delta_y: 60.0,
            });
        }
        w.dispatch_event(WindowEvent::PointerExited);
    });
    match scroll {
        Some(part) => scroll_to(c, page, part),
        None => ok(),
    }
}

/// Scrolls the page by the mouse wheel until it is `part` (0 to 1) of the way down.
fn scroll_to(c: &Ctx, page: i32, part: f32) -> Res {
    let position = LogicalPosition::new(400.0, 200.0);
    c.app
        .with_window(|w| w.dispatch_event(WindowEvent::PointerMoved { position }));
    for _ in 0..400 {
        let now: f32 = c.app.read(page, "scroll", 0).parse().map_err(|_| "no scroll")?;
        let max: f32 = c
            .app
            .read(page, "max-scroll", 0)
            .parse()
            .map_err(|_| "no scroll range")?;
        if now >= max * part - 0.5 {
            break;
        }
        c.app.with_window(|w| {
            w.dispatch_event(WindowEvent::PointerScrolled {
                position,
                delta_x: 0.0,
                delta_y: -30.0,
            })
        });
    }
    c.app.with_window(|w| w.dispatch_event(WindowEvent::PointerExited));
    ok()
}

pub fn steps() -> Vec<Step> {
    let mut v = Vec::new();
    routes(&mut v);
    trips(&mut v);
    camera(&mut v);
    settings(&mut v);
    v
}

fn routes(v: &mut Vec<Step>) {
    look(
        v,
        1,
        "list",
        |c| c.scene(Scene::Idle),
        |c| expect(c.snap().routes.len() >= 2, "routes"),
    );
    look(
        v,
        1,
        "long-name",
        |c| {
            change(c, |s| {
                let first = s.routes[0].clone();
                let mut list: Vec<RouteInfo> = s.routes.to_vec();
                list[0] = route(0, NAME60, 123_456.0, &first);
                s.settings.route = Some(list[0].id.clone());
                s.routes = list.into();
            })
        },
        |c| {
            expect(
                c.app.read(1, "overflow", 0).is_empty() && c.snap().routes[0].name == NAME60,
                "not shown",
            )
        },
    );
    look(
        v,
        1,
        "ship-at-end",
        |c| {
            change(c, |s| {
                let chosen = s
                    .routes
                    .iter()
                    .find(|r| Some(&r.id) == s.settings.route.as_ref())
                    .cloned();
                if let (Some(r), Some(ship)) = (chosen, s.ship.as_mut()) {
                    ship.pos = *r.points.last().unwrap_or(&ship.pos);
                    ship.map = r.map;
                }
                s.phase = Phase::Flying { progress: 1.0 };
            })
        },
        |c| expect(c.app.ship_marker().is_some(), "no ship drawn"),
    );
    look(v, 1, "locked", flying, |c| {
        expect(c.app.read(1, "locked", 0) == "1", "not locked")
    });
    look(
        v,
        1,
        "many",
        |c| {
            change(c, |s| {
                let like = s.routes[0].clone();
                let list: Vec<RouteInfo> = (0..30)
                    .map(|i| route(i, &format!("Đường bay số {i}"), 1000.0 + i as f64, &like))
                    .collect();
                s.settings.route = Some(list[12].id.clone());
                s.phase = Phase::Idle;
                s.routes = list.into();
            })
        },
        |c| expect(c.snap().routes.len() == 30, "not 30 routes"),
    );
    look(
        v,
        1,
        "recording",
        |c| {
            c.scene(Scene::RecordingRoute)?;
            Ok(())
        },
        |c| {
            expect(
                !c.app.read(1, "record-button", 0).is_empty() && matches!(c.snap().phase, Phase::RecordingRoute { .. }),
                "not recording",
            )
        },
    );
    look(
        v,
        1,
        "recording-big",
        |c| {
            change(c, |s| {
                s.phase = Phase::RecordingRoute {
                    points: 999_999,
                    metres: 10_000_000.0,
                };
            })
        },
        |c| expect(c.app.read(1, "status", 0).contains("10000000"), "figures not shown"),
    );
    look(
        v,
        1,
        "empty",
        |c| {
            change(c, |s| {
                s.phase = Phase::Idle;
                s.routes = Shared::default();
                s.settings.route = None;
            })
        },
        |c| expect(c.snap().routes.is_empty(), "routes are there"),
    );
}

fn trips(v: &mut Vec<Step>) {
    look(
        v,
        2,
        "list",
        |c| c.scene(Scene::Idle),
        |c| expect(!c.snap().trips.is_empty(), "no cities"),
    );
    look(
        v,
        2,
        "big",
        |c| {
            change(c, |s| {
                s.phase = Phase::Idle;
                s.trips = vec![
                    TripInfo {
                        city: 99_999,
                        count: 99,
                    },
                    TripInfo { city: 1_052, count: 0 },
                ]
                .into();
            })
        },
        |c| expect(c.snap().trips[0].count == 99, "not shown"),
    );
    look(
        v,
        2,
        "confirm",
        |c| c.click(at(2, "forget", 0)),
        |c| expect(c.app.read(2, "confirm-open", 0) == "1", "no question"),
    );
    look(
        v,
        2,
        "recording",
        |c| c.scene(Scene::RecordingTrip),
        |c| expect(matches!(c.snap().phase, Phase::RecordingTrip), "not recording"),
    );
    look(v, 2, "locked", flying, |c| {
        expect(c.app.read(2, "locked", 0) == "1", "not locked")
    });
    look(
        v,
        2,
        "empty",
        |c| {
            change(c, |s| {
                s.phase = Phase::Idle;
                s.trips = vec![TripInfo { city: 1_051, count: 0 }, TripInfo { city: 1_052, count: 0 }].into();
            })
        },
        |c| expect(c.snap().trips.iter().all(|t| t.count == 0), "trips are there"),
    );
}

fn camera(v: &mut Vec<Step>) {
    let all = |fov: f64, distance: f64, angle: f64, on: bool| {
        move |c: &Ctx| {
            change(c, |s| {
                s.phase = Phase::Idle;
                s.settings.camera = Camera {
                    fov: Held { number: fov, on },
                    distance: Held { number: distance, on },
                    angle: Held { number: angle, on },
                };
            })
        }
    };
    let shows = |c: &Ctx| expect(!c.app.read(3, "text", 0).is_empty(), "no numbers");
    look(v, 3, "normal", |c| c.scene(Scene::Idle), shows);
    look(v, 3, "min", all(1.0, 60.0, -88.0, true), shows);
    look(v, 3, "mid", all(95.0, 24_495.0, 0.0, true), shows);
    look(v, 3, "max", all(1000.0, 10_000_000.0, 88.0, true), |c| {
        expect(c.app.read(3, "text", 1) == "10000000", "not shown")
    });
    look(v, 3, "max-off", all(1000.0, 10_000_000.0, 88.0, false), shows);
    look(v, 3, "locked", flying, shows);
}

fn settings(v: &mut Vec<Step>) {
    let ready_page = |c: &Ctx| expect(c.app.page() == 4, "page");
    look(
        v,
        4,
        "empty",
        |c| {
            change(c, |s| {
                s.phase = Phase::Idle;
                s.settings.id = 0;
                s.routes = Shared::default();
                s.settings.route = None;
                s.trips = Shared::default();
                s.log = Shared::default();
            })
        },
        |c| expect(c.app.read(4, "id-text", 0).is_empty(), "id shown"),
    );
    look(
        v,
        4,
        "first-step-done",
        |c| change(c, |s| s.settings.id = 48_210_377),
        move |c| expect(c.app.read(4, "id-text", 0) == "48210377", "id"),
    );
    look(
        v,
        4,
        "required-done",
        |c| {
            change(c, |s| {
                let like = RouteInfo {
                    id: "a".into(),
                    name: "a".into(),
                    map: 0,
                    metres: 1.0,
                    points: Shared::default(),
                };
                s.routes = vec![route(0, "Đường bay một", 4065.0, &like)].into();
                s.trips = vec![TripInfo { city: 1_051, count: 0 }].into();
            })
        },
        ready_page,
    );
    look(
        v,
        4,
        "all-done",
        |c| change(c, |s| s.trips = vec![TripInfo { city: 1_051, count: 2 }].into()),
        |c| expect(c.app.read(4, "cards-enabled", 0) == "1", "cards"),
    );
    look(
        v,
        4,
        "big-numbers",
        |c| {
            change(c, |s| {
                s.settings.id = 2_147_483_647;
                s.settings.returns = 99;
                s.settings.use_cards = true;
                s.settings.overlay = Overlay::BottomRight;
            })
        },
        |c| expect(c.app.read(4, "id-text", 0) == "2147483647", "id"),
    );
    let long_log = |c: &Ctx| {
        change(c, |s| {
            let lines: Vec<LogLine> = (0..60)
                .map(|i| LogLine {
                    at_secs: f64::from(i) * 100.0,
                    text: if i % 3 == 0 {
                        format!("Dòng nhật ký số {i}: một dòng rất dài để thử cách xuống dòng, có cả số 1234567890123456789 và chữ không có chỗ ngắt: {}", "x".repeat(90))
                    } else {
                        format!("Dòng {i}")
                    },
                })
                .collect();
            s.log = lines.into();
        })
    };
    look(v, 4, "long-log", long_log, |c| expect(c.snap().log.len() == 60, "log"));
    look_at(
        v,
        4,
        "long-log-middle",
        Some(0.5),
        |_| ok(),
        |c| {
            expect(
                c.app.read(4, "scroll", 0).parse::<f32>().is_ok_and(|y| y > 100.0),
                "not scrolled",
            )
        },
    );
    look_at(
        v,
        4,
        "long-log-end",
        Some(1.0),
        |_| ok(),
        |c| {
            // The wrapped lines settle after the first draw, so the end moves: scroll again.
            scroll_to(c, 4, 1.0)?;
            let y: f32 = c.app.read(4, "scroll", 0).parse().unwrap_or(0.0);
            let max: f32 = c.app.read(4, "max-scroll", 0).parse().unwrap_or(1.0);
            expect(y >= max - 1.0, format!("not at the end: {y} of {max}"))
        },
    );
    look(v, 4, "locked", flying, |c| {
        expect(c.app.read(4, "locked", 0) == "1", "not locked")
    });
}
