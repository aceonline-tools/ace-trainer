//! The pretend game: a state that moves with time, answers every command, and keeps its files.
//! No thread and no clock here; `advance` is told how many story seconds went by, so tests run it at any speed.

use crate::scene::Scene;
use crate::seed;
use crate::text;
use acetrainer_core::*;
use std::collections::VecDeque;
use std::path::PathBuf;

/// The cities of the Python app (`streets.CITIES`).
pub const CITIES: [u32; 2] = [1051, 1052];
const HP_MAX: u32 = 12_000;
const START_CARDS: u32 = 5;
const LOG_MAX: usize = 200;
/// The map of routes the user records here, and of the fallback route.
const FIELD_MAP: i64 = 3012;
const FALLBACK: [[f64; 3]; 2] = [[0.0, 300.0, 0.0], [4000.0, 300.0, 2500.0]];

/// What one part of the story is. The number of `Fly` tells which flight it is.
#[derive(Clone, Copy, Debug, PartialEq)]
enum Kind {
    Wait,
    Fly(u8),
    Arrive,
    Missile,
    Respawn,
    City(CityStep),
    RecordRoute,
    RecordTrip,
}

#[derive(Clone, Copy, Debug)]
struct Step {
    kind: Kind,
    /// Story seconds.
    dur: f64,
}

/// The story of Start. The city part is left out when no trip is recorded.
fn story(city: bool) -> Vec<Step> {
    use CityStep::*;
    let mut kinds = vec![
        (Kind::Wait, 1.5),
        (Kind::Fly(0), 6.0),
        (Kind::Arrive, 2.0),
        (Kind::Missile, 4.0),
        (Kind::Respawn, 3.0),
        (Kind::Fly(1), 5.0),
        (Kind::Arrive, 2.5),
    ];
    if city {
        kinds.extend([
            (Kind::City(AcceptingPanel), 1.2),
            (Kind::City(UsingCard), 1.8),
            (Kind::City(Walking), 3.5),
            (Kind::City(OpeningMap), 1.2),
            (Kind::City(GoingBack), 1.5),
            (Kind::Fly(2), 5.0),
        ]);
    }
    kinds.into_iter().map(|(kind, dur)| Step { kind, dur }).collect()
}

/// Where in the story a scene is: the step and how far in it (0 to 1). None for scenes that are not in it.
fn place(scene: Scene) -> Option<(usize, f64)> {
    Some(match scene {
        Scene::Waiting => (0, 0.4),
        Scene::Flying => (1, 0.45),
        Scene::Arrived => (2, 0.3),
        Scene::MissileOne => (3, 0.25),
        Scene::MissilesSeveral => (3, 0.75),
        Scene::Respawning => (4, 0.4),
        Scene::FlyingBack => (5, 0.6),
        Scene::CityPanel => (7, 0.5),
        Scene::CityCard => (8, 0.7),
        Scene::CityWalking => (9, 0.5),
        Scene::CityMap => (10, 0.5),
        Scene::CityBack => (11, 0.5),
        _ => return None,
    })
}

pub struct Sim {
    folder: PathBuf,
    pub(crate) s: Snapshot,
    ship: Ship,
    routes: Vec<Route>,
    trips: Vec<Trip>,
    log: Vec<LogLine>,
    t: f64,
    cur: Option<(Step, f64)>,
    script: VecDeque<Step>,
    rec: Vec<[f64; 3]>,
    /// A scene's link, until the next command.
    forced: Option<Link>,
    flight: Vec<String>,
    walk: Vec<String>,
}

fn clean_name(name: &str) -> Option<String> {
    let name = name.trim();
    (!name.is_empty() && name.chars().count() <= 80 && !name.chars().any(char::is_control)).then(|| name.to_owned())
}

/// The point at `f` (0 to 1) of the way along `points`, by length.
fn along(points: &[[f64; 3]], f: f64) -> [f64; 3] {
    let dist = |a: &[f64; 3], b: &[f64; 3]| (0..3).map(|i| (b[i] - a[i]).powi(2)).sum::<f64>().sqrt();
    let total: f64 = points.windows(2).map(|w| dist(&w[0], &w[1])).sum();
    let mut left = f.clamp(0.0, 1.0) * total;
    for w in points.windows(2) {
        let d = dist(&w[0], &w[1]);
        if left <= d && d > 0.0 {
            let k = left / d;
            return [0, 1, 2].map(|i| w[0][i] + (w[1][i] - w[0][i]) * k);
        }
        left -= d;
    }
    points.last().copied().unwrap_or_default()
}

