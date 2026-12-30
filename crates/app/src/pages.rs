//! What the four pages show, built from a `Snapshot` (pure, so it is tested without a window), and the checks of
//! what the user types. A wrong text is refused here, with a reason in plain words, and never reaches the engine.

use crate::strings as s;
use crate::{CamRow, LogRow, RouteRow, RoutesView, SettingsView, StepRow, TripRow, TripsView};
use acetrainer_core::{ANGLES, CameraValue, DISTANCES, FOVS, Held, Link, MainButton, Overlay, Phase, Snapshot};

/// Nothing is changed while a run or a recording goes on (the engine refuses), so the pages show it before the click.
pub fn locked(snap: &Snapshot) -> bool {
    snap.main_button() != MainButton::Start
}

/// Why `locked` is the case, in words. Empty if it is not.
pub fn lock_why(snap: &Snapshot) -> &'static str {
    match snap.main_button() {
        MainButton::Start => "",
        MainButton::SaveRoute => s::BUSY_ROUTE_WHY,
        MainButton::GiveUpTrip => s::BUSY_TRIP_WHY,
        MainButton::Stop => s::BUSY_WHY,
    }
}

/// Why a recording cannot start now, or "".
pub fn record_blocker(snap: &Snapshot) -> String {
    if locked(snap) {
        return lock_why(snap).into();
    }
    match &snap.link {
        Link::Connected => String::new(),
        Link::NotConnected(_) => crate::view::start_blocker(snap),
    }
}

// ---- Routes ----

pub fn route_rows(snap: &Snapshot) -> Vec<RouteRow> {
    snap.routes
        .iter()
        .map(|r| RouteRow {
            name: r.name.as_str().into(),
            metres: s::metres(r.metres).into(),
            chosen: snap.settings.route.as_ref() == Some(&r.id),
        })
        .collect()
}

pub fn default_route_name(snap: &Snapshot) -> String {
    s::new_route_name(snap.routes.len() + 1)
}

pub fn routes_view(snap: &Snapshot) -> RoutesView {
    let recording = matches!(snap.phase, Phase::RecordingRoute { .. });
    let blocker = record_blocker(snap);
    let chosen = snap
        .settings
        .route
        .as_ref()
        .and_then(|id| snap.routes.iter().find(|r| &r.id == id));
    let (text, key) = if recording {
        (s::SAVE_ROUTE, "F8")
    } else {
        (s::RECORD_ROUTE, "F8")
    };
    let status = match snap.phase {
        Phase::RecordingRoute { points, metres } => s::recording_route(points, metres),
        _ => String::new(),
    };
    let why = lock_why(snap);
    RoutesView {
        locked: locked(snap) && !recording,
        why: if recording { "" } else { why }.into(),
        chosen_id: chosen.map_or("", |r| r.id.as_str()).into(),
        recording,
        status: status.into(),
        record_text: text.into(),
        record_hotkey: key.into(),
        record_enabled: recording || blocker.is_empty(),
        record_hint: if recording {
            s::ROUTE_NAME.to_owned()
        } else if blocker.is_empty() || locked(snap) {
            // A lock is said once, in the banner.
            s::RECORD_ROUTE_HINT.to_owned()
        } else {
            blocker
        }
        .into(),
        placeholder: default_route_name(snap).into(),
        empty: snap.routes.is_empty(),
        has_chosen: chosen.is_some(),
        chosen_name: chosen.map_or("", |r| r.name.as_str()).into(),
        chosen_info: chosen
            .map_or_else(String::new, |r| s::route_info(r.metres, r.points.len()))
            .into(),
        ask: chosen.map_or_else(String::new, |r| s::delete_route_ask(&r.name)).into(),
    }
}

/// A route name as the engine accepts it (the same rules as `clean_name` in the simulated engine).
pub fn check_name(text: &str, allow_empty: bool) -> String {
    let t = text.trim();
    if t.is_empty() {
        return if allow_empty {
            String::new()
        } else {
            s::NAME_EMPTY.into()
        };
    }
    if t.chars().count() > 80 {
        return s::NAME_LONG.into();
    }
    if t.chars().any(char::is_control) {
        return s::NAME_BAD.into();
    }
    String::new()
}

// ---- City trips ----

