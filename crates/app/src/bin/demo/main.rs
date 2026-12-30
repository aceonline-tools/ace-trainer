//! The demo: the real UI on the simulated game, plus a small strip of buttons to jump to every simulated scene.
//! Only this file knows `SimEngine`.
//!
//!     demo                   opens the windows
//!     demo --tour <folder>   drives them with pointer and key events, saves PNGs in <folder>, prints one line per
//!                            check, and exits with 1 if a check failed

mod tour;

use acetrainer_app::{App, DemoBar, sink};
use acetrainer_sim::{Scene, SimEngine};
use slint::{ComponentHandle, ModelRc, SharedString, VecModel};
use std::path::PathBuf;
use std::process::ExitCode;
use std::rc::Rc;

fn main() -> ExitCode {
    let tour_folder = std::env::args().skip_while(|a| a != "--tour").nth(1).map(PathBuf::from);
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
    let engine = Rc::new(SimEngine::start(data, sink()));
    let app = App::install(engine.clone());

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
            if let (Some(scene), Some(bar)) = (Scene::from_name(&name), weak.upgrade()) {
                engine.scene(scene, bar.get_hold());
            }
        }
    });
    bar.show().expect("cannot show the window");

    let failed = Rc::new(std::cell::Cell::new(false));
    let _tour =
        tour_folder.map(|folder| tour::start(app.clone(), engine.clone(), bar.clone_strong(), folder, failed.clone()));
    slint::run_event_loop_until_quit().expect("the event loop failed");
    drop(app);
    if failed.get() {
        ExitCode::FAILURE
    } else {
        ExitCode::SUCCESS
    }
}
