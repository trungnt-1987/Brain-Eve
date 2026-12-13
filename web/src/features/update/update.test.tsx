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
    warnings: [],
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
    expect(screen.queryByRole('region', { name: 'Có gì mới' })).not.toBeInTheDocument();
    expect(screen.getByText(/Chưa có thông tin bản phát hành\. Trình cập nhật ghi/)).toBeInTheDocument();
  });

  it('shows what is new and what to know first in a card of its own, both buttons in the check card', async () => {
    api.queue('GET /api/system/update', jsonResponse(200, info()));
    const seen = vi.fn();
    window.addEventListener(UPDATE_EVENT, seen);
    renderPage();
    const check = await screen.findByRole('region', { name: 'Kiểm tra bản mới' });
    expect(screen.getAllByText('Có bản mới v0.0.2').length).toBeGreaterThan(0);
    // Not inside the check card any more (owner 12/12/2026).
    const news = screen.getByRole('region', { name: 'Có gì mới' });
    expect(check).not.toContainElement(news);
    expect(within(news).getByText('v0.0.2', { exact: false })).toBeInTheDocument();
    // A few lines of each new version, features first, no notes.
    const lines = [...news.querySelectorAll('.upd-news-rel li')];
    expect(lines.map((li) => li.textContent)).toEqual([
      'Trang mới ở 0.0.2',
      'Vá lỗi đọc tệp',
      'Trang mới ở 0.0.1',
      'Vá lỗi đọc tệp',
    ]);
    const before = within(news).getByRole('note', { name: 'Cần biết trước khi cập nhật' });
    expect(within(before).getByText(/Eve tự sao lưu dữ liệu và khoá/)).toBeInTheDocument();
    expect(within(before).getByText(/Có 2 thay đổi cơ sở dữ liệu/)).toBeInTheDocument();
    expect(within(before).getByText(/ngừng khoảng 1 đến 3 phút/)).toBeInTheDocument();
    // The notes of every newer version, here one from each.
    expect(within(before).getAllByText('Đổi cổng')).toHaveLength(2);
    // "Kiểm tra lại" and "Cập nhật ngay" side by side.
    expect(within(check).getByRole('button', { name: 'Kiểm tra lại' })).toBeEnabled();
    expect(within(check).getByRole('button', { name: 'Cập nhật ngay' })).toBeEnabled();
    expect(screen.getByText('5feee48')).toBeInTheDocument();
    expect(seen).toHaveBeenCalled();
    expect((seen.mock.calls[0]?.[0] as CustomEvent).detail).toEqual({
      available: true,
      version: '0.0.2',
      running: { version: '0.0.0', commit: '5feee48', built_at: '2026-11-28T08:00:00Z', tag: 'eve-v0.0.0' },
    });
    window.removeEventListener(UPDATE_EVENT, seen);
  });

  it('puts "Có gì mới" right above "Quay lại bản trước", and drops it once Eve has updated', async () => {
    const rollback = {
      update_id: 'u1',
      target: { version: '0.0.0', tag: 'eve-v0.0.0', commit: 'aaa' },
      until: '2026-12-19T02:10:00Z',
      restores_data: false,
      backup_at: null,
    };
    api.queue('GET /api/system/update', jsonResponse(200, info({ apply: applyInfo({ rollback }) })));
    const first = renderPage();
    const news = await screen.findByRole('region', { name: 'Có gì mới' });
    expect(news.nextElementSibling).toBe(screen.getByRole('region', { name: 'Quay lại bản trước' }));
    first.unmount();

    api.queue('GET /api/system/update', jsonResponse(200, info({ available: false, newer: [], apply: applyInfo({ rollback }) })));
    renderPage();
    expect(await screen.findByRole('region', { name: 'Quay lại bản trước' })).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Có gì mới' })).not.toBeInTheDocument();
    expect(screen.queryByRole('note', { name: 'Cần biết trước khi cập nhật' })).not.toBeInTheDocument();
  });

  it('lists every version on one timeline, new ones and the one in use marked (A10)', async () => {
    api.queue('GET /api/system/update', jsonResponse(200, info()));
    renderPage();
    const timeline = await screen.findByRole('region', { name: 'Lịch sử phiên bản' });
    expect(within(timeline).getByText('Đang dùng v0.0.0')).toBeInTheDocument();
    expect(within(timeline).getByText('Có bản mới v0.0.2')).toBeInTheDocument();
    const [first, second, third] = within(timeline)
      .getAllByRole('listitem')
      .filter((li) => li.classList.contains('upd-tl-item'));
    const items = [first, second, third].map((li) => li as HTMLElement);
    expect(items.map((li) => within(li).getByRole('heading', { level: 4 }).textContent)).toEqual(['v0.0.2', 'v0.0.1', 'v0.0.0']);
    expect(within(items[0] as HTMLElement).getByText('Mới')).toBeInTheDocument();
    expect(within(items[1] as HTMLElement).getByText('Mới')).toBeInTheDocument();
    expect(within(items[2] as HTMLElement).getByText('Đang dùng')).toBeInTheDocument();
    // Only the line of each version shows; a click opens what it changed (owner 10/12/2026).
    expect(within(timeline).queryAllByRole('heading', { level: 5 })).toHaveLength(0);
    const toggle = within(items[0] as HTMLElement).getByRole('button', { name: 'v0.0.2' });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    await userEvent.setup().click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    expect(within(items[1] as HTMLElement).queryAllByRole('heading', { level: 5 })).toHaveLength(0);
    // Every group of the opened version, with its icon; features first, notes as "Cần biết".
    const groups = within(items[0] as HTMLElement).getAllByRole('heading', { level: 5 }).map((h) => h.textContent);
    expect(groups).toEqual(['Tính năng1', 'Bảo mật1', 'Cần biết1']);
    expect(within(items[0] as HTMLElement).getByText('Có nút Kiểm tra lại.')).toBeInTheDocument();
    expect(within(timeline).queryByRole('navigation')).not.toBeInTheDocument();
    await userEvent.setup().click(toggle);
    expect(within(timeline).queryAllByRole('heading', { level: 5 })).toHaveLength(0);
  });

  it('says on the version in use when this server moved to it (K2)', async () => {
    const entry = {
      id: 'u1',
      action: 'update' as const,
      by: 'trung',
      requested_at: '2026-12-04T03:40:00Z',
      finished_at: '2026-12-04T03:44:00Z',
      result: 'success' as const,
      error: null,
      origin: { version: '0.0.0', tag: 'eve-v0.0.0', commit: 'aaa' },
      target: { version: '0.0.1', tag: 'eve-v0.0.1', commit: 'bbb' },
      migrations: 0,
      data_restored: false,
      count: 1,
    };
    const running = { version: '0.0.1', commit: '001aaaa', built_at: null, tag: 'eve-v0.0.1' };
    api.queue(
      'GET /api/system/update',
      jsonResponse(
        200,
        info({
          running,
          newer: [release('0.0.2')],
          earlier: [release('0.0.1'), release('0.0.0')],
          apply: applyInfo({ history: [{ ...entry, id: 'u0', result: 'reverted' }, entry] }),
        }),
      ),
    );
    renderPage();
    const timeline = await screen.findByRole('region', { name: 'Lịch sử phiên bản' });
    expect(within(timeline).getAllByText(/^Đã cập nhật lên bản này: .* · Thành công$/)).toHaveLength(1);
    const log = screen.getByText('Nhật ký cập nhật trên máy này (2)');
    expect(log.closest('details')).not.toHaveAttribute('open');
  });

  it('says when the server has no Docker buildx, and still lets the update run (K8)', async () => {
    api.queue('GET /api/system/update', jsonResponse(200, info({ apply: applyInfo({ warnings: ['no_buildx'] }) })));
    renderPage();
    const check = await screen.findByRole('region', { name: 'Kiểm tra bản mới' });
    expect(within(check).getByText(/Máy chủ chưa có Docker buildx/)).toBeInTheDocument();
    expect(within(check).getByRole('button', { name: 'Cập nhật ngay' })).toBeEnabled();
  });

  it('shows 20 versions a page with Mới hơn / Cũ hơn', async () => {
    const many = Array.from({ length: 23 }, (_, i) => release(`0.${String(30 - i)}.0`));
    api.queue(
      'GET /api/system/update',
      jsonResponse(200, info({ available: false, newer: [], earlier: many, latest: many[0] ?? null, running: { version: '0.30.0', commit: null, built_at: null, tag: 'eve-v0.30.0' } })),
    );
    renderPage();
    const timeline = await screen.findByRole('region', { name: 'Lịch sử phiên bản' });
    const pager = within(timeline).getByRole('navigation', { name: 'Trang lịch sử phiên bản' });
    expect(within(pager).getByText('1–20 trên 23 bản')).toBeInTheDocument();
    expect(within(pager).getByRole('button', { name: 'Mới hơn' })).toBeDisabled();
    expect(within(timeline).getByText('Đã mới nhất')).toBeInTheDocument();
    await userEvent.setup().click(within(pager).getByRole('button', { name: 'Cũ hơn' }));
    expect(within(pager).getByText('21–23 trên 23 bản')).toBeInTheDocument();
    expect(within(timeline).getByRole('heading', { name: 'v0.8.0' })).toBeInTheDocument();
    expect(within(pager).getByRole('button', { name: 'Cũ hơn' })).toBeDisabled();
  });

  it('shows release notes as text, never as markup', async () => {
    const evil = release('0.0.1', {
      sections: [{ kind: 'features', title: 'Tính năng', items: [{ title: '<img src=x onerror=alert(1)>', summary: '<b>x</b>' }] }],
    });
    api.queue('GET /api/system/update', jsonResponse(200, info({ latest: evil, newer: [evil], earlier: [] })));
    const { container } = renderPage();
    expect(await screen.findAllByText('<img src=x onerror=alert(1)>')).toHaveLength(1);
    await userEvent.setup().click(screen.getByRole('button', { name: 'v0.0.1' }));
    expect(screen.getAllByText('<img src=x onerror=alert(1)>')).toHaveLength(2);
    expect(container.querySelector('img')).toBeNull();
  });

  it('is up to date when nothing is newer', async () => {
    api.queue('GET /api/system/update', jsonResponse(200, info({ available: false, newer: [], latest: release('0.0.0') })));
    renderPage();
    expect(await screen.findByText('Đang là bản mới nhất')).toBeInTheDocument();
    // Always beside "Kiểm tra lại" (owner 10/12/2026), off when nothing is newer.
    const now = screen.getByRole('button', { name: 'Cập nhật ngay' });
    expect(now).toBeDisabled();
    expect(now).toHaveAttribute('title', 'Đang là bản mới nhất.');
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
    expect(await screen.findByRole('region', { name: 'Có gì mới' })).toBeInTheDocument();
  });
});

describe('update notice', () => {
  it('opens the Update page', () => {
    expect(sourcePath({ id: 3, source_ref: 'update:eve-v0.0.1' })).toBe('/settings/update');
  });
});

