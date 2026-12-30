//! `demo --idle <seconds>`: the cost of each page while nothing happens. For each of the four pages it opens the page
//! (a click on the side bar), lets it settle for a second, then waits `seconds` and prints the CPU time the process
//! used meanwhile. Only single-shot timers run, so what is measured is the app. The numbers are from the machine the
//! demo runs on (macOS in development), not from Windows.

use acetrainer_app::{App, Target};
use slint::platform::{PointerEventButton, WindowEvent};
use slint::{LogicalPosition, Timer};
use std::time::Duration;

const PAGES: [(i32, &str); 4] = [(1, "routes"), (2, "trips"), (3, "camera"), (4, "settings")];

/// CPU seconds this process has used, from `ps` (10 ms steps on macOS).
fn cpu_seconds() -> f64 {
    let out = std::process::Command::new("ps")
        .args(["-o", "time=", "-p", &std::process::id().to_string()])
        .output()
        .expect("cannot run ps");
    String::from_utf8_lossy(&out.stdout)
        .trim()
        .split(':')
        .fold(0.0, |total, part| total * 60.0 + part.parse::<f64>().unwrap_or(0.0))
}

fn open(app: &App, page: i32) {
    if let Some((x, y)) = app.center(Target::Nav(page)) {
        let position = LogicalPosition::new(x, y);
        app.with_window(|w| {
            w.dispatch_event(WindowEvent::PointerMoved { position });
            w.dispatch_event(WindowEvent::PointerPressed {
                position,
                button: PointerEventButton::Left,
            });
            w.dispatch_event(WindowEvent::PointerReleased {
                position,
                button: PointerEventButton::Left,
            });
            w.dispatch_event(WindowEvent::PointerExited);
        });
    }
}

/// Opens the pages one after the other; each is measured for `seconds`.
pub fn start(app: App, seconds: u64) {
    println!("idle: {seconds} s on each page, CPU time of this process (not Windows)");
    next(app, seconds, 0);
}

fn next(app: App, seconds: u64, i: usize) {
    let Some(&(page, name)) = PAGES.get(i) else {
        let _ = slint::quit_event_loop();
        return;
    };
    open(&app, page);
    Timer::single_shot(Duration::from_secs(1), move || {
        let before = cpu_seconds();
        Timer::single_shot(Duration::from_secs(seconds), move || {
            let used = cpu_seconds() - before;
            println!("idle  {name:<9} {:.2} s of CPU in {seconds} s", used);
            next(app, seconds, i + 1);
        });
    });
}
