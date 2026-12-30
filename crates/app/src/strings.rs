//! Every string the UI shows, in Vietnamese, in one place.

use acetrainer_core::Phase;

pub const HEADING: &str = "Ứng dụng đưa phi thuyền về điểm huấn luyện: Tiếng Việt có dấu — ắ ằ ẳ ẵ ặ ấ ầ ẩ ẫ ậ ế ề ể ễ ệ ố ồ ổ ỗ ộ ớ ờ ở ỡ ợ ứ ừ ử ữ ự đ Đ";
pub const START: &str = "Bắt đầu";
pub const STOP: &str = "Dừng lại";

pub fn phase(phase: &Phase) -> &'static str {
    match phase {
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

pub fn returns(used: u32, limit: u32) -> String {
    format!("Lượt quay về: {used}/{limit}")
}
