// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { test } from '@playwright/test';

import { shootEveryScreen } from './screens';

test('screenshots: every screen, the menu and the bell box in Vietnamese, light and dark (phone, PR10c)', async ({ page, browser }, testInfo) => {
  test.setTimeout(180_000);
  await shootEveryScreen(page, browser, testInfo, 'phone');
});