impl Sim {
    pub fn new(folder: PathBuf) -> Sim {
        let s = Snapshot {
            cards: Cards::Left(START_CARDS),
            ..Snapshot::default()
        };
        let mut sim = Sim {
            s,
            ship: Ship {
                map: FIELD_MAP,
                pos: FALLBACK[0],
                hp: HP_MAX as f64,
                hp_max: HP_MAX,
            },
            routes: Vec::new(),
            trips: Vec::new(),
            log: Vec::new(),
            t: 0.0,
            cur: None,
            script: VecDeque::new(),
            rec: Vec::new(),
            forced: None,
            flight: Vec::new(),
            walk: Vec::new(),
            folder,
        };
        sim.s.settings = Settings::load(&sim.folder);
        let (routes, bad_routes) = RouteStore(sim.folder.clone()).load();
        let (trips, bad_trips) = TripStore(sim.folder.clone()).load();
        let has_files = !(routes.is_empty() && trips.is_empty() && bad_routes.is_empty() && bad_trips.is_empty());
        let mut seeded = false;
        match seed::seed_once(&sim.folder, has_files) {
            Ok(did) => {
                seeded = did;
                sim.routes = RouteStore(sim.folder.clone()).load().0;
                sim.trips = TripStore(sim.folder.clone()).load().0;
            }
            Err(e) => {
                sim.routes = routes;
                sim.trips = trips;
                sim.log(text::not_saved("dữ liệu mẫu", &e.to_string()));
            }
        }
        if !bad_routes.is_empty() {
            sim.log(text::bad_files("đường bay", &bad_routes));
        }
        if !bad_trips.is_empty() {
            sim.log(text::bad_files("chuyến vào thành", &bad_trips));
        }
        sim.sync_lists();
        if seeded && sim.s.settings.id == 0 {
            sim.s.settings.id = seed::CHARACTER_ID;
            sim.save_settings();
        }
        if let Some(route) = sim.chosen() {
            sim.ship.map = route.map;
        }
        sim
    }

    /// Something changes with time: the thread has to wake up regularly.
    pub fn moving(&self) -> bool {
        self.cur.is_some()
    }

    pub fn snapshot(&mut self) -> Snapshot {
        let connected = match &self.forced {
            Some(link) => *link == Link::Connected,
            None => self.s.settings.id != 0,
        };
        self.s.link = match (&self.forced, connected) {
            (Some(link), _) => link.clone(),
            (None, true) => Link::Connected,
            (None, false) => Link::NotConnected(Reason::NoCharacterId),
        };
        self.s.ship = connected.then_some(self.ship);
        self.s.camera_note = self.camera_note(connected);
        self.s.clone()
    }

    fn connected(&self) -> bool {
        self.forced
            .as_ref()
            .map_or(self.s.settings.id != 0, |l| *l == Link::Connected)
    }

    fn log(&mut self, text: impl Into<String>) {
        self.log.push(LogLine {
            at_secs: self.t,
            text: text.into(),
        });
        if self.log.len() > LOG_MAX {
            self.log.remove(0);
        }
        self.s.log = self.log.clone().into();
    }

    fn camera_note(&self, connected: bool) -> String {
        let c = &self.s.settings.camera;
        let held = |h: &Held| h.on.then_some(h.number);
        let (fov, distance, angle) = (held(&c.fov), held(&c.distance), held(&c.angle));
        if fov.is_none() && distance.is_none() && angle.is_none() {
            String::new()
        } else if connected {
            text::camera_held(fov, distance, angle)
        } else {
            text::CAMERA_NOT_CONNECTED.to_owned()
        }
    }

    fn chosen(&self) -> Option<&Route> {
        let id = self.s.settings.route.as_deref()?;
        self.routes.iter().find(|r| r.id.as_deref() == Some(id))
    }

    /// Where the ship is at `f` along the chosen route (or the fallback line).
    fn flight_pos(&self, f: f64) -> (i64, [f64; 3]) {
        match self.chosen() {
            Some(r) => (r.map, along(&r.points, f)),
            None => (FIELD_MAP, along(&FALLBACK, f)),
        }
    }

