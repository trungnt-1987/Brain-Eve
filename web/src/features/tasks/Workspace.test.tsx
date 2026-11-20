// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { jsonResponse, routedFetch } from '../../test-utils';
import { Workspace } from './Workspace';

const CARD = {
  id: 'k1',
  title: 'Cấu hình VLAN',
  description: '',
  column: 'backlog',
  position: 0,
  priority: 'high',
  labels: ['mạng'],
  due_at: null,
  source: 'web',
  version: 1,
  completed_at: null,
  created_at: '2026-11-18T00:00:00Z',
  updated_at: '2026-11-18T00:00:00Z',
};

const ITEM = {
  id: 7,
  kind: 'webhook',
  level: 'info',
  title: '[Grafana] CPU cao',
  body: '{"value": 97}',
  source_ref: 'webhook:abc',
  untrusted: true,
  read: false,
  archived: false,
  created_at: '2026-11-18T01:00:00Z',
};

const JOB = {
  id: 'j1',
  name: 'Kiểm tra backup',
  schedule_kind: 'cron',
  cron: '0 8 * * 1',
  run_at: null,
  interval_minutes: null,
  timezone: 'Asia/Ho_Chi_Minh',
  action: 'remind',
  payload: 'Xem Active Backup',
  engine: null,
  enabled: true,
  next_run_at: '2026-11-23T01:00:00Z',
  last_run_at: null,
  last_status: null,
  last_error: null,
  run_count: 0,
  created_at: '2026-11-18T00:00:00Z',
};

let api: ReturnType<typeof routedFetch>;

function bodyOf(call: number): unknown {
  const init = api.fn.mock.calls[call]?.[1];
  return init?.body ? JSON.parse(String(init.body)) : undefined;
}

function callsTo(key: string): number[] {
  return api.fn.mock.calls
    .map((c, i) => [`${c[1]?.method ?? 'GET'} ${String(c[0]).split('?')[0]}`, i] as const)
    .filter(([k]) => k === key)
    .map(([, i]) => i);
}

beforeEach(async () => {
  api = routedFetch({
    'GET /api/inbox/unread-count': () => jsonResponse(200, { count: 1 }),
    'GET /api/inbox': () => jsonResponse(200, [ITEM]),
    'GET /api/kanban': () => jsonResponse(200, { backlog: [CARD], todo: [], doing: [], done: [] }),
    'POST /api/kanban/cards': () => jsonResponse(201, { ...CARD, id: 'k2', title: 'Mới' }),
    'POST /api/kanban/cards/k1/move': () => jsonResponse(200, { ...CARD, column: 'todo', version: 2 }),
    'GET /api/jobs/meta': () =>
      jsonResponse(200, { timezone: 'Asia/Ho_Chi_Minh', now: '2026-11-18T08:00:00+07:00', scheduler_running: true }),
    'GET /api/jobs': () => jsonResponse(200, [JOB]),
    'POST /api/jobs': () => jsonResponse(201, JOB),
    'GET /api/webhooks': () => jsonResponse(200, []),
    'POST /api/webhooks': () =>
      jsonResponse(201, {
        endpoint: {
          id: 'w1',
          name: 'Grafana',
          scheme: 'eve',
          action: 'inbox',
          enabled: true,
          received_count: 0,
          last_received_at: null,
          created_at: '2026-11-18T00:00:00Z',
          path: '/webhooks/in/w1',
        },
        secret: 's3cr3t-value',
      }),
  });
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  await i18n.changeLanguage('vi');
});

