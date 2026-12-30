//! Owns the windows and the traffic between them and the engine. Only one of the big window and the mini
//! window exists at a time: the other is dropped, so the big window's memory is given back in mini mode.

use crate::map::{self, Drawing};
use crate::pages;
use crate::view::{self, MISSILE_ROWS};
use crate::{
    CamRow, CameraView, Labels, LogRow, MainWindow, MapGeom, MiniWindow, MissileRow, Pt, RouteRow, RoutesView,
    SettingsView, Ship2d, Shown, StepRow, TripRow, TripsView, View, strings as s,
};
use acetrainer_core::{CameraValue, Command, Engine, MainButton, Phase, Shared, Sink, Snapshot};
use slint::{CloseRequestResponse, ComponentHandle, Model, PhysicalPosition, SharedString, Timer, TimerMode, VecModel};
use std::cell::{Cell, RefCell};
use std::rc::{Rc, Weak};
use std::time::{Duration, Instant};

/// The engine can use about ten camera numbers a second; a dragged slider sends no more than that.
const CAMERA_EVERY: Duration = Duration::from_millis(100);
/// How long the copy button says "copied".
const COPIED_FOR: Duration = Duration::from_millis(1500);
/// The recorded path is kept at about this many points while a route is recorded.
const TRAIL_MAX: usize = 400;

mod ui_pages;

thread_local!(static APP: RefCell<Option<App>> = const { RefCell::new(None) });

/// A sink for the engine: it hands each snapshot to the UI thread. There is no timer; the engine's change is the
/// only wake-up. Call [`App::install`] before the event loop starts.
pub fn sink() -> Sink {
    Box::new(|snapshot: Snapshot| {
        let _ = slint::invoke_from_event_loop(move || {
            APP.with(|app| {
                if let Some(app) = app.borrow().as_ref() {
                    app.apply(snapshot);
                }
            });
        });
    })
}