    /// Where the ship is in the city at `f` along the way of the latest trip.
    fn city_pos(&self, f: f64) -> (i64, [f64; 3]) {
        match self.trips.last() {
            Some(t) => (t.city as i64, along(&t.way, f)),
            None => (CITIES[0] as i64, along(&FALLBACK, f * 0.1)),
        }
    }

    /// Rebuilds the lists in the snapshot after a route or trip changed, and keeps the chosen route one that exists.
    fn sync_lists(&mut self) {
        let infos: Vec<RouteInfo> = self
            .routes
            .iter()
            .map(|r| RouteInfo {
                id: r.id.clone().unwrap_or_default(),
                name: r.name.clone(),
                map: r.map,
                metres: r.length(),
                points: r.points.clone().into(),
            })
            .collect();
        let known = self
            .s
            .settings
            .route
            .as_ref()
            .is_some_and(|id| infos.iter().any(|r| &r.id == id));
        if !known {
            self.s.settings.route = infos.first().map(|r| r.id.clone());
        }
        self.s.routes = infos.into();
        let count = |city| self.trips.iter().filter(|t| t.city == city).count() as u32;
        self.s.trips = CITIES
            .iter()
            .map(|&city| TripInfo {
                city,
                count: count(city),
            })
            .collect::<Vec<_>>()
            .into();
    }

    fn save_settings(&mut self) {
        if let Err(e) = self.s.settings.save(&self.folder) {
            self.log(text::not_saved("cài đặt", &e.to_string()));
        }
    }

    // Time -----------------------------------------------------------------------------------------

    /// Lets `dt` story seconds go by.
    pub fn advance(&mut self, dt: f64) {
        let Some((mut step, mut at)) = self.cur.take() else {
            return;
        };
        self.t += dt;
        at += dt;
        while at >= step.dur {
            at -= step.dur;
            match self.script.pop_front() {
                Some(next) => {
                    if !self.enter(next.kind) {
                        return;
                    }
                    step = next;
                }
                None => {
                    self.finish(step.kind);
                    return;
                }
            }
        }
        self.apply(step, at);
        self.cur = Some((step, at));
    }

    /// Starts a step of the story (its log line and its effects), not its look.
    fn enter(&mut self, kind: Kind) -> bool {
        use CityStep::*;
        let use_cards = self.s.settings.use_cards;
        match kind {
            Kind::Wait => self.log(text::WAITING),
            Kind::Fly(1) => self.log(text::RESPAWNED),
            Kind::Fly(_) => {
                let name = self.chosen().map(|r| r.name.clone()).unwrap_or_default();
                self.log(text::flying_on(&name));
            }
            Kind::Arrive => {
                self.log(text::ARRIVED);
                self.flight = self.flight_report();
                self.set_report();
            }
            Kind::Missile => self.log(text::MISSILE),
            Kind::Respawn => {
                self.log(text::DIED);
                if self.s.returns_used >= self.s.settings.returns {
                    self.stop(text::LIMIT_REACHED);
                    return false;
                }
                self.s.returns_used += 1;
                self.log(text::returns(self.s.returns_used, self.s.settings.returns));
            }
            Kind::City(AcceptingPanel) => self.log(text::CITY_PANEL),
            Kind::City(UsingCard) if use_cards => {
                if self.s.cards == Cards::Left(0) {
                    self.stop(text::NO_CARDS);
                    return false;
                }
                self.log(text::CITY_CARD_LOOK);
            }
            Kind::City(Walking) => {
                if use_cards {
                    if let Cards::Left(n) = self.s.cards {
                        self.s.cards = Cards::Left(n.saturating_sub(1));
                    }
                    self.s.card_worn = true;
                    self.log(text::CITY_CARD_USED);
                }
                self.log(text::CITY_WALK);
            }
            Kind::City(OpeningMap) => {
                self.log(text::CITY_MAP);
                self.walk = self.walk_report();
                self.set_report();
            }
            Kind::City(GoingBack) => self.log(text::CITY_BACK),
            _ => {}
        }
        true
    }

