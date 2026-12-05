// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { act, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../i18n';
import { setCsrfToken } from '../api';
import i18n from '../i18n';
import { ChatPage } from '../pages/ChatPage';
import { CHAT_DEFAULTS, FakeWebSocket, jsonResponse, routedFetch } from '../test-utils';
import { filterSlash, leadingCommand, type SlashItem, slashToken } from './SlashMenu';

const SKILL = {
  slug: 'viet-email',
  name: 'Viết email',
  description: 'Soạn email theo giọng của chủ',
  group: 'Chung',
  enabled: true,
  source: 'brain',
  readonly: false,
  uses: 0,
  last_used: null,
  stale: false,
  references: [],
};

describe('slash helpers', () => {
  it('opens only at the start of the box or after a space', () => {
    expect(slashToken('/he', 3)).toEqual({ start: 0, end: 3, query: 'he', atStart: true });
    expect(slashToken('viết /vi', 8)).toMatchObject({ start: 5, query: 'vi', atStart: false });
    expect(slashToken('https://a.vn/notes', 18)).toBeNull();
    expect(slashToken('3/4', 3)).toBeNull();
    expect(slashToken('/help now', 9)).toBeNull();
  });

  it('runs session and system commands only from the start of the box', () => {
    expect(leadingCommand('/model opus')).toEqual({ name: 'model', rest: 'opus' });
    expect(leadingCommand('  /help')).toEqual({ name: 'help', rest: '' });
    expect(leadingCommand('xin /reset')).toBeNull();
    expect(leadingCommand('/viet-email chào')).toBeNull();
  });

  it('offers commands at the start only, slug matches first', () => {
    const items: SlashItem[] = [
      { kind: 'session', slug: 'new', name: 'Hội thoại mới', description: '' },
      { kind: 'skill', slug: 'notes', name: 'Ghi chú mới', description: '' },
      { kind: 'skill', slug: 'viet-email', name: 'Viết email', description: '' },
    ];
    expect(filterSlash(items, { start: 0, end: 1, query: '', atStart: true })).toHaveLength(3);
    expect(filterSlash(items, { start: 3, end: 4, query: '', atStart: false }).map((i) => i.slug)).toEqual([
      'notes',
      'viet-email',
    ]);
    expect(filterSlash(items, { start: 0, end: 3, query: 'vi', atStart: true }).map((i) => i.slug)).toEqual([
      'viet-email',
    ]);
  });
});

describe('the "/" menu in the chat box', () => {
  beforeEach(async () => {
    FakeWebSocket.instances = [];
    const fetchApi = routedFetch({
      ...CHAT_DEFAULTS,
      'GET /api/skills': () => jsonResponse(200, [SKILL]),
      'GET /api/agents': () =>
        jsonResponse(200, { agents: [], tags: [], core: { provider: null, model: null, last_activity: null, unread: 0, muted: false, muted_until: null, mute_forever: false } }),
      'GET /api/workflows': () => jsonResponse(200, []),
      'GET /api/chat/usage': () =>
        jsonResponse(200, {
          today: { input: 1200, output: 300, turns: 2, estimated: false },
          total: { input: 5000, output: 900, turns: 9, estimated: true },
          models: [{ model: 'claude-sonnet', input: 5000, output: 900 }],
        }),
    });
    vi.stubGlobal('fetch', fetchApi.fn);
    vi.stubGlobal('WebSocket', FakeWebSocket);
    setCsrfToken('tok');
    await i18n.changeLanguage('vi');
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    setCsrfToken(null);
  });

  async function open() {
    render(
      <MemoryRouter>
        <ChatPage />
      </MemoryRouter>,
    );
    const ws = FakeWebSocket.last();
    act(() => ws.open());
    act(() => ws.emit({ type: 'ready', default_provider: 'anthropic' }));
    await screen.findByText('Đã kết nối');
    return ws;
  }

  it('runs /help on this screen and sends nothing', async () => {
    const ws = await open();
    const user = userEvent.setup();
    const box = screen.getByLabelText(/Nhắn cho Eve/);
    await user.type(box, '/');
    const menu = await screen.findByRole('listbox', { name: 'Lệnh và kỹ năng' });
    expect(menu).toHaveTextContent('/new');
    expect(menu).toHaveTextContent('/viet-email');
    await user.type(box, 'help');
    await user.keyboard('{Enter}');
    expect(await screen.findByText(/\/status: Tình trạng hội thoại/)).toBeInTheDocument();
    expect(ws.sent.filter((f) => (f as { type: string }).type === 'send')).toHaveLength(0);
    expect(box).toHaveValue('');
  });

  it('shows /usage from the server, without sending anything', async () => {
    const ws = await open();
    const user = userEvent.setup();
    const box = screen.getByLabelText(/Nhắn cho Eve/);
    await user.type(box, '/usage');
    await user.keyboard('{Enter}');
    expect(await screen.findByText(/Hôm nay: 1\.200 token vào, 300 token ra, 2 câu trả lời/)).toBeInTheDocument();
    expect(screen.getByText(/claude-sonnet: 5\.900/)).toBeInTheDocument();
    expect(screen.getByText(/Eve ước tính/)).toBeInTheDocument();
    expect(ws.sent.filter((f) => (f as { type: string }).type === 'send')).toHaveLength(0);
  });

  it('says there is nothing to /compact in a new chat', async () => {
    await open();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/Nhắn cho Eve/), '/compact');
    await user.keyboard('{Enter}');
    expect(await screen.findByText('Chưa có hội thoại nào để nén.')).toBeInTheDocument();
  });

  it('puts a skill in at the caret, mid-sentence, without commands in the list', async () => {
    const ws = await open();
    const user = userEvent.setup();
    const box = screen.getByLabelText(/Nhắn cho Eve/);
    await user.type(box, 'viết /');
    const menu = await screen.findByRole('listbox', { name: 'Lệnh và kỹ năng' });
    expect(menu).not.toHaveTextContent('/new');
    await user.click(screen.getByRole('option', { name: /viet-email/ }));
    expect(box).toHaveValue('viết /viet-email ');
    await user.type(box, 'cho khách{Enter}');
    await waitFor(() =>
      expect(ws.sent.find((f) => (f as { type: string }).type === 'send')).toMatchObject({
        text: 'viết /viet-email cho khách',
      }),
    );
  });

  it('closes with Esc and picks the Model with /model', async () => {
    await open();
    const user = userEvent.setup();
    const box = screen.getByLabelText(/Nhắn cho Eve/);
    await user.type(box, '/mo');
    expect(await screen.findByRole('listbox')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
    await user.type(box, 'del claude-haiku-5-5{Enter}');
    expect(await screen.findByText('Đã chọn Anthropic API · claude-haiku-5-5 cho câu hỏi tiếp theo.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Model: Haiku/ })).toBeInTheDocument();
  });
});
