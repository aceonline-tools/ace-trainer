use crate::{Command, Snapshot};

/// Where an engine delivers snapshots. It is called from the engine's own thread.
pub type Sink = Box<dyn Fn(Snapshot) + Send>;

/// Whatever drives the game (or pretends to). It is given a [`Sink`] when it is made and delivers a
/// snapshot first at once, then only when something changed. Dropping it stops its thread and
/// runs the cleanup (keys released, camera restored).
///
/// The real engine for the game will be another implementation behind `cfg(windows)`.
pub trait Engine {
    fn send(&self, command: Command);
}

/// Keeps the last snapshot and calls the sink only when an update really changed it.
pub struct Publisher {
    sink: Sink,
    last: Option<Snapshot>,
}

impl Publisher {
    pub fn new(sink: Sink) -> Self {
        Publisher { sink, last: None }
    }

    /// Delivers `snapshot` unless it equals the last one. Returns whether it was delivered.
    pub fn publish(&mut self, snapshot: Snapshot) -> bool {
        if self.last.as_ref() == Some(&snapshot) {
            return false;
        }
        self.last = Some(snapshot.clone());
        (self.sink)(snapshot);
        true
    }
}
