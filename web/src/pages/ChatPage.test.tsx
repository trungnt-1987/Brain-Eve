// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../i18n';
import { setCsrfToken } from '../api';
import i18n from '../i18n';
import { socketUrl } from '../chat/socket';
import { CHAT_DEFAULTS, FakeWebSocket, jsonResponse, routedFetch } from '../test-utils';
import { ChatPage } from './ChatPage';

const CONV = {
  id: 'c1',
  title: 'Kế hoạch backup',
  engine: 'anthropic',
  model: null,
  has_summary: false,
  created_at: '2026-11-18T00:00:00Z',
  updated_at: '2026-11-18T00:00:00Z',
};

function message(id: number, role: 'user' | 'assistant', content: string, status = 'complete') {
  return {
    id,
    role,
    content,
    engine: role === 'assistant' ? 'anthropic' : null,
    model: role === 'assistant' ? 'claude-opus-5-5' : null,
    input_tokens: 12,
    output_tokens: 3,
    tokens_estimated: false,
    status,
    created_at: '2026-11-18T00:00:00Z',
  };
}

let fetchApi: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  FakeWebSocket.instances = [];
  fetchApi = routedFetch({
    ...CHAT_DEFAULTS,
    'GET /api/chat/conversations': () => jsonResponse(200, [CONV]),
    'GET /api/chat/conversations/c1/messages': () =>
      jsonResponse(200, [message(1, 'user', 'Xin chào'), message(2, 'assistant', 'Chào anh')]),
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

async function connected() {
  render(
    <MemoryRouter>
      <ChatPage />
    </MemoryRouter>,
  );
  const ws = FakeWebSocket.last();
  act(() => ws.open());
  expect(ws.sent[0]).toEqual({ type: 'hello', csrf: 'tok' });
  act(() => ws.emit({ type: 'ready', default_engine: 'anthropic' }));
  expect(await screen.findByText('Đã kết nối')).toBeInTheDocument();
  return ws;
}

describe('ChatPage', () => {
  it('streams an answer and reloads the stored messages', async () => {
    const ws = await connected();
    const user = userEvent.setup();
    const picker = screen.getByLabelText('Engine');
    await waitFor(() => expect(picker).toHaveValue('anthropic'));
    expect(within(picker).getByRole('option', { name: /Ollama/ })).toBeDisabled();

    await user.type(screen.getByLabelText(/Nhập tin nhắn/), 'Xin chào{Enter}');
    expect(ws.sent[1]).toEqual({
      type: 'send',
      text: 'Xin chào',
      engine: 'anthropic',
      tool_mode: 'safe',
    });
    expect(screen.getByRole('button', { name: 'Dừng' })).toBeInTheDocument();

    act(() => {
      ws.emit({
        type: 'start',
        conversation_id: 'c1',
        title: 'Xin chào',
        user_message_id: 1,
        engine: 'anthropic',
        model: null,
      });
      ws.emit({ type: 'delta', text: 'Chào ' });
      ws.emit({ type: 'delta', text: 'anh' });
    });
    expect(screen.getByText('Chào anh')).toBeInTheDocument();

    act(() =>
      ws.emit({
        type: 'done',
        conversation_id: 'c1',
        message_id: 2,
        status: 'complete',
        stop_reason: 'end_turn',
        model: 'claude-opus-5-5',
        usage: { input_tokens: 12, output_tokens: 3, estimated: false },
      }),
    );
    expect(await screen.findByText(/claude-opus-5-5 · 12\+3 tokens/)).toBeInTheDocument();
  });

  it('cancels and shows engine errors', async () => {
    const ws = await connected();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/Nhập tin nhắn/), 'Hỏi{Enter}');
    await user.click(screen.getByRole('button', { name: 'Dừng' }));
    expect(ws.sent.at(-1)).toEqual({ type: 'cancel' });
    act(() => ws.emit({ type: 'error', code: 'engine_unavailable', message: 'x' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('chưa được cấu hình');
  });

  it('opens history, searches and highlights matches as text', async () => {
    await connected();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Kế hoạch backup' }));
    expect(await screen.findByText('Chào anh')).toBeInTheDocument();

    fetchApi.queue(
      'GET /api/chat/search',
      jsonResponse(200, [
        {
          message_id: 1,
          conversation_id: 'c1',
          conversation_title: 'Kế hoạch backup',
          role: 'user',
          snippet: [
            { text: 'lịch ', match: false },
            { text: '<b>backup</b>', match: true },
          ],
          created_at: '2026-11-18T00:00:00Z',
        },
      ]),
    );
    await user.type(screen.getByLabelText('Tìm trong lịch sử'), 'backup{Enter}');
    const results = await screen.findByRole('list', { name: 'Kết quả tìm kiếm' });
    expect(within(results).getByText('<b>backup</b>').tagName).toBe('MARK');
  });

  it('reconnects after a drop but not after a refused session', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const ws = await connected();
      act(() => ws.drop(1006));
      expect(screen.getByText('Mất kết nối')).toBeInTheDocument();
      await act(async () => {
        await vi.advanceTimersByTimeAsync(1100);
      });
      expect(FakeWebSocket.instances).toHaveLength(2);
      act(() => FakeWebSocket.last().drop(4401));
      await act(async () => {
        await vi.advanceTimersByTimeAsync(5000);
      });
      expect(FakeWebSocket.instances).toHaveLength(2);
    } finally {
      vi.useRealTimers();
    }
  });

  it('asks before a full tool runs and shows tool results', async () => {
    const ws = await connected();
    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText('Quyền công cụ'), 'full');
    await user.type(screen.getByLabelText(/Nhập tin nhắn/), 'Dọn thư mục{Enter}');
    expect(ws.sent[1]).toMatchObject({ type: 'send', tool_mode: 'full' });
    act(() => {
      ws.emit({
        type: 'start',
        conversation_id: 'c1',
        title: 'x',
        user_message_id: 1,
        engine: 'anthropic',
        model: null,
      });
      ws.emit({ type: 'tool_call', id: 't1', name: 'm__fs__delete', level: 'full', source: 'mcp:fs' });
      ws.emit({
        type: 'tool_confirm',
        id: 'q1',
        tool: 'm__fs__delete',
        description: 'Delete files',
        level: 'full',
        source: 'mcp:fs',
        arguments: '{"path": "/tmp/x"}',
        max_minutes: 15,
      });
    });
    const dialog = screen.getByRole('alertdialog');
    expect(dialog).toHaveTextContent('Cho phép Eve One chạy "m__fs__delete"?');
    expect(dialog).toHaveTextContent('/tmp/x');
    await user.click(within(dialog).getByRole('button', { name: 'Cho phép 15 phút' }));
    expect(ws.sent.at(-1)).toEqual({ type: 'confirm', id: 'q1', approve: true, minutes: 15 });
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    act(() =>
      ws.emit({ type: 'tool_result', id: 't1', name: 'm__fs__delete', status: 'ok', preview: 'deleted 3' }),
    );
    expect(screen.getByText(/Công cụ "m__fs__delete" · xong/)).toBeInTheDocument();
    expect(screen.getByText('deleted 3')).toBeInTheDocument();

    act(() =>
      ws.emit({
        type: 'tool_confirm',
        id: 'q2',
        tool: 'm__fs__delete',
        description: 'Delete files',
        level: 'full',
        source: 'mcp:fs',
        arguments: '{}',
        max_minutes: 0,
      }),
    );
    expect(screen.queryByRole('button', { name: /phút/ })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Từ chối' }));
    expect(ws.sent.at(-1)).toEqual({ type: 'confirm', id: 'q2', approve: false, minutes: 0 });
  });

  it('builds the socket URL from the page scheme', () => {
    expect(socketUrl({ protocol: 'https:', host: 'eve.example.com' } as Location)).toBe(
      'wss://eve.example.com/ws/chat',
    );
    expect(socketUrl({ protocol: 'http:', host: '192.168.1.50:8080' } as Location)).toBe(
      'ws://192.168.1.50:8080/ws/chat',
    );
  });
});
