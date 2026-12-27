// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Strings of Settings > Mức dùng (v0.1.0, F12).
import i18n from '../../i18n';

const vi = {
  period: 'Khoảng thời gian',
  periods: {
    today: 'Hôm nay',
    yesterday: 'Hôm qua',
    this_week: 'Tuần này',
    last_week: 'Tuần trước',
    this_month: 'Tháng này',
    last_month: 'Tháng trước',
    last_3_months: '3 tháng qua',
    this_year: 'Năm nay',
  },
  groupBy: 'Xem theo',
  groups: {
    model: 'Model',
    provider: 'Nhà cung cấp',
    assistant: 'Trợ lý',
    chat: 'Cuộc trò chuyện',
    source: 'Nguồn',
  },
  kpi: {
    total: 'Tổng token',
    input: 'Token vào',
    output: 'Token ra',
    turns: 'Lượt trả lời',
    average: 'Trung bình mỗi lượt',
  },
  delta: {
    up: 'Tăng {{value}}% so với khoảng trước',
    down: 'Giảm {{value}}% so với khoảng trước',
    same: 'Không đổi so với khoảng trước',
  },
  estimatedBadge: 'ước tính',
  estimatedNote: 'Có lượt Model không báo số token, Eve ước tính. Những dòng này ghi "ước tính".',
  daily: 'Token mỗi ngày',
  dailyEmpty: 'Chưa có số liệu trong khoảng này.',
  table: 'Chi tiết',
  col: { name: 'Tên', input: 'Vào', output: 'Ra', total: 'Tổng', turns: 'Lượt' },
  unknown: 'Không rõ',
  core: 'Eve',
  other: 'Khác',
  sourceNames: { chat: 'Trò chuyện', team: 'Team', learning: 'Học', chatbot: 'Chatbot khách hàng', background: 'Việc nền', workflow: 'Quy trình', image: 'Ảnh đã vẽ (đếm số ảnh)' },
  learning: 'Eve học: {{tokens}} token ({{runs}} lần)',
  missing:
    'Chưa tính: các lượt gọi Model trước khi Eve bắt đầu đếm (bản cũ) và Model không báo số token. Ảnh vẽ chỉ được đếm theo số ảnh.',
  noMoney: 'Eve không giữ bảng giá nên trang này chỉ có token, không có tiền.',
  truncated: 'Có quá nhiều dòng nên chỉ tính một phần. Chọn khoảng ngắn hơn để xem đủ.',
  loadFailed: 'Không tải được số liệu.',
  loading: 'Đang tải…',
  empty: 'Chưa có lượt trả lời nào trong khoảng này.',
};

const en: typeof vi = {
  period: 'Period',
  periods: {
    today: 'Today',
    yesterday: 'Yesterday',
    this_week: 'This week',
    last_week: 'Last week',
    this_month: 'This month',
    last_month: 'Last month',
    last_3_months: 'Last 3 months',
    this_year: 'This year',
  },
  groupBy: 'Group by',
  groups: {
    model: 'Model',
    provider: 'Provider',
    assistant: 'Assistant',
    chat: 'Chat',
    source: 'Source',
  },
  kpi: {
    total: 'Total tokens',
    input: 'Tokens in',
    output: 'Tokens out',
    turns: 'Answers',
    average: 'Average per answer',
  },
  delta: {
    up: 'Up {{value}}% on the period before',
    down: 'Down {{value}}% on the period before',
    same: 'No change on the period before',
  },
  estimatedBadge: 'estimated',
  estimatedNote: 'Some Model calls gave no token count, so Eve estimated it. Those rows say "estimated".',
  daily: 'Tokens per day',
  dailyEmpty: 'Nothing yet in this period.',
  table: 'Details',
  col: { name: 'Name', input: 'In', output: 'Out', total: 'Total', turns: 'Answers' },
  unknown: 'Unknown',
  core: 'Eve',
  other: 'Other',
  sourceNames: { chat: 'Chat', team: 'Team', learning: 'Learning', chatbot: 'Customer chatbots', background: 'Background jobs', workflow: 'Workflows', image: 'Pictures drawn (counted by number)' },
  learning: 'Eve learning: {{tokens}} tokens ({{runs}} passes)',
  missing:
    'Not counted: Model calls made before Eve started counting them (older versions) and Models that report no tokens. Pictures are counted by number only.',
  noMoney: 'Eve keeps no price list, so this page shows tokens only, not money.',
  truncated: 'There were too many rows, so only part is counted. Pick a shorter period to see all.',
  loadFailed: 'Could not load the figures.',
  loading: 'Loading…',
  empty: 'No answers in this period yet.',
};

i18n.addResourceBundle('vi', 'translation', { usage: vi }, true, false);
i18n.addResourceBundle('en', 'translation', { usage: en }, true, false);
