// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { usePoll } from './usePoll';

function show(state: 'visible' | 'hidden') {
  Object.defineProperty(document, 'visibilityState', { value: state, configurable: true });
  document.dispatchEvent(new Event('visibilitychange'));
}

describe('usePoll (DEV4-04)', () => {
  beforeEach(() => void vi.useFakeTimers());
  afterEach(() => {
    show('visible');
    vi.useRealTimers();
  });

  it('asks now and again, stops while the tab is hidden and asks at once when it is back', async () => {
    const work = vi.fn(() => Promise.resolve());
    const { unmount } = renderHook(() => usePoll(work, 1000));
    expect(work.mock.calls).toEqual([[false]]);
    await vi.advanceTimersByTimeAsync(2500);
    expect(work.mock.calls).toEqual([[false], [true], [true]]);
    show('hidden');
    await vi.advanceTimersByTimeAsync(60_000);
    expect(work).toHaveBeenCalledTimes(3);
    show('visible');
    expect(work).toHaveBeenCalledTimes(4);
    await vi.advanceTimersByTimeAsync(1000);
    expect(work).toHaveBeenCalledTimes(5);
    unmount();
    await vi.advanceTimersByTimeAsync(5000);
    expect(work).toHaveBeenCalledTimes(5);
  });

  it('asks no more when the screen is left while an answer is on its way', async () => {
    let answer: () => void = () => undefined;
    const work = vi.fn(() => new Promise<void>((done) => (answer = done)));
    const { unmount } = renderHook(() => usePoll(work, 1000));
    unmount();
    answer();
    await vi.advanceTimersByTimeAsync(5000);
    expect(work).toHaveBeenCalledTimes(1);
  });

  it('goes on after a failed answer and does nothing without a pause given', async () => {
    const work = vi.fn(() => Promise.reject(new Error('x')));
    const { rerender } = renderHook(({ ms }: { ms: number | null }) => usePoll(work, ms, { now: false }), { initialProps: { ms: null as number | null } });
    await vi.advanceTimersByTimeAsync(5000);
    expect(work).not.toHaveBeenCalled();
    rerender({ ms: 1000 });
    await vi.advanceTimersByTimeAsync(2100);
    expect(work.mock.calls).toEqual([[true], [true]]);
  });
});
