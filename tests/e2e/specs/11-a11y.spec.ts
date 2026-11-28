// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { test } from '@playwright/test';

import { checkEveryScreen } from './a11y';
import { openEnglish } from './helpers';

test('accessibility: axe finds no WCAG A/AA problem on any screen, light or dark (desktop)', async ({ page }) => {
  test.setTimeout(180_000);
  await openEnglish(page);
  await checkEveryScreen(page, 'desktop');
});
