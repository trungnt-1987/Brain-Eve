// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import '@fontsource/be-vietnam-pro/400.css';
import '@fontsource/be-vietnam-pro/500.css';
import '@fontsource/be-vietnam-pro/600.css';
import '@fontsource/be-vietnam-pro/700.css';
import './i18n';
import './ui/tokens.css';
import './styles.css';

import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';

import { App } from './App';
import { applyFontSize, applyTheme, storedFontSize, storedTheme } from './ui/theme';

// Apply the saved colour mode and font size before the first paint. The palette waits for
// the signed-in shell: the sign-in screen is always Eve blue (M9.2).
applyTheme(storedTheme());
applyFontSize(storedFontSize());

const root = document.getElementById('root');
if (!root) throw new Error('missing #root');

createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
