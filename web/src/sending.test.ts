// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Whether what a form sent was saved (v0.1.29).
import { afterEach, expect, it, vi } from 'vitest';

import { request } from './api';
import { follow, sentNow, wasSaved } from './sending';

afterEach(() => vi.unstubAllGlobals());

it('knows the answer to what was sent at a moment: none, on its way, saved, refused', async () => {
  const at = sentNow();
  expect(wasSaved(at)).toBe(false);
  let answer: () => void = () => undefined;
  const saved = follow(new Promise<void>((yes) => (answer = yes)));
  expect(wasSaved(at)).toBe(true);
  answer();
  await saved;
  expect(wasSaved(at)).toBe(true);
  const next = sentNow();
  await expect(follow(Promise.reject(new Error('400')))).rejects.toThrow('400');
  expect(wasSaved(next)).toBe(false);
  // What was saved before that stays saved.
  expect(wasSaved(at)).toBe(true);
});

it('follows what changes something on the server, not a reading or a timed call', async () => {
  vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(new Response('{}', { status: 200 }))));
  const at = sentNow();
  await request('GET', '/api/notes');
  await request('POST', '/api/auth/activity', {}, { background: true });
  expect(sentNow()).toBe(at);
  await request('PUT', '/api/notes', {});
  expect(sentNow()).toBe(at + 1);
});
