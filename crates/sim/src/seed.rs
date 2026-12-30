//! What an empty data folder gets the first time: a few routes with real-looking curves and one city trip.
//! A marker file keeps it from coming back after the user deletes them.

use crate::text::SEEDED_ROUTES;
use acetrainer_core::{Key, Route, RouteStore, Trip, TripStore};
use std::fs;
use std::io;
use std::path::Path;

const MARKER: &str = "sim-seeded";

/// A believable character ID, so a first run is connected and Start works at once.
pub const CHARACTER_ID: u64 = 48_210_377;

/// Seeds once per folder, and only if the folder has no routes or trips of its own. True if it seeded.
pub fn seed_once(folder: &Path, has_files: bool) -> io::Result<bool> {
    let marker = folder.join(MARKER);
    if marker.exists() {
        return Ok(false);
    }
    if !has_files {
        let routes = RouteStore(folder.to_path_buf());
        for mut route in routes_to_seed() {
            routes.save(&mut route)?;
        }
        TripStore(folder.to_path_buf()).save(&mut trip_to_seed())?;
    }
    fs::create_dir_all(folder)?;
    fs::write(marker, "")?;
    Ok(!has_files)
}

fn routes_to_seed() -> Vec<Route> {
    let ring: Vec<[f64; 3]> = (0..=40)
        .map(|i| {
            let a = i as f64 / 40.0 * std::f64::consts::TAU * 0.9;
            [
                2000.0 + 1500.0 * a.cos(),
                320.0 + 40.0 * (a * 3.0).sin(),
                2000.0 + 1500.0 * a.sin(),
            ]
        })
        .collect();
    let wave: Vec<[f64; 3]> = (0..=45)
        .map(|i| {
            let x = i as f64 * 140.0;
            [x, 260.0 + 30.0 * (x / 1100.0).sin(), 900.0 + 700.0 * (x / 900.0).sin()]
        })
        .collect();
    let climb: Vec<[f64; 3]> = (0..=30)
        .map(|i| {
            let f = i as f64 / 30.0;
            [
                300.0 + 3400.0 * f,
                120.0 + 480.0 * f * f,
                400.0 + 1800.0 * (f * 3.0).sin().abs() * f,
            ]
        })
        .collect();
    [(ring, 3012), (wave, 3012), (climb, 3040)]
        .into_iter()
        .zip(SEEDED_ROUTES)
        .map(|((points, map), name)| Route::new(name, map, points).expect("seed route is good"))
        .collect()
}

fn trip_to_seed() -> Trip {
    let way = (0..24)
        .map(|i| {
            let f = i as f64 / 23.0;
            [120.0 + 190.0 * f, 12.0, 80.0 + 125.0 * f + 9.0 * (f * 9.0).sin()]
        })
        .collect();
    Trip {
        id: None,
        city: 1051,
        window: [1280, 720],
        way,
        arrival: vec![(0.6, Key::Enter, 0.0, 0.0, None), (0.8, Key::Esc, 0.0, 0.0, None)],
        npc: vec![
            (
                1.2,
                Key::Left,
                0.52,
                0.41,
                Some([310.0, 12.0, 205.0, 310.0, 14.0, 205.0]),
            ),
            (0.9, Key::I, 0.0, 0.0, None),
        ],
    }
}

/// A trip made by the "record" button, for a city: a short walk.
pub fn recorded_trip(city: u32) -> Trip {
    let mut trip = trip_to_seed();
    trip.city = city;
    trip.way.truncate(12);
    trip
}
