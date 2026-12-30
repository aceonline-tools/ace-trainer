//! From a `Snapshot` to the `View` the windows show. Pure, so it is tested without a window.

use crate::strings as s;
use crate::{ButtonKind, Tone, View};
use acetrainer_core::{Cards, Link, MainButton, Phase, Reason, Snapshot};

/// How many missiles the train view lists; the rest is one line ("and 2 more").
pub const MISSILE_ROWS: usize = 3;

pub fn missile_rows(snapshot: &Snapshot) -> Vec<String> {
    snapshot
        .missiles
        .iter()
        .take(MISSILE_ROWS)
        .map(|m| s::missile(&m.direction, m.away_m, m.seconds))
        .collect()
}

/// Why Start would not work now, or empty.
pub fn start_blocker(snapshot: &Snapshot) -> String {
    match &snapshot.link {
        Link::NotConnected(reason) => link_why(reason),
        Link::Connected if snapshot.settings.route.is_none() => s::NEED_ROUTE.into(),
        Link::Connected => String::new(),
    }
}

fn link_why(reason: &Reason) -> String {
    match reason {
        Reason::NoCharacterId => s::NEED_ID.into(),
        Reason::GameNotFound => s::GAME_NOT_FOUND.into(),
        Reason::Other(text) => text.clone(),
    }
}

pub fn view(snapshot: &Snapshot) -> View {
    let button = snapshot.main_button();
    let starting = button == MainButton::Start;
    let blocker = if starting {
        start_blocker(snapshot)
    } else {
        String::new()
    };
    let connected = snapshot.link == Link::Connected;
    let route = snapshot
        .settings
        .route
        .as_ref()
        .and_then(|id| snapshot.routes.iter().position(|r| &r.id == id));
    let route_name = route.map(|i| snapshot.routes[i].name.as_str());
    let (text, hotkey) = s::button(button);
    // Idle and not able to start: "not ready", with what to do about it.
    let not_ready = snapshot.phase == Phase::Idle && !snapshot.training && !blocker.is_empty();
    let (fix_hint, fix, fix_page) = if not_ready { fix_for(snapshot) } else { ("", "", 0) };

    let (has_progress, progress) = match snapshot.phase {
        Phase::Flying { progress } => (true, progress),
        _ => (false, 0.0),
    };
    let state_tone = match snapshot.phase {
        Phase::Stopped { .. } => Tone::Danger,
        Phase::Respawning => Tone::Warn,
        Phase::Arrived => Tone::Good,
        _ => Tone::Neutral,
    };
    let error = match &snapshot.phase {
        Phase::Stopped { error } => error.clone(),
        _ => String::new(),
    };

    let (cards, cards_tone) = match snapshot.cards {
        Cards::Unknown => (s::CARDS_UNKNOWN.to_string(), Tone::Neutral),
        Cards::Left(0) => (s::cards_value(0), Tone::Warn),
        Cards::Left(n) => (s::cards_value(n), Tone::Neutral),
    };
    let cards_note = if snapshot.card_worn {
        s::CARD_WORN
    } else if !snapshot.settings.use_cards {
        s::CARDS_OFF
    } else {
        ""
    };
    let limit = snapshot.settings.returns;
    let at_limit = snapshot.returns_used >= limit;

    let (has_hp, hp, hp_note, hp_low) = match snapshot.ship {
        Some(ship) => (
            true,
            s::hp_value(ship.hp),
            s::hp_note(ship.hp_max),
            ship.hp / f64::from(ship.hp_max.max(1)) < 0.3,
        ),
        None => (false, s::NO_VALUE.to_string(), String::new(), false),
    };
    let nearest = snapshot
        .missiles
        .first()
        .map(|m| s::missile(&m.direction, m.away_m, m.seconds))
        .unwrap_or_default();
    let missile_count = snapshot.missiles.len();

    View {
        connected,
        link: if connected { s::CONNECTED } else { s::NOT_CONNECTED }.into(),
        link_why: match &snapshot.link {
            Link::NotConnected(reason) => link_why(reason),
            Link::Connected => String::new(),
        }
        .into(),
        state: if not_ready {
            s::NOT_READY
        } else {
            s::phase(&snapshot.phase, snapshot.training)
        }
        .into(),
        state_tone,
        detail: if not_ready {
            fix_hint.to_owned()
        } else {
            s::detail(&snapshot.phase, snapshot.training, route_name, blocker.is_empty())
        }
        .into(),
        fix: fix.into(),
        fix_page,
        running: !starting,
        has_progress,
        progress,
        progress_text: if has_progress {
            s::percent(progress)
        } else {
            String::new()
        }
        .into(),
        route_index: route.map_or(-1, |i| i as i32),
        route_hint: if snapshot.routes.is_empty() {
            s::NO_ROUTES
        } else {
            s::PICK_ROUTE
        }
        .into(),
        route_enabled: starting && !snapshot.routes.is_empty(),
        cards: cards.into(),
        cards_note: cards_note.into(),
        cards_tone,
        returns: s::returns_value(snapshot.returns_used, limit).into(),
        returns_note: if at_limit { s::RETURNS_FULL } else { "" }.into(),
        returns_tone: if at_limit { Tone::Warn } else { Tone::Neutral },
        has_hp,
        hp: hp.into(),
        hp_note: hp_note.into(),
        hp_low,
        missile_count: missile_count as i32,
        missile_more: if missile_count > crate::view::MISSILE_ROWS {
            s::more_missiles(missile_count - crate::view::MISSILE_ROWS)
        } else {
            String::new()
        }
        .into(),
        nearest: nearest.into(),
        error_title: if error.is_empty() { "" } else { s::ERROR_TITLE }.into(),
        error: error.into(),
        button: text.into(),
        hotkey: hotkey.into(),
        hotkey_key: hotkey_key(button),
        button_kind: match button {
            MainButton::Start | MainButton::SaveRoute => ButtonKind::Primary,
            MainButton::Stop => ButtonKind::Danger,
            MainButton::GiveUpTrip => ButtonKind::Secondary,
        },
        button_enabled: blocker.is_empty(),
        reason: blocker.into(),
    }
}

