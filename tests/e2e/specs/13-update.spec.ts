// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Hệ thống > Cập nhật (M9 PR11a, round 13): the red dot in the menu, the new version with what it
// brings, and "Check again" handed to the host updater. No updater runs in the E2E stack: the
// test plays its part by taking the request and writing a newer status file.
import { readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { expect, test } from '@playwright/test';

import { openEnglish, watchErrors } from './helpers';

const UPDATER = fileURLToPath(new URL('../.e2e/updater/', import.meta.url));

test('update: red dot, the new version and check again', async ({ page }) => {
  const done = watchErrors(page);
  await openEnglish(page);
  const nav = page.getByRole('navigation', { name: 'Main navigation' });
  await nav.getByRole('link', { name: 'Updates (new version)' }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'Updates', exact: true })).toBeVisible();
  await expect(page).toHaveURL(/\/update$/);

  await expect(page.getByText('Version 0.0.1 is out')).toBeVisible();
  const news = page.getByRole('region', { name: 'New version 0.0.1' });
  await expect(news.getByRole('note')).toContainText('1 database change (migration)');
  await expect(news.getByRole('note')).toContainText('Cài trình cập nhật');
  await expect(news.getByText('Trang Cập nhật', { exact: true })).toBeVisible();
  await expect(news.getByRole('button', { name: 'Update now' })).toBeDisabled();
  await expect(page.getByRole('region', { name: 'Earlier versions' }).getByText('v0.0.0')).toBeVisible();

  // "Check again" leaves one request for the updater, and the page waits for it.
  const check = page.getByRole('region', { name: 'Check for a new version' });
  await check.getByRole('button', { name: 'Check again' }).click();
  await expect(check.getByText('Waiting for the updater to check...')).toBeVisible();
  const waiting = readdirSync(`${UPDATER}requests`);
  expect(waiting).toHaveLength(1);
  expect(waiting[0]).toMatch(/^check-\d{8}T\d{6}Z-[0-9a-f]{8}\.json$/);
  const request = JSON.parse(readFileSync(`${UPDATER}requests/${waiting[0]}`, 'utf-8')) as Record<string, unknown>;
  expect(request).toMatchObject({ schema: 1, action: 'check', by: 'owner' });

  // The updater takes the request and writes what it found.
  rmSync(`${UPDATER}requests/${waiting[0]}`);
  const status = JSON.parse(readFileSync(`${UPDATER}state/status.json`, 'utf-8')) as Record<string, unknown>;
  status.checked_at = new Date().toISOString();
  writeFileSync(`${UPDATER}state/status.json`, JSON.stringify(status));
  await expect(check.getByText('Check finished.')).toBeVisible();
  await expect(check.getByRole('button', { name: 'Check again' })).toBeEnabled();
  done();
});
