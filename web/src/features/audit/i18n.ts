// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Strings of the security-audit panel and the sandbox state (v0.0.3 2F).
import i18n from '../../i18n';

const vi = {
  audit: {
    open: 'Mã cần kiểm tra',
    openNamed: 'Mã cần kiểm tra cho kỹ năng {{name}}',
    title: 'Mã nguồn cần kiểm tra bảo mật',
    lead: 'Tải lên bộ mã dạng .zip. Mã được giải nén vào thư mục làm việc riêng, ngoài Bộ não và tự xoá sau {{days}} ngày; giữ tối đa {{max}} bộ, tải thêm thì bộ cũ nhất bị xoá. Eve chỉ đọc mã và chạy lệnh trong hộp cát không có mạng; báo cáo được lưu vào Bộ não ở exports/security-audit/.',
    removed: 'Đã xoá bộ mã cũ nhất để giữ tối đa {{max}} bộ: {{names}}',
    model: 'Model cho các vai phụ (tìm lỗi, kiểm chứng)',
    modelHint: 'Các vai phụ chạy lần lượt, mỗi vai một lượt mới. Chọn Model rẻ hơn để giảm chi phí; Model không còn kết nối thì Eve dùng thứ tự sử dụng.',
    modelOrder: 'Theo thứ tự sử dụng',
    modelFailed: 'Không lưu được Model: {{message}}',
    upload: 'Tải lên .zip',
    uploading: 'Đang tải lên và giải nén…',
    tooBig: 'Tệp lớn hơn giới hạn {{size}}.',
    notZip: 'Chỉ nhận tệp .zip.',
    uploadFailed: 'Không tải lên được: {{message}}',
    loadFailed: 'Không tải được danh sách: {{message}}',
    empty: 'Chưa có bộ mã nào.',
    files: '{{count}} tệp · {{size}}',
    expires: 'Tự xoá {{when}}',
    start: 'Bắt đầu kiểm tra',
    startNamed: 'Bắt đầu kiểm tra bộ mã {{name}}',
    startDraft: '/security-audit Kiểm toán bảo mật đầy đủ bộ mã "{{name}}" (thư mục làm việc {{id}}).',
    delete: 'Xoá',
    deleteNamed: 'Xoá bộ mã {{name}}',
    deleteFailed: 'Không xoá được: {{message}}',
    close: 'Đóng',
    limit: 'Tối đa {{size}} một tệp.',
  },
  sandbox: {
    downShort: 'Hộp cát chưa chạy',
    ready: 'Hộp cát sẵn sàng: Python {{python}}, Node {{node}}, {{slots}} việc cùng lúc, không có mạng.',
    busy: 'Đang chạy {{busy}}/{{slots}} việc.',
    down: 'Hộp cát chưa chạy: kiểm tra mã và chạy tập lệnh của kỹ năng sẽ không dùng được. ({{detail}})',
    reasons: {
      windows: 'bản Eve cho Windows không có hộp cát',
      not_started: 'dịch vụ eve-sandbox chưa được bật trên máy chủ này',
      unreachable: 'dịch vụ eve-sandbox không nhận kết nối',
      no_answer: 'dịch vụ eve-sandbox không trả lời',
    },
    checking: 'Đang kiểm tra hộp cát…',
  },
};

const en: typeof vi = {
  audit: {
    open: 'Code to audit',
    openNamed: 'Code to audit for the skill {{name}}',
    title: 'Source code to audit',
    lead: 'Upload the code as a .zip. It is unpacked into its own workspace, outside the Brain, and deleted after {{days}} days; at most {{max}} are kept, and a new upload removes the oldest. Eve only reads the code and runs commands in the sandbox, which has no network; reports are saved in the Brain under exports/security-audit/.',
    removed: 'Removed the oldest code to keep at most {{max}}: {{names}}',
    model: 'Model for the helper roles (hunting, verifying)',
    modelHint: 'Helper roles run one after another, each in a fresh turn. Pick a cheaper Model to save cost; if it is no longer connected, Eve uses the order of use.',
    modelOrder: 'Follow the order of use',
    modelFailed: 'Could not save the Model: {{message}}',
    upload: 'Upload .zip',
    uploading: 'Uploading and unpacking…',
    tooBig: 'The file is larger than the {{size}} limit.',
    notZip: 'Only .zip files are accepted.',
    uploadFailed: 'Could not upload: {{message}}',
    loadFailed: 'Could not load the list: {{message}}',
    empty: 'No code uploaded yet.',
    files: '{{count}} files · {{size}}',
    expires: 'Deleted {{when}}',
    start: 'Start the audit',
    startNamed: 'Start the audit of {{name}}',
    startDraft: '/security-audit Run a full security audit of "{{name}}" (workspace {{id}}).',
    delete: 'Delete',
    deleteNamed: 'Delete the code {{name}}',
    deleteFailed: 'Could not delete: {{message}}',
    close: 'Close',
    limit: 'Up to {{size}} per file.',
  },
  sandbox: {
    downShort: 'The sandbox is not running',
    ready: 'Sandbox ready: Python {{python}}, Node {{node}}, {{slots}} jobs at once, no network.',
    busy: 'Running {{busy}}/{{slots}} jobs.',
    down: 'The sandbox is not running: code audits and skill scripts cannot run. ({{detail}})',
    reasons: {
      windows: 'Eve for Windows has no sandbox',
      not_started: 'the eve-sandbox service is not switched on on this server',
      unreachable: 'the eve-sandbox service refuses the connection',
      no_answer: 'the eve-sandbox service does not answer',
    },
    checking: 'Checking the sandbox…',
  },
};

i18n.addResourceBundle('vi', 'translation', vi, true, false);
i18n.addResourceBundle('en', 'translation', en, true, false);
