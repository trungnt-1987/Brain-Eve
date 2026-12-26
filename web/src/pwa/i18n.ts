// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Strings of the app-on-the-device parts (M9 PR10, round 12 P1 to P3).
import i18n from '../i18n';

const vi = {
  pwa: {
    offline: 'Mất kết nối với máy chủ Eve. Đang thử lại…',
    retry: 'Thử lại ngay',
    unreachable: 'Chưa kết nối được máy chủ Eve. Eve tự thử lại khi có mạng.',
    update: 'Eve có bản cập nhật mới.',
    reload: 'Tải lại',
    later: 'Để sau',
    language: 'Chưa tải được ngôn ngữ vừa chọn. Eve sẽ đổi ngôn ngữ ở lần mở trang tiếp theo.',
    install: 'Cài Eve lên máy',
    installHelp: 'Mở Eve bằng biểu tượng trên màn hình, toàn màn hình',
    ios: {
      title: 'Cài Eve lên iPhone',
      steps: 'Trong Safari, bấm nút Chia sẻ (ô vuông có mũi tên lên) rồi chọn "Thêm vào MH chính".',
      why: 'Cài xong, Eve mở toàn màn hình và nhận được thông báo đẩy.',
      later: 'Để sau',
      never: 'Đừng nhắc nữa',
    },
  },
};

const en = {
  pwa: {
    offline: 'Lost the connection to the Eve server. Trying again…',
    retry: 'Try now',
    unreachable: 'Cannot reach the Eve server yet. Eve tries again when the network is back.',
    update: 'An update for Eve is ready.',
    reload: 'Reload',
    later: 'Later',
    language: 'The language just chosen could not be loaded. Eve changes to it the next time the page is opened.',
    install: 'Install Eve on this device',
    installHelp: 'Open Eve from an icon on the screen, full screen',
    ios: {
      title: 'Install Eve on your iPhone',
      steps: 'In Safari, tap Share (the square with an arrow up), then "Add to Home Screen".',
      why: 'Installed, Eve opens full screen and can receive push notifications.',
      later: 'Later',
      never: "Don't remind me",
    },
  },
};

i18n.addResourceBundle('vi', 'translation', vi, true, false);
i18n.addResourceBundle('en', 'translation', en, true, false);
