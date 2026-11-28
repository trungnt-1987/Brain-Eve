// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Hệ thống > Cập nhật, PR11b: "Cập nhật ngay" with a TOTP code, the progress while Eve restarts,
// "Quay lại bản trước" and the history, all in Eve's own words.
import { act, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { jsonResponse, routedFetch } from '../../test-utils';
import type { ApplyInfo, HistoryEntry, Release, RunInfo, UpdateInfo } from './api';
import { UpdatePage } from './UpdatePage';

let api: ReturnType<typeof routedFetch>;
const COMMIT = '9'.repeat(40);

function release(extra: Partial<Release> = {}): Release {
  return {
    tag: 'eve-v0.0.2',
    version: '0.0.2',
    commit: COMMIT,
    date: '2026-12-01',
    migrations: 1,
    signed: true,
    sections: [],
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

function info(apply: Partial<ApplyInfo> = {}, extra: Partial<UpdateInfo> = {}): UpdateInfo {
  return {
    installed: true,
    problem: null,
    running: {
      version: '0.0.1',
      commit: '1111111',
      built_at: null,
      tag: 'eve-v0.0.1',
    },
    checked_at: new Date().toISOString(),
    check_ok: true,
    check_error: null,
    latest: release(),
    available: true,
    newer: [release()],
    earlier: [],
    more_newer: false,
    pending_check: false,
    can_check: true,
    apply: applyInfo(apply),
    ...extra,
  };
}

const REF_OLD = { version: '0.0.1', tag: 'eve-v0.0.1', commit: '1'.repeat(40) };
const REF_NEW = { version: '0.0.2', tag: 'eve-v0.0.2', commit: COMMIT };

function run(extra: Partial<RunInfo> = {}): RunInfo {
  return {
    id: '20261201T080000Z-0123abcd',
    action: 'update',
    state: 'running',
    result: null,
    error: null,
    started_at: '2026-12-01T08:00:00Z',
    updated_at: '2026-12-01T08:01:00Z',
    finished_at: null,
    origin: REF_OLD,
    target: REF_NEW,
    steps: [
      { key: 'verify', state: 'done' },
      { key: 'build', state: 'running' },
      { key: 'stop', state: 'pending' },
    ],
    ...extra,
  };
}

function entry(extra: Partial<HistoryEntry> = {}): HistoryEntry {
  return {
    id: '20261130T080000Z-0123abcd',
    action: 'update',
    by: 'trung',
    requested_at: '2026-11-30T08:00:00Z',
    finished_at: '2026-11-30T08:05:00Z',
    result: 'success',
    error: null,
    origin: REF_OLD,
    target: REF_NEW,
    migrations: 0,
    data_restored: false,
    count: 1,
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

describe('Cập nhật ngay', () => {
  it('is off with the reason when the release is not signed', async () => {
    api.queue('GET /api/system/update', jsonResponse(200, info({ update_blocked: 'not_signed' })));
    renderPage();
    const button = await screen.findByRole('button', { name: 'Cập nhật ngay' });
    expect(button).toBeDisabled();
    expect(screen.getByText(/chưa có chữ ký hợp lệ/)).toBeInTheDocument();
  });

  it('reads an unknown reason as a plain sentence, never the raw code', async () => {
    api.queue('GET /api/system/update', jsonResponse(200, info({ update_blocked: 'made_up_code' })));
    renderPage();
    expect(await screen.findByText('Chưa cập nhật được lúc này.')).toBeInTheDocument();
    expect(screen.queryByText(/made_up_code/)).not.toBeInTheDocument();
  });

  it('asks for a TOTP code, sends the release seen, then follows the run through the restart', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    api.queue('GET /api/system/update', jsonResponse(200, info()));
    api.queue('POST /api/system/update/apply', jsonResponse(202, { id: '20261201T080000Z-0123abcd' }));
    api.queue('GET /api/system/update', jsonResponse(200, info({ pending: true, update_blocked: 'pending' })));
    api.queue('GET /api/system/update', jsonResponse(200, info({ run: run(), update_blocked: 'running' })));
    api.queue('GET /api/system/update', jsonResponse(502, { error: { code: 'bad_gateway', message: 'x' } }));
    const done = run({
      state: 'done',
      result: 'success',
      finished_at: '2026-12-01T08:06:00Z',
      steps: [
        { key: 'verify', state: 'done' },
        { key: 'build', state: 'done' },
        { key: 'stop', state: 'done' },
      ],
    });
    api.queue(
      'GET /api/system/update',
      jsonResponse(
        200,
        info(
          {
            run: done,
            history: [entry({ id: done.id })],
            update_blocked: 'no_update',
          },
          {
            running: {
              version: '0.0.2',
              commit: '9999999',
              built_at: null,
              tag: 'eve-v0.0.2',
            },
            newer: [],
            available: false,
          },
        ),
      ),
    );
    const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Cập nhật ngay' }));
    expect(screen.getByText('Cập nhật Eve từ v0.0.1 lên v0.0.2?')).toBeInTheDocument();
    expect(screen.getByText(/tự quay lại bản cũ cùng dữ liệu cũ/)).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Mã/), '123456');
    const form = screen.getByRole('form');
    await user.click(within(form).getByRole('button', { name: 'Cập nhật ngay' }));
    const post = api.fn.mock.calls.find(([, init]) => init?.method === 'POST');
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({
      tag: 'eve-v0.0.2',
      commit: COMMIT,
      code: '123456',
    });
    expect(post?.[1]?.headers).toMatchObject({ 'X-CSRF-Token': 'tok' });

    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(await screen.findByText(/Build bản mới \(Eve vẫn chạy\)/)).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(await screen.findByText('Eve đang khởi động lại, trang tự kết nối lại khi Eve chạy.')).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(3000));
    expect(await screen.findByText('Đã xong.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Tải lại trang' })).toBeInTheDocument();
    const history = screen.getByRole('region', { name: 'Lịch sử cập nhật' });
    expect(within(history).getByText('Xong')).toBeInTheDocument();
  });

  it('says a wrong code in words and keeps the box open', async () => {
    api.queue('GET /api/system/update', jsonResponse(200, info()));
    api.queue('POST /api/system/update/apply', jsonResponse(400, { error: { code: 'wrong_code', message: 'x' } }));
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Cập nhật ngay' }));
    await user.type(screen.getByLabelText(/Mã/), '000000');
    await user.click(
      within(screen.getByRole('form')).getByRole('button', {
        name: 'Cập nhật ngay',
      }),
    );
    expect(await screen.findByText(/Mã TOTP không đúng hoặc đã dùng/)).toBeInTheDocument();
  });

  it('gives the reason the server refused, from its details', async () => {
    api.queue('GET /api/system/update', jsonResponse(200, info()));
    api.queue(
      'POST /api/system/update/apply',
      jsonResponse(409, {
        error: {
          code: 'update_blocked',
          message: 'x',
          details: { reason: 'cooldown' },
        },
      }),
    );
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Cập nhật ngay' }));
    await user.type(screen.getByLabelText(/Mã/), '123456');
    await user.click(
      within(screen.getByRole('form')).getByRole('button', {
        name: 'Cập nhật ngay',
      }),
    );
    expect(await screen.findByText(/chờ 5 phút/)).toBeInTheDocument();
  });
});

