// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { test } from '@playwright/test';

import { shootEveryScreen } from './screens';

test('screenshots: every screen in Vietnamese, light and dark (desktop, PR10c)', async ({ page, browser }, testInfo) => {
  test.setTimeout(180_000);
  await shootEveryScreen(page, browser, testInfo, 'desktop');
});