describe('Workspace', () => {
  it('shows chat first and an unread badge on the inbox tab', async () => {
    render(<Workspace chat={<p>chat here</p>} />);
    expect(screen.getByText('chat here')).toBeVisible();
    const inboxTab = screen.getByRole('tab', { name: /Hộp thư/ });
    await waitFor(() => expect(within(inboxTab).getByText('1')).toBeInTheDocument());
  });

  it('lists inbox items and flags external data', async () => {
    const user = userEvent.setup();
    render(<Workspace chat={null} />);
    await user.click(screen.getByRole('tab', { name: /Hộp thư/ }));
    expect(await screen.findByText('[Grafana] CPU cao')).toBeInTheDocument();
    expect(screen.getByText('Dữ liệu bên ngoài, chưa kiểm chứng')).toBeInTheDocument();
    expect(screen.getByText(/không hỗ trợ thông báo đẩy/)).toBeInTheDocument();
    api.queue('PATCH /api/inbox/7', jsonResponse(200, { ...ITEM, read: true }));
    await user.click(screen.getByRole('button', { name: 'Đã đọc' }));
    await waitFor(() => expect(callsTo('PATCH /api/inbox/7')).toHaveLength(1));
    expect(bodyOf(callsTo('PATCH /api/inbox/7')[0] as number)).toEqual({ read: true });
    const init = api.fn.mock.calls[callsTo('PATCH /api/inbox/7')[0] as number]?.[1];
    expect((init?.headers as Record<string, string>)['X-CSRF-Token']).toBe('tok');
  });

  it('adds and moves Kanban cards', async () => {
    const user = userEvent.setup();
    render(<Workspace chat={null} />);
    await user.click(screen.getByRole('tab', { name: 'Kanban' }));
    const backlog = await screen.findByTestId('col-backlog');
    expect(await within(backlog).findByText('Cấu hình VLAN')).toBeInTheDocument();
    expect(within(backlog).getByText('Cao')).toBeInTheDocument();

    await user.type(screen.getByLabelText('Việc mới…'), 'Mới');
    await user.click(screen.getByRole('button', { name: 'Thêm thẻ' }));
    await waitFor(() => expect(callsTo('POST /api/kanban/cards')).toHaveLength(1));
    expect(bodyOf(callsTo('POST /api/kanban/cards')[0] as number)).toEqual({ title: 'Mới' });

    await user.click(within(backlog).getByRole('button', { name: 'Chuyển sang phải' }));
    await waitFor(() => expect(callsTo('POST /api/kanban/cards/k1/move')).toHaveLength(1));
    expect(bodyOf(callsTo('POST /api/kanban/cards/k1/move')[0] as number)).toEqual({
      version: 1,
      column: 'todo',
      index: 0,
    });
  });

  it('reloads the board after a version conflict', async () => {
    const user = userEvent.setup();
    api.queue('POST /api/kanban/cards/k1/move', jsonResponse(409, { error: { code: 'conflict', message: 'x' } }));
    render(<Workspace chat={null} />);
    await user.click(screen.getByRole('tab', { name: 'Kanban' }));
    const backlog = await screen.findByTestId('col-backlog');
    await within(backlog).findByText('Cấu hình VLAN');
    await user.click(within(backlog).getByRole('button', { name: 'Chuyển sang phải' }));
    expect(await screen.findByText(/vừa được sửa ở nơi khác/)).toBeInTheDocument();
    await waitFor(() => expect(callsTo('GET /api/kanban').length).toBeGreaterThan(1));
  });

  it('creates a cron reminder and a webhook whose secret is shown once', async () => {
    const user = userEvent.setup();
    render(<Workspace chat={null} />);
    await user.click(screen.getByRole('tab', { name: 'Nhắc hẹn' }));
    expect(await screen.findByText('Kiểm tra backup')).toBeInTheDocument();
    expect(screen.getByText('Múi giờ: Asia/Ho_Chi_Minh')).toBeInTheDocument();

    const [jobName, webhookName] = screen.getAllByLabelText('Tên') as [HTMLElement, HTMLElement];
    await user.type(jobName, 'Họp tuần');
    await user.selectOptions(screen.getByLabelText('Kiểu lịch'), 'cron');
    await user.type(screen.getByLabelText('Nội dung'), 'Chuẩn bị báo cáo');
    await user.click(screen.getByRole('button', { name: 'Tạo' }));
    await waitFor(() => expect(callsTo('POST /api/jobs')).toHaveLength(1));
    expect(bodyOf(callsTo('POST /api/jobs')[0] as number)).toEqual({
      name: 'Họp tuần',
      schedule: { kind: 'cron', cron: '0 8 * * 1-5' },
      action: 'remind',
      payload: 'Chuẩn bị báo cáo',
    });

    await user.type(webhookName, 'Grafana');
    await user.click(screen.getByRole('button', { name: 'Tạo webhook' }));
    expect(await screen.findByText('s3cr3t-value')).toBeInTheDocument();
    expect(screen.getByText('/webhooks/in/w1')).toBeInTheDocument();
  });

  it('shows a Vietnamese message when a reminder time is in the past (N-2)', async () => {
    const user = userEvent.setup();
    api.queue(
      'POST /api/jobs',
      jsonResponse(400, { error: { code: 'run_at_in_past', message: 'run_at must be in the future' } }),
    );
    render(<Workspace chat={null} />);
    await user.click(screen.getByRole('tab', { name: 'Nhắc hẹn' }));
    await screen.findByText('Kiểm tra backup');

    const [jobName] = screen.getAllByLabelText('Tên') as [HTMLElement];
    await user.type(jobName, 'Họp');
    await user.type(screen.getByLabelText('Thời điểm'), '2020-01-01T08:00');
    await user.type(screen.getByLabelText('Nội dung'), 'Chuẩn bị');
    await user.click(screen.getByRole('button', { name: 'Tạo' }));

    expect(await screen.findByText('Có lỗi: Thời điểm nhắc phải ở tương lai.')).toBeInTheDocument();
    expect(screen.queryByText(/must be in the future/)).not.toBeInTheDocument();
  });
});
