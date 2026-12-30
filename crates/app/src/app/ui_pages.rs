//! The four pages: what the windows' callbacks do, and how the page that is shown is brought up to date.
//! Only the page on screen is built and set; the others cost nothing. Each value is set only if it differs.

use super::*;
use slint::platform::Key;

/// A callback body that holds the app weakly (the windows are owned by the app).
macro_rules! cb {
    ($self:expr, |$app:ident $(, $arg:ident)*| $body:expr) => {{
        let me = $self.0.me.clone();
        move |$($arg),*| {
            if let Some(inner) = me.upgrade() {
                let $app = App(inner);
                $body;
            }
        }
    }};
}

impl App {
    pub(super) fn wire_pages(&self, w: &MainWindow) {
        let inner = &self.0;
        w.set_route_rows(inner.route_rows.clone().into());
        w.set_trip_rows(inner.trip_rows.clone().into());
        w.set_cam_rows(inner.cam_rows.clone().into());
        w.set_step_rows(inner.step_rows.clone().into());
        w.set_log_rows(inner.log_rows.clone().into());
        let names: Vec<SharedString> = s::OVERLAY_NAMES.iter().map(|n| SharedString::from(*n)).collect();
        w.set_overlay_names(Rc::new(VecModel::from(names)).into());

        w.on_check_name(|text, empty_ok| pages::check_name(&text, empty_ok).into());
        w.on_check_id(|text| pages::check_id(&text).into());
        w.on_check_limit(|text| pages::check_limit(&text).into());
        w.on_cam_check(|row, text| match pages::parse_camera(row.clamp(0, 2) as usize, &text) {
            Ok(_) => SharedString::new(),
            Err(why) => why.into(),
        });
        w.on_hotkey({
            let me = inner.me.clone();
            move |key, repeat| me.upgrade().is_some_and(|inner| App(inner).hotkey(&key, repeat))
        });
        w.on_page_changed(cb!(self, |app, page| app.page_changed(page)));
        w.on_go_page(cb!(self, |app, page| app.go_page(page)));
        w.on_go_step(cb!(self, |app, step| app.go_step(step)));

        w.on_route_record(cb!(self, |app| app.route_record()));
        w.on_route_rename(cb!(self, |app, id, name| app.route_rename(&id, &name)));
        w.on_route_delete(cb!(self, |app, id| app.route_delete(&id)));
        w.on_trip_record(cb!(self, |app| app.trip_record()));
        w.on_trip_forget(cb!(self, |app, city| app.trip_forget(city)));
        w.on_cam_toggle(cb!(self, |app, row, on| app.cam_toggle(row, on)));
        w.on_cam_slide(cb!(self, |app, row, pos| app.cam_slide(row, pos)));
        w.on_cam_release(cb!(self, |app, row| app.cam_release(row)));
        w.on_cam_commit(cb!(self, |app, row, text| app.cam_commit(row, &text)));
        w.on_cam_normal(cb!(self, |app| app.cam_normal()));
        w.on_set_id(cb!(self, |app, text| app.set_id(&text)));
        w.on_set_limit(cb!(self, |app, text| app.set_limit(&text)));
        w.on_set_cards(cb!(self, |app, on| app.send(Command::SetUseCards(on))));
        w.on_set_overlay(cb!(self, |app, i| app.set_overlay(i)));
        w.on_copy_report(cb!(self, |app| app.copy_report()));
    }

    pub(super) fn send(&self, command: Command) {
        self.0.sent.set(self.0.sent.get() + 1);
        self.0.engine.borrow().send(command);
    }

    // ---- Keys ----

    /// A key of the game's hotkeys. The F keys are always taken (so they never go into a text); Home is taken only
    /// when Start can run. Holding a key does the action once.
    fn hotkey(&self, key: &str, repeat: bool) -> bool {
        let is = |k: Key| key == SharedString::from(k).as_str();
        if is(Key::Home) {
            let ok = {
                let snap = self.0.last.borrow();
                snap.main_button() == MainButton::Start && view::start_blocker(&snap).is_empty()
            };
            if ok && !repeat {
                self.send(Command::Start);
            }
            ok
        } else if is(Key::F10) {
            let ok = self.0.last.borrow().main_button() == MainButton::Stop;
            if ok && !repeat {
                self.send(Command::Stop);
            }
            true
        } else if is(Key::F8) || is(Key::F7) {
            if !repeat {
                if is(Key::F8) {
                    self.route_record();
                } else {
                    self.trip_record();
                }
            }
            true
        } else {
            false
        }
    }