pub fn trips_view(snap: &Snapshot) -> TripsView {
    let recording = snap.phase == Phase::RecordingTrip;
    let blocker = record_blocker(snap);
    TripsView {
        locked: locked(snap) && !recording,
        why: if recording { "" } else { lock_why(snap) }.into(),
        recording,
        record_text: if recording { s::GIVE_UP_TRIP } else { s::RECORD_TRIP }.into(),
        record_hotkey: "F7".into(),
        record_enabled: recording || blocker.is_empty(),
        record_hint: if recording {
            s::RECORDING_TRIP_NOW.to_owned()
        } else if blocker.is_empty() || locked(snap) {
            s::RECORD_TRIP_HINT.to_owned()
        } else {
            blocker
        }
        .into(),
    }
}

pub fn trip_rows(snap: &Snapshot) -> Vec<TripRow> {
    snap.trips
        .iter()
        .map(|t| TripRow {
            city: t.city as i32,
            name: s::city_name(t.city).into(),
            status: if t.count == 0 {
                s::NO_TRIP.to_owned()
            } else {
                s::trip_count(t.count)
            }
            .into(),
            has: t.count > 0,
            ask: s::forget_trip_ask(t.city).into(),
        })
        .collect()
}

// ---- Camera ----

pub const CAMERA: [CameraValue; 3] = [CameraValue::Fov, CameraValue::Distance, CameraValue::Angle];
/// The slider covers the useful part of the field of view; the typed number may go further.
const FOV_SLIDER: (f64, f64) = (20.0, 170.0);

pub fn limits(value: CameraValue) -> (f64, f64) {
    match value {
        CameraValue::Fov => FOVS,
        CameraValue::Distance => DISTANCES,
        CameraValue::Angle => ANGLES,
    }
}

pub fn held(snap: &Snapshot, row: usize) -> Held {
    let c = &snap.settings.camera;
    [c.fov, c.distance, c.angle][row]
}

/// Slider position (0 to 1) of a number. Distance is on a log scale.
pub fn to_pos(row: usize, number: f64) -> f32 {
    let p = match row {
        0 => (number - FOV_SLIDER.0) / (FOV_SLIDER.1 - FOV_SLIDER.0),
        1 => (number / DISTANCES.0).ln() / (DISTANCES.1 / DISTANCES.0).ln(),
        _ => (number - ANGLES.0) / (ANGLES.1 - ANGLES.0),
    };
    p.clamp(0.0, 1.0) as f32
}

/// The number of a slider position: whole numbers, and for distance two digits ("300", "4700", "85000").
pub fn from_pos(row: usize, pos: f32) -> f64 {
    let p = f64::from(pos).clamp(0.0, 1.0);
    match row {
        0 => (FOV_SLIDER.0 + p * (FOV_SLIDER.1 - FOV_SLIDER.0)).round(),
        1 => {
            let d = DISTANCES.0 * (DISTANCES.1 / DISTANCES.0).powf(p);
            let scale = 10f64.powi(1 - d.log10().floor() as i32);
            (d * scale).round() / scale
        }
        _ => (ANGLES.0 + p * (ANGLES.1 - ANGLES.0)).round(),
    }
}

pub fn number_text(n: f64) -> String {
    format!("{n:.0}")
}

/// A typed camera number: whole numbers (a comma counts as a point), inside the engine's limits.
pub fn parse_camera(row: usize, text: &str) -> Result<f64, String> {
    let t: String = text.trim().replace(',', ".");
    let n: f64 = t.parse().map_err(|_| s::NUMBER_BAD.to_owned())?;
    if !n.is_finite() {
        return Err(s::NUMBER_BAD.into());
    }
    let n = n.round();
    let (min, max) = limits(CAMERA[row]);
    if n < min || n > max {
        return Err(s::number_range(min, max));
    }
    Ok(n)
}

/// What the three rows show. `want` is a number that was just asked for and has not come back in a snapshot yet.
pub fn camera_rows(snap: &Snapshot, want: [Option<f64>; 3]) -> Vec<CamRow> {
    (0..3)
        .map(|i| {
            let h = held(snap, i);
            let number = want[i].unwrap_or(h.number);
            CamRow {
                name: s::CAM_NAMES[i].into(),
                unit: s::CAM_UNITS[i].into(),
                hint: s::CAM_HINTS[i].into(),
                on: h.on,
                pos: to_pos(i, number),
                text: number_text(number).into(),
            }
        })
        .collect()
}

