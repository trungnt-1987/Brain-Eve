// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The app on the device (M9 PR10, round 12 P1 to P3): the manifest and icons, the kept app
// frame when the server cannot be reached, and the "new version" band.
import { expect, test } from '@playwright/test';

import { openEnglish, watchErrors } from './helpers';

test('install: the manifest names Eve One, its icons load and the build id is published', async ({ page, request }) => {
  const done = watchErrors(page);
  const manifest = await request.get('/manifest.webmanifest');
  expect(manifest.ok()).toBe(true);
  const body = (await manifest.json()) as {
    name: string;
    display: string;
    start_url: string;
    icons: { src: string; sizes: string; purpose: string }[];
  };
  expect([body.name, body.display, body.start_url]).toEqual(['Eve One', 'standalone', '/']);
  expect(body.icons.map((icon) => `${icon.sizes} ${icon.purpose}`)).toEqual([
    '192x192 any',
    '512x512 any',
    '512x512 maskable',
  ]);
  for (const icon of body.icons) {
    const file = await request.get(icon.src);
    expect(file.headers()['content-type']).toBe('image/png');
  }

  await page.goto('/');
  await expect(page.locator('link[rel="manifest"]')).toHaveAttribute('href', '/manifest.webmanifest');
  const running = await page.locator('meta[name="eve-build"]').getAttribute('content');
  expect(running).toMatch(/^[0-9a-f]{16}$/);
  const published = (await (await request.get('/version.json')).json()) as { build: string };
  expect(published.build).toBe(running);
  done();
});

test('new version: a different build on the server offers a reload and never reloads by itself', async ({ page }) => {
  await openEnglish(page);
  await page.route('/version.json', (route) => route.fulfill({ json: { build: 'ffffffffffffffff' } }));
  // A page that comes back into view asks at once (otherwise every 10 minutes).
  await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  const band = page.getByRole('status').filter({ hasText: 'A new version of Eve is ready.' });
  await expect(band).toBeVisible();
  await band.getByRole('button', { name: 'Later' }).click();
  await expect(band).toBeHidden();
});

test.describe('with the service worker', () => {
  test.use({ serviceWorkers: 'allow' });

  test('offline: the kept frame opens with the connection band, then Eve comes back by itself', async ({
    page,
    context,
  }) => {
    await openEnglish(page);
    await page.evaluate(async () => {
      await navigator.serviceWorker.ready;
    });
    // The frame is kept on activation: index.html and the files it loads.
    await expect
      .poll(() => page.evaluate(async () => Boolean(await caches.match('/index.html'))), { timeout: 15_000 })
      .toBe(true);
    const kept = await page.evaluate(async () => {
      const cache = await caches.open('eve-shell-v1');
      return (await cache.keys()).map((r) => new URL(r.url).pathname);
    });
    // Only the frame: no API answers or anything the owner wrote.
    expect(kept.every((path) => path === '/index.html' || path.startsWith('/assets/'))).toBe(true);

    await context.setOffline(true);
    await page.reload();
    await expect(page.getByText('Cannot reach the Eve server yet. Eve tries again when the network is back.')).toBeVisible();
    await expect(page.getByRole('status').filter({ hasText: 'Lost the connection to the Eve server' })).toBeVisible();

    await context.setOffline(false);
    await expect(page.getByRole('heading', { level: 1, name: 'Overview' })).toBeVisible({ timeout: 20_000 });
    await expect(page.getByText(/Lost the connection/)).toBeHidden();
  });
});