    // ---- Moving between pages ----

    fn page_changed(&self, _page: i32) {
        *self.0.cache.borrow_mut() = PageCache::default();
        self.refresh_page();
    }

    fn go_page(&self, page: i32) {
        let focus = page == 4 && self.0.last.borrow().settings.id == 0;
        if let Some(w) = self.0.main.borrow().as_ref() {
            w.set_page(page);
        }
        self.page_changed(page);
        if focus {
            self.focus_id();
        }
    }

    /// A setup step: the ID is a field on the settings page; the others are pages.
    fn go_step(&self, step: i32) {
        match step {
            0 => self.focus_id(),
            1 => self.go_page(1),
            _ => self.go_page(2),
        }
    }

    fn focus_id(&self) {
        if let Some(w) = self.0.main.borrow().as_ref() {
            w.invoke_focus_id();
        }
    }

    // ---- Routes ----

    fn typed_name(&self) -> String {
        match self.0.main.borrow().as_ref() {
            Some(w) if w.get_page() == 1 => w.get_typed_name().to_string(),
            _ => String::new(),
        }
    }

    /// F8 and the record button: start recording, or save with the typed name (an empty name gets the default).
    fn route_record(&self) {
        let snap = self.0.last.borrow();
        if matches!(snap.phase, Phase::RecordingRoute { .. }) {
            let typed = self.typed_name();
            if !pages::check_name(&typed, true).is_empty() {
                return;
            }
            let name = match typed.trim() {
                "" => pages::default_route_name(&snap),
                name => name.to_owned(),
            };
            self.send(Command::FinishRecordingRoute { name });
        } else if pages::record_blocker(&snap).is_empty() {
            self.send(Command::StartRecordingRoute);
        }
    }

    /// The dialogs name the route they were opened for; a route that is gone gets nothing.
    fn route_exists(&self, id: &str) -> bool {
        self.0.last.borrow().routes.iter().any(|r| r.id == id)
    }

    fn route_rename(&self, id: &str, name: &str) {
        if self.route_exists(id) && pages::check_name(name, false).is_empty() {
            self.send(Command::RenameRoute {
                id: id.to_owned(),
                name: name.trim().to_owned(),
            });
        }
    }

    fn route_delete(&self, id: &str) {
        if self.route_exists(id) {
            self.send(Command::DeleteRoute { id: id.to_owned() });
        }
    }

    // ---- City trips ----

    fn trip_record(&self) {
        let snap = self.0.last.borrow();
        if snap.phase == Phase::RecordingTrip {
            self.send(Command::CancelRecordingTrip);
        } else if pages::record_blocker(&snap).is_empty() {
            self.send(Command::StartRecordingTrip);
        }
    }

    /// The question names the city it was opened for, not a row.
    fn trip_forget(&self, city: i32) {
        let city = u32::try_from(city).ok();
        if city.is_some_and(|c| self.0.last.borrow().trips.iter().any(|t| t.city == c && t.count > 0)) {
            self.send(Command::ForgetTrip {
                city: city.unwrap_or_default(),
            });
        }
    }

    // ---- Camera ----

    /// Moving a value, or typing one, turns it on. Distance turns the angle on with it (as the Python app does).
    fn cam_turn_on(&self, row: usize) {
        let snap = self.0.last.borrow().clone();
        for r in [row].into_iter().chain((row == 1).then_some(2)) {
            if !pages::held(&snap, r).on {
                self.send(Command::SetCameraOn {
                    value: pages::CAMERA[r],
                    on: true,
                });
            }
        }
    }

    fn cam_toggle(&self, row: i32, on: bool) {
        let row = row.clamp(0, 2) as usize;
        self.send(Command::SetCameraOn {
            value: pages::CAMERA[row],
            on,
        });
        if row == 1 {
            self.send(Command::SetCameraOn {
                value: CameraValue::Angle,
                on,
            });
        }
    }