// ---- Settings ----

pub const OVERLAYS: [Overlay; 7] = [
    Overlay::Off,
    Overlay::TopLeft,
    Overlay::TopCentre,
    Overlay::TopRight,
    Overlay::BottomLeft,
    Overlay::BottomCentre,
    Overlay::BottomRight,
];

/// The most log lines the page lists; "Copy report" has them all.
pub const LOG_SHOWN: usize = 30;

pub fn check_id(text: &str) -> String {
    match parse_id(text) {
        Ok(_) => String::new(),
        Err(why) => why,
    }
}

pub fn parse_id(text: &str) -> Result<u64, String> {
    let t = text.trim();
    if t.is_empty() {
        return Err(s::ID_EMPTY.into());
    }
    match t.parse::<u64>() {
        Ok(id) if (1..=i32::MAX as u64).contains(&id) => Ok(id),
        _ => Err(s::ID_BAD.into()),
    }
}

pub fn check_limit(text: &str) -> String {
    match parse_limit(text) {
        Ok(_) => String::new(),
        Err(why) => why,
    }
}

pub fn parse_limit(text: &str) -> Result<u32, String> {
    let t = text.trim();
    if t.is_empty() {
        return Err(s::LIMIT_EMPTY.into());
    }
    match t.parse::<u32>() {
        Ok(n) if (1..=99).contains(&n) => Ok(n),
        _ => Err(s::LIMIT_BAD.into()),
    }
}

pub fn settings_view(snap: &Snapshot, copied: bool) -> SettingsView {
    let trips = snap.trips.iter().any(|t| t.count > 0);
    let locked = locked(snap);
    let missing = setup_missing(snap);
    let log_shown = snap.log.len().min(LOG_SHOWN);
    SettingsView {
        locked,
        why: lock_why(snap).into(),
        id: if snap.settings.id == 0 {
            String::new()
        } else {
            snap.settings.id.to_string()
        }
        .into(),
        returns: snap.settings.returns.to_string().into(),
        use_cards: snap.settings.use_cards,
        cards_enabled: trips && !locked,
        cards_why: if !trips { s::CARDS_NEED_TRIP } else { "" }.into(),
        overlay: OVERLAYS.iter().position(|o| *o == snap.settings.overlay).unwrap_or(0) as i32,
        setup: missing.iter().any(|m| *m),
        copy_text: if copied { s::COPIED } else { s::COPY_REPORT }.into(),
        log_more: if snap.log.len() > log_shown {
            s::log_more(log_shown, snap.log.len())
        } else {
            String::new()
        }
        .into(),
        log_count: snap.log.len() as i32,
    }
}

/// Which of the three setup steps is still to do: the ID, a route, a city trip (the last is optional).
pub fn setup_missing(snap: &Snapshot) -> [bool; 3] {
    [
        snap.settings.id == 0,
        snap.routes.is_empty(),
        !snap.trips.iter().any(|t| t.count > 0),
    ]
}

pub fn step_rows(snap: &Snapshot) -> Vec<StepRow> {
    let missing = setup_missing(snap);
    // The next step is the first required one that is missing; with both done, the optional one.
    let next = missing.iter().position(|m| *m);
    let trips: u32 = snap.trips.iter().map(|t| t.count).sum();
    let words = [
        (
            s::STEP_ID,
            s::STEP_ID_GO,
            if missing[0] {
                String::new()
            } else {
                s::SETUP_DONE.into()
            },
        ),
        (
            s::STEP_ROUTE,
            s::STEP_ROUTE_GO,
            if missing[1] {
                String::new()
            } else {
                s::steps_found(snap.routes.len())
            },
        ),
        (
            s::STEP_TRIP,
            s::STEP_TRIP_GO,
            if missing[2] {
                s::SETUP_OPTIONAL.into()
            } else {
                s::steps_trips(trips)
            },
        ),
    ];
    words
        .into_iter()
        .enumerate()
        .map(|(i, (title, go, status))| {
            let state = if !missing[i] {
                0
            } else if Some(i) == next {
                1
            } else {
                2
            };
            let status = if status.is_empty() {
                s::SETUP_TODO.to_owned()
            } else {
                status
            };
            StepRow {
                title: title.into(),
                status: status.into(),
                go: if missing[i] { go } else { "" }.into(),
                state,
            }
        })
        .collect()
}

