// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Strings for the channels feature, kept beside the feature so other features can add theirs
// without editing the shared language files.
import i18n from '../../i18n';

const vi = {
  channels: {
    open: 'Kênh',
    title: 'Kênh nhắn tin',
    help: 'Eve One chỉ trả lời tài khoản đã ghép. Token nhập trên máy chủ bằng lệnh eve secret set, không nhập ở đây.',
    loadFailed: 'Không tải được danh sách kênh.',
    on: 'Bật',
    off: 'Tắt',
    notAvailable: 'Đang tắt trong cấu hình máy chủ',
    zalo: {
      warn: 'API Zalo không chính thức: chỉ dùng tài khoản Zalo phụ, tài khoản có thể bị khoá.',
      state: 'Đăng nhập Zalo: {{state}}',
      states: {
        unknown: 'chưa rõ',
        logged_out: 'chưa đăng nhập',
        qr: 'chờ quét mã',
        scanned: 'đã quét, xác nhận trên điện thoại',
        logged_in: 'đã đăng nhập',
      },
      login: 'Đăng nhập bằng mã QR',
      enableFirst: 'Bật kênh trước rồi mới đăng nhập: mã QR được gửi về qua webhook của kênh.',
      logout: 'Đăng xuất Zalo',
      logoutConfirm: 'Đăng xuất tài khoản Zalo phụ và xoá dữ liệu đăng nhập đã lưu?',
      scan: 'Mở Zalo trên điện thoại (tài khoản phụ) > Quét mã QR này.',
      qrAlt: 'Mã QR đăng nhập Zalo',
    },
    missing: 'Còn thiếu secret:',
    owner: 'Tài khoản chủ',
    notPaired: 'Chưa ghép',
    paired: 'Đã ghép',
    pair: 'Lấy mã ghép',
    pairHint: 'Trong 10 phút, gửi đúng dòng này cho bot:',
    unpair: 'Gỡ ghép',
    unpairConfirm: 'Gỡ tài khoản đã ghép khỏi kênh {{label}}? Eve One sẽ ngừng trả lời trên kênh này.',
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
    help: 'Eve One answers only the paired account. Tokens are set on the server with eve secret set, never here.',
    loadFailed: 'Could not load channels.',
    on: 'On',
    off: 'Off',
    notAvailable: 'Switched off in the server configuration',
    zalo: {
      warn: 'Unofficial Zalo API: use a secondary Zalo account only; it can be locked.',
      state: 'Zalo login: {{state}}',
      states: {
        unknown: 'unknown',
        logged_out: 'logged out',
        qr: 'waiting for scan',
        scanned: 'scanned, confirm on the phone',
        logged_in: 'logged in',
      },
      login: 'Log in with QR code',
      enableFirst: 'Turn the channel on before logging in: the QR code arrives through its webhook.',
      logout: 'Log out of Zalo',
      logoutConfirm: 'Log out the secondary Zalo account and delete the stored login data?',
      scan: 'Open Zalo on the phone (secondary account) > Scan this QR code.',
      qrAlt: 'Zalo login QR code',
    },
    missing: 'Missing secrets:',
    owner: 'Owner account',
    notPaired: 'Not paired',
    paired: 'Paired',
    pair: 'Get pairing code',
    pairHint: 'Within 10 minutes, send exactly this line to the bot:',
    unpair: 'Unpair',
    unpairConfirm: 'Remove the paired account from {{label}}? Eve One stops answering on this channel.',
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