    /// The script is over: the story rests where it ended, or a recording of a trip is saved.
    fn finish(&mut self, kind: Kind) {
        if kind == Kind::RecordTrip {
            let city = *CITIES
                .iter()
                .min_by_key(|c| self.trips.iter().filter(|t| t.city == **c).count())
                .unwrap_or(&CITIES[0]);
            let mut trip = seed::recorded_trip(city);
            match TripStore(self.folder.clone()).save(&mut trip) {
                Ok(()) => {
                    self.trips.push(trip);
                    self.sync_lists();
                    self.log(text::TRIP_SAVED);
                }
                Err(e) => self.log(text::not_saved("chuyến vào thành", &e.to_string())),
            }
            self.s.phase = Phase::Idle;
        } else {
            self.apply(
                Step {
                    kind: Kind::Arrive,
                    dur: 1.0,
                },
                0.0,
            );
        }
    }

    /// Ends the run with a reason.
    fn stop(&mut self, error: &str) {
        self.cur = None;
        self.script.clear();
        self.s.missiles.clear();
        self.s.training = false;
        self.s.phase = Phase::Stopped {
            error: error.to_owned(),
        };
        self.log(error);
    }

    /// Sets what the snapshot shows for `step`, `at` story seconds into it.
    fn apply(&mut self, step: Step, at: f64) {
        let f = if step.dur.is_finite() {
            (at / step.dur).clamp(0.0, 1.0)
        } else {
            0.0
        };
        let use_cards = self.s.settings.use_cards;
        self.s.missiles.clear();
        let (map, pos) = match step.kind {
            Kind::Wait => {
                self.s.phase = Phase::WaitingForGame;
                self.flight_pos(0.0)
            }
            Kind::Fly(_) => {
                self.s.phase = Phase::Flying { progress: f as f32 };
                self.flight_pos(f)
            }
            Kind::Arrive => {
                self.s.phase = Phase::Arrived;
                self.flight_pos(1.0)
            }
            Kind::Missile => {
                self.s.phase = Phase::Arrived;
                let n = if f < 0.5 { 1 } else { 3 };
                self.s.missiles = (0..n)
                    .map(|i| Missile {
                        away_m: ((1.0 - f) * (900.0 + 120.0 * i as f64)).round(),
                        direction: text::DIRECTIONS[(i + usize::from(f > 0.5)) % 4].to_owned(),
                        seconds: Some((((1.0 - f) * step.dur + 0.3 * i as f64) * 10.0).round() / 10.0),
                        by: 70_001 + i as u64,
                    })
                    .collect();
                self.flight_pos(1.0)
            }
            Kind::Respawn => {
                self.s.phase = Phase::Respawning;
                self.flight_pos(0.0)
            }
            Kind::City(city_step) => {
                let card = match (use_cards, city_step) {
                    (false, _) => CardUse::Off,
                    (_, CityStep::AcceptingPanel) => CardUse::Looking,
                    (_, CityStep::UsingCard) if f < 0.5 => CardUse::Looking,
                    (_, CityStep::UsingCard) => CardUse::Using,
                    _ => CardUse::Worn,
                };
                self.s.phase = Phase::CityTrip { step: city_step, card };
                match city_step {
                    CityStep::AcceptingPanel | CityStep::UsingCard => self.city_pos(0.0),
                    CityStep::Walking => self.city_pos(f),
                    _ => self.city_pos(1.0),
                }
            }
            Kind::RecordRoute => {
                let wanted = 1 + (at * 2.0) as usize;
                while self.rec.len() < wanted {
                    let i = self.rec.len() as f64;
                    self.rec.push([
                        400.0 + 40.0 * i,
                        300.0 + 25.0 * (i * 0.3).sin(),
                        900.0 + 120.0 * (i * 0.17).sin(),
                    ]);
                }
                let metres = Route {
                    id: None,
                    name: String::new(),
                    map: 0,
                    points: self.rec.clone(),
                }
                .length();
                self.s.phase = Phase::RecordingRoute {
                    points: self.rec.len() as u32,
                    metres,
                };
                (FIELD_MAP, self.rec.last().copied().unwrap_or_default())
            }
            Kind::RecordTrip => {
                self.s.phase = Phase::RecordingTrip;
                self.city_pos(f)
            }
        };
        // The ship has no health while it waits to respawn, and gets it back at the end of the wait.
        let hp = if self.s.phase == Phase::Respawning && f < 0.7 {
            0.0
        } else {
            HP_MAX as f64
        };
        self.ship = Ship {
            map,
            pos,
            hp,
            hp_max: HP_MAX,
        };
    }

