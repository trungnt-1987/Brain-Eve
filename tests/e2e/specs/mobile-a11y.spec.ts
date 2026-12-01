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

test('phone keyboard: the menu keeps the focus, nothing focused hides under the bar, the veil covers the bar', async ({ page }) => {
  test.setTimeout(120_000);
  await openEnglish(page);
  // A focused control is never left under the bottom bar (WCAG 2.2, 2.4.11; review PR10b, L1).
  for (const path of ['/connections/channels', '/connections', '/settings/account']) {
    await page.goto(path);
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    await page.waitForLoadState('networkidle');
    const barTop = await page.locator('.bottombar').evaluate((el) => el.getBoundingClientRect().top);
    for (let i = 0; i < 40; i += 1) {
      await page.keyboard.press('Tab');
      const focus = await page.evaluate(() => {
        const el = document.activeElement;
        if (!el || el === document.body || el.closest('.bottombar')) return null;
        const box = el.getBoundingClientRect();
        return { bottom: box.bottom, name: (el.getAttribute('aria-label') ?? el.textContent ?? '').trim().slice(0, 40) };
      });
      if (focus) expect(focus.bottom, `${path}: "${focus.name}" is under the bottom bar`).toBeLessThanOrEqual(barTop + 1);
    }
  }
  // The open menu is a dialog: Tab never reaches the screen behind it (review PR10b, L2). Past its
  // last item the focus leaves the page for the browser, as with any modal dialog, then comes back.
  await page.goto('/overview');
  const more = page.getByRole('navigation', { name: 'Quick navigation' }).getByRole('button', { name: 'More, open the full menu' });
  await more.click();
  await expect(page.getByRole('button', { name: 'Close menu' })).toBeFocused();
  let inside = 0;
  for (let i = 0; i < 40; i += 1) {
    await page.keyboard.press('Tab');
    const where = await page.evaluate(() =>
      !document.activeElement || document.activeElement === document.body ? 'page' : document.activeElement.closest('.side') ? 'menu' : 'behind',
    );
    expect(where, `Tab ${i + 1} reached the screen behind the menu`).not.toBe('behind');
    if (where === 'menu') inside += 1;
  }
  expect(inside, 'Tab cycles through the menu').toBeGreaterThan(30);
  await page.keyboard.press('Escape');
  await expect(more).toBeFocused();
  // Closed, the menu is out of reach: the first Tabs go to the skip link, the top bar and the screen.
  await page.goto('/overview');
  await expect(page.getByRole('heading', { level: 1, name: 'Overview' })).toBeVisible();
  for (let i = 0; i < 5; i += 1) {
    await page.keyboard.press('Tab');
    const focused = await page.evaluate(() => {
      const el = document.activeElement;
      return el?.closest('.side') ? `${el.tagName} ${el.getAttribute('aria-label') ?? el.textContent} side-inert=${el.closest('.side')?.hasAttribute('inert')}` : '';
    });
    expect(focused, 'a closed menu takes no focus').toBe('');
  }
  // Behind the veil the bar cannot be reached and its unread number is not exposed (review N1).
  // Hide is in the account menu now, and Ctrl+Shift+H hides from anywhere (M9.2 UI review G4).
  await page.keyboard.press('Control+Shift+H');
  await expect(page.getByRole('button', { name: 'Show content' })).toBeFocused();
  expect(await page.evaluate(() => {
    const item = document.querySelector<HTMLElement>('.bottombar button');
    item?.focus();
    return document.activeElement === item;
  })).toBe(false);
  await expect(page.getByRole('link', { name: /unread/ })).toHaveCount(0);
  await page.getByRole('button', { name: 'Show content' }).click();
  await expect(more).toBeVisible();
});
