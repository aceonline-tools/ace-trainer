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

// Pages: shared
pub const CANCEL: &str = "Hủy";
pub const KEEP: &str = "Giữ lại";
pub const DELETE: &str = "Xóa";
pub const RENAME: &str = "Đổi tên";
pub const SAVE_NAME: &str = "Lưu tên";
pub const BUSY_WHY: &str = "Đang chạy, hãy dừng lại trước";
pub const BUSY_ROUTE_WHY: &str = "Đang ghi đường bay, hãy lưu trước";
pub const BUSY_TRIP_WHY: &str = "Đang ghi chuyến vào thành, hãy bỏ chuyến trước";
pub const NEED_GAME_WHY: &str = "Chưa kết nối với trò chơi";

// Pages: routes
pub const RECORD_ROUTE: &str = "Ghi đường bay";
pub const RECORD_ROUTE_HINT: &str = "Bay bằng tay theo đường bạn muốn, rồi lưu lại.";
pub const ROUTE_NAME: &str = "Tên đường bay";
pub const ROUTE_LIST: &str = "Đường bay đã lưu";
pub const NO_ROUTES_HELP: &str = "Chưa có đường bay nào. Hãy ghi một đường bay, rồi nó sẽ hiện ở đây.";
pub const START_POINT: &str = "Điểm đầu";
pub const END_POINT: &str = "Điểm cuối";
pub const SHIP: &str = "Phi thuyền";
pub const SHIP_OTHER_MAP: &str = "Phi thuyền đang ở bản đồ khác";
pub const NAME_EMPTY: &str = "Hãy nhập tên";
pub const NAME_LONG: &str = "Tên dài quá, tối đa 80 ký tự";
pub const NAME_BAD: &str = "Tên có ký tự không dùng được";
pub const CHOSEN: &str = "Đang chọn";

pub fn recording_route(points: u32, metres: f64) -> String {
    // A figure and its unit never part at a line break.
    format!("Đang ghi: {points}\u{a0}điểm · {metres:.0}\u{a0}m")
}

pub fn route_info(metres: f64, points: usize) -> String {
    format!("{metres:.0} m · {points} điểm")
}

pub fn metres(m: f64) -> String {
    format!("{m:.0} m")
}

pub fn delete_route_ask(name: &str) -> String {
    format!("Xóa đường bay «{name}»?")
}

// Pages: city trips
pub const TRIPS_PURPOSE: &str = "Dạy ứng dụng đường đi trong thành, để nó tự dùng thẻ ra vào khi quay về.";
pub const RECORD_TRIP: &str = "Ghi chuyến vào thành";
pub const RECORD_TRIP_HINT: &str = "Mỗi thành cần một chuyến để dùng thẻ.";
pub const RECORDING_TRIP_NOW: &str = "Đang ghi, hãy đi bằng tay đến nhân vật hướng dẫn";
pub const FORGET_TRIP: &str = "Quên chuyến";
pub const NO_TRIP: &str = "Chưa ghi chuyến nào";

pub fn city_name(city: u32) -> String {
    format!("Thành {city}")
}

pub fn trip_count(n: u32) -> String {
    format!("Đã ghi {n} chuyến")
}

pub fn forget_trip_ask(city: u32) -> String {
    format!("Xóa các chuyến của thành {city}?")
}

// Pages: camera
pub const CAM_NAMES: [&str; 3] = ["Góc rộng", "Khoảng cách", "Góc nghiêng"];
pub const CAM_UNITS: [&str; 3] = ["°", "m", "°"];
pub const CAM_HINTS: [&str; 3] = [
    "Lớn hơn thì thấy nhiều hơn, nhỏ hơn thì phóng to. Trò chơi dùng khoảng 72°.",
    "Nhìn từ xa bao nhiêu xuống phi thuyền. 60 m là bình thường.",
    "88° nhìn thẳng xuống, 0° nhìn ngang, dưới 0° nhìn từ dưới lên.",
];
pub const CAM_NORMAL: &str = "Về góc nhìn bình thường";
pub const CAM_NOT_HELD: &str = "Chưa chỉnh góc nhìn nào";
pub const CAM_HOLD: &str = "Bật";
pub const NUMBER_BAD: &str = "Hãy nhập một số";

pub fn number_range(min: f64, max: f64) -> String {
    format!("Chỉ nhận số từ {min:.0} đến {max:.0}")
}

