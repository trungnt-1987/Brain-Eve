// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Eve's texts speak of "the server" and "this browser". In the Windows program both are this
// computer, and a person cannot follow advice about Docker or environment variables there. The
// short phrases are replaced in every text; sentences that need more are written again here.
import i18n from '../i18n';

type Pair = [vi: string, en: string];

const AGAIN: Record<string, Pair> = {
  'chat.folder.off': ['Chưa có thư mục làm việc. Đóng hẳn Eve rồi mở lại.', 'There is no working folder yet. Quit Eve and open it again.'],
  'chat.folder.notWritable': [
    'Eve chưa ghi được vào thư mục làm việc. Kiểm tra quyền của thư mục work trong thư mục dữ liệu của Eve.',
    'Eve cannot write to the working folder. Check the permissions of the work folder in the data folder of Eve.',
  ],
  'chat.repo.privacy': [
    'Eve tải một bản sao chỉ-đọc của repository về máy này để đọc. Với repository riêng tư, phần mã Eve đọc sẽ được gửi tới Model đang dùng.',
    'Eve downloads a read-only copy of the repository to this computer to read it. For a private repository, the code Eve reads is sent to the Model in use.',
  ],
  'connections.stdioWarn': [
    'Máy chủ stdio chạy lệnh ngay trên máy này, với quyền của Eve. Lệnh npx cần Node.js, lệnh uvx cần uv: cài trong Windows trước. Thêm hoặc sửa máy chủ stdio cần mật khẩu hoặc mã PIN.',
    "A stdio server runs a command on this computer with Eve's rights. npx commands need Node.js and uvx commands need uv: install them in Windows first. Adding or editing a stdio server needs the password or PIN.",
  ],
  'connections.totpStdio': [
    'Lệnh stdio chạy trên máy này. Nhập mật khẩu hoặc mã PIN để xác nhận.',
    'The stdio command runs on this computer. Enter the password or PIN to confirm.',
  ],
  'brain.picker.limit': ['Đã đủ {{max}} bộ não.', '{{max}} brains already.'],
  'brains.trash.full': [
    'Đã đủ {{max}} bộ não nên chưa khôi phục được. Xoá một bộ não trước.',
    'There are already {{max}} brains, so nothing can be restored. Delete one first.',
  ],
  'brains.error.brain_limit': ['Đã đủ {{max}} bộ não.', '{{max}} brains already.'],
  'brains.error.file_too_large': ['Tệp lớn hơn giới hạn của Eve.', 'The file is larger than Eve allows.'],
  'brains.error.open_folder_off': ['Bản Eve cho Windows chưa mở được thư mục có sẵn.', 'Eve for Windows cannot open an existing folder yet.'],
  'brains.fold.title': ['Mở thư mục có sẵn trên máy này', 'Open a folder on this computer'],
  'brains.fold.off': ['Bản Eve cho Windows chưa có phần này.', 'Eve for Windows does not have this yet.'],
  'files.errors.invalid_name': [
    'Tên này không dùng được. Tên không được để trống, không bắt đầu hoặc kết thúc bằng dấu chấm, không chứa các ký tự / \\ : * ? " < > | và không phải tên riêng của Windows như CON, NUL, COM1.',
    'This name cannot be used. A name cannot be empty, start or end with a dot, contain / \\ : * ? " < > | or be a name Windows keeps for itself, such as CON, NUL or COM1.',
  ],
  'overview.edit.saveError': [
    'Chưa lưu được bố cục. Thay đổi vẫn hiện trên trang này, Eve sẽ thử lại khi có thay đổi tiếp.',
    'The layout could not be saved. Your changes stay on this page; saving is tried again on your next change.',
  ],
  'account.lockLead': [
    'Eve tự khoá khi không dùng trong khoảng thời gian này. Áp dụng cho mọi thiết bị. Tắt công tắc để không bao giờ tự khoá.',
    'Eve locks itself when it has not been used for this long. Applies to every device. Turn the switch off to never lock by itself.',
  ],
  'account.pinServerOff': ['Mở khoá bằng PIN đang tắt.', 'PIN unlock is switched off.'],
  'settings.zone.server': ['Theo Windows: {{zone}}', 'As in Windows: {{zone}}'],
  'settings.zone.serverUnknown': ['Theo Windows', 'As in Windows'],
  'settings.profile.error.invalid_avatar': ['Eve không nhận ảnh này. Thử ảnh khác.', 'Eve refused this picture. Try another one.'],
  'sb.save.takeTheirs': ['Dùng bản mới trong Eve', 'Use the copy in Eve'],
  'settings.devices.lead': [
    'Mỗi dòng là một thiết bị đã đăng nhập; dòng Eve Brain là cửa sổ này. Thấy thiết bị lạ thì đăng xuất nó ngay rồi đổi mật khẩu.',
    'One row per signed-in device; the row Eve Brain is this window. Sign out a device you do not know right away, then change the password.',
  ],
  'backup.help': [
    'Eve sao lưu cơ sở dữ liệu chung và mọi bộ não (kể cả Second Brain của từng bộ não), giữ {{keep}} bản trên máy này và {{days}} ngày trên đám mây. Giờ tự sao lưu đặt ở mục Lịch sao lưu tự động bên dưới.',
    'Eve backs up the shared database and every Brain (each with its Second Brain), keeps {{keep}} copies on this computer and {{days}} days in the cloud. The daily time is set under Automatic backup below.',
  ],
  'backup.stale': [
    'Chưa có bản sao lưu mới trong 26 giờ qua. Lịch tự động chỉ chạy khi Eve đang mở. Bấm Sao lưu ngay để tạo bản mới.',
    'No new backup in the last 26 hours. The schedule only runs while Eve is open. Press Back up now to make one.',
  ],
  'backup.staleInServer': [
    'Chưa có bản sao lưu mới trong 26 giờ qua. Lịch tự động chỉ chạy khi Eve đang mở. Bấm Sao lưu ngay để tạo bản mới.',
    'No new backup in the last 26 hours. The schedule only runs while Eve is open. Press Back up now to make one.',
  ],
  'cloud.appFromEnv': ['Ứng dụng Google cài sẵn trong Eve.', 'Google app built into Eve.'],
  'cloud.restartSlow': [
    'Eve chưa trả lời sau 3 phút. Thoát hẳn Eve rồi mở lại; nếu vẫn lỗi, xem Nhật ký hoạt động.',
    'Eve has not answered after 3 minutes. Quit Eve and open it again; if it still fails, look at the activity log.',
  ],
  'backup.nextStale': ['Lần chạy trước đã bị lỡ.', 'The last run was missed.'],
  'backup.noTargetsHow': ['Kết nối Google Drive hoặc OneDrive ở mục Sao lưu lên đám mây.', 'Connect Google Drive or OneDrive under Cloud backup.'],
  'backup.noConfig': ['Chưa kết nối đám mây nên chưa gửi lên được.', 'No cloud is connected yet, so nothing can be sent.'],
  'backup.restoreNote': [
    'Khôi phục thay toàn bộ dữ liệu hiện tại và khởi động lại Eve; dữ liệu hiện tại được giữ để quay lại.',
    'Restoring replaces all current data and restarts Eve; the current data is kept to go back to.',
  ],
  'ghsync.help': [
    'Đồng bộ ghi chú của mọi bộ não với một repository GitHub riêng tư, theo cả hai chiều. Dùng để có thêm một bản sao và để nhiều máy dùng chung dữ liệu. Chỉ tệp chữ được đồng bộ; ảnh tuỳ chọn, video, âm thanh, PDF thì không.',
    'Syncs every Brain’s notes with one private GitHub repository, both ways. It gives another copy and lets several computers share the data. Only text files are synced; images are optional; video, audio and PDF never.',
  ],
  'channels.phone.setupMissing': ['Chưa mở được phần Zalo', 'The Zalo part is not running'],
  'channels.zalo.setupMissing': [
    'Phần kết nối Zalo chưa chạy. Chờ một phút rồi thử lại; nếu vẫn vậy, thoát hẳn Eve rồi mở lại.',
    'The Zalo part is not running yet. Wait a minute and try again; if it stays so, quit Eve and open it again.',
  ],
  'channels.noPolling': [
    'Chế độ tự lấy tin đang tắt nên kênh này chưa nhận được tin. Bật Cài đặt > Truy cập từ xa để nhận tin.',
    'Fetching is turned off, so this channel gets no messages yet. Turn on Settings > Remote access to receive them.',
  ],
  'channels.unavailableHelp': ['Zalo cá nhân đang tắt trong bản này.', 'Zalo personal is switched off in this version.'],
  'channels.line.unavailable': ['Bản này chưa có kênh này.', 'This version does not have this channel.'],
  'learn.activity.offHint': ['Tự học đang tắt nên công tắc này không có tác dụng.', 'Learning is turned off, so this switch has no effect.'],
  'learn.activity.settingsHint': [
    'Để "Mặc định" thì dùng giá trị sẵn có của Eve. Mỗi lần đổi được ghi vào nhật ký kiểm toán.',
    '"Default" uses Eve’s own value. Every change goes to the audit log.',
  ],
  'imp.exp.noTrial': [
    'Bản này không chạy thử tự động. Áp dụng một bản sửa là áp dụng thử thủ công: dùng thử trong trò chuyện riêng của Trợ lý rồi tự đánh giá; Hoàn tác được bất cứ lúc nào.',
    'This version runs no automatic trials. Applying a candidate is a manual trial: try it in the assistant’s own chat and judge it; it can be reverted at any time.',
  ],
  'models.signin.help': [
    'Đăng nhập claude.ai một lần rồi dán mã trang đó đưa vào đây. Eve lưu token đã mã hoá, dùng được 1 năm.',
    'Sign in to claude.ai once and paste the code that page gives you here. Eve keeps the token encrypted, valid for 1 year.',
  ],
  'models.signin.unavailable': ['Eve cho Windows chưa làm được bước này. Nếu đã có token thì dán vào phần thêm tài khoản.', 'Eve for Windows cannot do this step yet. If you have a token, paste it where an account is added.'],
  'models.claudeCode.pasteHelp': [
    'Token dài hạn của Claude Code, dùng được 1 năm. Không dán token vào khung chat.',
    'The long-lived token of Claude Code, valid for 1 year. Never paste a token into the chat.',
  ],
  'models.login.help': [
    'Đăng nhập claude.ai rồi dán mã trang đó đưa vào đây. Phiên đăng nhập lưu trên máy này và được dùng trước.',
    'Sign in to claude.ai and paste the code that page gives you here. The session stays on this computer and is used first.',
  ],
  'models.login.tokenOnly': ['Kết nối bằng token dài hạn', 'Connect with a long-lived token'],
  'notify.settings.intro': [
    'Chọn mỗi loại tin được báo tới đâu. Lựa chọn dùng chung cho mọi Bộ não và mọi thiết bị.',
    'Choose where each kind of notice goes. For every Brain and every device.',
  ],
  'notify.settings.channelNeeds': [
    'Kênh nhắn tin: gửi tới các kênh đã ghép đôi của Bộ não có tin, chỉ gửi tiêu đề.',
    'Messaging: sent to the paired channels of the Brain the notice belongs to, only the title.',
  ],
  'recurring.help': [
    'Việc lặp tự chạy theo nhịp: mỗi vòng Eve làm đúng nhiệm vụ rồi báo kết quả. Mỗi lúc chỉ chạy một vòng, khi Eve đang mở. Việc mới luôn ở trạng thái tắt cho tới khi bật.',
    'Loops run on their own rhythm: each round Eve does exactly the task and reports. One round runs at a time, while Eve is open. A new loop stays off until it is switched on.',
  ],
  'remote.unavailable': ['Phần truy cập từ xa chưa chạy. Thoát hẳn Eve rồi mở lại.', 'The remote access part is not running. Quit Eve and open it again.'],
  'remote.fixed': ['Eve đang dùng địa chỉ cố định {{url}}.', 'Eve uses the fixed address {{url}}.'],
  'teams.form.overload': [
    'Đang có {{count}} team. Từ {{at}} team trở lên, máy có thể chậm khi nhiều team cùng làm việc.',
    'There are {{count}} teams. From {{at}} teams on, the computer may get slow when many work at once.',
  ],
  'voice.reader.browser': ['Giọng của Windows', 'Windows voice'],
  'voice.reader.piper': ['Piper (trên máy này)', 'Piper (on this computer)'],
  'voice.reader.hintBrowser': [
    'Miễn phí, chạy ngay trên máy, không gửi chữ đi đâu. Có giọng tiếng Việt hay không tuỳ các giọng đã cài trong Windows.',
    'Free, runs on this computer, no text leaves it. Whether a Vietnamese voice exists depends on the voices installed in Windows.',
  ],
  'voice.reader.hintPiper': [
    'Giọng mở chạy ngay trên máy, không cần tài khoản, không gửi chữ ra ngoài.',
    'An open voice that runs on this computer: no account, no text leaves it.',
  ],
  'voice.reader.piperMissing': ['Bản cài này thiếu giọng Piper.', 'This install has no Piper voice.'],
  'voice.read.reasons.missing': ['bản cài này thiếu Piper.', 'this install has no Piper.'],
  'voice.mic.noMic': [
    'Chưa dùng được micro. Mở Settings > Privacy & security > Microphone trong Windows để cho phép.',
    'The microphone is not available. Allow it in Windows under Settings > Privacy & security > Microphone.',
  ],
  'voice.mic.denied': [
    'Chưa được phép dùng micro. Mở Settings > Privacy & security > Microphone trong Windows để cho phép rồi thử lại.',
    'The microphone is not allowed. Allow it in Windows under Settings > Privacy & security > Microphone, then try again.',
  ],
  'meetings.mic.denied': [
    'Eve chưa được phép dùng micro. Mở Settings > Privacy & security > Microphone trong Windows để cho phép rồi thử lại.',
    'Eve may not use the microphone yet. Allow it in Windows under Settings > Privacy & security > Microphone, then try again.',
  ],
  'meetings.rec.otherTab': [
    'Cuộc họp đang được ghi ở một cửa sổ khác. Mở cửa sổ đó để dừng hoặc kết thúc.',
    'The meeting is being recorded in another window. Open that window to pause or end it.',
  ],
  'meetings.up.stay': [
    'Có thể mở trang khác của Eve trong lúc chờ. Đừng thoát hẳn Eve.',
    'Other pages of Eve can be used meanwhile. Do not quit Eve.',
  ],
  'meetings.rec.finishing': [
    'Đang lưu phần cuối',
    'Saving the last part',
  ],
  'meetings.rec.saved': [
    'Phần đã ghi được lưu lại mỗi vài giây.',
    'What was recorded is saved every few seconds.',
  ],
  'meetings.rec.full': [
    'Ổ đĩa sắp đầy. Các đoạn mới được giữ tạm trong cửa sổ này, tự lưu khi có chỗ trống.',
    'The disk is nearly full. New parts wait in this window and are saved once there is room.',
  ],
  'meetings.up.title': [
    'Đang đưa ghi âm vào Eve',
    'Bringing the recording into Eve',
  ],
  'meetings.up.full': [
    'Ổ đĩa sắp đầy. Tự đi tiếp khi có chỗ trống.',
    'The disk is nearly full. It goes on by itself once there is room.',
  ],
  'meetings.proc.sent': [
    'Đưa ghi âm vào Eve',
    'Recording brought into Eve',
  ],
  'meetings.failed.reasons.no_memory': [
    'Máy không đủ bộ nhớ hoặc chỗ trống để đọc tệp này. Đóng bớt phần mềm rồi thử lại, hoặc chuyển tệp sang MP3.',
    'This computer has too little free memory or disk space for this file. Close some programs and try again, or convert it to MP3.',
  ],
  'meetings.failed.reasons.no_program': [
    'Bản cài này thiếu ffmpeg để đọc ghi âm. Cài lại Eve.',
    'This install has no ffmpeg to read recordings. Install Eve again.',
  ],
  'meetings.failed.reasons.disk_full': [
    'Ổ đĩa đã đầy. Giải phóng dung lượng rồi thử lại.',
    'The disk is full. Free some space and try again.',
  ],
  'meetings.errors.disk_full': [
    'Ổ đĩa không đủ chỗ trống cho cuộc họp này.',
    'There is too little free disk space for this meeting.',
  ],
  'meetings.errors.upload': [
    'Eve không nhận tệp này.',
    'Eve did not take this file.',
  ],
  'pwa.offline': ['Phần xử lý của Eve đang khởi động lại…', 'Eve is starting again…'],
  'pwa.unreachable': ['Phần xử lý của Eve chưa trả lời. Eve tự thử lại.', 'Eve does not answer yet. It tries again by itself.'],
  'chat.error.offline': ['Phần xử lý của Eve chưa trả lời. Vui lòng chờ giây lát.', 'Eve does not answer yet. Please wait a moment.'],
  'common.screenError.offline': [
    'Chưa tải được màn hình này vì Eve đang khởi động lại. Màn hình sẽ tự mở sau giây lát.',
    'This screen could not be loaded because Eve is starting again. It opens by itself in a moment.',
  ],
};

