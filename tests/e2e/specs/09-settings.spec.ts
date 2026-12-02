// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Settings (M9 PR9, round 12): the section frame, signed-in devices, the security log and its
// CSV file, the "?" shortcut list and About. The password change is covered by the server
// tests: changing it here would sign the shared test owner out of the specs that follow.
import { readFileSync } from 'node:fs';

import { expect, test } from '@playwright/test';

import { expectAccessibleBasics, goTo, goToSettings, openEnglish, watchErrors } from './helpers';

test('settings: sections have their own address, Account moved in', async ({ page }) => {
  const done = watchErrors(page);
  await openEnglish(page);
  await page.goto(page.url().replace(/\/overview.*$/, '/account'));
  await expect(page).toHaveURL(/\/settings\/account$/);
  await expect(page.getByRole('heading', { level: 2, name: 'Account and security' })).toBeAttached();
  const sections = page.getByRole('navigation', { name: 'Settings sections' });
  await expect(sections.getByRole('link', { name: 'Account and security' })).toHaveAttribute('aria-current', 'page');
  // "About" left the list (M12): its old address opens the foot of "Updates".
  await expect(sections.getByRole('link', { name: 'About', exact: true })).toHaveCount(0);
  await page.goto(page.url().replace(/\/settings\/account$/, '/settings/about'));
  await expect(page).toHaveURL(/\/settings\/update#about$/);
  done();
});

test('settings: devices and the security log, with a CSV copy', async ({ page }) => {
  const done = watchErrors(page);
  await openEnglish(page);
  await goToSettings(page, 'Account and security');
  await expectAccessibleBasics(page);

  // The setup step signed in from headless Chromium on Linux: its browser name is not a known one.
  const here = page.getByRole('listitem').filter({ hasText: 'This device' });
  await expect(here).toContainText('Linux');
  await expect(here).toContainText('IP 127.0.0.1');
  await expect(here.getByRole('button')).toHaveCount(0);

  // The 10 newest events, two lines each; "Show N more" opens up to 30, older ones are in the CSV.
  const log = page.getByRole('list', { name: 'Security log' });
  await expect(log.getByRole('listitem').first()).toBeVisible();
  expect(await log.getByRole('listitem').count()).toBeLessThanOrEqual(10);
  const more = page.getByRole('button', { name: /^Show \d+ more$/ });
  if (await more.count()) {
    await more.click();
    await expect(page.getByRole('button', { name: 'Show less' })).toHaveAttribute('aria-expanded', 'true');
    expect(await log.getByRole('listitem').count()).toBeLessThanOrEqual(30);
  }
  await page.getByLabel('Kind').selectOption('login');
  await expect(log.getByRole('listitem').filter({ hasText: 'Sign in' }).first()).toBeVisible();
  await page.getByLabel('Result').selectOption('denied');
  // The setup step signs in once with a wrong code first, so a refused sign-in is there.
  await expect(log.getByRole('listitem').first()).toContainText('Refused');

  const download = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Download CSV' }).click();
  const file = await download;
  expect(file.suggestedFilename()).toMatch(/^eve-nhat-ky-bao-mat-\d{8}-\d{4}\.csv$/);
  const text = readFileSync(await file.path(), 'utf-8');
  expect(text.startsWith('﻿time_utc,category,action,outcome,actor,target,ip,brain,details')).toBe(true);
  expect(text).toContain('auth.login');

  // The download itself is written to the log.
  await page.getByLabel('Result').selectOption('');
  await page.getByLabel('Kind').selectOption('account');
  await expect(log.getByRole('listitem').filter({ hasText: 'Security log downloaded' }).first()).toBeVisible();
  done();
});

test('settings: "?" opens the shortcut list, About tells the version and the server', async ({ page }) => {
  const done = watchErrors(page);
  await openEnglish(page);
  await page.locator('body').press('?');
  const box = page.getByRole('dialog', { name: 'Keyboard shortcuts' });
  await expect(box).toBeVisible();
  await expectAccessibleBasics(page);
  await page.keyboard.press('Escape');
  await expect(box).toHaveCount(0);

  // The Updates link may carry "(new version)" when the test server offers one.
  await goTo(page, 'Settings');
  await page.getByRole('navigation', { name: 'Settings sections' }).getByRole('link', { name: /^Updates/ }).click();
  await expect(page.getByRole('heading', { level: 2, name: 'Updates', exact: true })).toBeVisible();
  await page.getByText('About and licenses', { exact: true }).click();
  await expect(page.getByText('Eve One took ideas from the JAVIS OS project')).toBeVisible();
  await expect(page.getByRole('cell', { name: 'fastapi', exact: true })).toBeVisible();
  await expect(page.getByText('Python', { exact: true })).toBeVisible();
  await expectAccessibleBasics(page);
  done();
});
