//! The demo: the real UI on the simulated game, plus a small strip of buttons to jump to every simulated scene.
//! Only this file knows `SimEngine`.
//!
//!     demo                   opens the windows
//!     demo --tour <folder>   drives them with pointer and key events, saves PNGs in <folder>, prints one line per
//!                            check, and exits with 1 if a check failed
//!     demo --idle <seconds>  opens each of the four pages and prints the CPU time used while it sits idle
//!     demo --state <name>    main, mini, fly or fly-mini: puts the app in that state and stays (for measuring)

mod idle;
mod tour;

use acetrainer_app::{App, DemoBar, sink};
use acetrainer_sim::{Scene, SimEngine};
use slint::{ComponentHandle, ModelRc, SharedString, VecModel};
use std::cell::RefCell;
use std::path::PathBuf;
use std::process::ExitCode;
use std::rc::Rc;

fn main() -> ExitCode {
    let tour_folder = std::env::args().skip_while(|a| a != "--tour").nth(1).map(PathBuf::from);
    let tour_folder_given = tour_folder.is_some();
    let idle_seconds: Option<u64> = std::env::args()
        .skip_while(|a| a != "--idle")
        .nth(1)
        .and_then(|s| s.parse().ok());
    // The demo keeps its own files in the temporary folder, never in the user's data folder.
    let data = std::env::temp_dir().join(if tour_folder.is_some() {
        "acetrainer-demo-tour"
    } else {
        "acetrainer-demo"
    });
    if tour_folder.is_some() {
        // The tour starts from the same files each time.
        let _ = std::fs::remove_dir_all(&data);
    }
    let engine: tour::Live = Rc::new(RefCell::new(Some(Rc::new(SimEngine::start(data.clone(), sink())))));
    let app = App::install(engine.borrow().clone().expect("just made"));

    let bar = DemoBar::new().expect("cannot open the window");
    bar.set_heading("DEMO ONLY: jump to a simulated state".into());
    bar.set_hold_text("Hold the state (it does not go on by itself)".into());
    bar.set_hold(true);
    let names: Vec<SharedString> = Scene::ALL.iter().map(|s| s.name().into()).collect();
    bar.set_scenes(ModelRc::new(VecModel::from(names)));
    bar.on_scene({
        let engine = engine.clone();
        let weak = bar.as_weak();
        move |name| {
            if let (Some(scene), Some(bar), Some(engine)) =
                (Scene::from_name(&name), weak.upgrade(), engine.borrow().as_ref())
            {
                engine.scene(scene, bar.get_hold());
            }
        }
    });
    bar.show().expect("cannot show the window");

    if let Some(seconds) = idle_seconds {
        idle::start(app.clone(), seconds);
    }
    if let Some(state) = std::env::args().skip_while(|a| a != "--state").nth(1) {
        idle::hold_state(app.clone(), engine.borrow().clone().expect("just made"), state);
    }
    // A tour that did not run to its end is a failure: it starts failed, and the tour clears it.
    let failed = Rc::new(std::cell::Cell::new(tour_folder.is_some()));
    let _tour = tour_folder.map(|folder| {
        tour::start(
            app.clone(),
            engine.clone(),
            bar.clone_strong(),
            folder,
            data,
            failed.clone(),
        )
    });
    slint::run_event_loop_until_quit().expect("the event loop failed");
    if tour_folder_given {
        if app.closes() == 0 {
            println!("FAIL  the app ended without a close request from the tour");
            failed.set(true);
        } else if failed.get() {
            println!("FAIL  the tour did not pass: a step failed, or a window was closed before the tour ended");
        } else {
            println!("ok    the close request in mini mode ended the app");
        }
    }
    drop(app);
    if failed.get() {
        ExitCode::FAILURE
    } else {
        ExitCode::SUCCESS
    }
}
