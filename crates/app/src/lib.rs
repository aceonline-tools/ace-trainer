//! The AceTrainer UI. It is written against `Engine` and `Snapshot` only; it does not know `SimEngine`.
//! The demo binary (`src/bin/demo/`) is the one that picks an engine.

pub mod app;
pub mod map;
pub mod pages;
pub mod strings;
pub mod view;

slint::include_modules!();

pub use app::{App, Target, sink};
