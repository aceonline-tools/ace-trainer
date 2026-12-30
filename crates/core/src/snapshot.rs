//! Everything the UI shows, as one value. Two equal snapshots mean nothing changed.

use serde::{Deserialize, Serialize};
use std::ops::Deref;
use std::sync::Arc;

pub const FOVS: (f64, f64) = (1.0, 1000.0);
pub const DISTANCES: (f64, f64) = (60.0, 10_000_000.0);
pub const ANGLES: (f64, f64) = (-88.0, 88.0);

/// A list that is shared, not copied, when a snapshot is cloned. Comparing two that are the same list is
/// one pointer check; the engine keeps one `Shared` and clones it into each snapshot until the list changes.
#[derive(Debug)]
pub struct Shared<T>(Arc<[T]>);

impl<T> Clone for Shared<T> {
    fn clone(&self) -> Self {
        Shared(Arc::clone(&self.0))
    }
}

impl<T> Default for Shared<T> {
    fn default() -> Self {
        Shared(Arc::from([]))
    }
}

impl<T> From<Vec<T>> for Shared<T> {
    fn from(v: Vec<T>) -> Self {
        Shared(v.into())
    }
}

impl<T> Deref for Shared<T> {
    type Target = [T];
    fn deref(&self) -> &[T] {
        &self.0
    }
}

impl<T: PartialEq> PartialEq for Shared<T> {
    fn eq(&self, other: &Self) -> bool {
        Arc::ptr_eq(&self.0, &other.0) || self.0 == other.0
    }
}

#[derive(Clone, Debug, PartialEq)]
pub struct Snapshot {
    pub link: Link,
    /// Training is on: it flies back by itself after a death. It can be true while the phase is `Idle`, for
    /// example in a city where no trip is recorded. The UI picks its main button with [`Snapshot::main_button`].
    pub training: bool,
    pub phase: Phase,
    /// Where the ship is, if it can be read.
    pub ship: Option<Ship>,
    /// Missiles aimed at the ship, the most urgent first.
    pub missiles: Vec<Missile>,
    /// Returns in a row so far; the limit is `settings.returns`.
    pub returns_used: u32,
    pub cards: Cards,
    /// An access card is in use now, whatever the phase.
    pub card_worn: bool,
    /// What there is to say about the changed camera view (a problem, or what is held); empty if nothing.
    pub camera_note: String,
    /// Lines for "Copy report" beyond the log: the last flight (route, trace) and the last walk in a city.
    /// The engine fills it; the UI only copies it.
    pub report: Shared<String>,
    /// The chosen route is the one whose `id` is `settings.route`.
    pub routes: Shared<RouteInfo>,
    pub trips: Shared<TripInfo>,
    pub settings: Settings,
    pub log: Shared<LogLine>,
}

/// What the main button does now.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum MainButton {
    Start,
    /// Also the state in which settings, routes and ID are locked.
    Stop,
    SaveRoute,
    GiveUpTrip,
}

impl Snapshot {
    /// Recording a route or a trip: save or give up, whatever `training` says. Otherwise Stop while training or
    /// while something runs; `Idle`, `Arrived` and `Stopped` are not running (a finished run is idle with a text).
    pub fn main_button(&self) -> MainButton {
        match self.phase {
            Phase::RecordingRoute { .. } => MainButton::SaveRoute,
            Phase::RecordingTrip => MainButton::GiveUpTrip,
            Phase::Idle | Phase::Arrived | Phase::Stopped { .. } if !self.training => MainButton::Start,
            _ => MainButton::Stop,
        }
    }
}

impl Default for Snapshot {
    fn default() -> Self {
        Snapshot {
            link: Link::NotConnected(Reason::NoCharacterId),
            training: false,
            phase: Phase::Idle,
            ship: None,
            missiles: Vec::new(),
            returns_used: 0,
            cards: Cards::Unknown,
            card_worn: false,
            camera_note: String::new(),
            report: Shared::default(),
            routes: Shared::default(),
            trips: Shared::default(),
            settings: Settings::default(),
            log: Shared::default(),
        }
    }
}

#[derive(Clone, Debug, PartialEq)]
pub enum Link {
    NotConnected(Reason),
    Connected,
}

#[derive(Clone, Debug, PartialEq)]
pub enum Reason {
    NoCharacterId,
    GameNotFound,
    /// Anything else, in the engine's words.
    Other(String),
}