type Rule = [RegExp, string];
/** Where a tunnel of the person's own finds Eve: a container there, the port of this window here. */
const ADDRESS = /http:\/\/eve-web:8080/g;
const HERE = `http://localhost:${window.location.port}`;
const PHRASES: { vi: Rule[]; en: Rule[] } = {
  vi: [
    [/trên máy chủ( Eve| này| của mình)?/g, 'trên máy này'],
    [/khỏi máy chủ/g, 'khỏi máy này'],
    [/ở máy chủ/g, 'trên máy này'],
    [/của máy chủ\)/g, 'của máy này)'],
    [/ngoài máy chủ/g, 'ngoài máy này'],
    [/rời máy chủ/g, 'rời máy này'],
    [/Mất máy chủ/g, 'Mất máy này'],
    [ADDRESS, HERE],
    [/([Mm])ạng của máy chủ/g, '$1ạng của máy này'],
    [/([Mm])áy chủ Eve/g, 'Eve'],
    [/([Mm])áy chủ (này|chưa cài)/g, '$1áy $2'],
    [/T(rình duyệt này)/g, 'Máy này'],
    [/trình duyệt này/g, 'máy này'],
  ],
  en: [
    [/in this browser/g, 'on this computer'],
    [/kept in (the|this) (Eve )?(server|browser)/g, 'kept on this computer'],
    [/on (the|this|its own) (Eve )?server/g, 'on this computer'],
    [/from the server/g, 'from this computer'],
    [/leave the server/g, 'leave this computer'],
    [/If the server is lost/g, 'If this computer is lost'],
    [/server time zone/g, "this computer's time zone"],
    [/(existing|and) server (folder|plugins)/g, '$1 $2'],
    [ADDRESS, HERE],
    [/the server's plugins/g, "Eve's plugins"],
    [/the (Eve )?server['’]s network/g, "this computer's network"],
    [/[Tt]he Eve server/g, 'Eve'],
    [/This (browser|server)/g, 'This computer'],
    [/this (browser|server)/g, 'this computer'],
  ],
};

/** About other servers (MCP), or never shown in the Windows program. */
export const LEFT_ALONE = /^(connections|update|setup|login|sub|desktop)\.|^sandbox\.reasons\.(not_started|unreachable|no_answer)$|^settings\.log\.|^projects\.icons\.|^brains\.(imp\.off|del\.mcp)|^models\.ollama\.guide(Install|Host|Fail)$/;

type Tree = { [key: string]: string | Tree };

function walk(tree: Tree, language: 'vi' | 'en', path: string): void {
  for (const [key, value] of Object.entries(tree)) {
    const at = path + key;
    if (typeof value !== 'string') {
      walk(value, language, `${at}.`);
      continue;
    }
    const again = AGAIN[at.replace(/_(one|other)$/, '')];
    if (again) tree[key] = again[language === 'vi' ? 0 : 1];
    else if (!LEFT_ALONE.test(at)) tree[key] = PHRASES[language].reduce((text, [from, to]) => text.replace(from, to), value);
  }
}

/** Screens bring their texts when they load: every time some arrive, all are looked at. */
export function speakWindows(): void {
  const look = () => {
    for (const language of ['vi', 'en'] as const) walk((i18n.getResourceBundle(language, 'translation') ?? {}) as Tree, language, '');
  };
  i18n.store.on('added', look);
  look();
}
