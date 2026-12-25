// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//! What the window itself says, outside Eve's pages: tray menu, notices, waiting and error page.

use serde_json::Value;

pub struct Words {
    pub open: &'static str,
    pub lock: &'static str,
    pub settings: &'static str,
    pub quit: &'static str,
    /// Asked before Eve ends while a meeting is being recorded.
    pub recording: &'static str,
    pub starting: &'static str,
    pub stopped: &'static str,
    pub view: &'static str,
    pub later: &'static str,
    pub again: &'static str,
    pub done: &'static str,
    pub minutes: [(&'static str, &'static str); 4],
}

const VI: Words = Words {
    open: "Mở Eve",
    lock: "Khoá Eve",
    settings: "Cài đặt",
    quit: "Thoát hẳn",
    recording: "Eve đang ghi âm một cuộc họp. Thoát bây giờ thì việc ghi dừng lại, phần đã ghi vẫn được giữ.\n\nVẫn thoát?",
    starting: "Eve đang khởi động",
    stopped: "Eve đang dừng",
    view: "Xem",
    later: "Để sau",
    again: "Nhắc lại sau",
    done: "Đã xong",
    minutes: [("10", "10 phút"), ("30", "30 phút"), ("60", "1 giờ"), ("240", "4 giờ")],
};

const EN: Words = Words {
    open: "Open Eve",
    lock: "Lock Eve",
    settings: "Settings",
    quit: "Quit",
    recording: "Eve is recording a meeting. If you quit now the recording stops; what was recorded is kept.\n\nQuit anyway?",
    starting: "Eve is starting",
    stopped: "Eve is stopped",
    view: "View",
    later: "Later",
    again: "Remind me in",
    done: "Done",
    minutes: [("10", "10 minutes"), ("30", "30 minutes"), ("60", "1 hour"), ("240", "4 hours")],
};

pub fn words(english: bool) -> &'static Words {
    if english { &EN } else { &VI }
}

/// The line under the pointer in the tray menu: "Eve đang chạy · 160 MB · CPU dưới 1%".
pub fn running(english: bool, memory: u64, cpu: f64) -> String {
    match (english, cpu < 1.0) {
        (false, true) => format!("Eve đang chạy · {memory} MB · CPU dưới 1%"),
        (false, false) => format!("Eve đang chạy · {memory} MB · CPU {cpu:.0}%"),
        (true, true) => format!("Eve is running · {memory} MB · CPU under 1%"),
        (true, false) => format!("Eve is running · {memory} MB · CPU {cpu:.0}%"),
    }
}

/// What the waiting page says for each step the server tells about.
pub fn phase(english: bool, phase: &str) -> &'static str {
    match (phase, english) {
        ("backup", false) => "Đang sao lưu trước khi nâng cấp",
        ("backup", true) => "Backing up before the upgrade",
        ("upgrade", false) => "Đang chuẩn bị dữ liệu",
        ("upgrade", true) => "Preparing the data",
        ("restore", false) => "Đang khôi phục bản sao lưu",
        ("restore", true) => "Restoring the backup",
        (_, false) => "Đang khởi động",
        (_, true) => "Starting",
    }
}

/// Why Eve did not start, in words, from the server's short code.
pub fn reason(english: bool, state: &Value) -> String {
    let number = |name: &str| state[name].as_i64().unwrap_or(0);
    let name = |name: &str| state[name].as_str().unwrap_or("").chars().take(20).collect::<String>();
    let version = |field: &str| match name(field) {
        known if known.is_empty() => known,
        known => format!(" ({known})"),
    };
    let kind = if state["phase"] == "failed" { state["reason"].as_str().unwrap_or("") } else { "" };
    match (kind, english) {
        ("disk", false) => format!("ổ đĩa sắp đầy, còn {} MB. Eve cần ít nhất {} MB trống. Dữ liệu vẫn còn nguyên.", number("free_mb"), number("need_mb").max(1)),
        ("disk", true) => format!("the disk is nearly full, {} MB left. Eve needs at least {} MB. The data is untouched.", number("free_mb"), number("need_mb").max(1)),
        ("private", false) => format!("thư mục dữ liệu ({}) chưa kín: nó hoặc một tệp trong đó thuộc tài khoản Windows khác. Eve chưa mở dữ liệu. Cách xử lý ở mục Dữ liệu của hướng dẫn trên trang tải về.", state["home"].as_str().unwrap_or("")),
        ("private", true) => format!("the data folder ({}) is not private: it or a file in it belongs to another Windows account. Eve did not open the data. The Data section of the guide on the download page says what to do.", state["home"].as_str().unwrap_or("")),
        ("away", false) => format!("không thấy ổ đĩa chứa dữ liệu ({}). Gắn lại ổ đó rồi bấm Thử lại.", state["home"].as_str().unwrap_or("")),
        ("away", true) => format!("the disk with the data is not there ({}). Connect it, then press Try again.", state["home"].as_str().unwrap_or("")),
        ("key", false) => "không tìm thấy khoá mã hoá trong thư mục keys. Mở thư mục dữ liệu, chép Tệp khoá khôi phục (eve-tep-khoa-khoi-phuc-….json) vào đó rồi bấm Khôi phục bản sao lưu.".into(),
        ("key", true) => "the encryption key is missing from the keys folder. Open the data folder, copy the recovery key file (eve-tep-khoa-khoi-phuc-….json) into it, then press Restore a backup.".into(),
        ("newer", false) => format!("dữ liệu đã được mở bằng một bản Eve{} mới hơn bản đang cài. Cần cập nhật Eve. Dữ liệu vẫn còn nguyên.", version("data")),
        ("newer", true) => format!("the data was opened by a newer Eve{} than this one. Update Eve. The data is untouched.", version("data")),
        ("no_backup", false) => "chưa có bản sao lưu nào dùng được trong thư mục backups. Nếu khoá trong thư mục keys không còn đúng, chép Tệp khoá khôi phục (eve-tep-khoa-khoi-phuc-….json) vào thư mục dữ liệu rồi bấm Khôi phục bản sao lưu.".into(),
        ("no_backup", true) => "there is no usable backup in the backups folder. If the keys in the keys folder are no longer right, copy the recovery key file (eve-tep-khoa-khoi-phuc-….json) into the data folder, then press Restore a backup.".into(),
        ("data", false) => "không mở được dữ liệu. Eve đã tự thử lại 3 lần. Chi tiết nằm trong nhật ký.".into(),
        ("data", true) => "the data could not be opened. Eve tried again 3 times. The log has the details.".into(),
        (_, false) => "phần xử lý của Eve dừng đột ngột. Eve đã tự thử lại 3 lần. Chi tiết nằm trong nhật ký.".into(),
        (_, true) => "Eve's server stopped unexpectedly. Eve tried again 3 times. The log has the details.".into(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn says_why_eve_did_not_start() {
        let full = json!({"phase": "failed", "reason": "disk", "free_mb": 90, "need_mb": 1024});
        assert!(reason(false, &full).contains("còn 90 MB. Eve cần ít nhất 1024 MB"));
        // A server that ended after it had started left another phase behind.
        assert!(reason(false, &json!({"phase": "serving", "reason": "disk"})).contains("đột ngột"));
        let away = json!({"phase": "failed", "reason": "away", "home": r"D:\EveBrain"});
        assert!(reason(false, &away).contains(r"(D:\EveBrain)"));
        assert!(running(false, 161, 0.4).ends_with("CPU dưới 1%"));
        assert!(running(true, 161, 12.6).ends_with("CPU 13%"));
    }
}
