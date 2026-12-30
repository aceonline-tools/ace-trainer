//! The demo window: one value from a snapshot, a Vietnamese string, and a button that sends a command.
//!
//! `demo --probe <folder>` is the automation probe (for T4): without any Screen Recording or
//! Accessibility consent it sends a click and a key press to its own window with `dispatch_event`,
//! and saves what the software renderer drew with `take_snapshot` as PNG files in `<folder>`.

#[path = "../strings.rs"]
mod strings;

use acetrainer_core::{Command, Engine, MainButton, Snapshot};
use acetrainer_sim::SimEngine;
use slint::platform::{PointerEventButton, WindowEvent};
use slint::{ComponentHandle, LogicalPosition, SharedString};
use std::cell::Cell;
use std::path::{Path, PathBuf};
use std::rc::Rc;

slint::include_modules!();

thread_local!(static BUTTON: Cell<MainButton> = const { Cell::new(MainButton::Start) });

fn main() {
    let probe = std::env::args()
        .skip_while(|a| a != "--probe")
        .nth(1)
        .map(PathBuf::from);
    if let Some(folder) = &probe {
        std::fs::create_dir_all(folder).expect("cannot create the probe folder");
    }
    let ui = Demo::new().expect("cannot open the window");
    ui.set_heading(strings::HEADING.into());
    // The demo keeps its own files in the temporary folder, never in the user's data folder.
    let folder = std::env::temp_dir().join("acetrainer-demo");
    let engine = Rc::new(SimEngine::start(folder, {
        let weak = ui.as_weak();
        let probe = probe.clone();
        Box::new(move |snapshot: Snapshot| {
            let weak = weak.clone();
            let probe = probe.clone();
            // Runs on the UI thread; there is no timer, a change of the snapshot is the only wake-up.
            let _ = slint::invoke_from_event_loop(move || {
                let Some(ui) = weak.upgrade() else { return };
                show(&ui, &snapshot);
                if let Some(folder) = &probe {
                    probe_step(&ui, folder, &snapshot);
                }
            });
        })
    }));
    ui.on_action({
        let engine = engine.clone();
        move || {
            engine.send(if BUTTON.get() == MainButton::Start {
                Command::Start
            } else {
                Command::Stop
            });
        }
    });
    ui.on_stop({
        let engine = engine.clone();
        move || engine.send(Command::Stop)
    });
    ui.run().expect("the window failed");
}

fn show(ui: &Demo, snapshot: &Snapshot) {
    BUTTON.set(snapshot.main_button());
    ui.set_state(strings::phase(&snapshot.phase).into());
    ui.set_returns(strings::returns(snapshot.returns_used, snapshot.settings.returns).into());
    ui.set_action_text(SharedString::from(if snapshot.main_button() == MainButton::Start {
        strings::START
    } else {
        strings::STOP
    }));
}

/// Probe script, one step for each snapshot that arrives:
/// 1. first snapshot: save `1-idle.png`, click the button;
/// 2. the snapshot after the click: save `2-flying.png`, press the key "x";
/// 3. the snapshot after the key: save `3-idle-again.png` and quit.
fn probe_step(ui: &Demo, folder: &Path, snapshot: &Snapshot) {
    thread_local!(static STEP: Cell<u32> = const { Cell::new(0) });
    let step = STEP.with(|s| {
        s.set(s.get() + 1);
        s.get()
    });
    let window = ui.window();
    let name = ["1-idle.png", "2-flying.png", "3-idle-again.png"][step as usize - 1];
    save_png(ui, &folder.join(name));
    println!("probe step {step}: phase {:?} -> {name}", snapshot.phase);
    match step {
        1 => {
            let at = LogicalPosition::new(ui.get_button_x(), ui.get_button_y());
            window.dispatch_event(WindowEvent::PointerMoved { position: at });
            window.dispatch_event(WindowEvent::PointerPressed {
                position: at,
                button: PointerEventButton::Left,
            });
            window.dispatch_event(WindowEvent::PointerReleased {
                position: at,
                button: PointerEventButton::Left,
            });
        }
        2 => {
            window.dispatch_event(WindowEvent::KeyPressed { text: "x".into() });
            window.dispatch_event(WindowEvent::KeyReleased { text: "x".into() });
        }
        _ => {
            let _ = slint::quit_event_loop();
        }
    }
}

fn save_png(ui: &Demo, path: &Path) {
    let image = ui
        .window()
        .take_snapshot()
        .expect("the renderer cannot take a snapshot");
    let file = std::fs::File::create(path).expect("cannot create the PNG");
    let mut encoder = png::Encoder::new(std::io::BufWriter::new(file), image.width(), image.height());
    encoder.set_color(png::ColorType::Rgba);
    encoder.set_depth(png::BitDepth::Eight);
    encoder
        .write_header()
        .and_then(|mut w| w.write_image_data(image.as_bytes()))
        .expect("cannot write the PNG");
}