/// Things the tour can find and click by asking the elements.
#[derive(Clone, Copy, Debug)]
pub enum Target {
    MainButton,
    Nav(i32),
    Select,
    SelectItem(i32),
    EnterMini,
    LeaveMini,
    MiniDrag,
    /// The button that fixes what blocks Start (main view).
    Fix,
    /// A part of a page: its page number, its name in the page's `where` function, and a row.
    At(i32, &'static str, i32),
}

/// Stands in for the engine while a new one is made.
struct NoEngine;

impl Engine for NoEngine {
    fn send(&self, _: Command) {}
}

/// What was last put into the page that is shown, so only what differs is set again.
#[derive(Default)]
struct PageCache {
    routes_view: Option<RoutesView>,
    routes_key: Option<(Shared<acetrainer_core::RouteInfo>, Option<String>)>,
    map_key: Option<MapKey>,
    drawing: Option<Drawing>,
    ship: Option<Ship2d>,
    trips_view: Option<TripsView>,
    trip_rows: Vec<TripRow>,
    camera_view: Option<CameraView>,
    cam_rows: Vec<CamRow>,
    settings_view: Option<SettingsView>,
    steps: Vec<StepRow>,
    log_key: Option<Shared<acetrainer_core::LogLine>>,
}

/// What the drawing was made from.
#[derive(PartialEq)]
enum MapKey {
    Nothing,
    Route(String, Shared<[f64; 3]>),
    Trail(usize, [f64; 3]),
}

#[derive(Clone)]
pub struct App(Rc<Inner>);

struct Inner {
    me: Weak<Inner>,
    engine: RefCell<Rc<dyn Engine>>,
    main: RefCell<Option<MainWindow>>,
    mini: RefCell<Option<MiniWindow>>,
    last: RefCell<Snapshot>,
    /// What the live window shows now; a new `View` is set only if it differs.
    shown: RefCell<Option<View>>,
    route_ids: RefCell<Vec<String>>,
    routes: Rc<VecModel<SharedString>>,
    missiles: Rc<VecModel<MissileRow>>,
    page: Cell<i32>,
    /// How many snapshots arrived (the tour waits on it).
    applied: Cell<u64>,
    /// How many times a window asked to be closed, and how many commands went to the engine (the tour counts them).
    closes: Cell<u32>,
    sent: Cell<u32>,
    /// The main button's action when the pointer or key went down; the press counts only if it is still the same.
    armed: Cell<Option<MainButton>>,
    last_routes: RefCell<acetrainer_core::Shared<acetrainer_core::RouteInfo>>,
    cache: RefCell<PageCache>,
    route_rows: Rc<VecModel<RouteRow>>,
    trip_rows: Rc<VecModel<TripRow>>,
    cam_rows: Rc<VecModel<CamRow>>,
    step_rows: Rc<VecModel<StepRow>>,
    log_rows: Rc<VecModel<LogRow>>,
    /// The path flown by hand while a route is recorded, from the ship's positions.
    trail: RefCell<Vec<[f64; 3]>>,
    /// A camera number just asked for that no snapshot has shown yet.
    want: Cell<[Option<f64>; 3]>,
    /// A dragged slider: the value that waits for its turn, when the last one was sent, and the one timer.
    cam_pending: Cell<Option<(usize, f64)>>,
    cam_sent_at: Cell<Option<Instant>>,
    cam_timer: Timer,
    /// "Copied" shows on the copy button until this timer ends.
    copied: Cell<bool>,
    copied_timer: Timer,
    last_missiles: RefCell<Vec<acetrainer_core::Missile>>,
    /// The tour's stand-in for the system clipboard (so a tour does not touch the user's). `None`: the real one.
    fake_clip: RefCell<Option<String>>,
    /// Where the window that was closed stood, so the next one opens there.
    position: Cell<Option<PhysicalPosition>>,
}

impl App {
    /// Opens the big window and makes this the app that engine snapshots go to.
    pub fn install(engine: Rc<dyn Engine>) -> App {
        let app = App(Rc::new_cyclic(|me| Inner {
            me: me.clone(),
            engine: RefCell::new(engine),
            main: RefCell::new(None),
            mini: RefCell::new(None),
            last: RefCell::new(Snapshot::default()),
            shown: RefCell::new(None),
            route_ids: RefCell::new(Vec::new()),
            routes: Rc::new(VecModel::default()),
            missiles: Rc::new(VecModel::default()),
            page: Cell::new(0),
            applied: Cell::new(0),
            closes: Cell::new(0),
            sent: Cell::new(0),
            armed: Cell::new(None),
            last_routes: RefCell::default(),
            cache: RefCell::default(),
            route_rows: Rc::new(VecModel::default()),
            trip_rows: Rc::new(VecModel::default()),
            cam_rows: Rc::new(VecModel::default()),
            step_rows: Rc::new(VecModel::default()),
            log_rows: Rc::new(VecModel::default()),
            trail: RefCell::default(),
            want: Cell::new([None; 3]),
            cam_pending: Cell::new(None),
            cam_sent_at: Cell::new(None),
            cam_timer: Timer::default(),
            copied: Cell::new(false),
            copied_timer: Timer::default(),
            last_missiles: RefCell::default(),
            position: Cell::new(None),
            fake_clip: RefCell::new(None),
        }));
        app.open_main();
        APP.with(|slot| *slot.borrow_mut() = Some(app.clone()));
        app
    }

    pub fn apply(&self, snapshot: Snapshot) {
        self.0.applied.set(self.0.applied.get() + 1);
        self.follow_trail(&snapshot);
        self.clear_wanted(&snapshot);
        *self.0.last.borrow_mut() = snapshot;
        self.refresh();
    }

    /// While a route is recorded, remember where the ship went (for the live drawing); forget it afterwards.
    fn follow_trail(&self, snapshot: &Snapshot) {
        let mut trail = self.0.trail.borrow_mut();
        if !matches!(snapshot.phase, Phase::RecordingRoute { .. }) {
            trail.clear();
            return;
        }
        let Some(ship) = snapshot.ship else { return };
        let far = trail
            .last()
            .is_none_or(|p| (0..3).map(|i| (p[i] - ship.pos[i]).powi(2)).sum::<f64>() >= 1.0);
        if far {
            trail.push(ship.pos);
        }
        if trail.len() > TRAIL_MAX {
            // Every second point goes; the shape stays.
            let mut n = 0;
            trail.retain(|_| {
                n += 1;
                n % 2 == 1
            });
        }
    }

    /// A camera number that came back in a snapshot is no longer "just asked for".
    fn clear_wanted(&self, snapshot: &Snapshot) {
        let mut want = self.0.want.get();
        for (i, w) in want.iter_mut().enumerate() {
            if *w == Some(pages::held(snapshot, i).number) {
                *w = None;
            }
        }
        self.0.want.set(want);
    }

    pub fn applied(&self) -> u64 {
        self.0.applied.get()
    }

