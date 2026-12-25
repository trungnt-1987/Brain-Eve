// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import '@fontsource/be-vietnam-pro/400.css';
import '@fontsource/be-vietnam-pro/500.css';
import '@fontsource/be-vietnam-pro/600.css';
import '@fontsource/be-vietnam-pro/700.css';
import './i18n';
import './ui/tokens.css';
import './styles.css';
import './ui/dialog.css';
import './ui/controls.css';

import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import { App } from './App';
import { inDesktop } from './desktop/bridge';
import { speakWindows } from './desktop/words';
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
if (inDesktop()) speakWindows();
else {
  watchInstall();
  registerServiceWorker();
}

const root = document.getElementById('root');
if (!root) throw new Error('missing #root');

// The window a service sent back to Eve after a sign-in gives its result to the Eve window that
// waits for it and closes (v0.1.14); any other window is a normal page.
void handOverConnectReturn().then((gone) => {
  if (gone) {
    root.textContent = document.documentElement.lang === 'en' ? 'Done. This window can be closed.' : 'Xong. Có thể đóng cửa sổ này.';
    return;
  }
  createRoot(root).render(
    <StrictMode>
      <App />
    </StrictMode>,
  );
});
