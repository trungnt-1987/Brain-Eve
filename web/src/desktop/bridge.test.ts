// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest';

import { say } from './bridge';

afterEach(() => {
  delete window.__EVE_DESKTOP__;
  vi.useRealTimers();
});

const leaving = () => !window.dispatchEvent(new Event('beforeunload', { cancelable: true }));

it('a word to the window does not make the page ask whether to leave', async () => {
  vi.useFakeTimers();
  vi.spyOn(console, 'error').mockImplementation(() => undefined); // jsdom cannot go there
  window.__EVE_DESKTOP__ = true;
  const warn = (event: Event) => event.preventDefault(); // as while a meeting is recorded
  window.addEventListener('beforeunload', warn);
  expect(leaving()).toBe(true);
  say('locked');
  await vi.advanceTimersByTimeAsync(10);
  expect(leaving()).toBe(false);
  await vi.advanceTimersByTimeAsync(300);
  expect(leaving()).toBe(true);
  window.removeEventListener('beforeunload', warn);
});
