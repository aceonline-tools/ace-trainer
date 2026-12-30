//! Every string the UI shows, in Vietnamese, in one place. The words match `crates/sim/src/text.rs`:
//! "mã nhân vật" (ID), "đường bay" (route), "thẻ ra vào" (access card), "quay về" (return), "tên lửa" (missile).

use acetrainer_core::{CardUse, CityStep, MainButton, Phase};

// Navigation and fixed labels
pub const NAV_TRAIN: &str = "Huấn luyện";
pub const NAV_ROUTES: &str = "Đường bay";
pub const NAV_TRIPS: &str = "Vào thành";
pub const NAV_CAMERA: &str = "Góc nhìn";
pub const NAV_SETTINGS: &str = "Cài đặt";
pub const SOON_TITLE: &str = "Sắp có";
pub const SOON_LINE: &str = "Màn hình này chưa làm xong. Nó sẽ có trong bản tiếp theo.";
pub const MINI: &str = "Thu nhỏ";
pub const EXPAND: &str = "Mở rộng";
pub const ROUTE: &str = "Đường bay";
pub const LOCKED: &str = "Khóa khi đang chạy";
pub const CARDS: &str = "Thẻ ra vào";
pub const RETURNS: &str = "Quay về";
pub const HP: &str = "Máu phi thuyền";
pub const MISSILES: &str = "Tên lửa đang lao tới";
pub const NO_MISSILES: &str = "Không có tên lửa";
pub const PROGRESS: &str = "Tiến độ";

// Connection
pub const CONNECTED: &str = "Đã kết nối";
pub const NOT_CONNECTED: &str = "Chưa kết nối";
pub const NEED_ID: &str = "Chưa nhập mã nhân vật";
pub const GAME_NOT_FOUND: &str = "Không tìm thấy trò chơi";

// The main button and its keys
pub const START: &str = "Bắt đầu";
pub const STOP: &str = "Dừng lại";
pub const SAVE_ROUTE: &str = "Lưu đường bay";
pub const GIVE_UP_TRIP: &str = "Bỏ chuyến";
pub const NEED_ROUTE: &str = "Chưa chọn đường bay";
pub const PICK_ROUTE: &str = "Chọn đường bay";
pub const NO_ROUTES: &str = "Chưa có đường bay";

// Cards
pub const CARDS_UNKNOWN: &str = "Chưa biết";
pub const CARDS_NONE: &str = "Hết thẻ";
pub const CARD_WORN: &str = "Đang dùng 1 thẻ";
pub const CARDS_OFF: &str = "Không dùng thẻ";
pub const RETURNS_FULL: &str = "đã đủ số lần";
pub const RETURNS_UNIT: &str = "lần";

pub const ERROR_TITLE: &str = "Lý do";
pub const NO_VALUE: &str = "—";
/// The name given to a route saved with the main button, until a name can be typed (next task).
pub const NEW_ROUTE: &str = "Đường bay mới";

pub fn button(kind: MainButton) -> (&'static str, &'static str) {
    match kind {
        MainButton::Start => (START, "Home"),
        MainButton::Stop => (STOP, "F10"),
        MainButton::SaveRoute => (SAVE_ROUTE, "F8"),
        MainButton::GiveUpTrip => (GIVE_UP_TRIP, "F7"),
    }
}

/// The headline: what is going on now.
pub fn phase(phase: &Phase, training: bool) -> &'static str {
    match phase {
        Phase::Idle if training => "Đang chờ",
        Phase::Idle => "Đang nghỉ",
        Phase::WaitingForGame => "Chờ cửa sổ trò chơi",
        Phase::RecordingRoute { .. } => "Đang ghi đường bay",
        Phase::RecordingTrip => "Đang ghi chuyến vào thành",
        Phase::Flying { .. } => "Đang bay về",
        Phase::Arrived => "Đã đến nơi",
        Phase::Respawning => "Đã chết, chờ hồi sinh",
        Phase::CityTrip { .. } => "Đang đi trong thành",
        Phase::Stopped { .. } => "Đã dừng vì lỗi",
    }
}

/// The line under the headline. `route` is the name of the chosen route, if any.
pub fn detail(phase: &Phase, training: bool, route: Option<&str>, can_start: bool) -> String {
    match phase {
        Phase::Idle if training => "Huấn luyện đang bật, chưa có việc để làm".into(),
        Phase::Idle if can_start => "Sẵn sàng bay về điểm huấn luyện".into(),
        Phase::Idle | Phase::Arrived | Phase::Stopped { .. } => String::new(),
        Phase::WaitingForGame => "Hãy đưa cửa sổ trò chơi lên trước".into(),
        Phase::RecordingRoute { points, metres } => format!("Hãy bay bằng tay: {points} điểm, {metres:.0} m"),
        Phase::RecordingTrip => "Hãy đi bằng tay đến nhân vật hướng dẫn".into(),
        Phase::Flying { .. } => route.map_or_else(String::new, |r| format!("Theo đường «{r}»")),
        Phase::Respawning => "Sẽ tự bay lại sau khi hồi sinh".into(),
        Phase::CityTrip { step, card } => {
            let step = match step {
                CityStep::AcceptingPanel => "Nhận bảng thông báo",
                CityStep::UsingCard => match card {
                    CardUse::Looking => "Tìm thẻ ra vào trong túi",
                    CardUse::Using => "Dùng một thẻ ra vào",
                    CardUse::Worn => "Đang đeo thẻ ra vào",
                    CardUse::Off => "Vào thành",
                },
                CityStep::Walking => "Đi bộ đến nhân vật hướng dẫn",
                CityStep::OpeningMap => "Mở bản đồ",
                CityStep::GoingBack => "Quay về bản đồ huấn luyện",
            };
            step.into()
        }
    }
}

pub fn cards_value(n: u32) -> String {
    if n == 0 {
        CARDS_NONE.into()
    } else {
        format!("{n} thẻ")
    }
}

pub fn returns_value(used: u32, limit: u32) -> String {
    format!("{used}/{limit} {RETURNS_UNIT}")
}

pub fn hp_value(hp: f64) -> String {
    format!("{:.0}", hp.max(0.0))
}

pub fn hp_note(max: u32) -> String {
    format!("tối đa {max}")
}

pub fn percent(fraction: f32) -> String {
    format!("{:.0}%", (fraction.clamp(0.0, 1.0) * 100.0).round())
}

/// "Sau bên trái · 420 m · 3 giây". Without seconds the missile is not aimed at the ship now.
pub fn missile(direction: &str, away_m: f64, seconds: Option<f64>) -> String {
    let mut chars = direction.chars();
    let direction: String = chars
        .next()
        .into_iter()
        .flat_map(char::to_uppercase)
        .chain(chars)
        .collect();
    match seconds {
        // One decimal under 10 s, so two missiles that are 1 s apart can be told apart (comma, as in Vietnamese).
        Some(s) if s < 10.0 => format!(
            "{direction} · {away_m:.0} m · {} giây",
            format!("{s:.1}").replace('.', ",")
        ),
        Some(s) => format!("{direction} · {away_m:.0} m · {s:.0} giây"),
        None => format!("{direction} · {away_m:.0} m · chưa nhắm tới"),
    }
}

pub fn more_missiles(n: usize) -> String {
    format!("và {n} tên lửa khác")
}

pub fn new_route_name(n: usize) -> String {
    format!("{NEW_ROUTE} {n}")
}