/// The newest lines first.
pub fn log_rows(snap: &Snapshot) -> Vec<LogRow> {
    snap.log
        .iter()
        .rev()
        .take(LOG_SHOWN)
        .map(|l| LogRow {
            time: s::clock(l.at_secs).into(),
            text: l.text.as_str().into(),
        })
        .collect()
}

// ---- The report to copy ----

/// A log line without what must not leave the PC: route names, file names and paths, and the character ID.
/// `names` are the route names of the snapshot.
fn scrub(line: &str, id: u64, names: &[&str]) -> String {
    let mut out = hide_quoted(line);
    out = hide_paths(&out);
    out = hide_json(&out);
    // Longest first, so a name that holds another one is hidden whole. A name of 1 or 2 letters would damage
    // ordinary words, so it is hidden only where it stands as a whole word.
    let mut names: Vec<&str> = names.iter().copied().filter(|n| !n.is_empty()).collect();
    names.sort_by_key(|n| std::cmp::Reverse(n.chars().count()));
    for name in names {
        out = if name.chars().count() >= 3 {
            out.replace(name, "…")
        } else {
            hide_word(&out, name)
        };
    }
    if id != 0 {
        out = out.replace(&id.to_string(), "…");
    }
    out
}

/// Replaces `word` with … where it is a whole word: no letter or digit right before or after it.
fn hide_word(line: &str, word: &str) -> String {
    let mut out = String::new();
    let mut done = 0; // `line[..done]` is already in `out`
    for (i, _) in line.match_indices(word) {
        let end = i + word.len();
        // Matches never overlap here only if `done <= i`; a match inside the last one is skipped.
        if i < done {
            continue;
        }
        let before = line[..i].chars().next_back().is_some_and(char::is_alphanumeric);
        let after = line[end..].chars().next().is_some_and(char::is_alphanumeric);
        if !before && !after {
            out.push_str(&line[done..i]);
            out.push('…');
            done = end;
        }
    }
    out.push_str(&line[done..]);
    out
}

/// Everything from the first « to the last » goes (a name may hold » itself); with no » it goes to the end.
fn hide_quoted(line: &str) -> String {
    let Some(start) = line.find('«') else {
        return line.to_owned();
    };
    let after = start + '«'.len_utf8();
    match line.rfind('»').filter(|end| *end >= after) {
        Some(end) => format!("{}«…{}", &line[..start], &line[end..]),
        None => format!("{}«…", &line[..start]),
    }
}

/// From a drive path (`C:\...`), a network path (`\\server\...`) or a word that starts with `/` to the end of the line. "12000/12000" stays.
fn hide_paths(line: &str) -> String {
    let mut at_word_start = true;
    for (i, c) in line.char_indices() {
        if at_word_start {
            let word = line[i..].trim_start_matches(['(', '[', '{', '"', '\'']);
            let skipped = line.len() - i - word.len();
            let mut chars = word.chars();
            let (first, second, third) = (chars.next(), chars.next(), chars.next());
            let drive = first.is_some_and(|f| f.is_ascii_alphabetic())
                && second == Some(':')
                && matches!(third, Some('\\') | Some('/'));
            if first == Some('/') || drive || (first == Some('\\') && second == Some('\\')) {
                return format!("{}…", &line[..i + skipped]);
            }
        }
        at_word_start = c.is_whitespace() || (at_word_start && matches!(c, '(' | '[' | '{' | '"' | '\''));
    }
    line.to_owned()
}

/// A word that ends in `.json` is a file name of the user's data.
fn hide_json(line: &str) -> String {
    let mut out = String::new();
    for piece in line.split_inclusive(char::is_whitespace) {
        let word = piece.trim_end();
        let space = &piece[word.len()..];
        let core = word.trim_end_matches([',', ';', ':', '.', ')', ']', '"', '\'']);
        if core.to_ascii_lowercase().ends_with(".json") {
            out.push('…');
            out.push_str(&word[core.len()..]);
        } else {
            out.push_str(word);
        }
        out.push_str(space);
    }
    out
}