    pub fn closes(&self) -> u32 {
        self.0.closes.get()
    }

    pub fn commands_sent(&self) -> u32 {
        self.0.sent.get()
    }

    /// What the live window shows, read back from its elements (not from the cache).
    pub fn shown(&self) -> Option<Shown> {
        if let Some(w) = self.0.main.borrow().as_ref() {
            return Some(w.get_shown());
        }
        self.0.mini.borrow().as_ref().map(|w| w.get_shown())
    }

    pub fn is_mini(&self) -> bool {
        self.0.mini.borrow().is_some()
    }

    pub fn snapshot(&self) -> Snapshot {
        self.0.last.borrow().clone()
    }

    /// What the live window shows now.
    pub fn view(&self) -> View {
        self.0.shown.borrow().clone().unwrap_or_default()
    }

    pub fn page(&self) -> i32 {
        self.0
            .main
            .borrow()
            .as_ref()
            .map_or(self.0.page.get(), |w| w.get_page())
    }

    /// The title of the page the big window shows.
    pub fn page_title(&self) -> String {
        self.0
            .main
            .borrow()
            .as_ref()
            .map(|w| w.invoke_page_title(w.get_page()).to_string())
            .unwrap_or_default()
    }

    /// Runs `f` on the live window (the big one or the mini one).
    pub fn with_window<R>(&self, f: impl FnOnce(&slint::Window) -> R) -> R {
        // A strong copy, so no borrow is held while `f` runs: an event sent to the window may switch windows.
        let main = self.0.main.borrow().as_ref().map(|w| w.clone_strong());
        if let Some(w) = main {
            return f(w.window());
        }
        let mini = self.0.mini.borrow().as_ref().map(|w| w.clone_strong());
        f(mini.expect("a window is open").window())
    }

    /// Some text of the live window is cut with "..." (headline, figures).
    pub fn text_cut(&self) -> bool {
        if let Some(w) = self.0.main.borrow().as_ref() {
            return w.get_page_text_cut();
        }
        self.0.mini.borrow().as_ref().is_some_and(|w| w.get_text_cut())
    }

    /// Whether the main button has keyboard focus (the ring shows).
    pub fn main_focused(&self) -> bool {
        if let Some(w) = self.0.main.borrow().as_ref() {
            return w.get_main_focused();
        }
        self.0.mini.borrow().as_ref().is_some_and(|w| w.get_main_focused())
    }

    /// The middle of a target in logical pixels, if it is on screen now.
    pub fn center(&self, target: Target) -> Option<(f32, f32)> {
        let pt = |p: Pt| Some((p.x, p.y));
        if let Some(w) = self.0.main.borrow().as_ref() {
            return match target {
                Target::MainButton => pt(w.get_main_center()),
                Target::Nav(i) => pt(w.invoke_nav_center(i)),
                Target::Select => pt(w.get_select_center()),
                Target::SelectItem(i) => {
                    let (a, b) = (w.get_select_item_0(), w.get_select_item_1());
                    pt(Pt {
                        x: a.x,
                        y: a.y + (b.y - a.y) * i as f32,
                    })
                }
                Target::EnterMini => pt(w.get_mini_center()),
                Target::Fix => pt(w.get_fix_center()).filter(|p| p.0 >= 0.0),
                Target::At(page, id, i) => pt(w.invoke_where(page, id.into(), i)).filter(|p| p.0 >= 0.0),
                Target::LeaveMini | Target::MiniDrag => None,
            };
        }
        let w = self.0.mini.borrow();
        let w = w.as_ref()?;
        match target {
            Target::MainButton => pt(w.get_main_center()),
            Target::LeaveMini => pt(w.get_expand_center()),
            Target::MiniDrag => pt(w.get_drag_center()),
            _ => None,
        }
    }

    /// What a part of a page shows now, read back from the live window (empty if it is not there).
    pub fn read(&self, page: i32, id: &str, row: i32) -> String {
        self.0
            .main
            .borrow()
            .as_ref()
            .map(|w| w.invoke_read(page, id.into(), row).to_string())
            .unwrap_or_default()
    }

    /// Where the ship is drawn on the route page, as fractions of the drawing, if it is drawn.
    pub fn ship_marker(&self) -> Option<(f32, f32)> {
        let main = self.0.main.borrow();
        let ship = main.as_ref()?.get_ship2d();
        ship.on.then_some((ship.x, ship.y))
    }

