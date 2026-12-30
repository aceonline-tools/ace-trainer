#![forbid(unsafe_code)]
//! What the UI and the engine agree on. No window code and no Windows code lives here.
//!
//! The UI sends [`Command`]s to an [`Engine`]; the engine hands back a [`Snapshot`] each time something
//! changed. The files of the Python app (settings, routes, city trips) are read and written as they were.

mod command;
mod engine;
mod files;
mod snapshot;

pub use command::{CameraValue, Command};
pub use engine::{Engine, Publisher, Sink};
pub use files::{Action, Key, Route, RouteStore, Trip, TripStore, data_dir};
pub use snapshot::*;