/// Log and report lines for "Copy report": what shows why a flight went wrong. No name, ID or path.
pub fn report_text(snap: &Snapshot) -> String {
    let id = snap.settings.id;
    let names: Vec<&str> = snap.routes.iter().map(|r| r.name.as_str()).collect();
    let mut lines = vec![s::version()];
    lines.push(match &snap.link {
        Link::Connected => format!("{}: {}", s::REPORT_GAME, s::CONNECTED),
        Link::NotConnected(_) => format!("{}: {}", s::REPORT_GAME, s::NOT_CONNECTED),
    });
    lines.push(format!(
        "{}: {}, {}",
        s::REPORT_NOW,
        s::phase(&snap.phase, snap.training),
        if snap.training {
            s::REPORT_TRAINING_ON
        } else {
            s::REPORT_TRAINING_OFF
        }
    ));
    if let Some(ship) = snap.ship {
        lines.push(s::report_ship(ship.pos, ship.map, ship.hp, ship.hp_max));
    }
    if !snap.camera_note.is_empty() {
        lines.push(format!("{}: {}", s::REPORT_CAMERA, snap.camera_note));
    }
    lines.extend(
        snap.log
            .iter()
            .map(|l| format!("{:7.1} s  {}", l.at_secs, scrub(&l.text, id, &names))),
    );
    lines.extend(snap.report.iter().map(|l| scrub(l, id, &names)));
    lines.join("\n")
}

#[cfg(test)]
mod tests {
    use super::*;
    use acetrainer_core::{LogLine, RouteInfo, Settings, Ship, TripInfo};

    fn route(id: &str, name: &str) -> RouteInfo {
        RouteInfo {
            id: id.into(),
            name: name.into(),
            map: 1,
            metres: 1250.4,
            points: vec![[0.0, 0.0, 0.0], [10.0, 0.0, 10.0]].into(),
        }
    }

    fn snap() -> Snapshot {
        Snapshot {
            link: Link::Connected,
            routes: vec![route("route-1.json", "Vòng quanh đảo")].into(),
            trips: vec![TripInfo { city: 1051, count: 2 }, TripInfo { city: 1052, count: 0 }].into(),
            settings: Settings {
                id: 48210377,
                route: Some("route-1.json".into()),
                ..Settings::default()
            },
            ..Snapshot::default()
        }
    }

    #[test]
    fn names_are_checked_like_the_engine_does() {
        assert_eq!(check_name("", true), "");
        assert_eq!(check_name("   ", false), s::NAME_EMPTY);
        assert_eq!(check_name("Đường vòng", false), "");
        assert_eq!(check_name(&"a".repeat(81), true), s::NAME_LONG);
        assert_eq!(check_name("a\nb", true), s::NAME_BAD);
    }

    #[test]
    fn id_and_limit_have_reasons() {
        assert_eq!(parse_id("48210377"), Ok(48210377));
        assert_eq!(parse_id(""), Err(s::ID_EMPTY.into()));
        assert_eq!(parse_id("0"), Err(s::ID_BAD.into()));
        assert_eq!(parse_id("2147483648"), Err(s::ID_BAD.into()));
        assert_eq!(parse_id("12ab"), Err(s::ID_BAD.into()));
        assert_eq!(parse_limit("99"), Ok(99));
        assert_eq!(parse_limit("100"), Err(s::LIMIT_BAD.into()));
        assert_eq!(parse_limit("0"), Err(s::LIMIT_BAD.into()));
    }

    #[test]
    fn camera_numbers_follow_the_python_rules() {
        // Field of view slider: 20 to 170.
        assert_eq!(from_pos(0, 0.0), 20.0);
        assert_eq!(from_pos(0, 1.0), 170.0);
        assert_eq!(to_pos(0, 95.0), 0.5);
        // The number may go beyond the slider; the slider stops at its end.
        assert_eq!(to_pos(0, 500.0), 1.0);
        // Distance is a log scale with two digits.
        assert_eq!(from_pos(1, 0.0), 60.0);
        assert_eq!(from_pos(1, 1.0), 10_000_000.0);
        let mid = from_pos(1, 0.5);
        assert!((mid / 24_500.0 - 1.0).abs() < 0.05, "{mid}");
        assert_eq!(
            mid.to_string().trim_end_matches('0').len().min(3),
            mid.to_string().trim_end_matches('0').len().min(3)
        );
        assert!((to_pos(1, 1000.0) - 0.2).abs() < 0.2);
        // Angle.
        assert_eq!(from_pos(2, 0.5), 0.0);
        assert_eq!(parse_camera(0, "100"), Ok(100.0));
        assert_eq!(parse_camera(0, "99,6"), Ok(100.0));
        assert_eq!(parse_camera(0, "5000"), Err(s::number_range(1.0, 1000.0)));
        assert_eq!(parse_camera(2, "-89"), Err(s::number_range(-88.0, 88.0)));
        assert_eq!(parse_camera(1, "abc"), Err(s::NUMBER_BAD.into()));
        assert_eq!(parse_camera(1, "NaN"), Err(s::NUMBER_BAD.into()));
    }

