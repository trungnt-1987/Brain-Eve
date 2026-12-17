// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { afterEach, describe, expect, it, vi } from 'vitest';

import { handOverConnectReturn, isConnectReturn, openConnectWindow } from './connectWindow';

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe('sign-in window (v0.1.14)', () => {
  it('knows the return page of a sign-in by its marker', () => {
    expect(isConnectReturn('?meta=ready')).toBe(true);
    expect(isConnectReturn('?google=done&x=1')).toBe(true);
    expect(isConnectReturn('?oauth=acc_1&result=ok')).toBe(true);
    expect(isConnectReturn('?tab=bots')).toBe(false);
    expect(isConnectReturn('')).toBe(false);
  });

  it('opens a separate window and does not send Eve itself away', () => {
    const popup = { closed: false } as Window;
    const open = vi.spyOn(window, 'open').mockReturnValue(popup);
    const assign = vi.fn();
    vi.spyOn(window, 'location', 'get').mockReturnValue({ ...window.location, assign } as Location);
    openConnectWindow('https://www.facebook.com/dialog/oauth?x=1');
    expect(open).toHaveBeenCalledWith('https://www.facebook.com/dialog/oauth?x=1', 'eve-connect', expect.stringContaining('popup'));
    expect(assign).not.toHaveBeenCalled();
  });

  it('falls back to this window when the browser blocks the new one', () => {
    vi.spyOn(window, 'open').mockReturnValue(null);
    const assign = vi.fn();
    vi.spyOn(window, 'location', 'get').mockReturnValue({ ...window.location, assign } as Location);
    openConnectWindow('https://www.facebook.com/dialog/oauth?x=1');
    expect(assign).toHaveBeenCalledWith('https://www.facebook.com/dialog/oauth?x=1');
  });

  it('lets the button be pressed again when the window is closed without a result', () => {
    vi.useFakeTimers();
    const popup = { closed: false };
    vi.spyOn(window, 'open').mockReturnValue(popup as unknown as Window);
    const gone = vi.fn();
    openConnectWindow('https://www.facebook.com/dialog/oauth', gone);
    popup.closed = true;
    vi.advanceTimersByTime(1100);
    expect(gone).toHaveBeenCalledTimes(1);
  });

  it('is a normal page when no Eve window waits, and when the address is not a return page', async () => {
    expect(await handOverConnectReturn()).toBe(false); // no marker in the test address
  });
});
