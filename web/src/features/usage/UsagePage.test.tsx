// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { jsonResponse, routedFetch } from '../../test-utils';
import type { UsageReport } from './api';
import { UsagePage } from './UsagePage';

const REPORT: UsageReport = {
  period: 'this_month',
  group: 'model',
  totals: { input: 12000, output: 3000, turns: 5, estimated: true },
  delta_pct: 25,
  rows: [
    { key: 'claude-x', label: 'claude-x', input: 10000, output: 2500, turns: 4, estimated: false },
    { key: '', label: null, input: 2000, output: 500, turns: 1, estimated: true },
  ],
  series: [
    { day: '2026-12-09', input: 5000, output: 1000, turns: 2 },
    { day: '2026-12-10', input: 7000, output: 2000, turns: 3 },
  ],
  sources: { learning: { key: 'learning', total: 800, turns: 2 } },
  missing: ['chatbots'],
  truncated: false,
};

let api: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  await i18n.changeLanguage('vi');
  api = routedFetch({});
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
});

afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfToken(null);
});

describe('UsagePage', () => {
  it('shows the totals, the days and the rows of the period', async () => {
    api.queue('GET /api/usage', jsonResponse(200, REPORT));
    render(<UsagePage />);
    expect(await screen.findByText('Tổng token')).toBeInTheDocument();
    expect(screen.getByText('15.000')).toBeInTheDocument();
    expect(screen.getByText('Tăng 25% so với khoảng trước')).toBeInTheDocument();
    const table = within(screen.getByRole('table'));
    expect(table.getByText('claude-x')).toBeInTheDocument();
    expect(table.getByText('Không rõ')).toBeInTheDocument();
    expect(screen.getAllByText('ước tính').length).toBeGreaterThan(0);
    expect(screen.getByText(/Eve học: 800 token/)).toBeInTheDocument();
    expect(screen.getByText(/Eve không giữ bảng giá/)).toBeInTheDocument();
    const url = String(api.fn.mock.calls[0]?.[0]);
    expect(url).toContain('period=this_month');
    expect(url).toContain('group=model');
  });

  it('asks again when the period or the grouping changes', async () => {
    api.queue('GET /api/usage', jsonResponse(200, REPORT));
    api.queue('GET /api/usage', jsonResponse(200, { ...REPORT, period: 'today', rows: [], series: [] }));
    render(<UsagePage />);
    await screen.findByText('Tổng token');
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Hôm nay' }));
    expect(await screen.findByText('Chưa có lượt trả lời nào trong khoảng này.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Hôm nay' })).toHaveAttribute('aria-pressed', 'true');
    await waitFor(() => expect(api.fn.mock.calls.length).toBe(2));
    expect(String(api.fn.mock.calls[1]?.[0])).toContain('period=today');
  });

  it('says so when the figures cannot be loaded', async () => {
    api.queue('GET /api/usage', jsonResponse(500, { error: { code: 'x', message: 'x' } }));
    render(<UsagePage />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Không tải được số liệu.');
  });
});
