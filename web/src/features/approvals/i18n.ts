// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Strings of the "Phê duyệt" button and page (v0.0.3 Đợt 3, 3A). UI text stays neutral: Eve is
// used by many owners.
import i18n from '../../i18n';

const vi = {
  approvals: {
    button: 'Phê duyệt',
    buttonCount: 'Phê duyệt ({{count}} việc chờ)',
    tabs: 'Danh sách phê duyệt',
    tab: { pending: 'Chờ duyệt', done: 'Đã xử lý' },
    intro:
      'Chatbot ở mức Toàn quyền và các bước của Team không tự làm việc gửi ra ngoài hoặc không hoàn tác được. Chúng chờ ở đây cho tới khi bạn quyết. Lời nhắn trong chat không bao giờ duyệt thay bạn.',
    empty: 'Không có việc nào chờ duyệt.',
    emptyDone: 'Chưa có việc nào đã xử lý.',
    loadFailed: 'Không tải được danh sách phê duyệt.',
    kind: { action: 'Thao tác', plan: 'Kế hoạch', question: 'Câu hỏi' },
    from: 'Từ {{source}}',
    tool: 'Công cụ',
    arguments: 'Nội dung sẽ chạy đúng như sau',
    untrusted:
      'Yêu cầu này được viết từ tin nhắn của người ngoài. Đọc kỹ nội dung trước khi duyệt.',
    expires: 'Hết hạn {{when}}',
    approve: 'Duyệt',
    requestChanges: 'Yêu cầu sửa',
    reject: 'Từ chối',
    revoke: 'Thu hồi',
    notePlaceholder: 'Cần sửa gì?',
    reasonPlaceholder: 'Lý do (không bắt buộc)',
    send: 'Gửi',
    cancel: 'Huỷ',
    already: 'Việc này đã được xử lý ở nơi khác.',
    failed: 'Chưa xử lý được: {{message}}',
    result: 'Kết quả',
    note: 'Ghi chú',
    decidedBy: '{{who}} · {{when}}',
    status: {
      pending: 'Chờ duyệt',
      approved: 'Đã duyệt',
      running: 'Đang chạy',
      done: 'Đã chạy xong',
      failed: 'Chạy lỗi',
      rejected: 'Đã từ chối',
      changes_requested: 'Đã yêu cầu sửa',
      revoked: 'Đã thu hồi',
      superseded: 'Đã thay bằng yêu cầu mới',
      cancelled: 'Đã huỷ',
      expired: 'Hết hạn',
    },
  },
};

const en = {
  approvals: {
    button: 'Approvals',
    buttonCount: 'Approvals ({{count}} waiting)',
    tabs: 'Approval list',
    tab: { pending: 'Waiting', done: 'Handled' },
    intro:
      'Chatbots at Full power and Team steps never take an action that leaves Eve or cannot be undone by themselves. They wait here until you decide. A chat message never approves for you.',
    empty: 'Nothing is waiting for approval.',
    emptyDone: 'Nothing handled yet.',
    loadFailed: 'Could not load the approval list.',
    kind: { action: 'Action', plan: 'Plan', question: 'Question' },
    from: 'From {{source}}',
    tool: 'Tool',
    arguments: 'What will run, exactly',
    untrusted: 'This request was written from an outside person’s message. Read it carefully before approving.',
    expires: 'Expires {{when}}',
    approve: 'Approve',
    requestChanges: 'Request changes',
    reject: 'Reject',
    revoke: 'Revoke',
    notePlaceholder: 'What should change?',
    reasonPlaceholder: 'Reason (optional)',
    send: 'Send',
    cancel: 'Cancel',
    already: 'This was already handled elsewhere.',
    failed: 'Not done: {{message}}',
    result: 'Result',
    note: 'Note',
    decidedBy: '{{who}} · {{when}}',
    status: {
      pending: 'Waiting',
      approved: 'Approved',
      running: 'Running',
      done: 'Done',
      failed: 'Failed',
      rejected: 'Rejected',
      changes_requested: 'Changes requested',
      revoked: 'Revoked',
      superseded: 'Replaced by a newer request',
      cancelled: 'Cancelled',
      expired: 'Expired',
    },
  },
};

i18n.addResourceBundle('vi', 'translation', vi, true, false);
i18n.addResourceBundle('en', 'translation', en, true, false);
