// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Strings of Eve Store (v0.1.24), kept beside the feature.
import i18n from "../../i18n";

const vi = {
  store: {
    search: "Tìm theo tên hoặc mô tả",
    refresh: "Làm mới danh mục",
    loadFailed: "Không tải được Eve Store: {{message}}",
    intro:
      "Trợ lý và kỹ năng làm sẵn. Mở một mục để xem nó sẽ thêm gì vào Bộ não này, rồi mới cài. Mọi thay đổi là một lần ghi của Bộ não nên Hoàn tác được.",
    bundled:
      "Đang dùng danh mục kèm theo Eve. Danh mục trên mạng chưa mở được: {{error}}",
    bundledNoError: "Đang dùng danh mục kèm theo Eve.",
    tabs: "Các mục của Eve Store",
    tab: { featured: "Khuyên dùng", agent: "Trợ lý", skill: "Kỹ năng" },
    allCategories: "Tất cả nhóm",
    category: "Nhóm",
    empty: "Chưa có mục nào ở đây.",
    noMatch: "Không có mục nào khớp.",
    count_agent_one: "{{count}} trợ lý",
    count_agent_other: "{{count}} trợ lý",
    count_skill_one: "{{count}} kỹ năng",
    count_skill_other: "{{count}} kỹ năng",
    hasCode: "Có mã chạy",
    hasCodeHint:
      "Gói này có tệp mã (script). Kỹ năng của nó được cài ở trạng thái tắt.",
    installed: "Đã cài",
    newVersion: "Có bản mới",
    open: "Xem và cài",
    openNamed: "Xem và cài {{name}}",
    update: "Cập nhật",
    updateNamed: "Cập nhật {{name}}",
    remove: "Gỡ",
    removeNamed: "Gỡ {{name}}",
    removeConfirmTitle: 'Gỡ "{{name}}"?',
    removeConfirm:
      "Eve xoá những gì gói này đã cài. Bản bạn đã tự thay bằng tên trùng được giữ lại. Mỗi lần xoá là một lần ghi của Bộ não nên Hoàn tác được.",
    removed: 'Đã gỡ "{{name}}"',
    removedKept: 'Đã gỡ "{{name}}". Còn giữ lại: {{kept}}',
    removeFailed: "Không gỡ được: {{message}}",
    installDone: 'Đã cài "{{name}}"',
    updateDone: 'Đã cập nhật "{{name}}"',
    switchedOff: "Kỹ năng đang tắt. Đọc mã rồi bật ở trang Kỹ năng.",
    skippedNote: "Bỏ qua {{count}} mục vì Bộ não đã có tên trùng.",
    close: "Đóng",
    dialog: {
      loading: "Đang đọc gói và kiểm tra mã kiểm tra…",
      failed: "Không mở được gói: {{message}}",
      author: "Tác giả",
      license: "Giấy phép",
      version: "Phiên bản",
      versionUpdate: "{{from}} lên {{to}}",
      size: "Dung lượng",
      digest: "Mã kiểm tra (sha256)",
      digestHint:
        "Eve chỉ cài khi gói tải về đúng mã này, đúng với danh mục. Mã này lệch thì không có gì được ghi.",
      adds: "Sẽ thêm vào Bộ não này",
      addsAgents: "Trợ lý",
      addsSkills: "Kỹ năng",
      moreItems: "và {{count}} mục khác",
      state: {
        new: "mới",
        mine: "sẽ được cập nhật",
        conflict: "đã có tên này, giữ bản của bạn, bỏ qua",
      },
      allExist:
        "Bộ não đã có mọi tên trong gói này do bạn tự tạo, nên không có gì để cài.",
      agentNote:
        "Trợ lý cài từ Eve Store được đánh dấu là nội dung của bên thứ ba: cuộc trò chuyện với trợ lý đó có thêm bảo vệ cho đến khi bạn tự lưu lại từ form.",
      codeTitle: "Gói có tệp mã",
      codeBody:
        "Các kỹ năng của gói này kèm tệp mã (script) sẽ chạy trong hộp cát khi bạn bật. Eve cài chúng ở trạng thái TẮT. Hãy đọc các tệp dưới đây ở trang Kỹ năng rồi mới bật.",
      codeCount: "{{count}} tệp mã",
      skipped:
        "{{count}} tệp không phải văn bản (ảnh, phông chữ, PDF) đã bỏ khỏi gói.",
      updateWarn:
        "Cập nhật ghi đè nội dung bạn đã sửa trong các mục của gói này (thẻ nhóm, ảnh đại diện và tài liệu của trợ lý được giữ). Hoàn tác được.",
      licenseTitle: "Giấy phép và nguồn",
      install: "Cài đặt",
      installing: "Đang cài…",
      updateBtn: "Cập nhật",
      cancel: "Huỷ",
      installFailed: "Không cài được: {{message}}",
    },
  },
};

