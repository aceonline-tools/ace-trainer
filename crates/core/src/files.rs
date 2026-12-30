//! Settings, routes and city trips on disk, in the same files and shapes the Python app writes:
//! `settings.json`, `route-<ns>.json`, `city-<city>-<ns>.json` in one folder.
//! A file that cannot be read is skipped and reported by name; one bad field never loses the rest.

use crate::snapshot::{Held, Overlay, Settings};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::fs;
use std::io;
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

/// `%APPDATA%\AceTrainer`, or `~/.config/AceTrainer` where there is no APPDATA (as in the Python app).
pub fn data_dir() -> PathBuf {
    let base = std::env::var_os("APPDATA")
        .map(PathBuf::from)
        .or_else(|| std::env::var_os("HOME").map(|h| PathBuf::from(h).join(".config")))
        .unwrap_or_default();
    base.join("AceTrainer")
}

fn now_ns() -> u128 {
    SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_nanos())
}

/// Writes to a temporary file first, so a crash cannot leave half a file.
fn write_file(path: &Path, text: &str) -> io::Result<()> {
    if let Some(folder) = path.parent() {
        fs::create_dir_all(folder)?;
    }
    let temporary = path.with_extension("tmp");
    fs::write(&temporary, text)?;
    fs::rename(&temporary, path)
}

/// A file name that is free in `folder`.
fn new_name(folder: &Path, prefix: &str) -> String {
    let mut ns = now_ns();
    loop {
        let name = format!("{prefix}{ns}.json");
        if !folder.join(&name).exists() {
            return name;
        }
        ns += 1;
    }
}

/// `name` if it is a plain file name like `route-123.json`: right start, `.json`, nothing that leaves the folder.
/// Spaces and Unicode are fine (the Python app may have written them); separators, `..`, `:` (Windows drives and
/// streams) and control characters are not. A route's id comes from outside (the UI's command), so it is checked
/// before it becomes a path.
fn plain_name<'a>(name: &'a str, prefix: &str) -> io::Result<&'a str> {
    let body = name.strip_prefix(prefix).and_then(|n| n.strip_suffix(".json"));
    match body {
        Some(b) if !b.is_empty() && !b.contains("..") && !b.chars().any(|c| c.is_control() || "/\\:".contains(c)) => {
            Ok(name)
        }
        _ => Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            format!("not a route file name: {name:?}"),
        )),
    }
}

fn good_points(points: &[[f64; 3]]) -> bool {
    points.iter().all(|p| p.iter().all(|v| v.is_finite()))
}

fn round1(v: f64) -> f64 {
    (v * 10.0).round() / 10.0
}

// Settings ---------------------------------------------------------------------------------------

impl Settings {
    pub const FILE: &'static str = "settings.json";

    /// Reads `settings.json` in `folder`; a missing or broken file, or a bad field, gives the default.
    pub fn load(folder: &Path) -> Settings {
        let text = fs::read_to_string(folder.join(Self::FILE)).unwrap_or_default();
        Self::from_json(&serde_json::from_str(&text).unwrap_or(Value::Null))
    }

    pub fn save(&self, folder: &Path) -> io::Result<()> {
        write_file(&folder.join(Self::FILE), &self.to_json().to_string())
    }

    fn to_json(&self) -> Value {
        json!({"id": self.id, "route": self.route, "returns": self.returns, "use cards": self.use_cards,
               "overlay": self.overlay, "camera": self.camera})
    }

    fn from_json(v: &Value) -> Settings {
        let mut s = Settings::default();
        if let Some(id) = v["id"].as_u64() {
            s.id = id;
        }
        s.route = v["route"].as_str().map(str::to_owned);
        if let Some(n) = v["returns"].as_u64().and_then(|n| u32::try_from(n).ok()) {
            s.returns = n;
        }
        s.use_cards = v["use cards"] != Value::Bool(false);
        if let Ok(o) = serde_json::from_value::<Overlay>(v["overlay"].clone()) {
            s.overlay = o;
        }
        let camera = &mut s.camera;
        for (name, row) in [
            ("fov", &mut camera.fov),
            ("distance", &mut camera.distance),
            ("angle", &mut camera.angle),
        ] {
            if let Ok(h) = serde_json::from_value::<Held>(v["camera"][name].clone())
                && h.number.is_finite()
            {
                *row = h;
            }
        }
        s
    }
}