    // Reports ----------------------------------------------------------------------------------------

    fn set_report(&mut self) {
        let lines: Vec<String> = self.flight.iter().chain(&self.walk).cloned().collect();
        self.s.report = lines.into();
    }

    fn flight_report(&self) -> Vec<String> {
        let (map, from) = self.flight_pos(0.0);
        let (_, to) = self.flight_pos(1.0);
        let (points, metres) = self.chosen().map_or((2, 0.0), |r| (r.points.len(), r.length()));
        let mut lines = text::flight_lines(text::FLIGHT_ENDED, points, metres, map, from, to).to_vec();
        for i in 0..8 {
            let f = i as f64 / 7.0;
            let (_, p) = self.flight_pos(f);
            lines.push(format!(
                "{:.1} {:.0} {:.0} {:.0} | {:.2} | {:.0} {:.0} | {} | {:.0} | {:.1}",
                f * 40.0,
                p[0],
                p[1],
                p[2],
                0.2 + f * 0.1,
                640,
                360,
                u8::from(i % 3 == 2),
                f * metres,
                (f * 5.0).sin().abs() * 3.0
            ));
        }
        lines
    }

    fn walk_report(&self) -> Vec<String> {
        let mut lines = vec![
            text::REPORT_WALK_HEADER.to_owned(),
            text::REPORT_WALK_COLUMNS.to_owned(),
        ];
        for i in 0..6 {
            let f = i as f64 / 5.0;
            let (_, p) = self.city_pos(f);
            lines.push(format!(
                "{:.1} {:.0} {:.0} {:.0} | 0.71 0.71 | {:.0} {:.0} | {} | 0 | {}",
                f * 12.0,
                p[0],
                p[1],
                p[2],
                p[0] + 5.0,
                p[2] + 5.0,
                u8::from(i == 3),
                if i == 5 { "0.52 0.41" } else { "-" }
            ));
        }
        lines
    }

    // Commands -------------------------------------------------------------------------------------