// Pages: settings
pub const SETUP_TITLE: &str = "Thiết lập";
pub const SETUP_NEXT: &str = "Việc tiếp theo";
pub const SETUP_DONE: &str = "Xong";
pub const SETUP_OPTIONAL: &str = "Không bắt buộc";
pub const STEP_ID: &str = "Nhập mã nhân vật";
pub const STEP_ROUTE: &str = "Ghi một đường bay";
pub const STEP_TRIP: &str = "Ghi chuyến vào thành";
pub const STEP_ID_GO: &str = "Nhập mã";
pub const STEP_ROUTE_GO: &str = "Đến Đường bay";
pub const STEP_TRIP_GO: &str = "Đến Vào thành";
pub const GENERAL: &str = "Chung";
pub const CHARACTER_ID: &str = "Mã nhân vật";
pub const CHARACTER_ID_HINT: &str = "Một số từ 1 đến 2147483647";
pub const ID_EMPTY: &str = "Hãy nhập mã nhân vật";
pub const ID_BAD: &str = "Mã nhân vật phải là số từ 1 đến 2147483647";
pub const RETURN_LIMIT: &str = "Số lần quay về tối đa";
pub const RETURN_LIMIT_HINT: &str = "Quá số lần này thì huấn luyện dừng";
pub const LIMIT_EMPTY: &str = "Hãy nhập số lần";
pub const LIMIT_BAD: &str = "Số lần quay về phải từ 1 đến 99";
pub const USE_CARDS: &str = "Dùng thẻ ra vào";
pub const USE_CARDS_HINT: &str = "Tự dùng thẻ khi quay về từ trong thành";
pub const CARDS_NEED_TRIP: &str = "Muốn dùng thẻ, hãy ghi một chuyến vào thành trước";
pub const OVERLAY: &str = "Chỗ hiện trạng thái trên màn hình";
pub const OVERLAY_NAMES: [&str; 7] = [
    "Tắt",
    "Trên bên trái",
    "Trên giữa",
    "Trên bên phải",
    "Dưới bên trái",
    "Dưới giữa",
    "Dưới bên phải",
];
pub const LOG_TITLE: &str = "Nhật ký";
pub const LOG_HINT: &str = "Dòng mới nhất ở trên";
pub const LOG_EMPTY: &str = "Chưa có gì trong nhật ký";
pub const COPY_REPORT: &str = "Sao chép báo cáo";
pub const COPIED: &str = "Đã sao chép";
pub const COPY_HINT: &str = "Có nhật ký và chuyến bay cuối. Không có tên, mã nhân vật hay đường dẫn.";
pub const ABOUT: &str = "Giới thiệu";
pub const ABOUT_LINE: &str = "Công cụ đi cùng trò chơi, chạy trên Windows.";

pub fn version() -> String {
    format!("AceTrainer {}", env!("CARGO_PKG_VERSION"))
}

pub fn log_more(shown: usize, all: usize) -> String {
    format!("Đang hiện {shown} dòng mới nhất trong {all}. Báo cáo có đủ cả.")
}

pub fn steps_found(n: usize) -> String {
    format!("Đã có {n} đường bay")
}

pub fn steps_trips(n: u32) -> String {
    format!("Đã ghi {n} chuyến")
}

/// "2:05" or "1:02:05".
pub fn clock(secs: f64) -> String {
    let t = secs.max(0.0) as u64;
    let (h, m, s) = (t / 3600, t / 60 % 60, t % 60);
    if h > 0 {
        format!("{h}:{m:02}:{s:02}")
    } else {
        format!("{m}:{s:02}")
    }
}

// The main view: not ready
pub const NOT_READY: &str = "Chưa sẵn sàng";
pub const FIX_ID_HINT: &str = "Nhập mã nhân vật để kết nối với trò chơi";
pub const FIX_ID: &str = "Nhập mã nhân vật";
pub const FIX_GAME_HINT: &str = "Hãy mở trò chơi lên, rồi thử lại";
pub const FIX_ROUTE_HINT: &str = "Chọn một đường bay để bay theo";
pub const FIX_NO_ROUTES_HINT: &str = "Hãy ghi một đường bay trước";
pub const FIX_RECORD: &str = "Ghi đường bay";

// The report to copy (no name, no ID, no path)
pub const REPORT_GAME: &str = "Trò chơi";
pub const REPORT_NOW: &str = "Bây giờ";
pub const REPORT_TRAINING_ON: &str = "huấn luyện bật";
pub const REPORT_TRAINING_OFF: &str = "huấn luyện tắt";
pub const REPORT_CAMERA: &str = "Góc nhìn";
pub const SETUP_TODO: &str = "Chưa làm";

pub fn report_ship(pos: [f64; 3], map: i64, hp: f64, hp_max: u32) -> String {
    format!(
        "Phi thuyền: vị trí [{:.0}, {:.0}, {:.0}], bản đồ {map}, máu {hp:.0}/{hp_max}",
        pos[0], pos[1], pos[2]
    )
}
