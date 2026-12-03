// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Hệ thống > Cập nhật (M9 PR11a, round 13): what the page shows for each state of the host
// updater, "Kiểm tra lại", and the red dot's event.
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { jsonResponse, routedFetch } from '../../test-utils';
import { sourcePath } from '../notify/api';
import type { ApplyInfo, Release, UpdateInfo } from './api';
import { UPDATE_EVENT } from './api';
import { UpdatePage } from './UpdatePage';

let api: ReturnType<typeof routedFetch>;

function release(version: string, extra: Partial<Release> = {}): Release {
  return {
    tag: `eve-v${version}`,
    version,
    commit: `${version.replace(/\./g, '')}aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa`.slice(0, 40),
    date: '2026-12-01',
    migrations: 2,
    signed: true,
    sections: [
      { kind: 'security', title: 'Bảo mật', items: [{ title: 'Vá lỗi đọc tệp', summary: '' }] },
      {
        kind: 'features',
        title: 'Tính năng',
        items: [{ title: `Trang mới ở ${version}`, summary: 'Có nút Kiểm tra lại.' }],
      },
      { kind: 'notes', title: 'Lưu ý khi cập nhật', items: [{ title: 'Đổi cổng', summary: 'mặc định sang 8081.' }] },
    ],
    ...extra,
  };
}

function applyInfo(extra: Partial<ApplyInfo> = {}): ApplyInfo {
  return {
    installed: true,
    ready: true,
    update_blocked: null,
    rollback_blocked: null,
    pending: false,
    cooldown_until: null,
    run: null,
    history: [],
    rollback: null,
    ...extra,
  };
}

function info(extra: Partial<UpdateInfo> = {}): UpdateInfo {
  return {
    installed: true,
    problem: null,
    running: { version: '0.0.0', commit: '5feee48', built_at: '2026-11-28T08:00:00Z', tag: 'eve-v0.0.0' },
    checked_at: new Date().toISOString(),
    check_ok: true,
    check_error: null,
    latest: release('0.0.2'),
    available: true,
    newer: [release('0.0.2'), release('0.0.1', { migrations: 1 })],
    earlier: [release('0.0.0', { migrations: null })],
    more_newer: false,
    pending_check: false,
    can_check: true,
    apply: applyInfo(),
    ...extra,
  };
}

function renderPage() {
  return render(
    <MemoryRouter>
      <UpdatePage />
    </MemoryRouter>,
  );
}