#[derive(Clone, Debug, PartialEq)]
pub enum Phase {
    Idle,
    /// Waiting for the game window to come to the front.
    WaitingForGame,
    RecordingRoute {
        points: u32,
        metres: f64,
    },
    RecordingTrip,
    /// `progress` is 0.0 to 1.0 along the route.
    Flying {
        progress: f32,
    },
    Arrived,
    /// Dead; waiting to fly back.
    Respawning,
    CityTrip {
        step: CityStep,
        card: CardUse,
    },
    /// Ended on its own; the text is the engine's reason.
    Stopped {
        error: String,
    },
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CityStep {
    AcceptingPanel,
    UsingCard,
    Walking,
    OpeningMap,
    GoingBack,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CardUse {
    /// "Access cards" is switched off.
    Off,
    Looking,
    Using,
    Worn,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Cards {
    Unknown,
    Left(u32),
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Ship {
    pub map: i64,
    pub pos: [f64; 3],
    pub hp: f64,
    pub hp_max: u32,
}

/// The overlay labels (their screen positions, the game window's rectangle) are not here: the overlay is
/// Win32 inside the Windows engine and does not read this snapshot.
#[derive(Clone, Debug, PartialEq)]
pub struct Missile {
    pub away_m: f64,
    /// Words such as "behind left".
    pub direction: String,
    /// Until it hits; None if it is not heading for the ship now.
    pub seconds: Option<f64>,
    /// Who fired it.
    pub by: u64,
}

#[derive(Clone, Debug, PartialEq)]
pub struct RouteInfo {
    /// File name.
    pub id: String,
    pub name: String,
    pub map: i64,
    pub metres: f64,
    /// For drawing the route in 2D; shared with the engine, not copied.
    pub points: Shared<[f64; 3]>,
}

#[derive(Clone, Debug, PartialEq)]
pub struct TripInfo {
    pub city: u32,
    /// How many trips of that city are saved.
    pub count: u32,
}

#[derive(Clone, Debug, PartialEq)]
pub struct LogLine {
    /// Seconds since the engine started.
    pub at_secs: f64,
    pub text: String,
}

/// Where the status text sits on the screen. The names are the ones the Python app saves.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub enum Overlay {
    #[serde(rename = "Off")]
    Off,
    #[serde(rename = "Top left")]
    TopLeft,
    #[serde(rename = "Top centre")]
    TopCentre,
    #[serde(rename = "Top right")]
    TopRight,
    #[serde(rename = "Bottom left")]
    BottomLeft,
    #[serde(rename = "Bottom centre")]
    BottomCentre,
    #[serde(rename = "Bottom right")]
    BottomRight,
}

/// A camera number with its own on/off. Saved as `[number, on]`.
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(from = "(f64, bool)", into = "(f64, bool)")]
pub struct Held {
    pub number: f64,
    pub on: bool,
}

impl From<(f64, bool)> for Held {
    fn from((number, on): (f64, bool)) -> Self {
        Held { number, on }
    }
}

impl From<Held> for (f64, bool) {
    fn from(h: Held) -> Self {
        (h.number, h.on)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
pub struct Camera {
    pub fov: Held,
    pub distance: Held,
    pub angle: Held,
}

impl Default for Camera {
    fn default() -> Self {
        let off = |number| Held { number, on: false };
        Camera {
            fov: off(100.0),
            distance: off(1000.0),
            angle: off(88.0),
        }
    }
}

#[derive(Clone, Debug, PartialEq)]
pub struct Settings {
    /// 0: not entered.
    pub id: u64,
    /// File name of the chosen route.
    pub route: Option<String>,
    pub returns: u32,
    pub use_cards: bool,
    pub overlay: Overlay,
    pub camera: Camera,
}

impl Default for Settings {
    fn default() -> Self {
        Settings {
            id: 0,
            route: None,
            returns: 3,
            use_cards: true,
            overlay: Overlay::TopCentre,
            camera: Camera::default(),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn main_button_for_every_phase() {
        use MainButton::*;
        let phases = [
            (Phase::Idle, Start, Stop),
            (Phase::Arrived, Start, Stop),
            (Phase::Stopped { error: "x".into() }, Start, Stop),
            (Phase::WaitingForGame, Stop, Stop),
            (Phase::Flying { progress: 0.5 }, Stop, Stop),
            (Phase::Respawning, Stop, Stop),
            (
                Phase::CityTrip {
                    step: CityStep::Walking,
                    card: CardUse::Off,
                },
                Stop,
                Stop,
            ),
            (Phase::RecordingRoute { points: 3, metres: 1.0 }, SaveRoute, SaveRoute),
            (Phase::RecordingTrip, GiveUpTrip, GiveUpTrip),
        ];
        for (phase, off, on) in phases {
            for (training, want) in [(false, off), (true, on)] {
                let s = Snapshot {
                    phase: phase.clone(),
                    training,
                    ..Snapshot::default()
                };
                assert_eq!(s.main_button(), want, "{phase:?}, training {training}");
            }
        }
    }
}
