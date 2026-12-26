// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// QA7-019: a screen opened without a connection says so and comes back by itself.
import { render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../i18n';
import i18n from '../i18n';
import { ScreenBoundary } from './ScreenBoundary';

function Broken({ error }: { error: Error }): never {
  throw error;
}

describe('ScreenBoundary', () => {
  const reload = vi.fn();
  beforeEach(async () => {
    await i18n.changeLanguage('vi');
    reload.mockClear();
    window.sessionStorage.clear();
    vi.spyOn(console, 'error').mockImplementation(() => undefined);
    Object.defineProperty(window, 'location', {
      configurable: true,
      value: { ...window.location, pathname: '/skills', reload },
    });
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('says the connection is lost when the code of a screen cannot be fetched, and reloads once the server answers', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let online = false;
    const fetchMock = vi.fn<typeof fetch>(() =>
      online ? Promise.resolve(new Response('{}', { status: 200 })) : Promise.reject(new TypeError('Failed to fetch')),
    );
    vi.stubGlobal('fetch', fetchMock);
    render(
      <ScreenBoundary resetKey="/skills">
        <Broken error={new TypeError('Failed to fetch dynamically imported module: http://x/assets/SkillsPage-abc.js')} />
      </ScreenBoundary>,
    );
    expect(await screen.findByRole('alert')).toHaveTextContent('mất kết nối tới máy chủ Eve');
    expect(screen.getByRole('button', { name: 'Thử lại ngay' })).toBeInTheDocument();
    await vi.advanceTimersByTimeAsync(5100);
    expect(fetchMock).toHaveBeenCalled();
    expect(reload).not.toHaveBeenCalled(); // still offline
    online = true;
    await vi.advanceTimersByTimeAsync(5100);
    await waitFor(() => expect(reload).toHaveBeenCalledTimes(1));
    // The same screen is not reloaded again and again when its file is really gone.
    await vi.advanceTimersByTimeAsync(11000);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it('knows what the build says when the style sheet of a screen cannot be fetched', async () => {
    vi.stubGlobal('fetch', vi.fn<typeof fetch>(() => Promise.reject(new TypeError('Failed to fetch'))));
    render(
      <ScreenBoundary resetKey="/recurring">
        <Broken error={new Error('Unable to preload CSS for http://x/assets/DataTable-D2RNWe0s.css')} />
      </ScreenBoundary>,
    );
    expect(await screen.findByRole('alert')).toHaveTextContent('mất kết nối tới máy chủ Eve');
  });

  it('keeps the general message for an error of the screen itself', async () => {
    vi.stubGlobal('fetch', vi.fn());
    render(
      <ScreenBoundary resetKey="/notes">
        <Broken error={new Error('x is not a function')} />
      </ScreenBoundary>,
    );
    expect(await screen.findByRole('alert')).toHaveTextContent('Màn hình này gặp lỗi khi hiển thị');
    expect(screen.queryByText(/mất kết nối/)).toBeNull();
  });

  it('says that Eve was updated when the server has a newer build, and reloads (DEV4-11)', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const meta = document.createElement('meta');
    meta.name = 'eve-build';
    meta.content = 'aaaaaaaaaaaaaaaa';
    document.head.appendChild(meta);
    try {
      vi.stubGlobal('fetch', vi.fn<typeof fetch>(() => Promise.resolve(new Response('{"build":"bbbbbbbbbbbbbbbb"}'))));
      render(
        <ScreenBoundary resetKey="/skills">
          <Broken error={new TypeError('Failed to fetch dynamically imported module: http://x/assets/SkillsPage-abc.js')} />
        </ScreenBoundary>,
      );
      expect(await screen.findByRole('alert')).toHaveTextContent('Eve vừa được cập nhật');
      expect(screen.queryByText(/mất kết nối/)).toBeNull();
      await vi.advanceTimersByTimeAsync(2000);
      expect(reload).toHaveBeenCalledTimes(1);
    } finally {
      meta.remove();
    }
  });
});
