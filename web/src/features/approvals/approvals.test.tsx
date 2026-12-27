// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The "Phê duyệt" button and page (v0.0.3 Đợt 3, 3A).
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { HeaderSlot, registerHeaderSlot } from '../../shell/HeaderSlot';
import { jsonResponse, routedFetch } from '../../test-utils';
import type { Approval } from './api';
import { ApprovalsButton } from './ApprovalsButton';
import { ApprovalsPage } from './ApprovalsPage';

function item(extra: Partial<Approval> = {}): Approval {
  return {
    id: 'a'.repeat(32),
    source: 'chatbot',
    source_label: 'Chatbot',
    kind: 'action',
    ref: 'bot1',
    title: 'Gửi tin Zalo cho khách',
    summary: 'Bot Tư vấn muốn gửi lịch học.',
    tool: 'zalo_send',
    arguments_preview: '{\n "text": "Lịch học thứ 2"\n}',
    context: {},
    untrusted: true,
    status: 'pending',
    note: '',
    result: '',
    decided_by: null,
    decided_at: null,
    created_at: '2026-12-06T10:00:00Z',
    expires_at: '2026-12-09T10:00:00Z',
    ...extra,
  };
}

let api: ReturnType<typeof routedFetch>;
const decided: unknown[] = [];

beforeEach(async () => {
  decided.length = 0;
  api = routedFetch({
    'GET /api/approvals/count': () => jsonResponse(200, { pending: 2 }),
    'GET /api/approvals?which=pending': () => jsonResponse(200, { items: [item()], pending: 1 }),
    'GET /api/approvals?which=done': () =>
      jsonResponse(200, {
        items: [item({ status: 'done', result: 'sent', decided_by: 'owner', decided_at: '2026-12-06T10:05:00Z' })],
        pending: 0,
      }),
    [`POST /api/approvals/${'a'.repeat(32)}/decide`]: (init) => {
      decided.push(JSON.parse(String(init?.body ?? '{}')));
      return jsonResponse(200, item({ status: 'done' }));
    },
  });
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
  registerHeaderSlot('approvals', ApprovalsButton);
});

describe('ApprovalsButton', () => {
  it('fills the slot next to the bell with the waiting count', async () => {
    render(
      <MemoryRouter>
        <HeaderSlot name="approvals" liveVersion={0} screenId="overview" />
      </MemoryRouter>,
    );
    const button = await screen.findByRole('button', { name: 'Phê duyệt (2 việc chờ)' });
    expect(screen.getByText('2')).toBeInTheDocument();
    // Items waiting: the button rings like the bell (owner 10/12/2026).
    expect(button).toHaveClass('ap-button', 'has-pending');
  });
});

describe('ApprovalsPage', () => {
  it('shows exactly what will run and approves with one click key', async () => {
    render(
      <MemoryRouter initialEntries={['/approvals']}>
        <ApprovalsPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText('Gửi tin Zalo cho khách')).toBeInTheDocument();
    expect(screen.getByText(/được viết từ tin nhắn của người ngoài/)).toBeInTheDocument();
    expect(screen.getByText(/Lịch học thứ 2/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Duyệt' }));
    await waitFor(() => expect(decided).toHaveLength(1));
    const body = decided[0] as { decision: string; idempotency_key: string; note: string };
    expect(body.decision).toBe('approve');
    expect(body.idempotency_key).toMatch(/^[0-9a-f]{32}$/);
  });

  it('shows a deadline, but none for a team card that stays open', async () => {
    const team = { source: 'team', source_label: 'Team', expires_at: '2076-12-13T05:10:00Z' };
    const items = [item(), item({ ...team, id: 'b'.repeat(32), title: 'Kế hoạch bài viết' })];
    api.queue('GET /api/approvals?which=pending', jsonResponse(200, { items, pending: 2 }));
    render(
      <MemoryRouter initialEntries={['/approvals']}>
        <ApprovalsPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText(/Từ Team/)).not.toHaveTextContent('Hết hạn');
    expect(screen.getByText(/Từ Chatbot/)).toHaveTextContent('Hết hạn');
  });

  it('asks for a note before requesting changes', async () => {
    render(
      <MemoryRouter initialEntries={['/approvals']}>
        <ApprovalsPage />
      </MemoryRouter>,
    );
    await userEvent.click(await screen.findByRole('button', { name: 'Yêu cầu sửa' }));
    const send = screen.getByRole('button', { name: 'Gửi' });
    expect(send).toBeDisabled();
    await userEvent.type(screen.getByRole('textbox', { name: 'Cần sửa gì?' }), 'Đổi giờ');
    await userEvent.click(send);
    await waitFor(() => expect(decided).toHaveLength(1));
    expect(decided[0]).toMatchObject({ decision: 'request_changes', note: 'Đổi giờ' });
  });

  it('lists handled items with their result', async () => {
    render(
      <MemoryRouter initialEntries={['/approvals?tab=done']}>
        <ApprovalsPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText('Đã chạy xong')).toBeInTheDocument();
    expect(screen.getByText(/Kết quả: sent/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Duyệt' })).not.toBeInTheDocument();
  });
});
