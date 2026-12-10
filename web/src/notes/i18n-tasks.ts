// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Strings of Task and Dataview in notes (v0.0.3 C7).
import i18n from '../i18n';

const vi = {
  tasks: {
    dv: {
      add: 'Việc',
      addText: 'Nội dung việc',
      addDue: 'Hạn (không bắt buộc)',
      addSave: 'Thêm',
      cancel: 'Huỷ',
      loading: 'Đang chạy truy vấn...',
      empty: 'Không có kết quả.',
      file: 'Ghi chú',
      bad: 'Truy vấn chưa chạy được: {{message}}',
      noJs: 'Khối dataviewjs (chạy mã JavaScript) không được hỗ trợ.',
      skipped: 'Bỏ qua dòng chưa hỗ trợ: {{lines}}',
      changed: 'Ghi chú đã thay đổi, tải lại rồi đánh dấu lại.',
      tick: 'Đánh dấu xong',
    },
    suggest: {
      label: 'Gợi ý cho việc',
      due: '📅 Hạn chót',
      scheduled: '⏳ Ngày dự kiến',
      start: '🛫 Ngày bắt đầu',
      high: '⏫ Ưu tiên cao',
      medium: '🔼 Ưu tiên vừa',
      low: '🔽 Ưu tiên thấp',
      today: 'Hôm nay',
      tomorrow: 'Ngày mai',
      weekend: 'Cuối tuần',
      nextWeek: 'Tuần sau',
      pick: 'Chọn ngày...',
    },
  },
};

const en: typeof vi = {
  tasks: {
    dv: {
      add: 'Task',
      addText: 'Task text',
      addDue: 'Due (optional)',
      addSave: 'Add',
      cancel: 'Cancel',
      loading: 'Running the query...',
      empty: 'No results.',
      file: 'Note',
      bad: 'The query could not run: {{message}}',
      noJs: 'dataviewjs blocks (JavaScript) are not supported.',
      skipped: 'Skipped lines not supported yet: {{lines}}',
      changed: 'The note changed; reload, then tick again.',
      tick: 'Mark done',
    },
    suggest: {
      label: 'Task suggestions',
      due: '📅 Due date',
      scheduled: '⏳ Scheduled date',
      start: '🛫 Start date',
      high: '⏫ High priority',
      medium: '🔼 Medium priority',
      low: '🔽 Low priority',
      today: 'Today',
      tomorrow: 'Tomorrow',
      weekend: 'This weekend',
      nextWeek: 'Next week',
      pick: 'Pick a date...',
    },
  },
};

i18n.addResourceBundle('vi', 'translation', vi, true, false);
i18n.addResourceBundle('en', 'translation', en, true, false);
