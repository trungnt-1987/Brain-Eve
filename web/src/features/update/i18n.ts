// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Strings of Hệ thống > Cập nhật (M9 PR11a, round 13; PR11b: update now, rollback, history).
import i18n from '../../i18n';

const vi = {
  update: {
    phone: {
      checkFailed: 'Lần kiểm tra gần nhất bị lỗi',
      stale: 'Đã lâu chưa kiểm tra bản mới',
      checkedAt: 'Kiểm tra lúc {{at}}',
      more: 'Khác',
      history: 'Các lần cập nhật',
      rollback: 'Quay về bản trước',
      details: 'Thông tin bản đang chạy',
    },
    running: {
      title: 'Bản đang chạy',
      version: 'Phiên bản',
      commit: 'Mã commit',
      built: 'Ngày build',
      unknown: 'Không rõ',
      release: 'bản phát hành {{tag}}',
      latest: 'Đang là bản mới nhất',
      newer: 'Có bản mới v{{version}}',
      noInfo: 'Chưa có thông tin bản phát hành',
    },
    news: {
      whatsNew: 'Có gì mới',
      more_one: 'Cập nhật lên bản mới nhất mang theo cả {{count}} bản trước nó. Xem đủ ở Lịch sử phiên bản.',
      more_other: 'Cập nhật lên bản mới nhất mang theo cả {{count}} bản trước nó. Xem đủ ở Lịch sử phiên bản.',
      before: 'Cần biết trước khi cập nhật',
      safety: 'Eve tự sao lưu dữ liệu và khoá trước khi chuyển. Nếu bản mới không chạy ổn trong 3 phút, Eve tự quay lại bản cũ cùng dữ liệu cũ; sau đó vẫn quay lại bản trước được trong 7 ngày.',
      migrations_one: 'Có {{count}} thay đổi cơ sở dữ liệu (migration).',
      migrations_other: 'Có {{count}} thay đổi cơ sở dữ liệu (migration).',
      noMigrations: 'Không có thay đổi cơ sở dữ liệu.',
      cut: 'Máy chủ chậm hơn cả {{count}} bản trong danh sách. Trang chỉ giữ {{count}} bản gần nhất, nên lưu ý của các bản cũ hơn không có ở đây: xem CHANGELOG.md trên GitHub trước khi cập nhật.',
      downtime: 'Eve build bản mới trong lúc vẫn chạy, rồi ngừng khoảng 1 đến 3 phút để chuyển (ước tính). Kênh nhắn tin nhận lại tin khi Eve chạy lại.',
      empty: 'Bản này không có ghi chú thay đổi.',
      updateNow: 'Cập nhật ngay',
    },
    apply: {
      until: "(đến {{time}})",
      sendFailed: "Không gửi được yêu cầu cập nhật.",
      warning: {
        no_buildx:
          "Máy chủ chưa có Docker buildx. Eve vẫn cập nhật được bằng trình build cũ, nhưng chậm hơn. Nên cài thêm gói docker-buildx-plugin (Docker CE) hoặc docker-buildx (docker.io của Ubuntu).",
      },
      blocked: {
        no_update: "Đang là bản mới nhất.",
        apply_missing:
          "Bước cập nhật của trình cập nhật chưa được cài trên máy chủ (eve-updater-apply). Hướng dẫn: docs/ops/trinh-cap-nhat.md",
        apply_unreadable:
          "Không đọc được tệp trạng thái của bước cập nhật. Chạy trên máy chủ: sudo systemctl start eve-updater-apply",
        no_folder: "Eve không ghi được vào thư mục yêu cầu của trình cập nhật.",
        needs_attention:
          "Lần cập nhật trước kết thúc không ổn. Xử lý trên máy chủ theo docs/ops/van-hanh.md mục 5.6, rồi mới cập nhật tiếp được.",
        repo_owner:
          "Kho mã trên máy chủ phải thuộc một tài khoản thường, không phải root.",
        no_signers:
          "Máy chủ chưa có khoá công khai để kiểm chữ ký tag (/etc/eve-updater/allowed_signers).",
        signers_unsafe:
          "Tệp khoá ký trên máy chủ không an toàn (phải thuộc root, chỉ root được sửa).",
        docker: "Trình cập nhật không điều khiển được Docker trên máy chủ.",
        not_signed:
          "Bản này chưa có chữ ký hợp lệ bằng khoá đã ghim trên máy chủ, nên không được cập nhật tự động.",
        running: "Đang có một lần cập nhật chạy.",
        pending: "Đã gửi yêu cầu, đang chờ trình cập nhật nhận.",
        cooldown: "Vừa có một lần cập nhật xong, bạn chờ 5 phút rồi làm tiếp.",
        not_latest:
          "Bản này không còn là bản mới nhất. Tải lại trang rồi thử lại.",
        no_rollback: "Không còn quay lại được bản trước.",
        internal: "Chưa cập nhật được lúc này.",
      },
      error: {
        not_latest: "Bản yêu cầu không phải bản mới nhất trên máy chủ.",
        not_signed: "Tag không có chữ ký hợp lệ bằng khoá đã ghim.",
        not_newer: "Bản yêu cầu không mới hơn bản đang chạy.",
        tree_dirty:
          "Có tệp trong kho mã trên máy chủ bị sửa tay, trình cập nhật không ghi đè.",
        no_space: "Máy chủ không đủ chỗ trống cho bản sao lưu.",
        layout_unsupported:
          "Thư mục dữ liệu của Eve không phải thư mục thường trình cập nhật ghi được, hoặc bản mới đổi chỗ để dữ liệu, nên không sao lưu và quay lại tự động được.",
        too_soon: "Lần trước vừa xong chưa đủ 5 phút.",
        rollback_unavailable:
          "Không còn quay lại được (kho mã đã đổi, hoặc đã quay lại rồi).",
        rollback_expired: "Đã quá 7 ngày kể từ lần cập nhật.",
        backup_missing: "Không còn bản sao lưu cần để quay lại.",
        needs_attention: "Lần trước kết thúc không ổn, cần xử lý trên máy chủ trước.",
        repo_owner: "Kho mã trên máy chủ thuộc root.",
        no_signers: "Máy chủ chưa có khoá để kiểm chữ ký.",
        signers_unsafe: "Tệp khoá ký trên máy chủ không an toàn.",
        docker: "Không điều khiển được Docker.",
        code_failed: "Không chuyển được mã sang bản mới.",
        build_failed: "Build bản mới bị lỗi. Eve vẫn chạy bản cũ.",
        stop_failed: "Không dừng được Eve.",
        backup_failed: "Sao lưu bị lỗi.",
        restore_failed: "Không phục hồi được dữ liệu.",
        start_failed: "Không khởi động được bản mới.",
        health_failed: "Bản mới không chạy ổn trong 3 phút.",
        wrong_version: "Bản mới chạy nhưng báo sai số phiên bản.",
        revert_failed: "Không tự quay lại được bản cũ.",
        interrupted: "Bị dừng giữa chừng (máy chủ tắt hoặc khởi động lại).",
        internal:
          "Trình cập nhật gặp lỗi. Xem nhật ký: journalctl -u eve-updater-apply",
      },
    },
    run: {
      title: { update: "Cập nhật lên {{to}}", rollback: "Quay lại {{to}}" },
      waitingTitle: "Đang gửi yêu cầu cập nhật",
      pending: "Đã gửi yêu cầu, trình cập nhật sẽ nhận trong giây lát.",
      starting: "Đang chờ trình cập nhật bắt đầu...",
      going:
        "Trình cập nhật đang làm. Bạn có thể để trang này mở, nó tự theo dõi.",
      offline: "Eve đang khởi động lại, trang tự kết nối lại khi Eve chạy.",
      notTaken:
        "Trình cập nhật chưa nhận yêu cầu. Kiểm tra eve-updater-apply.path trên máy chủ.",
      runbook:
        "Cần xử lý trên máy chủ: xem docs/ops/van-hanh.md, mục khôi phục sau cập nhật.",
      reload: "Tải lại trang",
      reloadHint: "Trang đang mở là của bản cũ. Tải lại để dùng bản mới.",
      result: {
        success: "Đã xong.",
        refused: "Trình cập nhật không thực hiện yêu cầu này.",
        failed: "Không thành công. Eve vẫn chạy bản cũ, dữ liệu không đổi.",
        reverted: "Không thành công. Eve đã tự quay lại bản cũ và dữ liệu cũ.",
        revert_failed: "Không thành công và chưa tự quay lại được bản cũ.",
        interrupted: "Bị dừng giữa chừng.",
      },
      step: {
        verify: "Kiểm tra bản phát hành và máy chủ",
        code: "Chuyển mã sang bản mới",
        build: "Build bản mới (Eve vẫn chạy)",
        stop: "Dừng Eve",
        backup: "Sao lưu dữ liệu và khoá",
        restore: "Phục hồi dữ liệu",
        start: "Chạy bản mới",
        health: "Kiểm tra sức khoẻ (tối đa 3 phút)",
        revert: "Quay lại bản cũ",
      },
      state: {
        pending: "chưa làm",
        running: "đang làm",
        done: "xong",
        failed: "lỗi",
        skipped: "bỏ qua",
      },
    },
    rollback: {
      title: "Quay lại bản trước",
      lead: "Quay về {{to}}, dùng được đến {{until}} (7 ngày sau lần cập nhật).",
      restores:
        "Bản mới có thay đổi cơ sở dữ liệu, nên dữ liệu sẽ trở về lúc sao lưu ({{time}}). Dữ liệu hiện tại được sao lưu riêng trên máy chủ trước, không mất hẳn.",
      keeps: "Bản mới không đổi cơ sở dữ liệu: chỉ đổi mã, dữ liệu giữ nguyên.",
      confirmTitle: "Quay lại {{to}}?",
      confirm: "Quay lại bản trước",
    },
    history: {
      title: "Nhật ký cập nhật trên máy này",
      none: "Chưa cập nhật lần nào từ trang này.",
      action: { update: "Cập nhật", rollback: "Quay lại" },
      result: {
        success: "Xong",
        refused: "Không thực hiện",
        failed: "Lỗi",
        reverted: "Đã tự quay lại",
        revert_failed: "Cần xử lý",
        interrupted: "Bị dừng",
      },
      count: "{{count}} lần",
      dataRestored: "đã phục hồi dữ liệu",
    },
    kind: {
      features: 'Tính năng',
      fixes: 'Sửa lỗi',
      security: 'Bảo mật',
      notes: 'Cần biết',
      other: 'Khác',
    },
    check: {
      title: 'Kiểm tra bản mới',
      lead: 'Trình cập nhật trên máy chủ tự kiểm tra mỗi ngày lúc 03:00 (giờ của máy chủ). Eve không tự hỏi Internet.',
      last: 'Lần kiểm tra gần nhất',
      never: 'Chưa kiểm tra lần nào',
      ok: 'Thành công',
      again: 'Kiểm tra lại',
      waiting: 'Đang chờ trình cập nhật kiểm tra...',
      slow: 'Trình cập nhật chưa trả lời. Kiểm tra dịch vụ eve-updater-check trên máy chủ.',
      done: 'Đã kiểm tra xong.',
      busy: 'Vừa kiểm tra xong, vui lòng thử lại sau ít giây.',
      failed: 'Không gửi được yêu cầu kiểm tra.',
      full: 'Trình cập nhật không nhận yêu cầu (thư mục yêu cầu đã đầy). Kiểm tra eve-updater-check.path trên máy chủ.',
      stale: 'Đã hơn hai ngày chưa kiểm tra. Bộ hẹn giờ eve-updater-check trên máy chủ có thể đã dừng.',
      error: {
        fetch_failed: 'Không lấy được dữ liệu từ GitHub (mạng hoặc quyền git của máy chủ). Thông tin bên dưới là của lần lấy được gần nhất.',
        no_branch: 'Kho mã trên máy chủ chưa có nhánh eve.',
        git_failed: 'Lệnh git trên máy chủ bị lỗi.',
        changelog_unreadable: 'Không đọc được ghi chú thay đổi của bản phát hành.',
        tag_rejected: 'Có tag phát hành bị bỏ qua vì không hợp lệ: tag không nằm sau bản phát hành trước, hoặc CHANGELOG của tag không có mục của bản đó. Có thể ai đó đã gắn tag sai. Xem nhật ký: journalctl -u eve-updater-check',
        tag_moved: 'Một tag phát hành trên GitHub đã bị chuyển sang commit khác. Trình cập nhật giữ tag cũ, không theo. Hãy kiểm tra ai đã đổi tag; xem nhật ký: journalctl -u eve-updater-check',
        internal: 'Trình cập nhật gặp lỗi. Xem nhật ký: journalctl -u eve-updater-check',
      },
    },
    missing: {
      title: 'Trình cập nhật chưa được cài',
      body: 'Eve vẫn chạy bình thường. Trình cập nhật là một dịch vụ riêng chạy trên máy chủ: nó kiểm tra bản mới và cập nhật Eve khi bấm "Cập nhật ngay". Container Eve không có quyền gì trên máy chủ.',
      guide: 'Hướng dẫn cài: docs/ops/trinh-cap-nhat.md',
      unreadable: 'Không đọc được tệp trạng thái của trình cập nhật. Chạy lại việc kiểm tra trên máy chủ: sudo systemctl start eve-updater-check',
    },
    timeline: {
      title: 'Lịch sử phiên bản',
      using: 'Đang dùng v{{version}}',
      hasNew: 'Có bản mới v{{version}}',
      upToDate: 'Đã mới nhất',
      none: 'Chưa có thông tin bản phát hành. Trình cập nhật ghi danh sách này sau lần kiểm tra đầu tiên.',
      current: 'Đang dùng',
      new: 'Mới',
      applied: {
        update: 'Đã cập nhật lên bản này: {{time}} · Thành công',
        rollback: 'Đã quay về bản này: {{time}} · Thành công',
      },
      pages: 'Trang lịch sử phiên bản',
      newer: 'Mới hơn',
      older: 'Cũ hơn',
      range: '{{from}}–{{to}} trên {{total}} bản',
    },
    loading: 'Đang tải thông tin cập nhật...',
    loadError: 'Không tải được thông tin cập nhật.',
    retry: 'Thử lại',
    dot: 'có bản mới',
  },
};

