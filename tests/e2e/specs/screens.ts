// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Automatic screenshots of every screen (M9 PR10c, round 12 P7): light and dark, desktop and
// phone, in Vietnamese, the owner's language. They are the sample pictures of the phone checklist
// and let a reviewer look over every screen without signing in. Only the E2E throw-away data
// shows, never a real Brain. CI keeps them for 7 days as the "screenshots" artifact.
import { mkdirSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { expect, type Browser, type Page, type TestInfo } from '@playwright/test';

import { SCREENS } from './a11y';
import { openEnglish, openVietnamese, watchErrors } from './helpers';

const OUT = fileURLToPath(new URL('../screenshots/', import.meta.url));

/** "/settings/display" -> "settings-display". */
function slug(path: string): string {
  return path.replace(/^\//, '').replace(/\//g, '-');
}

async function settle(page: Page): Promise<void> {
  // Lists and charts that load after the heading, then the fonts.
  await page.waitForLoadState('networkidle');
  await page.evaluate(() => document.fonts.ready.then(() => undefined));
}

/**
 * Sign-in screen, every screen of SCREENS, then on a phone the open menu and the bell box,
 * in light and dark. Files: screenshots/<device>-<scheme>/<NN>-<name>.png.
 */
export async function shootEveryScreen(
  page: Page,
  browser: Browser,
  testInfo: TestInfo,
  device: 'desktop' | 'phone',
): Promise<void> {
  const errorsSeen = watchErrors(page);
  await openVietnamese(page);
  try {
    for (const scheme of ['light', 'dark'] as const) {
      const dir = `${OUT}${device}-${scheme}/`;
      mkdirSync(dir, { recursive: true });

      // The sign-in screen, in a fresh browser without the owner's session.
      const fresh = await browser.newContext({
        ...testInfo.project.use,
        storageState: undefined,
        colorScheme: scheme,
        reducedMotion: 'reduce',
      });
      try {
        const signIn = await fresh.newPage();
        // Signed out, the session check answers 401 and Chrome logs it; only script errors count.
        const scriptErrors: string[] = [];
        signIn.on('pageerror', (err) => scriptErrors.push(err.message));
        await signIn.addInitScript(() => window.localStorage.setItem('eve.lang', 'vi'));
        await signIn.goto('/');
        await expect(signIn.getByRole('button', { name: 'Đăng nhập' })).toBeVisible();
        await settle(signIn);
        await signIn.screenshot({ path: `${dir}00-dang-nhap.png` });
        expect(scriptErrors, scriptErrors.join('\n')).toEqual([]);
      } finally {
        await fresh.close();
      }

      await page.emulateMedia({ colorScheme: scheme, reducedMotion: 'reduce' });
      for (const [index, screen] of SCREENS.entries()) {
        await page.goto(screen.path);
        await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
        await settle(page);
        const n = String(index + 1).padStart(2, '0');
        await page.screenshot({ path: `${dir}${n}-${slug(screen.path)}.png`, fullPage: true });
      }

      if (device === 'phone') {
        await page.goto('/overview');
        await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
        await settle(page);
        await page
          .getByRole('navigation', { name: 'Điều hướng nhanh' })
          .getByRole('button', { name: 'Thêm, mở toàn bộ menu' })
          .click();
        await expect(page.getByRole('button', { name: 'Đóng menu' })).toBeFocused();
        await page.screenshot({ path: `${dir}90-menu.png` });
        await page.keyboard.press('Escape');
        await page.getByRole('banner').getByRole('button', { name: /^Thông báo/ }).click();
        await expect(page.getByRole('dialog', { name: 'Thông báo' })).toBeVisible();
        await settle(page);
        await page.screenshot({ path: `${dir}91-hop-thong-bao.png` });
        await page.keyboard.press('Escape');
      }
    }
  } finally {
    // Best effort: later specs set the language themselves, and a failure here must not hide
    // the error that ended the loop above (review PR10c, L3).
    await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'no-preference' }).catch(() => undefined);
    await openEnglish(page).catch(() => undefined);
  }
  errorsSeen();
}