    pub fn command(&mut self, command: Command) {
        let free = self.s.main_button() == MainButton::Start;
        // The Python window locks these while something runs.
        let locked = |sim: &mut Sim| {
            if !free {
                sim.log(text::BUSY);
            }
            !free
        };
        match command {
            Command::Start => self.start(free),
            Command::Stop => {
                if matches!(self.s.main_button(), MainButton::Stop) {
                    self.cur = None;
                    self.script.clear();
                    self.s.missiles.clear();
                    self.s.training = false;
                    self.s.card_worn = false;
                    self.s.phase = Phase::Idle;
                    self.log(text::STOPPED);
                }
            }
            Command::ChooseRoute(id) => {
                if locked(self) {
                    return;
                }
                if id
                    .as_ref()
                    .is_some_and(|id| !self.routes.iter().any(|r| r.id.as_ref() == Some(id)))
                {
                    return self.log(text::NO_SUCH_ROUTE);
                }
                self.s.settings.route = id;
                self.save_settings();
            }
            Command::StartRecordingRoute => {
                if locked(self) || !self.can_record() {
                    return;
                }
                self.rec = vec![[400.0, 300.0, 900.0]];
                self.begin(
                    Step {
                        kind: Kind::RecordRoute,
                        dur: f64::INFINITY,
                    },
                    VecDeque::new(),
                );
                self.log(text::RECORDING_ROUTE);
            }
            Command::FinishRecordingRoute { name } => self.finish_route(&name),
            Command::RenameRoute { id, name } => {
                if locked(self) {
                    return;
                }
                let (Some(name), Some(at)) = (
                    clean_name(&name),
                    self.routes.iter().position(|r| r.id.as_ref() == Some(&id)),
                ) else {
                    return self.log(text::BAD_NAME);
                };
                let mut route = self.routes[at].clone();
                route.name = name.clone();
                match RouteStore(self.folder.clone()).save(&mut route) {
                    Ok(()) => {
                        self.routes[at] = route;
                        self.routes.sort_by_key(|r| r.name.to_lowercase());
                        self.sync_lists();
                        self.log(text::route_renamed(&name));
                    }
                    Err(e) => self.log(text::not_saved("đường bay", &e.to_string())),
                }
            }
            Command::DeleteRoute { id } => {
                if locked(self) {
                    return;
                }
                let Some(at) = self.routes.iter().position(|r| r.id.as_ref() == Some(&id)) else {
                    return self.log(text::NO_SUCH_ROUTE);
                };
                if let Err(e) = RouteStore(self.folder.clone()).delete(&self.routes[at]) {
                    return self.log(text::not_saved("việc xóa đường bay", &e.to_string()));
                }
                let gone = self.routes.remove(at);
                self.sync_lists();
                self.save_settings();
                self.log(text::route_deleted(&gone.name));
            }
            Command::StartRecordingTrip => {
                if locked(self) || !self.can_record() {
                    return;
                }
                self.begin(
                    Step {
                        kind: Kind::RecordTrip,
                        dur: 6.0,
                    },
                    VecDeque::new(),
                );
                self.log(text::RECORDING_TRIP);
            }
            Command::CancelRecordingTrip => {
                if self.s.phase == Phase::RecordingTrip {
                    self.cur = None;
                    self.s.phase = Phase::Idle;
                    self.log(text::TRIP_GIVEN_UP);
                } else {
                    self.log(text::NOT_RECORDING);
                }
            }
            Command::ForgetTrip { city } => {
                if locked(self) {
                    return;
                }
                if !self.trips.iter().any(|t| t.city == city) {
                    return self.log(text::NO_TRIPS_OF_CITY);
                }
                if let Err(e) = TripStore(self.folder.clone()).delete(city) {
                    return self.log(text::not_saved("việc xóa chuyến", &e.to_string()));
                }
                self.trips.retain(|t| t.city != city);
                self.sync_lists();
                self.log(text::trips_forgotten(city));
            }
            Command::SetCamera { value, number } => {
                let (min, max) = match value {
                    CameraValue::Fov => FOVS,
                    CameraValue::Distance => DISTANCES,
                    CameraValue::Angle => ANGLES,
                };
                if !(number >= min && number <= max) {
                    return self.log(text::BAD_NUMBER);
                }
                self.held(value).number = number;
                self.save_settings();
            }
            Command::SetCameraOn { value, on } => {
                self.held(value).on = on;
                self.save_settings();
            }
            Command::CameraNormal => {
                let c = &mut self.s.settings.camera;
                for h in [&mut c.fov, &mut c.distance, &mut c.angle] {
                    h.on = false;
                }
                self.save_settings();
                self.log(text::CAMERA_NORMAL);
            }
            Command::SetCharacterId(id) => {
                if locked(self) {
                    return;
                }
                if id == 0 || id > i32::MAX as u64 {
                    return self.log(text::BAD_ID);
                }
                self.forced = None;
                self.s.settings.id = id;
                self.save_settings();
            }
            Command::SetReturnLimit(n) => {
                if locked(self) {
                    return;
                }
                if !(1..=99).contains(&n) {
                    return self.log(text::BAD_LIMIT);
                }
                self.s.settings.returns = n;
                self.save_settings();
            }
            Command::SetUseCards(on) => {
                if locked(self) {
                    return;
                }
                if self.trips.is_empty() {
                    return self.log(text::CARDS_NEED_TRIP);
                }
                self.s.settings.use_cards = on;
                self.save_settings();
            }
            Command::SetOverlay(overlay) => {
                self.s.settings.overlay = overlay;
                self.save_settings();
            }
        }
    }

    fn held(&mut self, value: CameraValue) -> &mut Held {
        let c = &mut self.s.settings.camera;
        match value {
            CameraValue::Fov => &mut c.fov,
            CameraValue::Distance => &mut c.distance,
            CameraValue::Angle => &mut c.angle,
        }
    }

    /// Recording a route or a trip needs the game, as flying does.
    fn can_record(&mut self) -> bool {
        if !self.connected() {
            let no_id = match &self.forced {
                Some(link) => *link == Link::NotConnected(Reason::NoCharacterId),
                None => self.s.settings.id == 0,
            };
            self.log(if no_id { text::NEED_ID } else { text::NEED_GAME });
        }
        self.connected()
    }

    fn start(&mut self, free: bool) {
        if !free {
            if matches!(self.s.phase, Phase::RecordingRoute { .. } | Phase::RecordingTrip) {
                self.log(text::BUSY);
            }
            return;
        }
        if !self.can_record() {
            return;
        }
        if self.chosen().is_none() {
            return self.log(text::NEED_ROUTE);
        }
        self.s.training = true;
        self.s.returns_used = 0;
        self.s.card_worn = false;
        self.log(text::STARTED);
        let mut steps: VecDeque<Step> = story(!self.trips.is_empty()).into();
        let first = steps.pop_front().expect("the story has steps");
        self.begin(first, steps);
    }