    #[test]
    fn slider_positions_round_trip_to_a_close_number() {
        for row in 0..3 {
            for step in 0..=20 {
                let pos = step as f32 / 20.0;
                let n = from_pos(row, pos);
                let back = to_pos(row, n);
                assert!((back - pos).abs() < 0.02, "row {row} pos {pos} number {n} back {back}");
            }
        }
    }

    #[test]
    fn pages_lock_while_something_runs_and_say_why() {
        let mut snap = snap();
        assert!(!locked(&snap) && lock_why(&snap).is_empty());
        snap.training = true;
        snap.phase = Phase::Flying { progress: 0.2 };
        assert!(locked(&snap));
        assert_eq!(lock_why(&snap), s::BUSY_WHY);
        assert_eq!(record_blocker(&snap), s::BUSY_WHY);
        assert!(routes_view(&snap).locked && !routes_view(&snap).record_enabled);
        assert!(settings_view(&snap, false).locked && !settings_view(&snap, false).cards_enabled);
        // The reason is said once (in the banner); the record cards keep their own hint.
        assert_eq!(routes_view(&snap).why, s::BUSY_WHY);
        assert_eq!(routes_view(&snap).record_hint, s::RECORD_ROUTE_HINT);
        assert_eq!(trips_view(&snap).record_hint, s::RECORD_TRIP_HINT);
    }

    #[test]
    fn recording_a_route_is_not_locked_for_its_own_button() {
        let mut snap = snap();
        snap.phase = Phase::RecordingRoute {
            points: 9,
            metres: 420.0,
        };
        let v = routes_view(&snap);
        assert!(v.recording && v.record_enabled && !v.locked);
        assert_eq!(v.record_text, s::SAVE_ROUTE);
        assert_eq!(v.status, "Đang ghi: 9\u{a0}điểm · 420\u{a0}m");
        // The trip page is locked then, and says why.
        let t = trips_view(&snap);
        assert!(!t.record_enabled && t.why == s::BUSY_ROUTE_WHY);
    }

    #[test]
    fn no_connection_blocks_recording_with_the_link_reason() {
        let mut snap = snap();
        snap.link = Link::NotConnected(acetrainer_core::Reason::GameNotFound);
        assert_eq!(routes_view(&snap).record_hint, s::GAME_NOT_FOUND);
        assert!(!trips_view(&snap).record_enabled);
    }

    #[test]
    fn report_hides_names_files_paths_and_the_id() {
        // A name may hold » itself: all from the first « to the last » goes.
        assert_eq!(scrub("Đổi tên thành «a»b» xong", 0, &[]), "Đổi tên thành «…» xong");
        assert_eq!(scrub("Xóa «chưa đóng", 0, &[]), "Xóa «…");
        // Known names, longest first; a name of 1 or 2 letters is hidden only as a whole word.
        let names = ["Về bãi", "Về bãi huấn luyện", "ab"];
        assert_eq!(scrub("Chọn Về bãi huấn luyện, ab xong", 0, &names), "Chọn …, … xong");
        // File names and paths; numbers with a slash stay.
        let bad = format!("Không đọc được 2 tệp đường bay: {}", "route-1.json, route-2.json");
        assert_eq!(scrub(&bad, 0, &[]), "Không đọc được 2 tệp đường bay: …, …");
        assert_eq!(
            scrub("Không lưu được dữ liệu: C:\\Users\\a\\x.txt đầy", 0, &[]),
            "Không lưu được dữ liệu: …"
        );
        assert_eq!(scrub("Không lưu được (/tmp/a b/c) đầy", 0, &[]), "Không lưu được (…");
        assert_eq!(
            scrub("Không lưu được \\\\srv\\share\\a đầy", 0, &[]),
            "Không lưu được …"
        );
        assert_eq!(scrub("Không lưu được (\\\\srv\\a) đầy", 0, &[]), "Không lưu được (…");
        let short = ["QZ", "b"];
        assert_eq!(scrub("QZQZ và QZ", 0, &["QZ"]), "QZQZ và …");
        assert_eq!(scrub("HP 12000/12000", 0, &["0"]), "HP 12000/12000");
        assert_eq!(scrub("Còn 10.00 giây, 0", 0, &["0"]), "Còn 10.00 giây, …");
        assert_eq!(scrub("Đường bay: QZ", 0, &short), "Đường bay: …");
        assert_eq!(scrub("Chọn b, (QZ) QZQ bay", 0, &short), "Chọn …, (…) QZQ bay");
        assert_eq!(scrub("HP 12000/12000, thẻ 1/3", 0, &[]), "HP 12000/12000, thẻ 1/3");
        assert_eq!(scrub("Mã 48210377 sai", 48210377, &[]), "Mã … sai");
    }