beforeEach(async () => {
  await i18n.changeLanguage('vi');
  setCsrfToken('tok');
  api = routedFetch();
  vi.stubGlobal('fetch', api.fn);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('UpdatePage', () => {
  it('says the updater is not installed and cannot be asked', async () => {
    api.queue(
      'GET /api/system/update',
      jsonResponse(200, info({ installed: false, latest: null, available: false, newer: [], earlier: [], checked_at: null, check_ok: null, can_check: false })),
    );
    renderPage();
    expect(await screen.findByRole('heading', { name: 'Trình cập nhật chưa được cài' })).toBeInTheDocument();
    expect(screen.getByText('Chưa kiểm tra lần nào')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Kiểm tra lại' })).toBeDisabled();
    expect(screen.queryByRole('heading', { name: /Bản mới/ })).not.toBeInTheDocument();
  });

  it('shows the new version, what to know first and what it brings', async () => {
    api.queue('GET /api/system/update', jsonResponse(200, info()));
    const seen = vi.fn();
    window.addEventListener(UPDATE_EVENT, seen);
    renderPage();
    const news = await screen.findByRole('region', { name: 'Bản mới v0.0.2' });
    expect(screen.getByText('Có bản mới v0.0.2')).toBeInTheDocument();
    expect(within(news).getByText('Phát hành ngày 01/12/2026')).toBeInTheDocument();
    expect(within(news).getByText(/Cập nhật lên bản mới nhất cũng mang theo 1 bản/)).toBeInTheDocument();
    const before = within(news).getByRole('note');
    expect(within(before).getByText(/Có 2 thay đổi cơ sở dữ liệu/)).toBeInTheDocument();
    expect(within(before).getByText(/ngừng khoảng 1 đến 3 phút/)).toBeInTheDocument();
    // The notes of every newer version, here one from each.
    expect(within(before).getAllByText('Đổi cổng')).toHaveLength(2);
    // Features come before fixes and security, whatever order the notes had.
    const groups = within(news).getAllByRole('heading', { level: 5 }).map((h) => h.textContent);
    expect(groups.slice(0, 2)).toEqual(['Tính năng1', 'Bảo mật1']);
    expect(within(news).getByText('Trang mới ở 0.0.2')).toBeInTheDocument();
    expect(within(news).getByRole('button', { name: 'Cập nhật ngay' })).toBeEnabled();
    expect(within(news).getByText('v0.0.1', { exact: false })).toBeInTheDocument();
    const earlier = screen.getByRole('region', { name: 'Các bản trước' });
    expect(within(earlier).getByText('đang chạy')).toBeInTheDocument();
    expect(screen.getByText('5feee48')).toBeInTheDocument();
    expect(seen).toHaveBeenCalled();
    expect((seen.mock.calls[0]?.[0] as CustomEvent).detail).toEqual({
      available: true,
      version: '0.0.2',
      running: { version: '0.0.0', commit: '5feee48', built_at: '2026-11-28T08:00:00Z', tag: 'eve-v0.0.0' },
    });
    window.removeEventListener(UPDATE_EVENT, seen);
  });

  it('shows release notes as text, never as markup', async () => {
    const evil = release('0.0.1', {
      sections: [{ kind: 'features', title: 'Tính năng', items: [{ title: '<img src=x onerror=alert(1)>', summary: '<b>x</b>' }] }],
    });
    api.queue('GET /api/system/update', jsonResponse(200, info({ latest: evil, newer: [evil], earlier: [] })));
    const { container } = renderPage();
    expect(await screen.findByText('<img src=x onerror=alert(1)>')).toBeInTheDocument();
    expect(container.querySelector('img')).toBeNull();
  });

  it('is up to date when nothing is newer', async () => {
    api.queue('GET /api/system/update', jsonResponse(200, info({ available: false, newer: [], latest: release('0.0.0') })));
    renderPage();
    expect(await screen.findByText('Đang là bản mới nhất')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Cập nhật ngay' })).not.toBeInTheDocument();
  });

  it('explains a failed check in words, never with the raw code', async () => {
    api.queue('GET /api/system/update', jsonResponse(200, info({ check_ok: false, check_error: 'fetch_failed' })));
    renderPage();
    expect(await screen.findByText(/Không lấy được dữ liệu từ GitHub/)).toBeInTheDocument();
  });

  it('asks the updater to check again and follows it', async () => {
    const before = '2026-11-28T20:00:00Z';
    api.queue('GET /api/system/update', jsonResponse(200, info({ checked_at: before })));
    api.queue('POST /api/system/update/check', jsonResponse(202, { id: '20261128T200000Z-0123abcd', made: true }));
    api.queue('GET /api/system/update', jsonResponse(200, info({ checked_at: before, pending_check: true })));
    api.queue('GET /api/system/update', jsonResponse(200, info({ checked_at: '2026-11-28T20:01:00Z' })));
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Kiểm tra lại' }));
    expect(await screen.findByText('Đang chờ trình cập nhật kiểm tra...')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Kiểm tra lại' })).toBeDisabled();
    const post = api.fn.mock.calls.find(([, init]) => init?.method === 'POST');
    expect(post?.[1]?.headers).toMatchObject({ 'X-CSRF-Token': 'tok' });
    expect(await screen.findByText('Đã kiểm tra xong.', undefined, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Kiểm tra lại' })).toBeEnabled();
  });

  it('says so when a check was asked a moment ago', async () => {
    api.queue('GET /api/system/update', jsonResponse(200, info()));
    api.queue('POST /api/system/update/check', jsonResponse(429, { error: { code: 'rate_limited', message: 'x' } }));
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Kiểm tra lại' }));
    expect(await screen.findByText('Vừa kiểm tra xong, vui lòng thử lại sau ít giây.')).toBeInTheDocument();
  });

  it('warns when the daily check has not run for more than two days', async () => {
    const old = new Date(Date.now() - 49 * 60 * 60 * 1000).toISOString();
    api.queue('GET /api/system/update', jsonResponse(200, info({ checked_at: old })));
    renderPage();
    expect(await screen.findByText(/Đã hơn hai ngày chưa kiểm tra/)).toBeInTheDocument();
  });

  it('does not warn after one missed daily check', async () => {
    const old = new Date(Date.now() - 40 * 60 * 60 * 1000).toISOString();
    api.queue('GET /api/system/update', jsonResponse(200, info({ checked_at: old })));
    renderPage();
    expect(await screen.findByRole('button', { name: 'Kiểm tra lại' })).toBeInTheDocument();
    expect(screen.queryByText(/chưa kiểm tra\./)).not.toBeInTheDocument();
  });

  it('says when the server is further behind than the list goes', async () => {
    api.queue('GET /api/system/update', jsonResponse(200, info({ earlier: [], more_newer: true })));
    renderPage();
    expect(await screen.findByText(/Máy chủ chậm hơn cả 2 bản trong danh sách/)).toBeInTheDocument();
  });

  it('offers to try again when the page cannot load', async () => {
    api.queue('GET /api/system/update', jsonResponse(500, { error: { code: 'internal_error', message: 'x' } }));
    api.queue('GET /api/system/update', jsonResponse(200, info()));
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Thử lại' }));
    expect(await screen.findByRole('region', { name: 'Bản mới v0.0.2' })).toBeInTheDocument();
  });
});

describe('update notice', () => {
  it('opens the Update page', () => {
    expect(sourcePath({ id: 3, source_ref: 'update:eve-v0.0.1' })).toBe('/settings/update');
  });
});