/// What to tell the user, and the button that leads to the fix (words and page), when Start is blocked.
fn fix_for(snapshot: &Snapshot) -> (&'static str, &'static str, i32) {
    match &snapshot.link {
        Link::NotConnected(Reason::NoCharacterId) => (s::FIX_ID_HINT, s::FIX_ID, 4),
        Link::NotConnected(Reason::GameNotFound) => (s::FIX_GAME_HINT, "", 0),
        Link::NotConnected(Reason::Other(_)) => ("", "", 0),
        Link::Connected if snapshot.routes.is_empty() => (s::FIX_NO_ROUTES_HINT, s::FIX_RECORD, 1),
        Link::Connected => (s::FIX_ROUTE_HINT, "", 0),
    }
}

fn hotkey_key(button: MainButton) -> slint::SharedString {
    use slint::platform::Key;
    slint::SharedString::from(match button {
        MainButton::Start => Key::Home,
        MainButton::Stop => Key::F10,
        MainButton::SaveRoute => Key::F8,
        MainButton::GiveUpTrip => Key::F7,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use acetrainer_core::{Cards, Settings, Ship};

    fn connected() -> Snapshot {
        Snapshot {
            link: Link::Connected,
            settings: Settings {
                route: Some("a".into()),
                ..Settings::default()
            },
            ..Snapshot::default()
        }
    }

    #[test]
    fn start_is_off_with_a_reason_until_connected_and_a_route_is_chosen() {
        let v = view(&Snapshot::default());
        assert!(!v.button_enabled);
        assert_eq!(v.reason, s::NEED_ID);
        let mut snap = connected();
        snap.settings.route = None;
        assert_eq!(view(&snap).reason, s::NEED_ROUTE);
        let v = view(&connected());
        assert!(v.button_enabled && v.reason.is_empty());
    }

    #[test]
    fn running_locks_the_fields_and_shows_stop() {
        let mut snap = connected();
        snap.training = true;
        snap.phase = Phase::Flying { progress: 0.5 };
        let v = view(&snap);
        assert!(v.running && !v.route_enabled && v.button_enabled);
        assert_eq!((v.button.as_str(), v.hotkey.as_str()), (s::STOP, "F10"));
        assert_eq!(v.progress_text, "50%");
        assert!(v.has_progress);
    }

    #[test]
    fn cards_unknown_none_and_one_in_use() {
        let mut snap = connected();
        assert_eq!(view(&snap).cards, s::CARDS_UNKNOWN);
        snap.cards = Cards::Left(0);
        let v = view(&snap);
        assert_eq!((v.cards.as_str(), v.cards_tone), (s::CARDS_NONE, Tone::Warn));
        snap.cards = Cards::Left(4);
        snap.card_worn = true;
        let v = view(&snap);
        assert_eq!((v.cards.as_str(), v.cards_note.as_str()), ("4 thẻ", s::CARD_WORN));
    }

    #[test]
    fn returns_and_hp() {
        let mut snap = connected();
        snap.returns_used = 3;
        snap.ship = Some(Ship {
            map: 1,
            pos: [0.0; 3],
            hp: 250.0,
            hp_max: 1000,
        });
        let v = view(&snap);
        assert_eq!((v.returns.as_str(), v.returns_tone), ("3/3 lần", Tone::Warn));
        assert_eq!((v.hp.as_str(), v.hp_note.as_str()), ("250", "tối đa 1000"));
        assert!(v.hp_low);
    }

    #[test]
    fn missile_text_starts_with_a_capital_and_counts_the_rest() {
        assert_eq!(
            s::missile("sau bên trái", 420.4, Some(2.6)),
            "Sau bên trái · 420 m · 2,6 giây"
        );
        assert!(s::missile("phía trước", 90.0, None).ends_with("chưa nhắm tới"));
        assert!(s::missile("phía sau", 90.0, Some(12.4)).ends_with("12 giây"));
        assert!(s::missile("phía sau", 90.0, Some(1.14)).ends_with("1,1 giây"));
    }
}
