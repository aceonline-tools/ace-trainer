//! Named states the UI (or a test) can jump to at once.

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Scene {
    NoId,
    NoGame,
    Idle,
    IdleTraining,
    Waiting,
    Flying,
    Arrived,
    MissileOne,
    MissilesSeveral,
    Respawning,
    FlyingBack,
    CityPanel,
    CityCard,
    CityWalking,
    CityMap,
    CityBack,
    RecordingRoute,
    RecordingTrip,
    Stopped,
    NoCards,
}

impl Scene {
    pub const ALL: [Scene; 20] = [
        Scene::NoId,
        Scene::NoGame,
        Scene::Idle,
        Scene::IdleTraining,
        Scene::Waiting,
        Scene::Flying,
        Scene::Arrived,
        Scene::MissileOne,
        Scene::MissilesSeveral,
        Scene::Respawning,
        Scene::FlyingBack,
        Scene::CityPanel,
        Scene::CityCard,
        Scene::CityWalking,
        Scene::CityMap,
        Scene::CityBack,
        Scene::RecordingRoute,
        Scene::RecordingTrip,
        Scene::Stopped,
        Scene::NoCards,
    ];

    /// A short name without spaces, for a menu, a command line or a test.
    pub fn name(self) -> &'static str {
        match self {
            Scene::NoId => "no-id",
            Scene::NoGame => "no-game",
            Scene::Idle => "idle",
            Scene::IdleTraining => "idle-training",
            Scene::Waiting => "waiting",
            Scene::Flying => "flying",
            Scene::Arrived => "arrived",
            Scene::MissileOne => "missile-one",
            Scene::MissilesSeveral => "missiles-several",
            Scene::Respawning => "respawning",
            Scene::FlyingBack => "flying-back",
            Scene::CityPanel => "city-panel",
            Scene::CityCard => "city-card",
            Scene::CityWalking => "city-walking",
            Scene::CityMap => "city-map",
            Scene::CityBack => "city-back",
            Scene::RecordingRoute => "recording-route",
            Scene::RecordingTrip => "recording-trip",
            Scene::Stopped => "stopped",
            Scene::NoCards => "no-cards",
        }
    }

    pub fn from_name(name: &str) -> Option<Scene> {
        Scene::ALL.into_iter().find(|s| s.name() == name)
    }
}