// Routes -----------------------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Route {
    /// File name; None until saved.
    #[serde(skip)]
    pub id: Option<String>,
    pub name: String,
    pub map: i64,
    pub points: Vec<[f64; 3]>,
}

impl Route {
    /// None if there are fewer than two points or one is not a number.
    pub fn new(name: &str, map: i64, points: Vec<[f64; 3]>) -> Option<Route> {
        (points.len() >= 2 && good_points(&points)).then(|| Route {
            id: None,
            name: name.to_owned(),
            map,
            points,
        })
    }

    pub fn length(&self) -> f64 {
        self.points
            .windows(2)
            .map(|w| (0..3).map(|i| (w[1][i] - w[0][i]).powi(2)).sum::<f64>().sqrt())
            .sum()
    }
}

/// One JSON file for each route.
pub struct RouteStore(pub PathBuf);

impl RouteStore {
    /// (routes sorted by name, names of files that could not be read)
    pub fn load(&self) -> (Vec<Route>, Vec<String>) {
        let (mut routes, mut bad) = (Vec::new(), Vec::new());
        for name in files(&self.0, "route-") {
            let read = fs::read_to_string(self.0.join(&name))
                .ok()
                .and_then(|t| serde_json::from_str::<Route>(&t).ok())
                .and_then(|r| Route::new(&r.name, r.map, r.points));
            match read {
                Some(mut r) => {
                    r.id = Some(name);
                    routes.push(r);
                }
                None => bad.push(name),
            }
        }
        routes.sort_by_key(|r| r.name.to_lowercase());
        (routes, bad)
    }

    /// Saves it; a new route gets its file name.
    pub fn save(&self, route: &mut Route) -> io::Result<()> {
        let id = match &route.id {
            Some(id) => plain_name(id, "route-")?.to_owned(),
            None => new_name(&self.0, "route-"),
        };
        route.id = Some(id.clone());
        let points: Vec<[f64; 3]> = route.points.iter().map(|p| p.map(round1)).collect();
        let text = json!({"name": route.name, "map": route.map, "points": points}).to_string();
        write_file(&self.0.join(id), &text)
    }

    pub fn delete(&self, route: &Route) -> io::Result<()> {
        match &route.id {
            Some(id) => remove(&self.0.join(plain_name(id, "route-")?)),
            None => Ok(()),
        }
    }
}

// City trips -------------------------------------------------------------------------------------

/// The keys of an action. The names are the ones in the files.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum Key {
    #[serde(rename = "left")]
    Left,
    I,
    Enter,
    Esc,
}

/// (pause before it in seconds, key, x, y, place). x and y are shares of the game window. A click on the NPC
/// also has place: two world places on the line of sight, at the ground and at head height.
pub type Action = (f64, Key, f64, f64, Option<[f64; 6]>);

fn good_action(a: &Action) -> bool {
    [a.0, a.2, a.3].iter().all(|v| v.is_finite()) && a.4.is_none_or(|p| p.iter().all(|v| v.is_finite()))
}

/// One city trip by hand: arrival actions, the way to the NPC, and what was done there.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
pub struct Trip {
    #[serde(skip)]
    pub id: Option<String>,
    pub city: u32,
    /// Size of the game window when it was recorded.
    pub window: [u32; 2],
    pub way: Vec<[f64; 3]>,
    pub arrival: Vec<Action>,
    pub npc: Vec<Action>,
}

impl Trip {
    fn usable(&self) -> bool {
        !self.way.is_empty()
            && !self.npc.is_empty()
            && good_points(&self.way)
            && self.arrival.iter().chain(&self.npc).all(good_action)
    }
}

/// One JSON file for each trip.
pub struct TripStore(pub PathBuf);

impl TripStore {
    /// (trips from old to new, names of files that could not be read)
    pub fn load(&self) -> (Vec<Trip>, Vec<String>) {
        let (mut trips, mut bad) = (Vec::new(), Vec::new());
        for name in files(&self.0, "city-") {
            let read = fs::read_to_string(self.0.join(&name))
                .ok()
                .and_then(|t| serde_json::from_str::<Trip>(&t).ok())
                .filter(Trip::usable);
            match read {
                Some(mut t) => {
                    t.id = Some(name.clone());
                    trips.push((name, t));
                }
                None => bad.push(name),
            }
        }
        trips.sort_by_key(|(name, _)| stamp(name));
        (trips.into_iter().map(|(_, t)| t).collect(), bad)
    }

