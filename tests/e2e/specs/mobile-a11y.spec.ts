// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { expect, test } from '@playwright/test';

import { checkEveryScreen, SCREENS, smallTargets } from './a11y';
import { openEnglish } from './helpers';

test('accessibility: axe finds no WCAG A/AA problem on any screen, light or dark (phone)', async ({ page }) => {
  test.setTimeout(180_000);
  await openEnglish(page);
  await checkEveryScreen(page, 'phone');
});

test('touch targets: every button, link and field on a phone is at least 44 by 44 px (P5)', async ({ page }) => {
  test.setTimeout(180_000);
  await openEnglish(page);
  expect(await page.evaluate(() => window.matchMedia('(pointer: coarse)').matches), 'a phone has a coarse pointer').toBe(true);
  const problems: string[] = [];
  for (const screen of SCREENS) {
    await page.goto(screen.path);
    await expect(page.getByRole('heading', { level: 1, name: screen.heading, exact: true })).toBeVisible();
    await page.waitForLoadState('networkidle');
    problems.push(...(await smallTargets(page, screen.path)));
  }
  // The whole menu and the bell box open over the screen.
  await page.goto('/overview');
  await page.getByRole('navigation', { name: 'Quick navigation' }).getByRole('button', { name: 'More, open the full menu' }).click();
  problems.push(...(await smallTargets(page, 'menu')));
  await page.keyboard.press('Escape');
  await page.getByRole('banner').getByRole('button', { name: /^Notifications/ }).click();
  problems.push(...(await smallTargets(page, 'bell box')));
  expect(problems, problems.join('\n')).toEqual([]);
});