const en = {
  store: {
    search: "Search by name or description",
    refresh: "Refresh the catalog",
    loadFailed: "Cannot load Eve Store: {{message}}",
    intro:
      "Ready-made assistants and skills. Open one to see what it adds to this Brain, then install. Every change is one write of the Brain, so it can be undone.",
    bundled:
      "Using the catalog that ships with Eve. The online catalog cannot be opened: {{error}}",
    bundledNoError: "Using the catalog that ships with Eve.",
    tabs: "Eve Store sections",
    tab: { featured: "Recommended", agent: "Assistants", skill: "Skills" },
    allCategories: "All categories",
    category: "Category",
    empty: "Nothing here yet.",
    noMatch: "Nothing matches.",
    count_agent_one: "{{count}} assistant",
    count_agent_other: "{{count}} assistants",
    count_skill_one: "{{count}} skill",
    count_skill_other: "{{count}} skills",
    hasCode: "Has code",
    hasCodeHint:
      "This pack has code files (scripts). Its skills are installed switched off.",
    installed: "Installed",
    newVersion: "Update available",
    open: "Review and install",
    openNamed: "Review and install {{name}}",
    update: "Update",
    updateNamed: "Update {{name}}",
    remove: "Remove",
    removeNamed: "Remove {{name}}",
    removeConfirmTitle: 'Remove "{{name}}"?',
    removeConfirm:
      "Eve deletes what this pack installed. Anything you replaced under the same name is kept. Each deletion is one write of the Brain, so it can be undone.",
    removed: 'Removed "{{name}}"',
    removedKept: 'Removed "{{name}}". Kept: {{kept}}',
    removeFailed: "Cannot remove: {{message}}",
    installDone: 'Installed "{{name}}"',
    updateDone: 'Updated "{{name}}"',
    switchedOff:
      "Skills are switched off. Read the code and switch them on in Skills.",
    skippedNote:
      "Skipped {{count}} items because the Brain already has that name.",
    close: "Close",
    dialog: {
      loading: "Reading the pack and checking its digest…",
      failed: "Cannot open the pack: {{message}}",
      author: "Author",
      license: "Licence",
      version: "Version",
      versionUpdate: "{{from}} to {{to}}",
      size: "Size",
      digest: "Digest (sha256)",
      digestHint:
        "Eve only installs when the downloaded pack has exactly this digest, the one in the catalog. If it differs nothing is written.",
      adds: "Will be added to this Brain",
      addsAgents: "Assistants",
      addsSkills: "Skills",
      moreItems: "and {{count}} more",
      state: {
        new: "new",
        mine: "will be updated",
        conflict: "name already exists, your version is kept, skipped",
      },
      allExist:
        "This Brain already has every name in this pack, made by you, so there is nothing to install.",
      agentNote:
        "Assistants installed from Eve Store are marked as third-party text: chats with them get extra protection until you save them again from the form.",
      codeTitle: "This pack has code files",
      codeBody:
        "The skills of this pack carry code files (scripts) that run in the sandbox once you switch them on. Eve installs them switched OFF. Read the files below in Skills before you switch them on.",
      codeCount: "{{count}} code files",
      skipped:
        "{{count}} files that are not text (images, fonts, PDF) were left out of the pack.",
      updateWarn:
        "Updating writes over what you edited in this pack's items (tags, avatar and documents of an assistant are kept). It can be undone.",
      licenseTitle: "Licence and source",
      install: "Install",
      installing: "Installing…",
      updateBtn: "Update",
      cancel: "Cancel",
      installFailed: "Cannot install: {{message}}",
    },
  },
};

i18n.addResourceBundle("vi", "translation", vi, true, false);
i18n.addResourceBundle("en", "translation", en, true, false);
