// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { act, render } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { jsonResponse } from '../test-utils';
import { useIdleLock } from './useIdleLock';

function Probe({ onIdle }: { onIdle: () => void }) {
  useIdleLock(15, onIdle);
  return null;
}

const fetchMock = vi.fn<typeof fetch>(() => Promise.resolve(jsonResponse(204, null)));

beforeEach(() => {
  vi.useFakeTimers();
  fetchMock.mockClear();
  vi.stubGlobal('fetch', fetchMock);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('useIdleLock', () => {
  it('locks after the idle time with no input', () => {
    const onIdle = vi.fn();
    render(<Probe onIdle={onIdle} />);
    act(() => vi.advanceTimersByTime(14 * 60_000));
    expect(onIdle).not.toHaveBeenCalled();
    act(() => vi.advanceTimersByTime(61_000));
    expect(onIdle).toHaveBeenCalledTimes(1);
  });

  it('input keeps it open and is reported to the server once a minute', () => {
    const onIdle = vi.fn();
    render(<Probe onIdle={onIdle} />);
    for (let i = 0; i < 6; i += 1) {
      act(() => vi.advanceTimersByTime(5 * 60_000));
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'a' }));
    }
    act(() => vi.advanceTimersByTime(10_000));
    expect(onIdle).not.toHaveBeenCalled();
    const beats = fetchMock.mock.calls.filter(([url]) => url === '/api/auth/activity');
    expect(beats.length).toBeGreaterThan(0);
    expect(beats.length).toBeLessThanOrEqual(6);
  });
});
