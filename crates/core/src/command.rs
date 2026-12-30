use crate::snapshot::Overlay;

/// Which of the three camera values.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CameraValue {
    Fov,
    Distance,
    Angle,
}

/// What the UI asks the engine to do. A route is named by its file name (`Route::id`).
#[derive(Clone, Debug, PartialEq)]
pub enum Command {
    Start,
    Stop,
    ChooseRoute(Option<String>),
    StartRecordingRoute,
    /// Saves the route under this name.
    FinishRecordingRoute {
        name: String,
    },
    RenameRoute {
        id: String,
        name: String,
    },
    DeleteRoute {
        id: String,
    },
    StartRecordingTrip,
    CancelRecordingTrip,
    /// Deletes every trip of this city.
    ForgetTrip {
        city: u32,
    },
    /// Sets the number; it does not change whether it is on.
    SetCamera {
        value: CameraValue,
        number: f64,
    },
    SetCameraOn {
        value: CameraValue,
        on: bool,
    },
    /// Holds nothing, and puts the normal view back.
    CameraNormal,
    SetCharacterId(u64),
    SetReturnLimit(u32),
    SetUseCards(bool),
    SetOverlay(Overlay),
}
