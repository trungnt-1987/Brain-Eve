// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
//
// End-to-end tests for Eve v0.0.0 (EVE-054). Starts three local processes, all bound to
// 127.0.0.1: a fake Ollama (deterministic chat engine), a throw-away Eve server and the
// built web app served by `vite preview` (which proxies /api and /ws like nginx does).
import { defineConfig, devices } from '@playwright/test';

const python = process.env.EVE_PYTHON ?? 'python3';
const chromium = process.env.PW_CHROMIUM_PATH; // e.g. /opt/pw-browsers/chromium in a sandbox
// E2E_BASE_URL points the suite at an already running front end instead of `vite preview`,
// e.g. the eve-web nginx container on http://127.0.0.1:8080 (tests the real proxy and CSP).
export const baseURL = process.env.E2E_BASE_URL ?? 'http://127.0.0.1:5173';
const viteServer = {
  command: 'npm --prefix ../../web run build && npm --prefix ../../web run preview -- --port 5173 --strictPort',
  url: 'http://127.0.0.1:5173/',
  reuseExistingServer: false,
  timeout: 180_000,
};

export default defineConfig({
  testDir: './specs',
  fullyParallel: false,
  workers: 1, // one owner, one session, TOTP steps cannot be replayed
  forbidOnly: !!process.env.CI,
  retries: 0,
  timeout: 30_000,
  expect: { timeout: 10_000 },
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  use: {
    baseURL,
    trace: 'off',
    screenshot: 'only-on-failure',
    locale: 'vi-VN',
    timezoneId: 'Asia/Ho_Chi_Minh',
    // The service worker keeps the app frame (M9 PR10); only 10-pwa.spec.ts turns it on, so
    // every other test talks to the server directly and page.route() sees every request.
    serviceWorkers: 'block',
    launchOptions: chromium ? { executablePath: chromium } : {},
  },
  projects: [
    { name: 'setup', testMatch: /auth\.setup\.ts/ },
    {
      name: 'app',
      testMatch: /\d\d-.*\.spec\.ts/,
      dependencies: ['setup'],
      use: { ...devices['Desktop Chrome'], storageState: '.e2e/owner-state.json' },
    },
    {
      name: 'mobile',
      testMatch: /mobile(-a11y|-screens)?\.spec\.ts/,
      dependencies: ['app'],
      use: { ...devices['Pixel 7'], storageState: '.e2e/owner-state.json' },
    },
    {
      name: 'logout',
      testMatch: /zz-logout\.spec\.ts/,
      dependencies: ['mobile'],
      use: { ...devices['Desktop Chrome'], storageState: '.e2e/owner-state.json' },
    },
  ],
  webServer: [
    {
      command: `${python} stack/fake_ollama.py`,
      url: 'http://127.0.0.1:11434/api/tags',
      reuseExistingServer: false,
      timeout: 30_000,
    },
    {
      command: 'bash stack/start-server.sh',
      url: 'http://127.0.0.1:8000/api/health',
      env: {
        EVE_PYTHON: python,
        EVE_E2E_PASSWORD: 'E2e-only-Passw0rd-not-real',
        EVE_ALLOWED_ORIGINS: new URL(baseURL).origin,
        // Never reach a real bot API from a test run.
        EVE_CHANNEL_POLLING: 'false',
      },
      reuseExistingServer: false,
      timeout: 60_000,
    },
    ...(process.env.E2E_BASE_URL ? [] : [viteServer]),
  ],
});