const en: typeof vi = {
  update: {
    phone: {
      checkFailed: 'The last check failed',
      stale: 'New versions were not checked lately',
      checkedAt: 'Checked {{at}}',
      more: 'More',
      history: 'Past updates',
      rollback: 'Go back to the previous version',
      details: 'About the running version',
    },
    running: {
      title: 'Running version',
      version: 'Version',
      commit: 'Commit',
      built: 'Built',
      unknown: 'Unknown',
      release: 'release {{tag}}',
      latest: 'Up to date',
      newer: 'Version {{version}} is out',
      noInfo: 'No release information yet',
    },
    news: {
      whatsNew: "What's new",
      more_one: 'Updating to the newest version also brings the {{count}} version before it. See them all in the version history.',
      more_other: 'Updating to the newest version also brings the {{count}} versions before it. See them all in the version history.',
      before: 'Good to know before you update',
      safety: "Eve backs up its data and keys before it switches. If the new version does not run well within 3 minutes, Eve goes back to the old version and the old data by itself; afterwards you can still go back for 7 days.",
      migrations_one: '{{count}} database change (migration).',
      migrations_other: '{{count}} database changes (migrations).',
      noMigrations: 'No database changes.',
      cut: 'The server is behind all {{count}} versions in the list. The page keeps only the newest {{count}}, so the notes of older versions are not here: read CHANGELOG.md on GitHub before you update.',
      downtime: 'Eve builds the new version while it keeps running, then stops for about 1 to 3 minutes to switch (estimate). Messaging channels get their messages again once Eve is back.',
      empty: 'This version has no release notes.',
      updateNow: 'Update now',
    },
    apply: {
      until: "(until {{time}})",
      sendFailed: "Could not send the update request.",
      warning: {
        no_buildx:
          "The server has no Docker buildx. Eve still updates with the classic builder, only slower. Install the docker-buildx-plugin package (Docker CE) or docker-buildx (Ubuntu's docker.io).",
      },
      blocked: {
        no_update: "Up to date.",
        apply_missing:
          "The updater's update step is not installed on the server (eve-updater-apply). Guide: docs/ops/trinh-cap-nhat.md",
        apply_unreadable:
          "The update step's state file cannot be read. On the server: sudo systemctl start eve-updater-apply",
        no_folder: "Eve cannot write to the updater's request folder.",
        needs_attention:
          "The last update did not end well. Fix it on the server with docs/ops/van-hanh.md section 5.6 before updating again.",
        repo_owner:
          "The checkout on the server must belong to an ordinary account, not root.",
        no_signers:
          "The server has no public key to check tag signatures (/etc/eve-updater/allowed_signers).",
        signers_unsafe:
          "The signing key file on the server is not safe (it must belong to root and only root may change it).",
        docker: "The updater cannot control Docker on the server.",
        not_signed:
          "This version has no valid signature by the key pinned on the server, so it is not updated automatically.",
        running: "An update is running.",
        pending: "Request sent, waiting for the updater to take it.",
        cooldown:
          "An update just finished; wait 5 minutes before the next one.",
        not_latest:
          "This is no longer the newest version. Reload the page and try again.",
        no_rollback: "Going back is no longer possible.",
        internal: "Cannot update right now.",
      },
      error: {
        not_latest: "The version asked for is not the newest on the server.",
        not_signed: "The tag has no valid signature by the pinned key.",
        not_newer: "The version asked for is not newer than the running one.",
        tree_dirty:
          "Files of the checkout on the server were changed by hand; the updater does not overwrite them.",
        no_space: "Not enough free space on the server for the backup.",
        layout_unsupported:
          "Eve's data folders are not plain folders the updater may write, or the new version moves the data, so backup and going back cannot be automatic.",
        too_soon: "Less than 5 minutes since the last run.",
        rollback_unavailable:
          "Going back is no longer possible (the checkout changed, or it went back already).",
        rollback_expired: "More than 7 days since the update.",
        backup_missing: "The backup needed to go back is gone.",
        needs_attention: "The last run did not end well; it needs fixing on the server first.",
        repo_owner: "The checkout on the server belongs to root.",
        no_signers: "The server has no key to check signatures.",
        signers_unsafe: "The signing key file on the server is not safe.",
        docker: "Docker cannot be controlled.",
        code_failed: "Could not switch the code to the new version.",
        build_failed:
          "Building the new version failed. Eve still runs the old one.",
        stop_failed: "Could not stop Eve.",
        backup_failed: "The backup failed.",
        restore_failed: "Could not restore the data.",
        start_failed: "Could not start the new version.",
        health_failed: "The new version did not run well within 3 minutes.",
        wrong_version:
          "The new version runs but reports the wrong version number.",
        revert_failed: "Could not go back to the old version by itself.",
        interrupted: "Cut short (the server was turned off or restarted).",
        internal:
          "The updater ran into an error. See its log: journalctl -u eve-updater-apply",
      },
    },
    run: {
      title: { update: "Updating to {{to}}", rollback: "Going back to {{to}}" },
      waitingTitle: "Sending the update request",
      pending: "Request sent; the updater takes it in a moment.",
      starting: "Waiting for the updater to start...",
      going:
        "The updater is working. You can keep this page open; it follows by itself.",
      offline: "Eve is restarting; the page reconnects once Eve runs.",
      notTaken:
        "The updater has not taken the request. Check eve-updater-apply.path on the server.",
      runbook:
        "Needs action on the server: see docs/ops/van-hanh.md, recovery after an update.",
      reload: "Reload the page",
      reloadHint:
        "This page is from the old version. Reload to use the new one.",
      result: {
        success: "Done.",
        refused: "The updater did not carry out this request.",
        failed:
          "Not successful. Eve still runs the old version; the data did not change.",
        reverted:
          "Not successful. Eve went back to the old version and the old data by itself.",
        revert_failed:
          "Not successful, and it could not go back to the old version by itself.",
        interrupted: "Cut short.",
      },
      step: {
        verify: "Check the release and the server",
        code: "Switch the code to the new version",
        build: "Build the new version (Eve keeps running)",
        stop: "Stop Eve",
        backup: "Back up data and keys",
        restore: "Restore the data",
        start: "Start the new version",
        health: "Health check (up to 3 minutes)",
        revert: "Go back to the old version",
      },
      state: {
        pending: "not started",
        running: "in progress",
        done: "done",
        failed: "failed",
        skipped: "skipped",
      },
    },
    rollback: {
      title: "Back to the previous version",
      lead: "Go back to {{to}}, possible until {{until}} (7 days after the update).",
      restores:
        "The new version changed the database, so the data goes back to the time of the backup ({{time}}). The current data is backed up separately on the server first; it is not lost.",
      keeps:
        "The new version did not change the database: only the code changes, the data stays.",
      confirmTitle: "Go back to {{to}}?",
      confirm: "Back to the previous version",
    },
    history: {
      title: "Update log on this server",
      none: "No update from this page yet.",
      action: { update: "Update", rollback: "Back" },
      result: {
        success: "Done",
        refused: "Not carried out",
        failed: "Failed",
        reverted: "Went back by itself",
        revert_failed: "Needs action",
        interrupted: "Cut short",
      },
      count: "{{count}} times",
      dataRestored: "data restored",
    },
    kind: {
      features: 'Features',
      fixes: 'Fixes',
      security: 'Security',
      notes: 'Good to know',
      other: 'Other',
    },
    check: {
      title: 'Check for a new version',
      lead: 'The updater on the server checks every day at 03:00 (server time). Eve itself never asks the Internet.',
      last: 'Last check',
      never: 'Never checked',
      ok: 'Succeeded',
      again: 'Check again',
      waiting: 'Waiting for the updater to check...',
      slow: 'The updater has not answered. Check the eve-updater-check service on the server.',
      done: 'Check finished.',
      busy: 'A check just ran; try again in a few seconds.',
      failed: 'Could not ask for a check.',
      full: 'The updater does not take requests (the request folder is full). Check eve-updater-check.path on the server.',
      stale: 'No check for more than two days. The eve-updater-check timer on the server may have stopped.',
      error: {
        fetch_failed: 'Could not reach GitHub (network or the server\'s git access). The information below is from the last time it worked.',
        no_branch: 'The checkout on the server has no eve branch.',
        git_failed: 'A git command on the server failed.',
        changelog_unreadable: 'The release notes could not be read.',
        tag_rejected: 'A release tag was left out as invalid: it does not come after the previous release, or its CHANGELOG has no section for it. Someone may have tagged the wrong commit. See the log: journalctl -u eve-updater-check',
        tag_moved: 'A release tag on GitHub was moved to another commit. The updater keeps the old one and does not follow. Check who changed the tag; see the log: journalctl -u eve-updater-check',
        internal: 'The updater ran into an error. See its log: journalctl -u eve-updater-check',
      },
    },
    missing: {
      title: 'The updater is not installed',
      body: 'Eve works as usual. The updater is a separate service on the server: it checks for new versions and updates Eve when you press "Update now". The Eve container has no rights on the server.',
      guide: 'How to install it: docs/ops/trinh-cap-nhat.md',
      unreadable: 'The updater\'s state file cannot be read. Run the check again on the server: sudo systemctl start eve-updater-check',
    },
    timeline: {
      title: 'Version history',
      using: 'Using v{{version}}',
      hasNew: 'Version {{version}} is out',
      upToDate: 'Up to date',
      none: 'No release information yet. The updater writes this list after its first check.',
      current: 'In use',
      new: 'New',
      applied: {
        update: 'Updated to this version: {{time}} · Succeeded',
        rollback: 'Went back to this version: {{time}} · Succeeded',
      },
      pages: 'Version history pages',
      newer: 'Newer',
      older: 'Older',
      range: '{{from}}–{{to}} of {{total}} versions',
    },
    loading: 'Loading the update information...',
    loadError: 'Could not load the update information.',
    retry: 'Try again',
    dot: 'new version',
  },
};

i18n.addResourceBundle('vi', 'translation', vi, true, false);
i18n.addResourceBundle('en', 'translation', en, true, false);
