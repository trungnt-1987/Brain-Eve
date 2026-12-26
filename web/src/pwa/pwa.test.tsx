// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import i18n, { LANGUAGE_NOT_LOADED } from '../i18n';
import { App } from '../App';
import { request, setBrain } from '../api';
import { jsonResponse } from '../test-utils';
import { isGatewayDown, isReachable, reportFailure, reportResponse, resetConnection } from './connection';
import { resetInstall } from './install';
import { HINT_EVERY_MS, InstallButton, IosInstallHint, PwaBands } from './PwaBands';
import { serverBuild, untilCheckHour } from './version';

const fetchMock = vi.fn<typeof fetch>();
const IPHONE =
  'Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1';

function htmlResponse(status: number) {
  return new Response('<html>Bad Gateway</html>', { status, headers: { 'Content-Type': 'text/html' } });
}

beforeEach(async () => {
  fetchMock.mockReset();
  vi.stubGlobal('fetch', fetchMock);
  resetConnection();
  resetInstall();
  window.localStorage.clear();
  document.head.querySelector('meta[name="eve-build"]')?.remove();
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  resetConnection();
});

describe('connection', () => {
  it('tells the server is down only for network failures and gateway error pages', () => {
    expect(isGatewayDown(htmlResponse(502))).toBe(true);
    expect(isGatewayDown(htmlResponse(504))).toBe(true);
    expect(isGatewayDown(htmlResponse(503))).toBe(true);
    // Eve's own 503 (an provider that is not ready) is an answer from the server.
    expect(isGatewayDown(jsonResponse(503, { error: { code: 'provider_unavailable' } }))).toBe(false);
    expect(isGatewayDown(jsonResponse(500, {}))).toBe(false);
    // Cloudflare (option B) answers 520-530 with its own page when the server is down.
    expect(isGatewayDown(htmlResponse(530))).toBe(true);
    expect(isGatewayDown(htmlResponse(429))).toBe(false);
    expect(isGatewayDown(htmlResponse(404))).toBe(false);
    reportFailure(new DOMException('stopped', 'AbortError'));
    expect(isReachable()).toBe(true);
    reportResponse(htmlResponse(502));
    expect(isReachable()).toBe(false);
    reportResponse(jsonResponse(401, {}));
    expect(isReachable()).toBe(true);
  });

  it('shows the band while the server does not answer and asks again', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    fetchMock.mockRejectedValueOnce(new TypeError('Failed to fetch'));
    render(<PwaBands />);
    await expect(request('GET', '/api/notes')).rejects.toThrow('Failed to fetch');
    const band = await screen.findByRole('status');
    expect(band).toHaveTextContent('Mất kết nối với máy chủ Eve. Đang thử lại…');

    // The first check after 3 seconds still fails; "Thử lại ngay" asks at once.
    fetchMock.mockResolvedValueOnce(htmlResponse(502));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3_000);
    });
    expect(fetchMock).toHaveBeenLastCalledWith('/api/health', expect.objectContaining({ cache: 'no-store' }));
    expect(screen.getByRole('status')).toBeInTheDocument();
    fetchMock.mockResolvedValueOnce(jsonResponse(200, { status: 'ok' }));
    await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).click(screen.getByRole('button', { name: 'Thử lại ngay' }));
    await waitFor(() => expect(screen.queryByRole('status')).toBeNull());
  });

  it('keeps asking while nginx says the server is down, every time, until it answers', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    fetchMock.mockResolvedValue(htmlResponse(502));
    render(<PwaBands />);
    await expect(request('GET', '/api/notes')).rejects.toThrow();
    expect(await screen.findByRole('status')).toHaveTextContent('Mất kết nối');
    const checks = () => fetchMock.mock.calls.filter(([url]) => String(url) === '/api/health').length;
    // 3 + 5 + 10 + 30 + 30 seconds: five checks, all answered 502 by nginx.
    for (const step of [3_000, 5_000, 10_000, 30_000, 30_000]) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(step);
      });
    }
    expect(checks()).toBe(5);
    expect(screen.getByRole('status')).toBeInTheDocument();
    // A rate limit or a missing page is still an answer from the server.
    fetchMock.mockResolvedValue(jsonResponse(429, {}));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(30_000);
    });
    await waitFor(() => expect(screen.queryByRole('status')).toBeNull());
    expect(isReachable()).toBe(true);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(120_000);
    });
    expect(checks()).toBe(6);
  });

  it('waits for the server instead of showing the sign-in page', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    fetchMock.mockRejectedValueOnce(new TypeError('Failed to fetch'));
    render(<App />);
    expect(await screen.findByText('Chưa kết nối được máy chủ Eve. Eve tự thử lại khi có mạng.')).toBeInTheDocument();
    expect(screen.queryByLabelText('Mật khẩu')).toBeNull();
    // The server is back: health, then the session check (signed out here).
    fetchMock.mockImplementation((input) =>
      Promise.resolve(String(input) === '/api/health' ? jsonResponse(200, { status: 'ok' }) : jsonResponse(401, {})),
    );
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3_000);
    });
    expect(await screen.findByLabelText('Mật khẩu')).toBeInTheDocument();
    expect(screen.queryByText(/Mất kết nối/)).toBeNull();
  });
});

