#![forbid(unsafe_code)]
//! The simulated engine. T2 fills this in; for now it only answers Start and Stop so the UI has
//! something to show.

use acetrainer_core::{Command, Engine, Phase, Publisher, Sink, Snapshot};
use std::sync::mpsc::{Sender, channel};
use std::thread::{self, JoinHandle};

pub struct SimEngine {
    commands: Option<Sender<Command>>,
    thread: Option<JoinHandle<()>>,
}

impl SimEngine {
    /// Starts the engine's thread and delivers the first snapshot at once.
    pub fn start(sink: Sink) -> SimEngine {
        let (commands, inbox) = channel();
        let thread = thread::spawn(move || {
            let mut publisher = Publisher::new(sink);
            let mut snapshot = Snapshot::default();
            publisher.publish(snapshot.clone());
            while let Ok(command) = inbox.recv() {
                match command {
                    Command::Start => snapshot.phase = Phase::Flying { progress: 0.0 },
                    Command::Stop => snapshot.phase = Phase::Idle,
                    _ => {}
                }
                publisher.publish(snapshot.clone());
            }
        });
        SimEngine {
            commands: Some(commands),
            thread: Some(thread),
        }
    }
}

impl Engine for SimEngine {
    fn send(&self, command: Command) {
        if let Some(commands) = &self.commands {
            let _ = commands.send(command);
        }
    }
}

impl Drop for SimEngine {
    fn drop(&mut self) {
        self.commands = None; // closes the channel, which ends the thread
        if let Some(thread) = self.thread.take() {
            let _ = thread.join();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::mpsc;

    #[test]
    fn delivers_first_snapshot_then_only_changes() {
        let (tx, rx) = mpsc::channel();
        let engine = SimEngine::start(Box::new(move |s| tx.send(s).unwrap()));
        assert_eq!(rx.recv().unwrap().phase, Phase::Idle);
        engine.send(Command::Start);
        engine.send(Command::Start); // changes nothing
        engine.send(Command::Stop);
        drop(engine);
        let phases: Vec<Phase> = rx.iter().map(|s| s.phase).collect();
        assert_eq!(phases, [Phase::Flying { progress: 0.0 }, Phase::Idle]);
    }
}
