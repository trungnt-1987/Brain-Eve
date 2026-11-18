// Strings for the channels feature, kept beside the feature so other features can add theirs
// without editing the shared language files.
import i18n from '../../i18n';

const vi = {
  channels: {
    open: 'Kênh',
    title: 'Kênh nhắn tin',
    help: 'Eve chỉ trả lời tài khoản đã ghép. Token nhập trên máy chủ bằng lệnh eve secret set, không nhập ở đây.',
    loadFailed: 'Không tải được danh sách kênh.',
    on: 'Bật',
    off: 'Tắt',
    notAvailable: 'Chưa có (chờ câu N5)',
    missing: 'Còn thiếu secret:',
    owner: 'Tài khoản chủ',
    notPaired: 'Chưa ghép',
    paired: 'Đã ghép',
    pair: 'Lấy mã ghép',
    pairHint: 'Trong 10 phút, gửi đúng dòng này cho bot:',
    unpair: 'Gỡ ghép',
    unpairConfirm: 'Gỡ tài khoản đã ghép khỏi kênh {{label}}? Eve sẽ ngừng trả lời trên kênh này.',
    webhook: 'Đăng ký webhook',
    webhookUrl: 'Địa chỉ webhook',
    noPublicUrl: 'Chưa đặt EVE_PUBLIC_URL',
    rotate: 'Đổi đường dẫn',
    rotateConfirm: 'Đổi đường dẫn webhook của {{label}}? Phải đăng ký lại webhook sau đó.',
    stats: 'Nhận {{received}} · Từ chối {{rejected}}',
  },
};

const en = {
  channels: {
    open: 'Channels',
    title: 'Messaging channels',
    help: 'Eve answers only the paired account. Tokens are set on the server with eve secret set, never here.',
    loadFailed: 'Could not load channels.',
    on: 'On',
    off: 'Off',
    notAvailable: 'Not available (waits for N5)',
    missing: 'Missing secrets:',
    owner: 'Owner account',
    notPaired: 'Not paired',
    paired: 'Paired',
    pair: 'Get pairing code',
    pairHint: 'Within 10 minutes, send exactly this line to the bot:',
    unpair: 'Unpair',
    unpairConfirm: 'Remove the paired account from {{label}}? Eve stops answering on this channel.',
    webhook: 'Register webhook',
    webhookUrl: 'Webhook URL',
    noPublicUrl: 'EVE_PUBLIC_URL is not set',
    rotate: 'Change path',
    rotateConfirm: 'Change the webhook path of {{label}}? The webhook must be registered again.',
    stats: 'Received {{received}} · Rejected {{rejected}}',
  },
};

i18n.addResourceBundle('vi', 'translation', vi, true, false);
i18n.addResourceBundle('en', 'translation', en, true, false);
