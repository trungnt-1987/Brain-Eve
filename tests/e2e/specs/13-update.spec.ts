// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Hệ thống > Cập nhật (M9 PR11a, round 13; v0.0.3 A9/A10): the red dot in the menu, the new version
// with what it brings, the version timeline, and "Check again" handed to the host updater. No updater runs in the E2E stack: the
// test plays its part by taking the request and writing a newer status file (PR11b: apply.json,
// the update request and the end of the run).
import { existsSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

import { expect, test } from '@playwright/test';

import { openDrawer, openEnglish, watchErrors } from './helpers';

const UPDATER = fileURLToPath(new URL('../.e2e/updater/', import.meta.url));
// The server runs the code's own version; the fixture's new release is the next patch
// (stack/start-server.sh fills both into stack/updater-status.json).
const RUNNING = /^__version__ = "(\d+)\.(\d+)\.(\d+)"$/m.exec(
  readFileSync(fileURLToPath(new URL('../../../server/eve/__init__.py', import.meta.url)), 'utf-8'),
)!.slice(1, 4);
const RUN = RUNNING.join('.');
const NEXT = `${RUNNING[0]}.${RUNNING[1]}.${Number(RUNNING[2]) + 1}`;

test('update: red dot, the new version and check again', async ({ page }) => {
  const done = watchErrors(page);
  await openEnglish(page);
  // The dot is on "System settings" (M9.2), a plain link to Settings since M12 (03/12); there the
  // section "Updates" carries it too.
  await openDrawer(page);
  await page.getByRole('link', { name: 'System settings (new version)' }).click();
  await page.getByRole('navigation', { name: 'Settings sections' }).getByRole('link', { name: 'Updates (new version)' }).click();
  await expect(page.getByRole('heading', { level: 2, name: 'Updates', exact: true })).toBeVisible();
  await expect(page).toHaveURL(/\/settings\/update$/);
  await expect(
    page.getByRole('navigation', { name: 'Settings sections' }).getByRole('link', { name: 'Updates (new version)' }),
  ).toHaveAttribute('aria-current', 'page');

  await expect(page.getByText(`Version ${NEXT} is out`).first()).toBeVisible();
  // What is new and what to know have a card of their own (owner 12/12/2026), outside the check
  // card with both buttons; one timeline (v0.0.3 A10).
  const check = page.getByRole('region', { name: 'Check for a new version' });
  const news = page.getByRole('region', { name: "What's new" });
  await expect(news.getByText('Trang Cập nhật', { exact: true })).toBeVisible();
  const know = news.getByRole('note', { name: 'Good to know before you update' });
  await expect(know).toContainText('1 database change (migration)');
  await expect(know).toContainText('Cài trình cập nhật');
  await expect(check.getByRole('button', { name: 'Update now' })).toBeDisabled();
  const timeline = page.getByRole('region', { name: 'Version history' });
  await expect(timeline.getByRole('heading', { name: `v${NEXT}` })).toBeVisible();
  await expect(timeline.getByRole('heading', { name: `v${RUN}` })).toBeVisible();
  await expect(timeline.getByText('New', { exact: true })).toBeVisible();

  // "Check again" leaves one request for the updater, and the page waits for it.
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

test('update now: one press (no confirm box, no TOTP code), the request for the apply step, then the run it reports', async ({ page }) => {
  const done = watchErrors(page);
  const statusFile = `${UPDATER}state/status.json`;
  const applyFile = `${UPDATER}state/apply.json`;
  const before = readFileSync(statusFile, 'utf-8');
  try {
    // The updater found the release signed with the pinned key, and its apply step is ready.
    const status = JSON.parse(before) as { releases: Record<string, unknown>[] };
    status.releases[0].signed = true;
    writeFileSync(statusFile, JSON.stringify(status));
    const apply = {
      schema: 1,
      updater: '3',
      written_at: new Date().toISOString(),
      ready: true,
      problem: null,
      cooldown_until: null,
      run: null,
      history: [],
      rollback: null,
    };
    writeFileSync(applyFile, JSON.stringify(apply));
    await openEnglish(page);
    await page.goto('/update');
    const check = page.getByRole('region', { name: 'Check for a new version' });
    await expect(page.getByRole('region', { name: "What's new" }).getByRole('note')).toContainText('backs up its data and keys');
    // No TOTP code since 28/11/2026 and no confirm box since v0.0.3 A9 (Trung 04/12); "Go back"
    // keeps its code.
    await check.getByRole('button', { name: 'Update now' }).click();
    await expect(page.getByRole('form')).toHaveCount(0);
    await expect(check.getByRole('heading', { name: 'Sending the update request' })).toBeVisible();

    const waiting = readdirSync(`${UPDATER}requests`).filter((n) => n.startsWith('update-'));
    expect(waiting).toHaveLength(1);
    const request = JSON.parse(readFileSync(`${UPDATER}requests/${waiting[0]}`, 'utf-8')) as Record<string, unknown>;
    expect(request).toMatchObject({
      schema: 1,
      action: 'update',
      tag: `eve-v${NEXT}`,
      commit: '0123456789abcdef0123456789abcdef01234567',
      by: 'owner',
    });

    // The apply step takes it, works, and ends.
    rmSync(`${UPDATER}requests/${waiting[0]}`);
    const ref = { version: NEXT, tag: `eve-v${NEXT}`, commit: '0123456789abcdef0123456789abcdef01234567' };
    const run = {
      id: request.id,
      action: 'update',
      state: 'done',
      result: 'success',
      error: null,
      started_at: new Date().toISOString(),
      updated_at: new Date().toISOString(),
      finished_at: new Date().toISOString(),
      from: { version: RUN, tag: `eve-v${RUN}`, commit: '5feee48dfa64687dc372a8454eab852661b13ef7' },
      to: ref,
      steps: ['verify', 'code', 'build', 'stop', 'backup', 'start', 'health'].map((key) => ({ key, state: 'done' })),
    };
    writeFileSync(
      applyFile,
      JSON.stringify({
        ...apply,
        written_at: new Date().toISOString(),
        run,
        history: [{ ...run, by: 'owner', requested_at: request.requested_at, migrations: 1, data_restored: false, count: 1 }],
      }),
    );
    await expect(page.getByText('Done.', { exact: true })).toBeVisible({ timeout: 15_000 });
    await expect(page.getByRole('button', { name: 'Reload the page' })).toBeVisible();
    const log = page.locator('details.upd-history');
    await expect(log.locator('summary')).toContainText('Update log on this server (1)');
    await log.locator('summary').click();
    await expect(log).toContainText(`Update v${RUN} → v${NEXT}`);
  } finally {
    writeFileSync(statusFile, before);
    if (existsSync(applyFile)) rmSync(applyFile);
    for (const name of readdirSync(`${UPDATER}requests`)) rmSync(`${UPDATER}requests/${name}`, { force: true });
  }
  done();
});