    /// The first (newest) line of the log list as shown: time and text.
    pub fn log_first(&self) -> Option<(String, String)> {
        let row = self.0.log_rows.row_data(0)?;
        Some((row.time.to_string(), row.text.to_string()))
    }

    /// Ends the app's state and starts it again on the engine that `start` makes (the tour's restart). The windows
    /// are closed, the old engine is let go first (so its thread has ended and its files are written), and every
    /// value starts again as in `install`. The counters are kept: the tour counts with them.
    pub fn restart(&self, start: impl FnOnce() -> Rc<dyn Engine>) {
        let inner = &self.0;
        let main = inner.main.borrow_mut().take();
        let mini = inner.mini.borrow_mut().take();
        if let Some(w) = &main {
            let _ = w.hide();
        }
        if let Some(w) = &mini {
            let _ = w.hide();
        }
        drop((main, mini));
        inner.cam_timer.stop();
        inner.copied_timer.stop();
        inner.copied.set(false);
        inner.cam_pending.set(None);
        inner.cam_sent_at.set(None);
        inner.want.set([None; 3]);
        inner.armed.set(None);
        inner.page.set(0);
        inner.trail.borrow_mut().clear();
        *inner.last.borrow_mut() = Snapshot::default();
        *inner.last_routes.borrow_mut() = Default::default();
        inner.last_missiles.borrow_mut().clear();
        inner.route_ids.borrow_mut().clear();
        sync(&inner.routes, &[]);
        sync(&inner.missiles, &[]);
        sync(&inner.route_rows, &[]);
        sync(&inner.trip_rows, &[]);
        sync(&inner.cam_rows, &[]);
        sync(&inner.step_rows, &[]);
        sync(&inner.log_rows, &[]);
        // The old engine goes first; the new one is made after that.
        let placeholder: Rc<dyn Engine> = Rc::new(NoEngine);
        drop(inner.engine.replace(placeholder));
        *inner.engine.borrow_mut() = start();
        self.open_main();
    }

    /// A slider is being followed: a number waits for its turn, or the timer for it runs.
    pub fn camera_busy(&self) -> bool {
        self.0.cam_pending.get().is_some() || self.0.cam_timer.running()
    }

    /// The page that shows is taller than the window (so it scrolls).
    pub fn page_scrolls(&self) -> bool {
        self.0.main.borrow().as_ref().is_some_and(|w| w.get_page_scrolls())
    }

    /// From now on "copy" goes to a held text, not to the system clipboard. The tour does this before its first step
    /// and never reads the system clipboard: there is no way to read it from here. The app's code path is the same.
    pub fn use_fake_clipboard(&self) {
        *self.0.fake_clip.borrow_mut() = Some(String::new());
    }

    pub fn clipboard_is_fake(&self) -> bool {
        self.0.fake_clip.borrow().is_some()
    }

    /// Puts `text` on the clipboard (the system's, unless the tour's stand-in is in).
    pub fn clipboard_set(&self, text: &str) {
        if let Some(fake) = self.0.fake_clip.borrow_mut().as_mut() {
            *fake = text.to_owned();
        } else if let Some(w) = self.0.main.borrow().as_ref() {
            w.invoke_copy_text(text.into());
        }
    }

    /// What the tour's stand-in holds (empty if it is not in).
    pub fn fake_clipboard_text(&self) -> String {
        self.0.fake_clip.borrow().clone().unwrap_or_default()
    }

    /// The smallest size the big window allows, in logical pixels.
    pub fn min_size(&self) -> Option<(f32, f32)> {
        let main = self.0.main.borrow();
        let p = main.as_ref()?.get_min_size();
        Some((p.x, p.y))
    }

    pub fn enter_mini(&self) {
        let Some(main) = self.0.main.borrow_mut().take() else {
            return;
        };
        self.0.page.set(main.get_page());
        self.0.position.set(Some(main.window().position()));
        self.open_mini();
        let _ = main.hide();
    }

    pub fn leave_mini(&self) {
        let Some(mini) = self.0.mini.borrow_mut().take() else {
            return;
        };
        self.0.position.set(Some(mini.window().position()));
        self.open_main();
        let _ = mini.hide();
    }

