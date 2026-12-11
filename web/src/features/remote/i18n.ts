// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import i18n from '../../i18n';

const vi = {
  remote: {
    unavailable:
      'Bản cài này chưa có container truy cập từ xa (cài bằng Docker từ v0.1.0). Cập nhật Eve rồi mở lại mục này.',
    fixed: 'Máy chủ đã đặt địa chỉ cố định {{url}} (EVE_PUBLIC_URL), Eve dùng địa chỉ đó.',
    state: {
      off: 'Đang tắt',
      starting: 'Đang kết nối...',
      connected: 'Đã kết nối',
      error: 'Lỗi kết nối',
    },
    address: 'Địa chỉ truy cập',
    noAddress: 'Đã kết nối nhưng chưa biết địa chỉ: nhập Tên miền công khai bên dưới (Public hostname đã đặt trong Cloudflare).',
    copy: 'Chép',
    copied: 'Đã chép',
    mode: 'Cách kết nối',
    quick: 'Nhanh (không cần tài khoản)',
    quickHelp: 'Cloudflare cấp một địa chỉ ngẫu nhiên dạng ...trycloudflare.com. Địa chỉ đổi mỗi khi tunnel khởi động lại; Telegram và Zalo Bot tự đăng ký lại, các kênh dán địa chỉ tay (Messenger, Zalo OA, WhatsApp) nên dùng cách Tên miền riêng.',
    token: 'Tên miền riêng (token Cloudflare)',
    tokenHelp: 'Tạo tunnel ở Cloudflare Zero Trust > Networks > Tunnels, thêm Public hostname trỏ tới http://eve-web:8080, rồi dán token (hoặc cả dòng lệnh cài đặt Cloudflare hiện ra).',
    tokenField: 'Token tunnel',
    tokenSaved: 'Đã lưu token. Để trống nếu không đổi',
    hostField: 'Tên miền công khai (không bắt buộc)',
    hostHint: 'Eve tự đọc từ Cloudflare; chỉ nhập khi Eve không đọc được.',
    turnOn: 'Bật truy cập từ xa',
    apply: 'Áp dụng',
    turnOff: 'Tắt truy cập từ xa',
    confirm: 'Mở Eve ra Internet',
    confirmHelp: 'Ai có địa chỉ đều thấy trang đăng nhập của Eve. Nhập mật khẩu hoặc mã PIN để xác nhận.',
    safety: 'Mọi người truy cập vẫn phải đăng nhập tài khoản Eve.',
    on: 'Đã bật truy cập từ xa.',
    off: 'Đã tắt truy cập từ xa.',
    err: {
      noToken: 'Không tìm thấy token trong nội dung vừa dán. Dán cả dòng lệnh Cloudflare đưa, hoặc chuỗi bắt đầu bằng eyJ.',
      needToken: 'Dán token của tunnel Cloudflare trước.',
      host: 'Tên miền không hợp lệ (ví dụ: eve.ten-mien.vn).',
    },
  },
};

const en = {
  remote: {
    unavailable:
      'This install has no remote access container yet (Docker installs since v0.1.0). Update Eve, then open this section again.',
    fixed: 'The server has a fixed address {{url}} (EVE_PUBLIC_URL); Eve uses it.',
    state: {
      off: 'Off',
      starting: 'Connecting...',
      connected: 'Connected',
      error: 'Connection error',
    },
    address: 'Address',
    noAddress: 'Connected, but the address is not known: enter the Public hostname set in Cloudflare below.',
    copy: 'Copy',
    copied: 'Copied',
    mode: 'How to connect',
    quick: 'Quick (no account)',
    quickHelp: 'Cloudflare gives a random ...trycloudflare.com address. It changes whenever the tunnel restarts; Telegram and Zalo Bot register again by themselves, channels whose address is pasted by hand (Messenger, Zalo OA, WhatsApp) should use Own domain.',
    token: 'Own domain (Cloudflare token)',
    tokenHelp: 'Create a tunnel in Cloudflare Zero Trust > Networks > Tunnels, add a Public hostname pointing to http://eve-web:8080, then paste the token (or the whole install command Cloudflare shows).',
    tokenField: 'Tunnel token',
    tokenSaved: 'Token saved. Leave blank to keep it',
    hostField: 'Public hostname (optional)',
    hostHint: 'Eve reads it from Cloudflare; enter it only when Eve cannot.',
    turnOn: 'Turn on remote access',
    apply: 'Apply',
    turnOff: 'Turn off remote access',
    confirm: 'Open Eve to the Internet',
    confirmHelp: 'Anyone with the address sees Eve’s sign-in page. Enter your password or PIN to confirm.',
    safety: 'Everyone still has to sign in with an Eve account.',
    on: 'Remote access is on.',
    off: 'Remote access is off.',
    err: {
      noToken: 'No tunnel token found in what was pasted. Paste the whole command Cloudflare shows, or the string starting with eyJ.',
      needToken: 'Paste the Cloudflare tunnel token first.',
      host: 'The hostname is not valid (for example: eve.example.com).',
    },
  },
};

i18n.addResourceBundle('vi', 'translation', vi, true, false);
i18n.addResourceBundle('en', 'translation', en, true, false);