    fn set_wanted(&self, row: usize, number: f64) {
        let mut want = self.0.want.get();
        want[row] = Some(number);
        self.0.want.set(want);
    }

    /// The slider moved: the number follows at once on the screen; the engine gets it at most ten times a second,
    /// and the last one always (see `cam_release`).
    fn cam_slide(&self, row: i32, pos: f32) {
        let row = row.clamp(0, 2) as usize;
        let number = pages::from_pos(row, pos);
        if self.0.want.get()[row] == Some(number) {
            return;
        }
        let first = self.0.want.get()[row].is_none() && self.0.cam_pending.get().is_none();
        self.set_wanted(row, number);
        if let Some(model_row) = self.0.cam_rows.row_data(row) {
            self.0.cam_rows.set_row_data(
                row,
                CamRow {
                    pos,
                    text: pages::number_text(number).into(),
                    ..model_row
                },
            );
        }
        if first {
            self.cam_turn_on(row);
        }
        let now = Instant::now();
        let wait = self
            .0
            .cam_sent_at
            .get()
            .map(|at| CAMERA_EVERY.saturating_sub(now - at))
            .unwrap_or_default();
        if wait.is_zero() {
            self.cam_send(row, number);
        } else {
            self.0.cam_pending.set(Some((row, number)));
            if !self.0.cam_timer.running() {
                let me = self.0.me.clone();
                self.0.cam_timer.start(TimerMode::SingleShot, wait, move || {
                    if let Some(inner) = me.upgrade() {
                        App(inner).cam_flush();
                    }
                });
            }
        }
    }

    fn cam_send(&self, row: usize, number: f64) {
        self.0.cam_pending.set(None);
        self.0.cam_sent_at.set(Some(Instant::now()));
        self.send(Command::SetCamera {
            value: pages::CAMERA[row],
            number,
        });
    }

    fn cam_flush(&self) {
        if let Some((row, number)) = self.0.cam_pending.take() {
            self.cam_send(row, number);
        }
    }

    /// The pointer or key came up: the last number goes now, and the timer is gone.
    fn cam_release(&self, _row: i32) {
        self.0.cam_timer.stop();
        self.cam_flush();
    }

    fn cam_commit(&self, row: i32, text: &str) {
        let row = row.clamp(0, 2) as usize;
        if let Ok(number) = pages::parse_camera(row, text) {
            self.set_wanted(row, number);
            self.cam_turn_on(row);
            self.cam_send(row, number);
        }
    }

    fn cam_normal(&self) {
        self.0.want.set([None; 3]);
        self.send(Command::CameraNormal);
    }

    // ---- Settings ----

    fn set_id(&self, text: &str) {
        if let Ok(id) = pages::parse_id(text) {
            self.send(Command::SetCharacterId(id));
        }
    }

    fn set_limit(&self, text: &str) {
        if let Ok(n) = pages::parse_limit(text) {
            self.send(Command::SetReturnLimit(n));
        }
    }

    fn set_overlay(&self, i: i32) {
        if let Some(overlay) = usize::try_from(i).ok().and_then(|i| pages::OVERLAYS.get(i)) {
            self.send(Command::SetOverlay(*overlay));
        }
    }

    /// Copies the report, and says so for a moment.
    fn copy_report(&self) {
        let text = pages::report_text(&self.0.last.borrow());
        self.clipboard_set(&text);
        self.0.copied.set(true);
        let me = self.0.me.clone();
        self.0.copied_timer.start(TimerMode::SingleShot, COPIED_FOR, move || {
            if let Some(inner) = me.upgrade() {
                inner.copied.set(false);
                App(inner).refresh_page();
            }
        });
        self.refresh_page();
    }

    // ---- Bringing the page that shows up to date ----

