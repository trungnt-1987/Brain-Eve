// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asPhone, PhoneScreen } from '../../test-phone';
import { jsonResponse, routedFetch } from '../../test-utils';
import type { LoopRow } from './api';
import { RecurringPage } from './RecurringPage';

function loop(slug: string, extra: Partial<LoopRow> = {}): LoopRow {
  return {
    slug,
    brain: 'abcd1234',
    brain_label: 'Brain chính',
    name: slug,
    task: `Nhiệm vụ ${slug}`,
    enabled: false,
    mode: 'suggest',
    interval_minutes: 120,
    quiet_hours: '',
    max_runs_per_day: 0,
    notify: true,
    untrusted: false,
    broken: '',
    content_hash: 'h',
    running: false,
    last_run_at: null,
    last_status: null,
    last_summary: '',
    last_verify: null,
    last_verify_reason: '',
    fail_streak: 0,
    paused_at: null,
    paused_reason: '',
    runs_today: 0,
    next_at: null,
    needs_confirm: false,
    ...extra,
  };
}

let api: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  api = routedFetch({
    'GET /api/loops': () =>
      jsonResponse(200, {
        loops: [
          loop('don-hang', { name: 'Quét đơn hàng' }),
          loop('dang-bai', { name: 'Đăng bài', mode: 'full', needs_confirm: true }),
          loop('gia', { name: 'Theo dõi giá', enabled: true, paused_at: '2026-12-05T10:00:00Z', paused_reason: 'Tự tạm dừng 05/12 17:00' }),
        ],
        running: null,
      }),
    'POST /api/b/abcd1234/loops/don-hang/enabled': () => jsonResponse(200, { slug: 'don-hang', commit: null }),
    'POST /api/b/abcd1234/loops/dang-bai/enabled': () => jsonResponse(200, { slug: 'dang-bai', commit: null }),
    'POST /api/loops': () => jsonResponse(201, { slug: 'moi', commit: 'c1' }),
    'GET /api/incidents': () =>
      jsonResponse(200, {
        open: [
          {
            id: 7, source: 'job', ref: 'j1', title: 'Báo cáo sáng', error: '401', cause: 'auth',
            decision: 'notify', by_model: true, retried: false, status: 'open',
            note: 'Cần đăng nhập lại Gmail.', created_at: '2026-12-05T10:00:00Z', closed_at: null,
          },
        ],
        recent: [],
        by_cause: [{ cause: 'auth', count: 1 }],
      }),
    'POST /api/incidents/7/close': () => jsonResponse(200, {}),
  });
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfToken(null);
});

function bodies(key: string) {
  return api.fn.mock.calls
    .filter(([url, init]) => `${init?.method ?? 'GET'} ${String(url).split('?')[0]}`.endsWith(key))
    .map(([, init]) => JSON.parse(String(init?.body ?? 'null')) as unknown);
}

function show(path = '/recurring') {
  render(
    <MemoryRouter initialEntries={[path]}>
      <RecurringPage />
    </MemoryRouter>,
  );
}

describe('Việc định kỳ', () => {
  it('lists loops with their state and switches one on', async () => {
    show();
    expect(await screen.findByText('Quét đơn hàng')).toBeInTheDocument();
    expect(screen.getByText('Tự tạm dừng')).toBeInTheDocument();
    expect(screen.getByText('Tự tạm dừng 05/12 17:00', { exact: false })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('switch', { name: 'Bật việc lặp Quét đơn hàng' }));
    await waitFor(() => expect(bodies('POST /api/b/abcd1234/loops/don-hang/enabled')).toEqual([{ enabled: true, confirm_full: false, content_hash: 'h' }]));
  });

  it('asks before Toàn quyền', async () => {
    show();
    await userEvent.click(await screen.findByRole('switch', { name: 'Bật việc lặp Đăng bài' }));
    expect(screen.getByRole('dialog', { name: 'Bật Toàn quyền?' })).toBeInTheDocument();
    expect(bodies('POST /api/b/abcd1234/loops/dang-bai/enabled')).toEqual([]);
    await userEvent.click(screen.getByRole('button', { name: 'Đồng ý Toàn quyền' }));
    await waitFor(() => expect(bodies('POST /api/b/abcd1234/loops/dang-bai/enabled')).toEqual([{ enabled: true, confirm_full: true, content_hash: 'h' }]));
  });

  it('creates a loop from the form', async () => {
    show();
    await userEvent.click(await screen.findByRole('button', { name: 'Thêm việc lặp' }));
    await userEvent.type(screen.getByLabelText('Tên'), 'Tóm tắt email');
    await userEvent.type(screen.getByLabelText('Mô tả nhiệm vụ mỗi vòng'), 'Đọc email mới');
    await userEvent.click(screen.getByRole('button', { name: 'Lưu' }));
    await waitFor(() => expect(bodies('POST /api/loops')).toHaveLength(1));
    expect(bodies('POST /api/loops')[0]).toMatchObject({ name: 'Tóm tắt email', mode: 'suggest', interval_minutes: 120 });
  });

  it('names wrong fields instead of saving (UI-045, UI-046)', async () => {
    show();
    await userEvent.click(await screen.findByRole('button', { name: 'Thêm việc lặp' }));
    const rhythm = screen.getByLabelText('Nhịp (phút, ít nhất 5)');
    await userEvent.clear(rhythm);
    await userEvent.type(rhythm, '1');
    await userEvent.click(screen.getByRole('button', { name: 'Lưu' }));
    expect(await screen.findByText('Chưa nhập tên việc lặp.')).toBeInTheDocument();
    expect(screen.getByText('Chưa nhập mô tả nhiệm vụ.')).toBeInTheDocument();
    expect(screen.getByText('Nhịp phải là số phút nguyên, từ 5 đến 10080 (7 ngày).')).toBeInTheDocument();
    expect(rhythm).toHaveAttribute('aria-invalid', 'true');
    await waitFor(() => expect(screen.getByLabelText('Tên')).toHaveFocus());
    expect(bodies('POST /api/loops')).toHaveLength(0);
  });

  it('shows incidents and closes one', async () => {
    show('/recurring?tab=incidents');
    expect(await screen.findByText('Cần đăng nhập lại Gmail.')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Đã xử lý' }));
    await waitFor(() => expect(bodies('POST /api/incidents/7/close')).toHaveLength(1));
  });
});

describe('Việc định kỳ on a phone (v0.1.29)', () => {
  beforeEach(() => asPhone());

  it('switches a job on its row; running, editing and deleting wait behind "⋯"', async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/recurring']}>
        <PhoneScreen title="Việc định kỳ">
          <RecurringPage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    const row = (await screen.findByText('Quét đơn hàng')).closest('li') as HTMLElement;
    await user.click(within(row).getByRole('switch'));
    await waitFor(() => expect(bodies('POST /api/b/abcd1234/loops/don-hang/enabled')).toHaveLength(1));
    await user.click(within(row).getByRole('button', { name: 'Thao tác khác: Quét đơn hàng' }));
    const rows = within(screen.getByRole('dialog', { name: 'Quét đơn hàng' })).getAllByRole('button');
    expect(rows.at(-1)).toHaveTextContent(/^Xoá/);
    expect(rows.some((r) => r.textContent?.startsWith('Chạy ngay'))).toBe(true);
  });
});