    /// Saves it as a new file.
    pub fn save(&self, trip: &mut Trip) -> io::Result<()> {
        let id = new_name(&self.0, &format!("city-{}-", trip.city));
        write_file(&self.0.join(&id), &serde_json::to_string(trip)?)?;
        trip.id = Some(id);
        Ok(())
    }

    /// Forgets every trip of this city.
    pub fn delete(&self, city: u32) -> io::Result<()> {
        files(&self.0, &format!("city-{city}-"))
            .iter()
            .try_for_each(|name| remove(&self.0.join(name)))
    }
}

/// The time part of `city-<city>-<ns>.json`.
fn stamp(name: &str) -> u128 {
    name.trim_end_matches(".json")
        .rsplit('-')
        .next()
        .and_then(|s| s.parse().ok())
        .unwrap_or(0)
}

/// Names of the `.json` files in `folder` that start with `prefix`, sorted.
fn files(folder: &Path, prefix: &str) -> Vec<String> {
    let mut names: Vec<String> = fs::read_dir(folder)
        .into_iter()
        .flatten()
        .flatten()
        .filter_map(|e| e.file_name().into_string().ok())
        .filter(|n| n.starts_with(prefix) && n.ends_with(".json"))
        .collect();
    names.sort();
    names
}

fn remove(path: &Path) -> io::Result<()> {
    match fs::remove_file(path) {
        Err(e) if e.kind() != io::ErrorKind::NotFound => Err(e),
        _ => Ok(()),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::snapshot::Camera;

    /// A new empty folder that is removed when it goes out of scope.
    struct Temp(PathBuf);
    impl Temp {
        fn new(tag: &str) -> Temp {
            let path = std::env::temp_dir().join(format!("acetrainer-test-{tag}-{}-{}", std::process::id(), now_ns()));
            Temp(path)
        }
    }
    impl Drop for Temp {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn settings_round_trip() {
        let t = Temp::new("settings");
        let mut s = Settings {
            id: 1234567,
            route: Some("route-1.json".into()),
            returns: 5,
            use_cards: false,
            overlay: Overlay::BottomRight,
            ..Settings::default()
        };
        s.camera.distance = Held {
            number: 4700.0,
            on: true,
        };
        s.save(&t.0).unwrap();
        assert_eq!(Settings::load(&t.0), s);
    }

    #[test]
    fn settings_default_when_missing_and_keep_good_fields() {
        let t = Temp::new("settings-bad");
        assert_eq!(Settings::load(&t.0), Settings::default());
        fs::create_dir_all(&t.0).unwrap();
        fs::write(
            t.0.join("settings.json"),
            r#"{"id": 9, "returns": "many", "overlay": "Sideways", "camera": {"fov": [70, true], "angle": "x"}}"#,
        )
        .unwrap();
        let s = Settings::load(&t.0);
        assert_eq!((s.id, s.returns, s.overlay), (9, 3, Overlay::TopCentre));
        assert_eq!(s.camera.fov, Held { number: 70.0, on: true });
        assert_eq!(s.camera.angle, Camera::default().angle);
    }

    #[test]
    fn settings_file_has_the_python_keys() {
        let t = Temp::new("settings-keys");
        Settings::default().save(&t.0).unwrap();
        let v: Value = serde_json::from_str(&fs::read_to_string(t.0.join("settings.json")).unwrap()).unwrap();
        assert_eq!(v["use cards"], true);
        assert_eq!(v["overlay"], "Top centre");
        assert_eq!(v["camera"]["fov"], json!([100.0, false]));
    }

    fn route(name: &str) -> Route {
        Route::new(name, 7, vec![[200.0, 0.0, 200.0], [900.04, 10.0, 200.0]]).unwrap()
    }

    #[test]
    fn routes_save_rename_delete_and_skip_bad_files() {
        let t = Temp::new("routes");
        let store = RouteStore(t.0.clone());
        let (mut b, mut a) = (route("bãi Bắc"), route("Ánh sáng"));
        store.save(&mut b).unwrap();
        store.save(&mut a).unwrap();
        fs::write(t.0.join("route-broken.json"), "{").unwrap();
        let (routes, bad) = store.load();
        assert_eq!(bad, ["route-broken.json"]);
        assert_eq!(
            routes.iter().map(|r| r.name.as_str()).collect::<Vec<_>>(),
            ["bãi Bắc", "Ánh sáng"] // by lower case code points, as in Python
        );
        assert!((routes[0].length() - 700.0).abs() < 0.1);
        assert_eq!(routes[0].points[1][0], 900.0);
        let mut renamed = routes[1].clone();
        renamed.name = "Mới".into();
        store.save(&mut renamed).unwrap();
        assert_eq!(store.load().0.len(), 2);
        assert_eq!(store.load().0[1].name, "Mới"); // "mới" sorts after "bãi"
        store.delete(&renamed).unwrap();
        assert_eq!(store.load().0.len(), 1);
    }

    #[test]
    fn route_id_must_be_a_plain_route_file_name() {
        let t = Temp::new("route-id");
        let store = RouteStore(t.0.clone());
        fs::create_dir_all(&t.0).unwrap();
        fs::write(t.0.join("settings.json"), "keep").unwrap();
        for bad in [
            "settings.json",
            "../x.json",
            "route-../x.json",
            "route-a/b.json",
            "route-a\\b.json",
            "route-.json",
            "route-1.txt",
            "route-C:evil.json",
            "route-a\0b.json",
            "route-a..b.json",
            "",
        ] {
            let mut r = route("x");
            r.id = Some(bad.to_string());
            assert!(store.save(&mut r).is_err(), "save {bad:?}");
            assert!(store.delete(&r).is_err(), "delete {bad:?}");
        }
        assert_eq!(fs::read_to_string(t.0.join("settings.json")).unwrap(), "keep");
        let mut ok = route("x");
        for good in ["route-1.json", "route-my flight.json", "route-bãi Bắc.json"] {
            ok.id = Some(good.into());
            store.save(&mut ok).unwrap();
            assert_eq!(store.load().0.len(), 1, "{good}");
            store.delete(&ok).unwrap();
            assert!(store.load().0.is_empty(), "{good}");
        }
    }

    #[test]
    fn route_needs_two_good_points() {
        assert!(Route::new("x", 1, vec![[0.0; 3]]).is_none());
        assert!(Route::new("x", 1, vec![[0.0; 3], [f64::NAN, 0.0, 0.0]]).is_none());
    }

    fn trip(city: u32) -> Trip {
        Trip {
            id: None,
            city,
            window: [1280, 720],
            way: vec![[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]],
            arrival: vec![(0.5, Key::Enter, 0.0, 0.0, None)],
            npc: vec![(1.0, Key::Left, 0.4, 0.6, Some([1.0, 2.0, 3.0, 4.0, 5.0, 6.0]))],
        }
    }

    #[test]
    fn trips_save_reload_in_order_and_forget_a_city() {
        let t = Temp::new("trips");
        let store = TripStore(t.0.clone());
        let (mut first, mut other, mut second) = (trip(1051), trip(1052), trip(1051));
        second.way.push([7.0, 8.0, 9.0]);
        store.save(&mut first).unwrap();
        store.save(&mut other).unwrap();
        store.save(&mut second).unwrap();
        let (trips, bad) = store.load();
        assert!(bad.is_empty());
        assert_eq!(trips, [first, other, second]);
        store.delete(1051).unwrap();
        let (left, _) = store.load();
        assert_eq!(left.len(), 1);
        assert_eq!(left[0].city, 1052);
    }

    #[test]
    fn trip_file_is_the_python_shape_and_bad_ones_are_skipped() {
        let t = Temp::new("trips-shape");
        fs::create_dir_all(&t.0).unwrap();
        fs::write(
            t.0.join("city-1051-5.json"),
            r#"{"city": 1051, "window": [800, 600], "way": [[1, 2, 3]], "arrival": [[0.1, "Esc", 0.0, 0.0, null]], "npc": [[1, "left", 0.5, 0.5, [1,2,3,4,5,6]]]}"#,
        )
        .unwrap();
        fs::write(
            t.0.join("city-1051-6.json"),
            r#"{"city": 1051, "window": [800, 600], "way": [], "arrival": [], "npc": []}"#,
        )
        .unwrap();
        let (trips, bad) = TripStore(t.0.clone()).load();
        assert_eq!((trips.len(), bad), (1, vec!["city-1051-6.json".to_string()]));
        assert_eq!(trips[0].npc[0].1, Key::Left);
    }
}