describe('the run and the history', () => {
  it('points to the runbook when the updater could not put Eve back', async () => {
    const bad = run({
      state: 'done',
      result: 'revert_failed',
      error: 'health_failed',
      finished_at: '2026-12-01T08:09:00Z',
    });
    api.queue(
      'GET /api/system/update',
      jsonResponse(
        200,
        info({
          run: bad,
          history: [
            entry({
              id: bad.id,
              result: 'revert_failed',
              error: 'health_failed',
            }),
          ],
        }),
      ),
    );
    renderPage();
    expect(await screen.findByRole('alert')).toHaveTextContent(/van-hanh\.md/);
    expect(screen.getAllByText('Bản mới không chạy ổn trong 3 phút.').length).toBeGreaterThan(0);
    expect(screen.getByText('Cần xử lý')).toBeInTheDocument();
  });

  it('lists refusals counted, in words', async () => {
    api.queue(
      'GET /api/system/update',
      jsonResponse(
        200,
        info({
          history: [
            entry({ result: 'refused', error: 'not_signed', count: 4 }),
            entry({
              id: '20261129T080000Z-0123abcd',
              error: 'weird',
              result: 'failed',
            }),
          ],
        }),
      ),
    );
    renderPage();
    const history = await screen.findByRole('region', {
      name: 'Lịch sử cập nhật',
    });
    expect(within(history).getByText(/4 lần/)).toBeInTheDocument();
    expect(within(history).getByText('Tag không có chữ ký hợp lệ bằng khoá đã ghim.')).toBeInTheDocument();
    expect(within(history).getByText(/Trình cập nhật gặp lỗi/)).toBeInTheDocument();
    expect(within(history).queryByText(/weird/)).not.toBeInTheDocument();
  });
});

describe('Quay lại bản trước', () => {
  const offer = {
    update_id: '20261130T080000Z-0123abcd',
    target: REF_OLD,
    until: '2026-12-07T08:05:00Z',
    restores_data: true,
    backup_at: '2026-11-30T08:02:00Z',
  };

  it('says the data goes back and asks for a TOTP code', async () => {
    api.queue('GET /api/system/update', jsonResponse(200, info({ rollback: offer, history: [entry()] })));
    api.queue('POST /api/system/update/rollback', jsonResponse(202, { id: '20261201T090000Z-0123abcd' }));
    api.queue('GET /api/system/update', jsonResponse(200, info({ rollback: offer, pending: true, rollback_blocked: 'pending' })));
    const user = userEvent.setup();
    renderPage();
    const panel = await screen.findByRole('region', {
      name: 'Quay lại bản trước',
    });
    expect(within(panel).getByText(/dữ liệu sẽ trở về lúc sao lưu/)).toBeInTheDocument();
    await user.click(within(panel).getByRole('button', { name: 'Quay lại bản trước' }));
    await user.type(screen.getByLabelText(/Mã/), '123456');
    await user.click(
      within(screen.getByRole('form')).getByRole('button', {
        name: 'Quay lại bản trước',
      }),
    );
    const post = api.fn.mock.calls.find(([, init]) => init?.method === 'POST');
    expect(String(post?.[0])).toContain('/api/system/update/rollback');
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({
      update_id: offer.update_id,
      code: '123456',
    });
  });

  it('keeps the data when the update changed no database', async () => {
    api.queue('GET /api/system/update', jsonResponse(200, info({ rollback: { ...offer, restores_data: false } })));
    renderPage();
    expect(await screen.findByText(/chỉ đổi mã, dữ liệu giữ nguyên/)).toBeInTheDocument();
  });

  it('is off while a run goes', async () => {
    api.queue('GET /api/system/update', jsonResponse(200, info({ rollback: offer, rollback_blocked: 'running', run: run() })));
    renderPage();
    const panel = await screen.findByRole('region', {
      name: 'Quay lại bản trước',
    });
    expect(within(panel).getByRole('button', { name: 'Quay lại bản trước' })).toBeDisabled();
  });
});
