// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The display store keeps the screen and the server in step (M9.2 security review, findings
// 1 and 2): a change names only its own fields, changes go out in order, a late answer does
// not undo a newer choice, and a slow load does not paint over a change made meanwhile.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setCsrfToken } from '../api';
import { DISPLAY_DEFAULTS, jsonResponse } from '../test-utils';
import { changeDisplay, displayState, forgetCachedPalette, loadDisplay, resetDisplay } from './display';

interface Pending {
  method: string;
  body: Record<string, unknown>;
  answer: (response: Response) => void;
}

let pending: Pending[];

function fakeServer(): void {
  pending = [];
  vi.stubGlobal(
    'fetch',
    vi.fn<typeof fetch>(
      (_input, init) =>
        new Promise<Response>((answer) => {
          pending.push({
            method: init?.method ?? 'GET',
            body: init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {},
            answer,
          });
        }),
    ),
  );
}

async function tick(): Promise<void> {
  for (let i = 0; i < 5; i += 1) await Promise.resolve();
  await new Promise((resolve) => setTimeout(resolve, 0));
}

beforeEach(() => {
  setCsrfToken('tok');
  window.localStorage.clear();
  resetDisplay();
  fakeServer();
});

afterEach(() => {
  vi.unstubAllGlobals();
  resetDisplay();
});

describe('display store (M9.2)', () => {
  it('sends only the fields a change names, one change at a time', async () => {
    const first = changeDisplay({ palette: 'forest' });
    const second = changeDisplay({ date_format: 'ymd' });
    await tick();
    expect(pending).toHaveLength(1); // the second waits for the first answer
    expect(pending[0]).toMatchObject({ method: 'PATCH', body: { palette: 'forest' } });
    pending[0]?.answer(jsonResponse(200, { ...DISPLAY_DEFAULTS, palette: 'forest' }));
    await first;
    await tick();
    expect(pending).toHaveLength(2);
    expect(pending[1]?.body).toEqual({ date_format: 'ymd' });
    // The first answer did not undo the newer choice on screen.
    expect(displayState().prefs).toMatchObject({ palette: 'forest', date_format: 'ymd' });
    pending[1]?.answer(jsonResponse(200, { ...DISPLAY_DEFAULTS, palette: 'forest', date_format: 'ymd' }));
    await second;
    expect(displayState().prefs).toMatchObject({ palette: 'forest', date_format: 'ymd' });
  });

  it('a refused change does not undo a newer change of the same field', async () => {
    const first = changeDisplay({ palette: 'forest' }).catch((err: unknown) => err);
    const second = changeDisplay({ palette: 'violet' });
    await tick();
    pending[0]?.answer(jsonResponse(500, { error: { code: 'boom', message: 'x' } }));
    expect(await first).toBeInstanceOf(Error);
    expect(displayState().prefs.palette).toBe('violet');
    expect(document.documentElement.dataset.palette).toBe('violet');
    await tick();
    pending[1]?.answer(jsonResponse(200, { ...DISPLAY_DEFAULTS, palette: 'violet' }));
    await second;
    expect(displayState().prefs.palette).toBe('violet');
  });

  it('a refused change puts back only its own fields', async () => {
    void changeDisplay({ date_format: 'mdy' });
    await tick();
    pending[0]?.answer(jsonResponse(200, { ...DISPLAY_DEFAULTS, date_format: 'mdy' }));
    await tick();
    const refused = changeDisplay({ palette: 'amber' }).catch((err: unknown) => err);
    await tick();
    pending[1]?.answer(jsonResponse(500, { error: { code: 'boom', message: 'x' } }));
    expect(await refused).toBeInstanceOf(Error);
    expect(displayState().prefs).toMatchObject({ palette: null, date_format: 'mdy' });
    expect(document.documentElement.dataset.palette).toBeUndefined();
  });

  it('a slow load keeps what was changed while it was on its way', async () => {
    const loading = loadDisplay();
    void changeDisplay({ language: 'vi' });
    await tick();
    const get = pending.find((p) => p.method === 'GET');
    get?.answer(jsonResponse(200, { ...DISPLAY_DEFAULTS, palette: 'violet', language: 'en' }));
    await loading;
    expect(displayState().prefs).toMatchObject({ palette: 'violet', language: 'vi' });
  });

  it('forgets the cached palette on sign-out', async () => {
    void changeDisplay({ palette: 'amber' });
    expect(window.localStorage.getItem('eve.palette')).toBe('amber');
    forgetCachedPalette();
    expect(window.localStorage.getItem('eve.palette')).toBeNull();
    await tick();
    pending[0]?.answer(jsonResponse(200, { ...DISPLAY_DEFAULTS, palette: 'amber' }));
  });
});
