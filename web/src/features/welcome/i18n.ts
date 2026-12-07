// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Strings of the welcome box and the account bands (v0.0.3 Đợt 5, 5B).
import i18n from '../../i18n';

const vi = {
  welcome: {
    title: 'Chào mừng đến với Eve',
    lead: 'Vài thiết lập đầu tiên. Bỏ qua cũng được, sau này đổi trong Cài đặt.',
    name: 'Tên hiển thị',
    model: 'Model chính',
    loading: 'Đang tải...',
    noModel: 'Chưa có Model nào được kết nối.',
    toModels: 'Mở trang Models AI',
    zone: 'Múi giờ',
    save: 'Lưu và bắt đầu',
    skip: 'Bỏ qua',
    error: 'Chưa lưu được. Thử lại hoặc bấm Bỏ qua.',
    generated: 'Mật khẩu hiện tại do trình cài đặt tạo. Nên đổi sang mật khẩu của riêng bạn.',
    changePassword: 'Đổi mật khẩu',
    twoFactor: 'Nên bật xác thực 2 lớp: mật khẩu lộ ra ngoài cũng chưa đủ để vào được Eve.',
    turnOn: 'Bật ngay',
    later: 'Để sau',
  },
};

const en: typeof vi = {
  welcome: {
    title: 'Welcome to Eve',
    lead: 'A few first settings. You can skip them and change them later in Settings.',
    name: 'Display name',
    model: 'Main Model',
    loading: 'Loading...',
    noModel: 'No Model is connected yet.',
    toModels: 'Open the AI Models page',
    zone: 'Time zone',
    save: 'Save and start',
    skip: 'Skip',
    error: 'Could not save. Try again or press Skip.',
    generated: 'The current password was made by the installer. Changing it to your own is recommended.',
    changePassword: 'Change password',
    twoFactor: 'Turning on two-factor sign-in is recommended: a leaked password alone is then not enough to get into Eve.',
    turnOn: 'Turn on',
    later: 'Later',
  },
};

i18n.addResourceBundle('vi', 'translation', vi, true, false);
i18n.addResourceBundle('en', 'translation', en, true, false);