    fn open_main(&self) {
        let inner = &self.0;
        let w = MainWindow::new().expect("cannot open the window");
        w.set_t(labels());
        w.set_routes(inner.routes.clone().into());
        w.set_missiles(inner.missiles.clone().into());
        w.set_page(inner.page.get());
        w.on_main_down(self.callback(|app| app.main_down()));
        w.on_main_pressed(self.callback(|app| app.main_pressed()));
        w.on_enter_mini(self.callback(|app| app.enter_mini()));
        w.on_choose_route({
            let me = inner.me.clone();
            move |i| {
                if let Some(app) = me.upgrade() {
                    App(app).choose_route(i);
                }
            }
        });
        self.wire_pages(&w);
        w.window().on_close_requested(self.close_handler());
        if let Some(p) = inner.position.get() {
            w.window().set_position(p);
        }
        *inner.shown.borrow_mut() = None;
        *inner.cache.borrow_mut() = PageCache::default();
        *inner.main.borrow_mut() = Some(w);
        self.refresh();
        let _ = self.0.main.borrow().as_ref().expect("just set").show();
    }

    fn open_mini(&self) {
        let inner = &self.0;
        let w = MiniWindow::new().expect("cannot open the window");
        w.set_t(labels());
        w.on_main_pressed(self.callback(|app| app.main_pressed()));
        w.on_expand(self.callback(|app| app.leave_mini()));
        w.on_main_down(self.callback(|app| app.main_down()));
        w.window().on_close_requested(self.close_handler());
        w.on_drag({
            let me = Rc::downgrade(&self.0);
            move |dx, dy| {
                if let Some(app) = me.upgrade() {
                    App(app).drag(dx, dy);
                }
            }
        });
        if let Some(p) = inner.position.get() {
            w.window().set_position(p);
        }
        *inner.shown.borrow_mut() = None;
        *inner.mini.borrow_mut() = Some(w);
        self.refresh();
        let _ = self.0.mini.borrow().as_ref().expect("just set").show();
    }

    /// A callback body that holds the app weakly (the windows are owned by the app).
    fn callback(&self, f: impl Fn(&App) + 'static) -> impl Fn() + 'static {
        let me = self.0.me.clone();
        move || {
            if let Some(app) = me.upgrade() {
                f(&App(app));
            }
        }
    }

    /// What both windows do when asked to close (the close button, Alt+F4): the app ends. This is the one place to
    /// change if closing should hide to the tray instead.
    fn close_handler(&self) -> impl Fn() -> CloseRequestResponse + 'static {
        let me = self.0.me.clone();
        move || {
            if let Some(inner) = me.upgrade() {
                inner.closes.set(inner.closes.get() + 1);
            }
            let _ = slint::quit_event_loop();
            CloseRequestResponse::HideWindow
        }
    }

    fn drag(&self, dx: f32, dy: f32) {
        if let Some(w) = self.0.mini.borrow().as_ref() {
            let window = w.window();
            let scale = window.scale_factor();
            let p = window.position();
            window.set_position(PhysicalPosition::new(
                p.x + (dx * scale).round() as i32,
                p.y + (dy * scale).round() as i32,
            ));
        }
    }

    /// The pointer or a key went down on the main button: remember which action it showed.
    fn main_down(&self) {
        self.0.armed.set(Some(self.0.last.borrow().main_button()));
    }

    fn main_pressed(&self) {
        let snapshot = self.0.last.borrow();
        // The button may have changed (Stop became Start) between down and up: then do nothing.
        if self.0.armed.take() != Some(snapshot.main_button()) {
            return;
        }
        let command = match snapshot.main_button() {
            MainButton::Start => Command::Start,
            MainButton::Stop => Command::Stop,
            MainButton::SaveRoute => Command::FinishRecordingRoute {
                name: s::new_route_name(snapshot.routes.len() + 1),
            },
            MainButton::GiveUpTrip => Command::CancelRecordingTrip,
        };
        self.0.sent.set(self.0.sent.get() + 1);
        self.0.engine.borrow().send(command);
    }

    fn choose_route(&self, index: i32) {
        let ids = self.0.route_ids.borrow();
        if let Some(id) = usize::try_from(index).ok().and_then(|i| ids.get(i)) {
            self.0.sent.set(self.0.sent.get() + 1);
            self.0.engine.borrow().send(Command::ChooseRoute(Some(id.clone())));
        }
    }

