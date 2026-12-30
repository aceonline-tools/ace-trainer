//! Every line the simulated engine writes for the user, in Vietnamese. Nothing else in this crate has such text.

pub const SEEDED_ROUTES: [&str; 3] = ["Vòng quanh đảo", "Đường bay uốn lượn", "Về bãi huấn luyện"];

pub const GAME_NOT_FOUND: &str = "Không tìm thấy trò chơi";

pub const STARTED: &str = "Bắt đầu huấn luyện";
pub const STOPPED: &str = "Đã dừng theo yêu cầu";
pub const WAITING: &str = "Chờ cửa sổ trò chơi lên trước";
pub const ARRIVED: &str = "Đã đến điểm huấn luyện";
pub const MISSILE: &str = "Có tên lửa lao tới phi thuyền";
pub const DIED: &str = "Phi thuyền bị bắn rơi, chờ hồi sinh";
pub const RESPAWNED: &str = "Đã hồi sinh, bay trở lại";
pub const LIMIT_REACHED: &str = "Đã quay về quá số lần cho phép";
pub const NO_CARDS: &str = "Trong túi đã hết thẻ ra vào";
pub const NO_TRIP_LEFT: &str = "Chưa ghi chuyến vào thành nào, nên không thể tự vào lại";
pub const CITY_PANEL: &str = "Đang nhận bảng thông báo trong thành";
pub const CITY_CARD_LOOK: &str = "Đang tìm thẻ ra vào trong túi";
pub const CITY_CARD_USED: &str = "Đã dùng một thẻ ra vào";
pub const CITY_WALK: &str = "Đang đi bộ đến nhân vật hướng dẫn";
pub const CITY_MAP: &str = "Đang mở bản đồ";
pub const CITY_BACK: &str = "Đang quay về bản đồ huấn luyện";

pub const NEED_ID: &str = "Chưa nhập mã nhân vật";
pub const NEED_GAME: &str = "Chưa kết nối với trò chơi";
pub const NEED_ROUTE: &str = "Chưa chọn đường bay";
pub const BUSY: &str = "Đang chạy, hãy dừng lại trước";
pub const NOT_RECORDING: &str = "Đang không ghi gì cả";
pub const BAD_NAME: &str = "Tên không hợp lệ";
pub const NO_SUCH_ROUTE: &str = "Không có đường bay này";
pub const BAD_ID: &str = "Mã nhân vật phải là số từ 1 đến 2147483647";
pub const BAD_LIMIT: &str = "Số lần quay về phải từ 1 đến 99";
pub const CARDS_NEED_TRIP: &str = "Muốn dùng thẻ, hãy ghi một chuyến vào thành trước";
pub const BAD_NUMBER: &str = "Số nằm ngoài giới hạn";
pub const NO_TRIPS_OF_CITY: &str = "Không có chuyến nào của thành này";
pub const CAMERA_NORMAL: &str = "Đã trả góc nhìn về bình thường";
pub const RECORDING_ROUTE: &str = "Đang ghi đường bay, hãy bay bằng tay";
pub const RECORDING_TRIP: &str = "Đang ghi chuyến vào thành, hãy đi bằng tay";
pub const TRIP_GIVEN_UP: &str = "Đã bỏ chuyến đang ghi";
pub const TRIP_SAVED: &str = "Đã lưu chuyến vào thành";
pub const CAMERA_NOT_CONNECTED: &str = "Chưa chỉnh được góc nhìn vì chưa kết nối với trò chơi";

pub const REPORT_FLIGHT_HEADER: &str = "thời gian x y z | hướng | con trỏ x y | phanh | dọc | lệch";
pub const REPORT_WALK_HEADER: &str = "Lần đi bộ cuối trong thành:";
pub const REPORT_WALK_COLUMNS: &str = "thời gian x y z | hướng x z | tới x z | trái | trượt | bấm tại";

pub fn route_saved(name: &str) -> String {
    format!("Đã lưu đường bay «{name}»")
}
pub fn route_renamed(name: &str) -> String {
    format!("Đã đổi tên đường bay thành «{name}»")
}
pub fn route_deleted(name: &str) -> String {
    format!("Đã xóa đường bay «{name}»")
}
pub fn route_too_short() -> String {
    "Đường bay quá ngắn, hãy bay thêm rồi lưu".to_owned()
}
pub fn flying_on(name: &str) -> String {
    format!("Đang bay theo đường «{name}»")
}
pub fn returns(used: u32, limit: u32) -> String {
    format!("Lần quay về thứ {used}/{limit}")
}
pub fn trips_forgotten(city: u32) -> String {
    format!("Đã xóa các chuyến vào thành {city}")
}
pub fn bad_files(kind: &str, names: &[String]) -> String {
    format!("Không đọc được {} tệp {kind}: {}", names.len(), names.join(", "))
}
pub fn not_saved(what: &str, error: &str) -> String {
    format!("Không lưu được {what}: {error}")
}
pub fn camera_held(fov: Option<f64>, distance: Option<f64>, angle: Option<f64>) -> String {
    let mut parts = Vec::new();
    if let Some(v) = fov {
        parts.push(format!("góc rộng {v:.0}"));
    }
    if let Some(v) = distance {
        parts.push(format!("khoảng cách {v:.0} m"));
    }
    if let Some(v) = angle {
        parts.push(format!("góc nghiêng {v:.0}°"));
    }
    format!("Đang giữ góc nhìn: {}", parts.join(", "))
}
pub fn flight_lines(ended: &str, points: usize, metres: f64, map: i64, from: [f64; 3], to: [f64; 3]) -> [String; 3] {
    [
        format!("Chuyến bay cuối: {ended}"),
        format!(
            "Đường bay: {points} điểm, {metres:.0} m, bản đồ {map}, từ {:?} đến {:?}",
            from.map(f64::round),
            to.map(f64::round)
        ),
        REPORT_FLIGHT_HEADER.to_owned(),
    ]
}
pub const FLIGHT_ENDED: &str = "đã đến nơi";

/// The directions of missiles, as the overlay would say them.
pub const DIRECTIONS: [&str; 4] = ["sau bên trái", "phía trước", "bên phải", "phía sau"];
pub const LOST_GAME: &str = "Mất kết nối với trò chơi giữa chừng";
