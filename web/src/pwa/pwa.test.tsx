// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from '../i18n';
import { App } from '../App';
import { request } from '../api';
import { jsonResponse } from '../test-utils';
import { isGatewayDown, isReachable, reportFailure, reportResponse, resetConnection } from './connection';
import { resetInstall } from './install';
import { HINT_EVERY_MS, InstallButton, IosInstallHint, PwaBands } from './PwaBands';
import { serverBuild, VERSION_CHECK_MS } from './version';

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
  it('tells the server is down only for network failures and nginx gateway errors', () => {
    expect(isGatewayDown(htmlResponse(502))).toBe(true);
    expect(isGatewayDown(htmlResponse(504))).toBe(true);
    expect(isGatewayDown(htmlResponse(503))).toBe(true);
    // Eve's own 503 (an engine that is not ready) is an answer from the server.
    expect(isGatewayDown(jsonResponse(503, { error: { code: 'engine_unavailable' } }))).toBe(false);
    expect(isGatewayDown(jsonResponse(500, {}))).toBe(false);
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

  it('offers a reload when the server has another build, never reloads by itself', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    stamp('aaaa1111bbbb2222');
    fetchMock.mockResolvedValue(jsonResponse(200, { build: 'aaaa1111bbbb2222' }));
    render(<PwaBands />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/version.json', expect.objectContaining({ cache: 'no-store' })));
    expect(screen.queryByRole('status')).toBeNull();

    fetchMock.mockResolvedValue(jsonResponse(200, { build: 'cccc3333dddd4444' }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(VERSION_CHECK_MS);
    });
    const band = await screen.findByRole('status');
    expect(band).toHaveTextContent('Eve có bản mới.');
    expect(screen.getByRole('button', { name: 'Tải lại' })).toBeInTheDocument();
    await userEvent.setup({ advanceTimers: vi.advanceTimersByTime }).click(screen.getByRole('button', { name: 'Để sau' }));
    expect(screen.queryByRole('status')).toBeNull();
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
