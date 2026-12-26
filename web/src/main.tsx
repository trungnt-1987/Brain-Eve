// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import '@fontsource/be-vietnam-pro/400.css';
import '@fontsource/be-vietnam-pro/500.css';
import '@fontsource/be-vietnam-pro/600.css';
import '@fontsource/be-vietnam-pro/700.css';
import { startLanguage, storedLanguage } from './i18n';
import './ui/tokens.css';
import './styles.css';
import './ui/dialog.css';
import './ui/controls.css';

import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import { App } from './App';
import { inDesktop } from './desktop/bridge';
import { watchInstall } from './pwa/install';
import { registerServiceWorker } from './pwa/register';
import { handOverConnectReturn } from './ui/connectWindow';
import { applyFontSize, applyTheme, storedFontSize, storedTheme } from './ui/theme';

// Apply the saved colour mode and font size before the first paint. The palette waits for
// the signed-in shell: the sign-in screen is always Eve blue (M9.2).
applyTheme(storedTheme());
applyFontSize(storedFontSize());

// The browser may offer installing Eve before React renders: listen from the start (P1).
// Eve for Windows is installed already, and Windows shows its notices.
if (!inDesktop()) {
  watchInstall();
  registerServiceWorker();
}

/** What has to be here before the first paint: the words, and in Eve for Windows the parts of its window. */
async function prepare(): Promise<boolean> {
  const [spoken] = await Promise.all([
    startLanguage(),
    inDesktop() ? import('./desktop/window').then((m) => m.speakWindows(), () => undefined) : undefined,
  ]);
  return spoken;
}
const prepared = prepare();

const root = document.getElementById('root');
if (!root) throw new Error('missing #root');

// The window a service sent back to Eve after a sign-in gives its result to the Eve window that
// waits for it and closes (v0.1.14); any other window is a normal page.
void handOverConnectReturn().then(async (gone) => {
  if (gone) {
    root.textContent = document.documentElement.lang === 'en' ? 'Done. This window can be closed.' : 'Xong. Có thể đóng cửa sổ này.';
    return;
  }
  if (!(await prepared)) {
    root.textContent =
      storedLanguage() === 'en'
        ? 'Eve could not be loaded. Check the connection, then load this page again.'
        : 'Chưa tải được Eve. Kiểm tra kết nối rồi tải lại trang này.';
    return;
  }
  createRoot(root).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
});