describe('new version', () => {
  function stamp(id: string) {
    const meta = document.createElement('meta');
    meta.name = 'eve-build';
    meta.content = id;
    document.head.append(meta);
  }

  it('reads only a well-formed build id', async () => {
    fetchMock.mockResolvedValueOnce(jsonResponse(200, { build: '<script>' }));
    expect(await serverBuild()).toBeNull();
    fetchMock.mockResolvedValueOnce(jsonResponse(404, {}));
    expect(await serverBuild()).toBeNull();
    fetchMock.mockResolvedValueOnce(jsonResponse(200, { build: 'cc499d09da1a46bf' }));
    expect(await serverBuild()).toBe('cc499d09da1a46bf');
  });

  it('asks when the page opens and at 3h, offers a reload, never reloads by itself', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, now: new Date(2026, 10, 29, 2, 30, 0) });
    stamp('aaaa1111bbbb2222');
    fetchMock.mockResolvedValue(jsonResponse(200, { build: 'aaaa1111bbbb2222' }));
    render(<PwaBands />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/version.json', expect.objectContaining({ cache: 'no-store' })));
    expect(screen.queryByRole('status')).toBeNull();

    // No more asking every 10 minutes (owner, C1 and round 13 U3): the next check is at 3h.
    fetchMock.mockResolvedValue(jsonResponse(200, { build: 'cccc3333dddd4444' }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(20 * 60_000);
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('status')).toBeNull();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10 * 60_000);
    });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    const band = await screen.findByRole('status');
    expect(band).toHaveTextContent('Eve có bản cập nhật mới.');
    expect(screen.getByRole('button', { name: 'Tải lại' })).toBeInTheDocument();
    await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).click(screen.getByRole('button', { name: 'Để sau' }));
    expect(screen.queryByRole('status')).toBeNull();
  });

  it('a tab hidden at 3h asks when it is shown again', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, now: new Date(2026, 10, 29, 2, 50, 0) });
    stamp('aaaa1111bbbb2222');
    fetchMock.mockResolvedValue(jsonResponse(200, { build: 'aaaa1111bbbb2222' }));
    const visibility = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible');
    render(<PwaBands />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    visibility.mockReturnValue('hidden');
    document.dispatchEvent(new Event('visibilitychange'));
    fetchMock.mockResolvedValue(jsonResponse(200, { build: 'cccc3333dddd4444' }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(15 * 60_000);
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    visibility.mockReturnValue('visible');
    await act(async () => {
      document.dispatchEvent(new Event('visibilitychange'));
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(await screen.findByRole('status')).toHaveTextContent('Eve có bản cập nhật mới.');
  });

  it('says why a language did not come: an updated Eve reloads the page, else it waits (RQA1-02)', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const reload = vi.fn();
    const real = window.location;
    window.sessionStorage.clear();
    Object.defineProperty(window, 'location', { configurable: true, value: { ...real, pathname: '/overview', reload } });
    const ask = () => act(async () => void window.dispatchEvent(new Event(LANGUAGE_NOT_LOADED)));
    try {
      stamp('aaaa1111bbbb2222');
      fetchMock.mockResolvedValue(jsonResponse(200, { build: 'aaaa1111bbbb2222' }));
      render(<PwaBands />);
      await ask();
      expect(await screen.findByRole('alert')).toHaveTextContent('Chưa tải được ngôn ngữ vừa chọn');
      await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).click(screen.getByRole('button', { name: 'Để sau' }));
      expect(screen.queryByRole('alert')).toBeNull();
      expect(reload).not.toHaveBeenCalled();

      fetchMock.mockResolvedValue(jsonResponse(200, { build: 'cccc3333dddd4444' }));
      await ask();
      expect(await screen.findByRole('alert')).toHaveTextContent('Eve vừa được cập nhật. Trang đang tải lại');
      await act(async () => void (await vi.advanceTimersByTimeAsync(1600)));
      expect(reload).toHaveBeenCalledTimes(1);
    } finally {
      Object.defineProperty(window, 'location', { configurable: true, value: real });
    }
  });

  it('counts the time to the next 3h on this device', () => {
    expect(untilCheckHour(new Date(2026, 10, 29, 2, 30, 0))).toBe(30 * 60_000);
    expect(untilCheckHour(new Date(2026, 10, 29, 3, 0, 0))).toBe(24 * 60 * 60_000);
    expect(untilCheckHour(new Date(2026, 10, 28, 23, 0, 0))).toBe(4 * 60 * 60_000);
  });

  it('does not ask in development, where the page has no build id', async () => {
    render(<PwaBands />);
    await act(async () => Promise.resolve());
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe('install', () => {
  function offer() {
    const prompt = vi.fn(() => Promise.resolve());
    const event = Object.assign(new Event('beforeinstallprompt'), {
      prompt,
      userChoice: Promise.resolve({ outcome: 'accepted' as const }),
    });
    act(() => {
      window.dispatchEvent(event);
    });
    return prompt;
  }

  it('shows "Cài Eve lên máy" only when the browser offers installing', async () => {
    const onIos = vi.fn();
    render(<InstallButton compact={false} onIos={onIos} />);
    expect(screen.queryByRole('button')).toBeNull();
    const prompt = offer();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Cài Eve lên máy' }));
    expect(prompt).toHaveBeenCalledOnce();
    expect(onIos).not.toHaveBeenCalled();
    // An offer can be used once; installed, the button is gone.
    act(() => {
      window.dispatchEvent(new Event('appinstalled'));
    });
    expect(screen.queryByRole('button')).toBeNull();
  });

  it('on an iPhone explains Share > Add to Home Screen at most once a week', async () => {
    vi.spyOn(navigator, 'userAgent', 'get').mockReturnValue(IPHONE);
    vi.stubGlobal('isSecureContext', true);
    const user = userEvent.setup();
    const first = render(<IosInstallHint open={false} onClose={() => undefined} />);
    expect(screen.getByRole('heading', { name: 'Cài Eve lên iPhone' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Để sau' }));
    expect(screen.queryByRole('heading')).toBeNull();
    first.unmount();

    // Again within the week: nothing; the sidebar button still opens it.
    const again = render(<IosInstallHint open={false} onClose={() => undefined} />);
    expect(screen.queryByRole('heading')).toBeNull();
    again.rerender(<IosInstallHint open onClose={() => undefined} />);
    expect(screen.getByRole('heading', { name: 'Cài Eve lên iPhone' })).toHaveFocus();
    again.unmount();

    // A week later it comes back; "Đừng nhắc nữa" ends it.
    const later = Date.now() + HINT_EVERY_MS + 1_000;
    vi.spyOn(Date, 'now').mockReturnValue(later);
    render(<IosInstallHint open={false} onClose={() => undefined} />);
    await user.click(screen.getByRole('button', { name: 'Đừng nhắc nữa' }));
    expect(window.localStorage.getItem('eve.pwa.iosHint')).toBe('never');
  });

  it('says nothing on a computer that cannot install', () => {
    render(<IosInstallHint open={false} onClose={() => undefined} />);
    render(<InstallButton compact onIos={() => undefined} />);
    expect(screen.queryByRole('heading')).toBeNull();
    expect(screen.queryByRole('button')).toBeNull();
  });
});

describe('a Brain that is gone (QA1-14)', () => {
  afterEach(() => setBrain(null));

  it('says so in the UI language with a button to the default Brain', async () => {
    const gone = () => jsonResponse(404, { error: { code: 'brain_not_found', message: 'Brain not found' } });
    fetchMock.mockImplementation(() => Promise.resolve(gone()));
    const assign = vi.fn();
    vi.stubGlobal('location', { ...window.location, assign });
    render(<PwaBands />);
    setBrain('abcd1234');
    // Another Brain looked for on the Brains screen says nothing about this one.
    await act(async () => void (await request('GET', '/api/brains/zzzz9999').catch(() => undefined)));
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    await act(async () => {
      await expect(request('GET', '/api/kanban')).rejects.toThrow('Bộ não này không còn mở (đã xoá).');
    });
    expect(screen.getByRole('alert')).toHaveTextContent('Bộ não này không còn mở (đã xoá).');
    await userEvent.setup().click(screen.getByRole('button', { name: 'Mở bộ não mặc định' }));
    expect(assign).toHaveBeenCalledWith('/');
  });
});
