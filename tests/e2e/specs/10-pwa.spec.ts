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
  // The icons travel inside the manifest (M12): an installer behind Cloudflare Access fetches
  // nothing else, so it cannot get the login page instead of the logo.
  for (const icon of body.icons) {
    expect(icon.src).toMatch(/^data:image\/png;base64,iVBORw0KGgo/);
  }

  await page.goto('/');
  await expect(page.locator('link[rel="manifest"]')).toHaveAttribute('href', '/manifest.webmanifest');
  // Fetched with the sign-in cookie, so a proxy such as Cloudflare Access does not answer it.
  await expect(page.locator('link[rel="manifest"]')).toHaveAttribute('crossorigin', 'use-credentials');
  // The iOS home-screen icon is inline too; the manifest icons decode at their sizes.
  await expect(page.locator('link[rel="apple-touch-icon"]')).toHaveAttribute('href', /^data:image\/png;base64,/);
  const sizes = await page.evaluate(async (sources) => {
    const out: string[] = [];
    for (const src of sources) {
      const image = new Image();
      image.src = src;
      await image.decode();
      out.push(`${image.naturalWidth}x${image.naturalHeight}`);
    }
    return out;
  }, body.icons.map((icon) => icon.src));
  expect(sizes).toEqual(body.icons.map((icon) => icon.sizes));
  // Large page icons for shortcuts made without the manifest; every one of them loads.
  const icons = await page.locator('link[rel="icon"]').evaluateAll((links) =>
    links.map((link) => link.getAttribute('href') ?? ''),
  );
  expect(icons).toEqual(expect.arrayContaining(['/app-icons/android-chrome-192x192.png', '/app-icons/icon-512.png']));
  for (const href of icons) {
    const file = await request.get(href);
    expect(file.ok()).toBe(true);
    expect(file.headers()['content-type']).toMatch(/^image\//);
  }
  const running = await page.locator('meta[name="eve-build"]').getAttribute('content');
  expect(running).toMatch(/^[0-9a-f]{16}$/);
  const published = (await (await request.get('/version.json')).json()) as { build: string };
  expect(published.build).toBe(running);
  done();
});

test('new version: a different build on the server offers a reload and never reloads by itself', async ({ page }) => {
  await openEnglish(page);
  await page.route('/version.json', (route) => route.fulfill({ json: { build: 'ffffffffffffffff' } }));
  // A page asks when it opens (and then at 0h every day).
  await page.reload();
  const band = page.getByRole('status').filter({ hasText: 'An update for Eve is ready.' });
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
    // Open a screen whose address carries a value, then read what the worker kept.
    await page.goto('/settings/about?probe=e2e-secret-value');
    await expect(page.getByRole('heading', { level: 1, name: 'Settings' })).toBeVisible();
    await expect
      .poll(
        () =>
          page.evaluate(async () => {
            const cache = await caches.open('eve-shell-v1');
            const page = await cache.match('/index.html');
            const served = await (await fetch('/index.html', { cache: 'no-store' })).text();
            return {
              keys: (await cache.keys()).map((r) => r.url),
              pageUrl: page?.url ?? null,
              same: page ? (await page.text()) === served : false,
            };
          }),
        { timeout: 15_000 },
      )
      .toMatchObject({ same: true });
    const kept = await page.evaluate(async () => {
      const cache = await caches.open('eve-shell-v1');
      const page = await cache.match('/index.html');
      return { keys: (await cache.keys()).map((r) => r.url), pageUrl: page?.url ?? '' };
    });
    // Only the frame: Eve's own index.html and flat built files; no API answers, nothing the
    // owner wrote, and not the address that was opened.
    for (const key of kept.keys) {
      const path = new URL(key).pathname;
      expect(path === '/index.html' || /^\/assets\/[\w-][\w.-]*$/.test(path), key).toBe(true);
      expect(key).not.toContain('e2e-secret-value');
    }
    expect(kept.pageUrl).not.toContain('e2e-secret-value');
    expect(kept.keys.length).toBeGreaterThan(1);

    await context.setOffline(true);
    await page.reload();
    await expect(page.getByText('Cannot reach the Eve server yet. Eve tries again when the network is back.')).toBeVisible();
    await expect(page.getByRole('status').filter({ hasText: 'Lost the connection to the Eve server' })).toBeVisible();

    await context.setOffline(false);
    await expect(page.getByRole('heading', { level: 1, name: 'Settings' })).toBeVisible({ timeout: 20_000 });
    await expect(page.getByText(/Lost the connection/)).toBeHidden();
  });
});