    /// Brings the live window and the models up to date. Only what differs is set.
    fn refresh(&self) {
        let inner = &self.0;
        let snapshot = inner.last.borrow();
        // The lists are rebuilt only when they changed (`Shared` equality is a pointer check first).
        if *inner.last_routes.borrow() != snapshot.routes {
            let names: Vec<SharedString> = snapshot
                .routes
                .iter()
                .map(|r| SharedString::from(r.name.as_str()))
                .collect();
            sync(&inner.routes, &names);
            *inner.route_ids.borrow_mut() = snapshot.routes.iter().map(|r| r.id.clone()).collect();
            *inner.last_routes.borrow_mut() = snapshot.routes.clone();
        }
        if *inner.last_missiles.borrow() != snapshot.missiles {
            let rows: Vec<MissileRow> = view::missile_rows(&snapshot)
                .into_iter()
                .map(|text| MissileRow { text: text.into() })
                .collect();
            debug_assert!(rows.len() <= MISSILE_ROWS);
            sync(&inner.missiles, &rows);
            inner.last_missiles.borrow_mut().clone_from(&snapshot.missiles);
        }
        let new = view::view(&snapshot);
        if inner.shown.borrow().as_ref() == Some(&new) {
            drop(snapshot);
            return self.refresh_page();
        }
        if let Some(w) = inner.main.borrow().as_ref() {
            w.set_view(new.clone());
        }
        if let Some(w) = inner.mini.borrow().as_ref() {
            w.set_view(new.clone());
        }
        *inner.shown.borrow_mut() = Some(new);
        drop(snapshot);
        self.refresh_page();
    }
}

/// Makes `model` equal to `new` by changing only the rows that differ.
fn sync<T: Clone + PartialEq + 'static>(model: &VecModel<T>, new: &[T]) {
    for (i, value) in new.iter().enumerate() {
        if i < model.row_count() {
            if model.row_data(i).as_ref() != Some(value) {
                model.set_row_data(i, value.clone());
            }
        } else {
            model.push(value.clone());
        }
    }
    while model.row_count() > new.len() {
        model.remove(model.row_count() - 1);
    }
}

fn labels() -> Labels {
    Labels {
        nav_train: s::NAV_TRAIN.into(),
        nav_routes: s::NAV_ROUTES.into(),
        nav_trips: s::NAV_TRIPS.into(),
        nav_camera: s::NAV_CAMERA.into(),
        nav_settings: s::NAV_SETTINGS.into(),
        soon_title: s::SOON_TITLE.into(),
        soon_line: s::SOON_LINE.into(),
        mini: s::MINI.into(),
        expand: s::EXPAND.into(),
        route: s::ROUTE.into(),
        locked: s::LOCKED.into(),
        cards: s::CARDS.into(),
        returns: s::RETURNS.into(),
        hp: s::HP.into(),
        missiles: s::MISSILES.into(),
        no_missiles: s::NO_MISSILES.into(),
        progress: s::PROGRESS.into(),
        record_route: s::RECORD_ROUTE.into(),
        route_name: s::ROUTE_NAME.into(),
        route_list: s::ROUTE_LIST.into(),
        no_routes_help: s::NO_ROUTES_HELP.into(),
        start_point: s::START_POINT.into(),
        end_point: s::END_POINT.into(),
        ship: s::SHIP.into(),
        rename: s::RENAME.into(),
        delete: s::DELETE.into(),
        save_name: s::SAVE_NAME.into(),
        cancel: s::CANCEL.into(),
        keep: s::KEEP.into(),
        chosen: s::CHOSEN.into(),
        trips_purpose: s::TRIPS_PURPOSE.into(),
        forget_trip: s::FORGET_TRIP.into(),
        cam_normal: s::CAM_NORMAL.into(),
        setup_title: s::SETUP_TITLE.into(),
        setup_next: s::SETUP_NEXT.into(),
        general: s::GENERAL.into(),
        character_id: s::CHARACTER_ID.into(),
        character_id_hint: s::CHARACTER_ID_HINT.into(),
        return_limit: s::RETURN_LIMIT.into(),
        return_limit_hint: s::RETURN_LIMIT_HINT.into(),
        use_cards: s::USE_CARDS.into(),
        use_cards_hint: s::USE_CARDS_HINT.into(),
        overlay: s::OVERLAY.into(),
        log_title: s::LOG_TITLE.into(),
        log_hint: s::LOG_HINT.into(),
        log_empty: s::LOG_EMPTY.into(),
        copy_hint: s::COPY_HINT.into(),
        about: s::ABOUT.into(),
        about_line: s::ABOUT_LINE.into(),
        version: s::version().into(),
    }
}