    pub(super) fn refresh_page(&self) {
        let main = self.0.main.borrow();
        let Some(w) = main.as_ref() else { return };
        let snap = self.0.last.borrow();
        let mut c = self.0.cache.borrow_mut();
        match w.get_page() {
            1 => {
                let v = pages::routes_view(&snap);
                if c.routes_view.as_ref() != Some(&v) {
                    w.set_routes_view(v.clone());
                    c.routes_view = Some(v);
                }
                let key = (snap.routes.clone(), snap.settings.route.clone());
                if c.routes_key.as_ref() != Some(&key) {
                    sync(&self.0.route_rows, &pages::route_rows(&snap));
                    c.routes_key = Some(key);
                }
                self.refresh_map(w, &snap, &mut c);
            }
            2 => {
                let v = pages::trips_view(&snap);
                if c.trips_view.as_ref() != Some(&v) {
                    w.set_trips_view(v.clone());
                    c.trips_view = Some(v);
                }
                let rows = pages::trip_rows(&snap);
                if c.trip_rows != rows {
                    sync(&self.0.trip_rows, &rows);
                    c.trip_rows = rows;
                }
            }
            3 => {
                let v = CameraView {
                    note: if snap.camera_note.is_empty() {
                        s::CAM_NOT_HELD.into()
                    } else {
                        snap.camera_note.as_str().into()
                    },
                    held: !snap.camera_note.is_empty(),
                };
                if c.camera_view.as_ref() != Some(&v) {
                    w.set_camera_view(v.clone());
                    c.camera_view = Some(v);
                }
                let rows = pages::camera_rows(&snap, self.0.want.get());
                if c.cam_rows != rows {
                    sync(&self.0.cam_rows, &rows);
                    c.cam_rows = rows;
                }
            }
            4 => {
                let v = pages::settings_view(&snap, self.0.copied.get());
                if c.settings_view.as_ref() != Some(&v) {
                    w.set_settings_view(v.clone());
                    c.settings_view = Some(v);
                }
                let steps = pages::step_rows(&snap);
                if c.steps != steps {
                    sync(&self.0.step_rows, &steps);
                    c.steps = steps;
                }
                if c.log_key.as_ref() != Some(&snap.log) {
                    sync(&self.0.log_rows, &pages::log_rows(&snap));
                    c.log_key = Some(snap.log.clone());
                }
            }
            _ => {}
        }
    }

    /// The drawing of the route (or of the path being recorded) is rebuilt only when what it is made from changed;
    /// the ship is set on its own.
    fn refresh_map(&self, w: &MainWindow, snap: &Snapshot, c: &mut PageCache) {
        let recording = matches!(snap.phase, Phase::RecordingRoute { .. });
        let trail = self.0.trail.borrow();
        let chosen = snap
            .settings
            .route
            .as_ref()
            .and_then(|id| snap.routes.iter().find(|r| &r.id == id));
        let key = match (recording, chosen) {
            (true, _) => MapKey::Trail(trail.len(), trail.last().copied().unwrap_or_default()),
            (false, Some(r)) => MapKey::Route(r.id.clone(), r.points.clone()),
            (false, None) => MapKey::Nothing,
        };
        if c.map_key.as_ref() != Some(&key) {
            let drawing = match &key {
                MapKey::Trail(..) => map::draw(&trail),
                MapKey::Route(..) => chosen.and_then(|r| map::draw(&r.points)),
                MapKey::Nothing => None,
            };
            w.set_map(match &drawing {
                Some(d) => MapGeom {
                    commands: d.commands.as_str().into(),
                    aspect: d.aspect,
                    sx: d.start.0,
                    sy: d.start.1,
                    ex: d.end.0,
                    ey: d.end.1,
                    has: true,
                },
                None => MapGeom::default(),
            });
            c.drawing = drawing;
            c.map_key = Some(key);
            c.ship = None;
        }
        // The ship counts when it is on the map of the route (or when a route is being recorded).
        let ship = match (&c.drawing, snap.ship) {
            (Some(d), Some(ship)) if recording || chosen.is_some_and(|r| r.map == ship.map) => d.ship(ship.pos),
            _ => None,
        };
        let ship = match ship {
            Some((x, y)) => Ship2d { on: true, x, y },
            None => Ship2d::default(),
        };
        if c.ship.as_ref() != Some(&ship) {
            w.set_ship2d(ship.clone());
            c.ship = Some(ship);
        }
    }
}
