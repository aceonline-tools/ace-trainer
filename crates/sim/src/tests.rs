use super::*;
use acetrainer_core::*;
use std::path::Path;
use std::sync::mpsc;

/// A new folder that is removed when it goes out of scope.
struct Temp(PathBuf);
impl Temp {
    fn new(tag: &str) -> Temp {
        let nanos = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        Temp(std::env::temp_dir().join(format!("acetrainer-sim-{tag}-{}-{nanos}", std::process::id())))
    }
}
impl Drop for Temp {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

fn sim(folder: &Path) -> Sim {
    Sim::new(folder.to_path_buf())
}

/// A sim that knows the character ID, as after the user typed it.
fn ready(folder: &Path) -> Sim {
    let mut s = sim(folder);
    s.command(Command::SetCharacterId(1234567));
    s
}

/// The variant name of a phase: `Flying`, `CityTrip`, ...
fn tag(phase: &Phase) -> String {
    let text = format!("{phase:?}");
    text.split([' ', '{', '(']).next().unwrap().to_owned()
}

fn last_log(s: &mut Sim) -> String {
    s.snapshot().log.last().map(|l| l.text.clone()).unwrap_or_default()
}

// Scenes -----------------------------------------------------------------------------------------

#[test]
fn every_scene_gives_its_phase_and_data() {
    let t = Temp::new("scenes");
    let mut s = sim(&t.0);
    for scene in Scene::ALL {
        s.scene(scene, true);
        let snap = s.snapshot();
        let phase = tag(&snap.phase);
        let want = match scene {
            Scene::NoId | Scene::NoGame | Scene::Idle | Scene::IdleTraining => "Idle",
            Scene::Waiting => "WaitingForGame",
            Scene::Flying | Scene::FlyingBack => "Flying",
            Scene::Arrived | Scene::MissileOne | Scene::MissilesSeveral => "Arrived",
            Scene::Respawning => "Respawning",
            Scene::CityPanel | Scene::CityCard | Scene::CityWalking | Scene::CityMap | Scene::CityBack => "CityTrip",
            Scene::RecordingRoute => "RecordingRoute",
            Scene::RecordingTrip => "RecordingTrip",
            Scene::Stopped | Scene::NoCards => "Stopped",
        };
        assert_eq!(phase, want, "{}", scene.name());
        assert!(!s.moving(), "{} is held", scene.name());
        assert_eq!(Scene::from_name(scene.name()), Some(scene));
        match scene {
            Scene::NoId => assert_eq!(snap.link, Link::NotConnected(Reason::NoCharacterId)),
            Scene::NoGame => assert_eq!(snap.link, Link::NotConnected(Reason::GameNotFound)),
            _ => assert_eq!(snap.link, Link::Connected, "{}", scene.name()),
        }
        assert_eq!(snap.ship.is_some(), snap.link == Link::Connected);
        assert_eq!(
            snap.missiles.len(),
            match scene {
                Scene::MissileOne => 1,
                Scene::MissilesSeveral => 3,
                _ => 0,
            }
        );
        match scene {
            Scene::Flying => assert_eq!(snap.phase, Phase::Flying { progress: 0.45 }),
            Scene::CityCard => assert!(matches!(
                snap.phase,
                Phase::CityTrip {
                    step: CityStep::UsingCard,
                    card: CardUse::Using
                }
            )),
            Scene::CityWalking => {
                assert!(matches!(
                    snap.phase,
                    Phase::CityTrip {
                        step: CityStep::Walking,
                        card: CardUse::Worn
                    }
                ));
                assert_eq!((snap.cards, snap.card_worn), (Cards::Left(4), true)); // one card fewer
                assert_eq!(snap.ship.unwrap().map, 1051);
            }
            Scene::Respawning | Scene::FlyingBack => assert_eq!(snap.returns_used, 1),
            Scene::NoCards => assert_eq!(snap.cards, Cards::Left(0)),
            Scene::IdleTraining => assert_eq!(snap.main_button(), MainButton::Stop),
            Scene::RecordingRoute => {
                assert!(matches!(snap.phase, Phase::RecordingRoute { points: 15, metres } if metres > 100.0));
                assert_eq!(snap.main_button(), MainButton::SaveRoute);
            }
            Scene::RecordingTrip => assert_eq!(snap.main_button(), MainButton::GiveUpTrip),
            Scene::Stopped => assert!(matches!(&snap.phase, Phase::Stopped { error } if !error.is_empty())),
            _ => {}
        }
        if let Some(ship) = snap.ship {
            assert!(ship.hp <= ship.hp_max as f64);
        }
    }
    // The scenes that need nothing from earlier ones.
    s.scene(Scene::Respawning, true);
    assert_eq!(s.snapshot().ship.unwrap().hp, 0.0);
    s.scene(Scene::Arrived, true);
    assert!(s.snapshot().report.len() >= 4);
    s.scene(Scene::CityMap, true);
    assert!(s.snapshot().report.iter().any(|l| l.contains("trong thành")));
}

#[test]
fn a_scene_is_the_same_every_time() {
    let (a, b) = (Temp::new("same-a"), Temp::new("same-b"));
    let (mut one, mut other) = (sim(&a.0), sim(&b.0));
    for scene in Scene::ALL {
        one.scene(Scene::Flying, false); // a different state before, running
        one.advance(1.3);
        one.scene(scene, true);
        other.scene(scene, true);
        let (x, y) = (one.snapshot(), other.snapshot());
        // The files of the two folders have different names; everything the UI shows is equal.
        assert_eq!(x.phase, y.phase, "{}", scene.name());
        assert_eq!(
            (x.ship, x.log, x.cards, x.missiles),
            (y.ship, y.log, y.cards, y.missiles),
            "{}",
            scene.name()
        );
        one.advance(5.0); // held: time does nothing
        assert_eq!(one.snapshot().phase, x.phase);
    }
}

#[test]
fn a_running_scene_goes_on_with_the_story() {
    let t = Temp::new("run-scene");
    let mut s = sim(&t.0);
    s.scene(Scene::CityWalking, false);
    assert!(s.moving());
    let mut seen = vec![tag(&s.snapshot().phase)];
    for _ in 0..400 {
        s.advance(0.1);
        seen.push(tag(&s.snapshot().phase));
    }
    seen.dedup();
    assert_eq!(seen, ["CityTrip", "Flying", "Arrived"]);
    assert!(!s.moving());
}

// The story --------------------------------------------------------------------------------------

#[test]
fn start_runs_the_story_in_order() {
    let t = Temp::new("story");
    let mut s = ready(&t.0);
    s.command(Command::Start);
    let mut seen = Vec::new();
    let (mut most_missiles, mut cards_end, mut max_progress) = (0, Cards::Unknown, 0.0f32);
    for _ in 0..1000 {
        let snap = s.snapshot();
        let name = match &snap.phase {
            Phase::CityTrip { step, .. } => format!("{step:?}"),
            p => tag(p),
        };
        seen.push(name);
        most_missiles = most_missiles.max(snap.missiles.len());
        cards_end = snap.cards;
        if let Phase::Flying { progress } = snap.phase {
            max_progress = max_progress.max(progress);
        }
        assert_eq!(snap.main_button(), MainButton::Stop);
        if !s.moving() {
            break;
        }
        s.advance(0.1);
    }
    seen.dedup();
    assert_eq!(
        seen,
        [
            "WaitingForGame",
            "Flying",
            "Arrived",
            "Respawning",
            "Flying",
            "Arrived",
            "AcceptingPanel",
            "UsingCard",
            "Walking",
            "OpeningMap",
            "GoingBack",
            "Flying",
            "Arrived"
        ]
    );
    assert_eq!(most_missiles, 3);
    assert_eq!(cards_end, Cards::Left(4));
    assert!(max_progress > 0.9);
    let snap = s.snapshot();
    assert_eq!((snap.returns_used, snap.training), (1, true));
    assert!(!s.moving(), "the story rests at the end");
    assert!(snap.log.len() >= 12 && snap.log.windows(2).all(|w| w[0].at_secs <= w[1].at_secs));
    assert!(snap.report.iter().any(|l| l.starts_with("Chuyến bay cuối")));
    s.command(Command::Stop);
    let snap = s.snapshot();
    assert_eq!((snap.phase, snap.training), (Phase::Idle, false));
}

#[test]
fn the_story_stops_at_the_return_limit_and_with_no_cards() {
    let t = Temp::new("limits");
    let mut s = ready(&t.0);
    s.command(Command::SetReturnLimit(1));
    s.command(Command::Start);
    for _ in 0..400 {
        s.advance(0.1);
    }
    assert!(
        !matches!(s.snapshot().phase, Phase::Stopped { .. }),
        "one death is within a limit of one"
    );
    // a second death with the limit used up ends the run
    s.scene(Scene::MissileOne, false);
    s.s.returns_used = 1;
    s.s.training = true;
    s.advance(10.0);
    assert_eq!(
        s.snapshot().phase,
        Phase::Stopped {
            error: text::LIMIT_REACHED.into()
        }
    );
    assert_eq!(s.snapshot().main_button(), MainButton::Start);
    // no cards in the bag: the city trip stops at the card
    s.command(Command::Start);
    s.s.cards = Cards::Left(0);
    for _ in 0..400 {
        s.advance(0.1);
    }
    assert_eq!(
        s.snapshot().phase,
        Phase::Stopped {
            error: text::NO_CARDS.into()
        }
    );
    s.scene(Scene::NoCards, true);
    assert_eq!(last_log(&mut s), text::NO_CARDS);
}

#[test]
fn start_needs_an_id_and_a_route() {
    let t = Temp::new("start-needs");
    let mut s = sim(&t.0);
    s.scene(Scene::NoId, true); // the first-time state
    s.command(Command::Start);
    assert_eq!(s.snapshot().phase, Phase::Idle);
    assert_eq!(last_log(&mut s), text::NEED_ID);
    s.command(Command::SetCharacterId(5));
    s.command(Command::ChooseRoute(None));
    s.command(Command::Start);
    assert_eq!(last_log(&mut s), text::NEED_ROUTE);
    assert!(!s.moving());
}

// Commands ---------------------------------------------------------------------------------------

#[test]
fn seeds_once_and_not_again_after_delete() {
    let t = Temp::new("seed");
    let mut s = sim(&t.0);
    let snap = s.snapshot();
    assert_eq!(snap.routes.len(), 3);
    assert!(snap.routes.iter().all(|r| r.points.len() > 20 && r.metres > 1000.0));
    assert_eq!(snap.settings.route.as_deref(), Some(snap.routes[0].id.as_str()));
    assert_eq!(
        snap.trips.iter().map(|t| (t.city, t.count)).collect::<Vec<_>>(),
        [(1051, 1), (1052, 0)]
    );
    for r in snap.routes.iter() {
        s.command(Command::DeleteRoute { id: r.id.clone() });
    }
    s.command(Command::ForgetTrip { city: 1051 });
    let snap = s.snapshot();
    assert!(snap.routes.is_empty() && snap.settings.route.is_none());
    assert!(snap.trips.iter().all(|t| t.count == 0));
    drop(s);
    let snap = sim(&t.0).snapshot();
    assert!(snap.routes.is_empty(), "no seeding again");
    assert_eq!(RouteStore(t.0.clone()).load().0.len(), 0);
    assert_eq!(TripStore(t.0.clone()).load().0.len(), 0);
}

#[test]
fn does_not_seed_a_folder_that_has_its_own_files() {
    let t = Temp::new("own");
    let store = RouteStore(t.0.clone());
    store
        .save(&mut Route::new("Của tôi", 9, vec![[0.0; 3], [10.0, 0.0, 0.0]]).unwrap())
        .unwrap();
    let snap = sim(&t.0).snapshot();
    assert_eq!(
        snap.routes.iter().map(|r| r.name.as_str()).collect::<Vec<_>>(),
        ["Của tôi"]
    );
}

#[test]
fn routes_record_save_rename_choose_delete_and_survive_a_restart() {
    let t = Temp::new("routes");
    let mut s = ready(&t.0);
    s.command(Command::StartRecordingRoute);
    assert!(matches!(s.snapshot().phase, Phase::RecordingRoute { points: 1, .. }));
    let mut seen = Vec::new();
    for _ in 0..30 {
        s.advance(0.5);
        if let Phase::RecordingRoute { points, .. } = s.snapshot().phase {
            seen.push(points);
        }
    }
    assert!(seen.windows(2).all(|w| w[0] < w[1]), "points grow: {seen:?}");
    s.command(Command::FinishRecordingRoute { name: "  ".into() });
    assert!(
        matches!(s.snapshot().phase, Phase::RecordingRoute { .. }),
        "bad name keeps the recording"
    );
    s.command(Command::FinishRecordingRoute {
        name: "Bãi tập mới".into(),
    });
    let snap = s.snapshot();
    assert_eq!(snap.phase, Phase::Idle);
    assert_eq!(snap.routes.len(), 4);
    let new = snap.routes.iter().find(|r| r.name == "Bãi tập mới").unwrap().clone();
    assert_eq!(snap.settings.route.as_ref(), Some(&new.id), "the new route is chosen");
    s.command(Command::RenameRoute {
        id: new.id.clone(),
        name: "Đường của tôi".into(),
    });
    s.command(Command::ChooseRoute(Some(snap.routes[0].id.clone())));
    let first = snap.routes[0].id.clone();
    let doomed = snap.routes[1].id.clone();
    s.command(Command::DeleteRoute { id: doomed.clone() });
    drop(s);
    let mut s = sim(&t.0);
    let snap = s.snapshot();
    assert_eq!(snap.settings.id, 1234567);
    assert_eq!(snap.routes.len(), 3);
    assert!(snap.routes.iter().any(|r| r.id == new.id && r.name == "Đường của tôi"));
    assert!(snap.routes.iter().all(|r| r.id != doomed));
    assert_eq!(snap.settings.route, Some(first));
    // a bad id is refused with a line, and the real route files are untouched
    s.command(Command::DeleteRoute {
        id: "../settings.json".into(),
    });
    s.command(Command::RenameRoute {
        id: "nope".into(),
        name: "x".into(),
    });
    s.command(Command::ChooseRoute(Some("nope".into())));
    assert_eq!(s.snapshot().routes.len(), 3);
    assert!(t.0.join("settings.json").exists());
}

#[test]
fn route_with_spaces_and_unicode_in_its_file_name_can_be_renamed_and_deleted() {
    let t = Temp::new("spaces");
    std::fs::create_dir_all(&t.0).unwrap();
    std::fs::write(
        t.0.join("route-my flight bãi.json"),
        r#"{"name": "Cũ", "map": 5, "points": [[0,0,0],[100,0,0]]}"#,
    )
    .unwrap();
    let mut s = sim(&t.0);
    assert_eq!(s.snapshot().routes.len(), 1);
    s.command(Command::RenameRoute {
        id: "route-my flight bãi.json".into(),
        name: "Mới".into(),
    });
    assert_eq!(s.snapshot().routes[0].name, "Mới");
    s.command(Command::DeleteRoute {
        id: "route-my flight bãi.json".into(),
    });
    assert!(s.snapshot().routes.is_empty());
}

#[test]
fn recording_a_trip_saves_one_and_giving_up_saves_none() {
    let t = Temp::new("trips");
    let mut s = ready(&t.0);
    s.command(Command::StartRecordingTrip);
    assert_eq!(s.snapshot().phase, Phase::RecordingTrip);
    s.command(Command::CancelRecordingTrip);
    assert_eq!(s.snapshot().phase, Phase::Idle);
    assert_eq!(TripStore(t.0.clone()).load().0.len(), 1, "only the seeded one");
    s.command(Command::StartRecordingTrip);
    for _ in 0..80 {
        s.advance(0.1);
    }
    let snap = s.snapshot();
    assert_eq!(snap.phase, Phase::Idle);
    assert_eq!(
        snap.trips.iter().map(|t| t.count).collect::<Vec<_>>(),
        [1, 1],
        "the other city got it"
    );
    drop(s);
    assert_eq!(TripStore(t.0.clone()).load().0.len(), 2);
    let mut s = sim(&t.0);
    s.command(Command::ForgetTrip { city: 1052 });
    s.command(Command::ForgetTrip { city: 1052 });
    assert_eq!(last_log(&mut s), text::NO_TRIPS_OF_CITY);
    assert_eq!(TripStore(t.0.clone()).load().0.len(), 1);
}

#[test]
fn settings_and_camera_commands_have_their_effect_and_persist() {
    let t = Temp::new("settings");
    let mut s = sim(&t.0);
    s.command(Command::SetCharacterId(42));
    s.command(Command::SetReturnLimit(7));
    s.command(Command::SetUseCards(false));
    s.command(Command::SetOverlay(Overlay::BottomLeft));
    s.command(Command::SetCamera {
        value: CameraValue::Distance,
        number: 4700.0,
    });
    s.command(Command::SetCameraOn {
        value: CameraValue::Distance,
        on: true,
    });
    s.command(Command::SetCamera {
        value: CameraValue::Fov,
        number: 70.0,
    });
    let snap = s.snapshot();
    assert_eq!(snap.camera_note, "Đang giữ góc nhìn: khoảng cách 4700 m");
    assert!(
        snap.settings.camera.fov.number == 70.0 && !snap.settings.camera.fov.on,
        "number does not switch it on"
    );
    drop(s);
    let mut s = sim(&t.0);
    let snap = s.snapshot();
    assert_eq!(
        (snap.settings.id, snap.settings.returns, snap.settings.use_cards),
        (42, 7, false)
    );
    assert_eq!(snap.settings.overlay, Overlay::BottomLeft);
    assert_eq!(
        snap.settings.camera.distance,
        Held {
            number: 4700.0,
            on: true
        }
    );
    assert_eq!(snap.link, Link::Connected);
    s.command(Command::CameraNormal);
    let snap = s.snapshot();
    assert!(!snap.settings.camera.distance.on && snap.camera_note.is_empty());
    assert!(Settings::load(&t.0).camera.distance.number == 4700.0);
}

#[test]
fn bad_input_is_refused_with_a_line() {
    let t = Temp::new("bad");
    let mut s = ready(&t.0);
    let before = s.snapshot().settings;
    for (command, line) in [
        (Command::SetCharacterId(0), text::BAD_ID),
        (Command::SetCharacterId(1 << 40), text::BAD_ID),
        (Command::SetReturnLimit(0), text::BAD_LIMIT),
        (Command::SetReturnLimit(100), text::BAD_LIMIT),
        (
            Command::SetCamera {
                value: CameraValue::Fov,
                number: f64::NAN,
            },
            text::BAD_NUMBER,
        ),
        (
            Command::SetCamera {
                value: CameraValue::Fov,
                number: 5000.0,
            },
            text::BAD_NUMBER,
        ),
        (
            Command::SetCamera {
                value: CameraValue::Distance,
                number: 1.0,
            },
            text::BAD_NUMBER,
        ),
        (
            Command::SetCamera {
                value: CameraValue::Angle,
                number: 90.0,
            },
            text::BAD_NUMBER,
        ),
        (Command::FinishRecordingRoute { name: "x".into() }, text::NOT_RECORDING),
        (Command::CancelRecordingTrip, text::NOT_RECORDING),
    ] {
        s.command(command.clone());
        assert_eq!(last_log(&mut s), line, "{command:?}");
    }
    assert_eq!(s.snapshot().settings, before);
    s.command(Command::StartRecordingRoute);
    s.command(Command::FinishRecordingRoute { name: "a\nb".into() }); // no points yet: too short or bad name
    assert!(matches!(s.snapshot().phase, Phase::RecordingRoute { .. }));
}

#[test]
fn what_the_python_window_locks_is_refused_while_running() {
    let t = Temp::new("locked");
    let mut s = ready(&t.0);
    s.command(Command::Start);
    s.advance(2.0);
    let before = s.snapshot();
    let id = before.routes[1].id.clone();
    for command in [
        Command::ChooseRoute(Some(id.clone())),
        Command::RenameRoute {
            id: id.clone(),
            name: "x".into(),
        },
        Command::DeleteRoute { id },
        Command::ForgetTrip { city: 1051 },
        Command::SetCharacterId(99),
        Command::SetReturnLimit(9),
        Command::SetUseCards(false),
        Command::StartRecordingRoute,
        Command::StartRecordingTrip,
    ] {
        s.command(command.clone());
        assert_eq!(last_log(&mut s), text::BUSY, "{command:?}");
    }
    let after = s.snapshot();
    assert_eq!(
        (&after.routes, &after.trips, &after.settings),
        (&before.routes, &before.trips, &before.settings)
    );
    // the camera and the overlay are free while running, as in Python
    s.command(Command::SetOverlay(Overlay::Off));
    assert_eq!(s.snapshot().settings.overlay, Overlay::Off);
    // and so are they while recording: saving is the way out
    s.command(Command::Stop);
    s.command(Command::StartRecordingRoute);
    s.command(Command::Start);
    assert_eq!(last_log(&mut s), text::BUSY);
    s.command(Command::Stop);
    assert!(
        matches!(s.snapshot().phase, Phase::RecordingRoute { .. }),
        "Stop does not end a recording"
    );
}

#[test]
fn a_different_id_after_a_scene_connects_again() {
    let t = Temp::new("scene-id");
    let mut s = sim(&t.0);
    s.scene(Scene::NoGame, true);
    s.command(Command::Start);
    assert_eq!(last_log(&mut s), text::NEED_GAME);
    s.command(Command::SetCharacterId(77));
    assert_eq!(s.snapshot().link, Link::Connected);
}

// The thread -------------------------------------------------------------------------------------

fn engine(folder: &Path, speed: f64) -> (SimEngine, mpsc::Receiver<Snapshot>) {
    let (tx, rx) = mpsc::channel();
    (
        SimEngine::start_at_speed(folder.to_path_buf(), Box::new(move |s| tx.send(s).unwrap()), speed),
        rx,
    )
}

#[test]
fn idle_engine_sends_nothing_and_does_not_wake() {
    let t = Temp::new("idle");
    let (engine, rx) = engine(&t.0, 1.0);
    assert!(rx.recv().is_ok(), "the first snapshot comes at once");
    engine.send(Command::SetCharacterId(5));
    assert!(rx.recv().is_ok());
    engine.scene(Scene::Arrived, true); // a held scene does not move either
    assert_eq!(tag(&rx.recv().unwrap().phase), "Arrived");
    std::thread::sleep(Duration::from_millis(250)); // lets the last throttled flush happen
    while rx.try_recv().is_ok() {}
    let wakes = engine.wakes();
    std::thread::sleep(Duration::from_millis(600));
    assert_eq!(engine.wakes(), wakes, "no wake while idle");
    assert!(rx.try_recv().is_err(), "no snapshot while idle");
    let started = Instant::now();
    drop(engine);
    assert!(
        started.elapsed() < Duration::from_millis(200),
        "drop ends the thread promptly"
    );
    assert!(rx.try_recv().is_err());
}

#[test]
fn moving_engine_sends_at_most_ten_a_second_and_drops_promptly() {
    let t = Temp::new("moving");
    let (engine, rx) = engine(&t.0, 25.0);
    engine.send(Command::SetCharacterId(5));
    engine.send(Command::Start);
    let begun = Instant::now();
    let (mut phases, mut times, mut last) = (Vec::new(), Vec::new(), None);
    while let Ok(snap) = rx.recv_timeout(Duration::from_secs(2)) {
        times.push(begun.elapsed());
        phases.push(tag(&snap.phase));
        last = Some(snap);
    }
    // The story is over when snapshots stop; it was seen from the start to the end, in its order.
    phases.dedup();
    let order = [
        "Idle",
        "WaitingForGame",
        "Flying",
        "Arrived",
        "Respawning",
        "Flying",
        "Arrived",
        "CityTrip",
        "Flying",
        "Arrived",
    ];
    let mut from = 0;
    for p in &phases {
        from += order[from..]
            .iter()
            .position(|o| o == p)
            .unwrap_or_else(|| panic!("{p} out of order in {phases:?}"));
    }
    assert_eq!(phases.first().map(String::as_str), Some("Idle"));
    let last = last.unwrap();
    assert_eq!(
        (tag(&last.phase), last.cards, last.returns_used),
        ("Arrived".to_string(), Cards::Left(4), 1)
    );
    assert!(phases.len() >= 5, "{phases:?}");
    for w in times.windows(2).skip(2) {
        assert!(w[1] - w[0] >= Duration::from_millis(90), "{:?}", w[1] - w[0]);
    }
    let wakes = engine.wakes();
    std::thread::sleep(Duration::from_millis(300));
    assert_eq!(engine.wakes(), wakes, "no wake once the story rests");
    let started = Instant::now();
    drop(engine);
    assert!(started.elapsed() < Duration::from_millis(300));
}

#[test]
fn changes_survive_dropping_the_engine() {
    let t = Temp::new("restart");
    let (engine, rx) = engine(&t.0, 1.0);
    engine.send(Command::SetCharacterId(9));
    engine.send(Command::SetReturnLimit(4));
    drop(engine);
    drop(rx);
    let (_engine, rx) = self::engine(&t.0, 1.0);
    let snap = rx.recv().unwrap();
    assert_eq!((snap.settings.id, snap.settings.returns), (9, 4));
}

#[test]
fn a_fresh_folder_is_connected_and_keeps_an_id_that_is_there() {
    let t = Temp::new("fresh-id");
    let mut s = sim(&t.0);
    let snap = s.snapshot();
    assert_eq!((snap.link, snap.settings.id), (Link::Connected, seed::CHARACTER_ID));
    s.command(Command::Start);
    assert!(s.moving());
    drop(s);
    assert_eq!(Settings::load(&t.0).id, seed::CHARACTER_ID, "saved");
    let u = Temp::new("own-id");
    std::fs::create_dir_all(&u.0).unwrap();
    std::fs::write(u.0.join("settings.json"), r#"{"id": 777}"#).unwrap();
    assert_eq!(sim(&u.0).snapshot().settings.id, 777);
}

#[test]
fn a_refused_command_changes_nothing_but_the_log() {
    let t = Temp::new("refused");
    let mut s = sim(&t.0);
    let id = s.snapshot().routes[0].id.clone();
    let bad = |c: Command| c;
    let always = [
        Command::SetCharacterId(0),
        Command::SetCharacterId(1 << 40),
        Command::SetReturnLimit(0),
        Command::SetReturnLimit(100),
        Command::SetCamera {
            value: CameraValue::Fov,
            number: f64::NAN,
        },
        Command::SetCamera {
            value: CameraValue::Angle,
            number: 90.0,
        },
        Command::ChooseRoute(Some("nope".into())),
        Command::RenameRoute {
            id: "nope".into(),
            name: "x".into(),
        },
        Command::RenameRoute {
            id: id.clone(),
            name: " ".into(),
        },
        Command::DeleteRoute {
            id: "../settings.json".into(),
        },
        Command::FinishRecordingRoute { name: "x".into() },
        Command::CancelRecordingTrip,
        Command::ForgetTrip { city: 1052 },
    ];
    // while something runs, the locked ones are refused too
    let locked = [
        Command::ChooseRoute(Some(id.clone())),
        Command::RenameRoute {
            id: id.clone(),
            name: "x".into(),
        },
        Command::DeleteRoute { id: id.clone() },
        Command::ForgetTrip { city: 1051 },
        Command::SetCharacterId(99),
        Command::SetReturnLimit(9),
        Command::SetUseCards(false),
        Command::StartRecordingRoute,
        Command::StartRecordingTrip,
        Command::Start,
    ];
    for scene in Scene::ALL {
        for (n, command) in always.iter().chain(&locked).enumerate() {
            s.scene(scene, true);
            let running = s.snapshot().main_button() != MainButton::Start;
            if n >= always.len() && !running {
                continue; // allowed here, so not a refusal
            }
            let saves = scene == Scene::RecordingRoute && matches!(command, Command::FinishRecordingRoute { .. });
            let gives_up = scene == Scene::RecordingTrip && matches!(command, Command::CancelRecordingTrip);
            if saves || gives_up {
                continue; // these are not refusals there
            }
            if matches!(command, Command::Start) && running {
                continue; // a Start while running is ignored without a line
            }
            let before = s.snapshot();
            s.command(bad(command.clone()));
            let mut after = s.snapshot();
            after.log = before.log.clone();
            assert_eq!(after, before, "{} / {command:?}", scene.name());
        }
    }
}