    /// Makes `step` the one that runs now, then `rest`.
    fn begin(&mut self, step: Step, rest: VecDeque<Step>) {
        self.script = rest;
        if self.enter(step.kind) {
            self.apply(step, 0.0);
            self.cur = Some((step, 0.0));
        }
    }

    fn finish_route(&mut self, name: &str) {
        if !matches!(self.s.phase, Phase::RecordingRoute { .. }) {
            return self.log(text::NOT_RECORDING);
        }
        let Some(name) = clean_name(name) else {
            return self.log(text::BAD_NAME);
        };
        let Some(mut route) = Route::new(&name, FIELD_MAP, self.rec.clone()) else {
            return self.log(text::route_too_short());
        };
        if let Err(e) = RouteStore(self.folder.clone()).save(&mut route) {
            return self.log(text::not_saved("đường bay", &e.to_string()));
        }
        self.s.settings.route = route.id.clone();
        self.routes.push(route);
        self.routes.sort_by_key(|r| r.name.to_lowercase());
        self.cur = None;
        self.rec.clear();
        self.s.phase = Phase::Idle;
        self.sync_lists();
        self.save_settings();
        self.log(text::route_saved(&name));
    }

    // Scenes ---------------------------------------------------------------------------------------

    /// Jumps to a scene at once. The same scene always gives the same state (for the same routes and settings).
    /// `hold`: it stands still; otherwise the story goes on from there.
    pub fn scene(&mut self, scene: Scene, hold: bool) {
        self.cur = None;
        self.script.clear();
        self.log.clear();
        self.s.log = Shared::default();
        self.s.missiles.clear();
        self.s.training = false;
        self.s.returns_used = 0;
        self.s.card_worn = false;
        self.s.cards = Cards::Left(START_CARDS);
        self.s.phase = Phase::Idle;
        self.flight.clear();
        self.walk.clear();
        self.set_report();
        self.rec.clear();
        self.t = 0.0;
        self.forced = Some(Link::Connected);
        let (map, pos) = self.flight_pos(1.0);
        self.ship = Ship {
            map,
            pos,
            hp: HP_MAX as f64,
            hp_max: HP_MAX,
        };
        if let Some((index, f)) = place(scene) {
            // Go through the story up to here, so the log, the cards and the returns are what they would be.
            let steps = story(true);
            self.s.training = true;
            for (k, step) in steps.iter().enumerate().take(index + 1) {
                self.t = k as f64 * 3.0;
                self.enter(step.kind);
            }
            let step = steps[index];
            self.t += f * step.dur;
            self.apply(step, f * step.dur);
            if !hold {
                self.script = steps[index + 1..].iter().copied().collect();
                self.cur = Some((step, f * step.dur));
            }
            return;
        }
        match scene {
            Scene::NoId => self.forced = Some(Link::NotConnected(Reason::NoCharacterId)),
            Scene::NoGame => {
                self.forced = Some(Link::NotConnected(Reason::GameNotFound));
                self.log(text::GAME_NOT_FOUND);
            }
            Scene::IdleTraining => {
                self.s.training = true;
                self.log(text::NO_TRIP_LEFT);
            }
            Scene::Stopped => self.stop(text::LOST_GAME),
            Scene::NoCards => {
                self.s.cards = Cards::Left(0);
                self.stop(text::NO_CARDS);
            }
            Scene::RecordingRoute => {
                self.rec = vec![[400.0, 300.0, 900.0]];
                self.log(text::RECORDING_ROUTE);
                let step = Step {
                    kind: Kind::RecordRoute,
                    dur: f64::INFINITY,
                };
                self.apply(step, 7.0);
                self.cur = (!hold).then_some((step, 7.0));
            }
            Scene::RecordingTrip => {
                self.log(text::RECORDING_TRIP);
                let step = Step {
                    kind: Kind::RecordTrip,
                    dur: 6.0,
                };
                self.apply(step, 2.0);
                self.cur = (!hold).then_some((step, 2.0));
            }
            _ => {}
        }
    }
}
