#![forbid(unsafe_code)]
//! The simulated engine: a whole pretend game behind the `Engine` interface, so the UI can be built and
//! clicked through with no game. Values are believable, not physical. The files are real (through the core
//! stores), in a folder the caller gives; this crate never looks at the user's own data folder.
//!
//! One thread. It blocks on the command channel when nothing moves, and wakes at most ten times a second
//! while something does.

mod scene;
mod seed;
mod sim;
mod text;

pub use scene::Scene;
pub use sim::CITIES;

use acetrainer_core::{Command, Engine, Publisher, Sink};
use sim::Sim;
use std::path::PathBuf;
use std::sync::Arc;
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::mpsc::{Receiver, RecvTimeoutError, Sender, channel};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

/// The shortest time between two snapshots while something moves.
const TICK: Duration = Duration::from_millis(100);

enum Message {
    Command(Command),
    Scene(Scene, bool),
}

pub struct SimEngine {
    messages: Option<Sender<Message>>,
    thread: Option<JoinHandle<()>>,
    wakes: Arc<AtomicU64>,
}

impl SimEngine {
    /// Starts the engine's thread and delivers the first snapshot at once. `folder` holds its files.
    pub fn start(folder: PathBuf, sink: Sink) -> SimEngine {
        Self::start_at_speed(folder, sink, 1.0)
    }

    /// Like `start`, but story time runs `speed` times faster than the clock (for tests).
    pub fn start_at_speed(folder: PathBuf, sink: Sink, speed: f64) -> SimEngine {
        let (messages, inbox) = channel();
        let wakes = Arc::new(AtomicU64::new(0));
        let counter = wakes.clone();
        let thread = thread::spawn(move || run(Sim::new(folder), sink, speed, inbox, counter));
        SimEngine {
            messages: Some(messages),
            thread: Some(thread),
            wakes,
        }
    }

    /// Jumps to a scene at once (the UI's and tests' way; it is not a core `Command`). With `hold` the scene
    /// stands still, so a screenshot can be repeated; without it the story goes on from there.
    pub fn scene(&self, scene: Scene, hold: bool) {
        self.post(Message::Scene(scene, hold));
    }

    /// How many times the thread has woken up. It does not grow while nothing moves.
    pub fn wakes(&self) -> u64 {
        self.wakes.load(Ordering::Relaxed)
    }

    fn post(&self, message: Message) {
        if let Some(messages) = &self.messages {
            let _ = messages.send(message);
        }
    }
}

impl Engine for SimEngine {
    fn send(&self, command: Command) {
        self.post(Message::Command(command));
    }
}

impl Drop for SimEngine {
    fn drop(&mut self) {
        self.messages = None; // closes the channel, which ends the thread
        if let Some(thread) = self.thread.take() {
            let _ = thread.join();
        }
    }
}

fn run(mut sim: Sim, sink: Sink, speed: f64, inbox: Receiver<Message>, wakes: Arc<AtomicU64>) {
    let mut publisher = Publisher::new(sink);
    publisher.publish(sim.snapshot());
    let (mut last_publish, mut last_wake) = (Instant::now(), Instant::now());
    // A change that waits for its turn, so snapshots are never closer than TICK.
    let mut pending = false;
    loop {
        let wait = if pending {
            Some(TICK.saturating_sub(last_publish.elapsed()))
        } else if sim.moving() {
            Some(TICK)
        } else {
            None
        };
        let message = match wait {
            None => match inbox.recv() {
                Ok(m) => Some(m),
                Err(_) => return,
            },
            Some(wait) => match inbox.recv_timeout(wait) {
                Ok(m) => Some(m),
                Err(RecvTimeoutError::Timeout) => None,
                Err(RecvTimeoutError::Disconnected) => return,
            },
        };
        wakes.fetch_add(1, Ordering::Relaxed);
        let now = Instant::now();
        if sim.moving() {
            // A long gap (the computer slept) counts as half a second.
            sim.advance((now - last_wake).min(Duration::from_millis(500)).as_secs_f64() * speed);
        }
        last_wake = now;
        match message {
            Some(Message::Command(command)) => sim.command(command),
            Some(Message::Scene(scene, hold)) => sim.scene(scene, hold),
            None => {}
        }
        if last_publish.elapsed() >= TICK {
            publisher.publish(sim.snapshot());
            last_publish = now;
            pending = false;
        } else {
            pending = true;
        }
    }
}

#[cfg(test)]
mod tests;