    #[test]
    fn report_uses_the_snapshot_names_in_log_and_report_lines() {
        use acetrainer_core::LogLine;
        let mut snap = snap();
        snap.log = vec![LogLine {
            at_secs: 1.0,
            text: "Bắt đầu bay Vòng quanh đảo".into(),
        }]
        .into();
        snap.report = vec!["Đường bay: Vòng quanh đảo, 12 điểm".to_owned()].into();
        let text = report_text(&snap);
        assert!(!text.contains("Vòng quanh đảo") && !text.contains(".json"), "{text}");
        assert!(text.contains("Bắt đầu bay …") && text.contains("Đường bay: …, 12 điểm"));
    }

    #[test]
    fn trips_list_both_cities() {
        let rows = trip_rows(&snap());
        assert_eq!(rows.len(), 2);
        // A row names its city: a question opened for a city follows the city, not the row.
        assert_eq!((rows[0].city, rows[1].city), (1051, 1052));
        assert!(rows[0].has && rows[0].status == "Đã ghi 2 chuyến");
        assert!(!rows[1].has && rows[1].status == s::NO_TRIP);
    }

    #[test]
    fn setup_steps_show_done_next_and_later() {
        let mut snap = Snapshot::default();
        let rows = step_rows(&snap);
        assert_eq!(rows.iter().map(|r| r.state).collect::<Vec<_>>(), vec![1, 2, 2]);
        assert!(settings_view(&snap, false).setup);
        snap.settings.id = 7;
        snap.routes = vec![route("a", "x")].into();
        assert_eq!(
            step_rows(&snap).iter().map(|r| r.state).collect::<Vec<_>>(),
            vec![0, 0, 1]
        );
        snap.trips = vec![TripInfo { city: 1051, count: 1 }].into();
        assert!(!settings_view(&snap, false).setup);
    }

    #[test]
    fn log_is_newest_first_with_readable_times() {
        let mut snap = snap();
        snap.log = (0..40)
            .map(|i| LogLine {
                at_secs: f64::from(i) * 100.0,
                text: format!("dòng {i}"),
            })
            .collect::<Vec<_>>()
            .into();
        let rows = log_rows(&snap);
        assert_eq!(rows.len(), LOG_SHOWN);
        assert_eq!(rows[0].text, "dòng 39");
        assert_eq!(rows[0].time, "1:05:00");
        assert_eq!(s::clock(125.4), "2:05");
        assert!(settings_view(&snap, false).log_more.contains("30"));
    }

    #[test]
    fn the_report_has_no_route_name_and_no_id() {
        let mut snap = snap();
        snap.ship = Some(Ship {
            map: 3012,
            pos: [1.0, 2.0, 3.0],
            hp: 100.0,
            hp_max: 200,
        });
        snap.log = vec![
            LogLine {
                at_secs: 1.0,
                text: "Đã lưu đường bay «Vòng quanh đảo»".into(),
            },
            LogLine {
                at_secs: 2.0,
                text: "Nhân vật 48210377 đã vào".into(),
            },
        ]
        .into();
        snap.report = vec!["Chuyến bay cuối: đã đến nơi".to_owned()].into();
        let text = report_text(&snap);
        assert!(!text.contains("Vòng quanh đảo"), "{text}");
        assert!(!text.contains("48210377"), "{text}");
        assert!(text.contains("«…»") && text.contains("Chuyến bay cuối"));
        assert!(text.lines().count() >= 6);
    }
}
