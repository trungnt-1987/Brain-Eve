// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../i18n';
import { setCsrfToken } from '../api';
import i18n from '../i18n';
import * as footer from '../chat/MessageFooter';
import { type Asked, keepUnsent } from '../chat/lost';
import { socketUrl } from '../chat/socket';
import { asPhone, asTurningPhone, PhoneScreen } from '../test-phone';
import { CHAT_DEFAULTS, FakeWebSocket, jsonResponse, routedFetch } from '../test-utils';
import { ChatPage } from './ChatPage';

const PROJECT = {
  id: 'a'.repeat(32),
  name: 'WebSite-OutOffice',
  description: '',
  icon: 'folder',
  color: 'blue',
  folder: 'du-an/website-outoffice',
  pinned: false,
  archived: false,
  deleted_at: null,
  purge_at: null,
  provider: null,
  model: null,
  tool_mode: null,
  memory_only: false,
  source_kind: 'server',
  source_access: 'read',
  source_remote: null,
  chats: 2,
  documents: 0,
  created_at: '2026-11-18T00:00:00Z',
  updated_at: '2026-11-18T00:00:00Z',
};

const CONV = {
  id: 'c1',
  title: 'Kế hoạch backup',
  provider: 'anthropic',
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
    provider: role === 'assistant' ? 'anthropic' : null,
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
      jsonResponse(200, [message(1, 'user', 'Xin chào'), message(2, 'assistant', 'Chào bạn')]),
  });
  vi.stubGlobal('fetch', fetchApi.fn);
  vi.stubGlobal('WebSocket', FakeWebSocket);
  localStorage.removeItem('eve.chat.scope');
  localStorage.removeItem('eve.chat.effort');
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
  act(() => ws.emit({ type: 'ready', default_provider: 'anthropic' }));
  // Connected is said to screen readers only; the dot shows only while the link is down.
  expect(await screen.findByText('Đã kết nối')).toHaveClass('visually-hidden');
  return ws;
}

describe('ChatPage', () => {
  it('streams an answer and reloads the stored messages', async () => {
    const ws = await connected();
    const user = userEvent.setup();
    expect(await screen.findByRole('button', { name: 'Model: Opus 5.5' })).toBeInTheDocument();

    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Xin chào{Enter}');
    // Nothing picked: no card goes out, so the chat follows the order of the Models page and
    // the card runs its own Effort (EVE-100).
    expect(ws.sent[1]).toEqual({
      type: 'send',
      text: 'Xin chào',
      tool_mode: 'full',
    });
    expect(screen.getByRole('button', { name: 'Dừng' })).toBeInTheDocument();

    act(() => {
      ws.emit({
        type: 'start',
        conversation_id: 'c1',
        title: 'Xin chào',
        user_message_id: 1,
        provider: 'anthropic',
        model: null,
      });
      ws.emit({ type: 'delta', text: 'Chào ' });
      ws.emit({ type: 'delta', text: 'bạn' });
    });
    expect(screen.getByText('Chào bạn')).toBeInTheDocument();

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
    // No model or token line under the answer (review C3, 26/11).
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Dừng' })).not.toBeInTheDocument());
    expect(screen.queryByText(/12\+3 tokens/)).not.toBeInTheDocument();
  });

  it('adds words to a running ChatGPT answer and sends late ones next (5C)', async () => {
    const ws = await connected();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Hỏi{Enter}');
    act(() => {
      ws.emit({
        type: 'start',
        conversation_id: 'c1',
        title: 'Hỏi',
        user_message_id: 1,
        provider: 'chatgpt',
        model: null,
      });
      ws.emit({ type: 'notice', code: 'steer_open' });
    });
    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'thêm ý');
    await user.click(screen.getByRole('button', { name: 'Gửi thêm vào câu trả lời đang chạy' }));
    expect(ws.sent.at(-1)).toEqual({ type: 'steer', text: 'thêm ý', conversation_id: 'c1' });
    act(() => {
      ws.emit({ type: 'steered', text: 'thêm ý', message_id: 5 });
      ws.emit({ type: 'notice', code: 'reconnecting' });
    });
    expect(await screen.findByText('thêm ý')).toBeInTheDocument();
    expect(screen.getByText('Nói thêm khi đang trả lời', { exact: false })).toBeInTheDocument();
    expect(screen.getByText('Kết nối tới ChatGPT bị ngắt, đang kết nối lại…')).toBeInTheDocument();
    act(() => {
      ws.emit({ type: 'steer_left', texts: ['muộn'] });
      ws.emit({
        type: 'done',
        conversation_id: 'c1',
        message_id: 6,
        status: 'complete',
        stop_reason: 'end_turn',
        model: 'gpt-5.5',
        usage: { input_tokens: 1, output_tokens: 1, estimated: false },
      });
    });
    await waitFor(() => expect(ws.sent.at(-1)).toMatchObject({ type: 'send', text: 'muộn', conversation_id: 'c1' }));
  });

  it('cancels and shows provider errors', async () => {
    const ws = await connected();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Hỏi{Enter}');
    await user.click(screen.getByRole('button', { name: 'Dừng' }));
    expect(ws.sent.at(-1)).toEqual({ type: 'cancel' });
    act(() => ws.emit({ type: 'error', code: 'provider_unavailable', message: 'x' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('chưa được kết nối');
  });

  it('opens history, searches and highlights matches as text', async () => {
    await connected();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /^Kế hoạch backup/ }));
    expect(await screen.findByText('Chào bạn')).toBeInTheDocument();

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

  describe('when the connection drops while Eve answers (RQA1-04)', () => {
    const WAITING = 'Mất kết nối khi Eve đang trả lời và câu trả lời chưa được lưu. Nếu Eve viết xong, câu trả lời sẽ hiện ở đây.';
    let stored: unknown[];
    const after = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
    const box = () => screen.getByLabelText(/Nhắn cho Eve/);

    beforeEach(() => {
      vi.useFakeTimers({ shouldAdvanceTime: true });
      stored = [];
      const answer = fetchApi.fn.getMockImplementation() as typeof fetch;
      fetchApi.fn.mockImplementation((input, init) =>
        String(input).includes('/api/chat/conversations/c1/messages')
          ? Promise.resolve(jsonResponse(200, stored))
          : answer(input, init),
      );
    });
    afterEach(() => vi.useRealTimers());

    /** Ask, see the first words, lose the line. */
    async function cut(start = true) {
      const ws = await connected();
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });
      await user.type(box(), 'Kể chuyện dài{Enter}');
      if (start) {
        act(() => {
          ws.emit({ type: 'start', conversation_id: 'c1', title: 'x', user_message_id: 7, provider: 'anthropic', model: null });
          ws.emit({ type: 'delta', text: 'Ngày xưa' });
        });
      }
      act(() => ws.drop(1012));
      return user;
    }

    async function back() {
      await after(1100);
      const ws = FakeWebSocket.last();
      act(() => ws.open());
      act(() => ws.emit({ type: 'ready', default_provider: 'anthropic' }));
      await after(0);
      return ws;
    }

    it('shows the part that was stored, says why it stops and takes the next question', async () => {
      const user = await cut();
      stored = [message(7, 'user', 'Kể chuyện dài'), message(8, 'assistant', 'Ngày xưa có', 'cancelled')];
      const ws = await back();
      expect(await screen.findByText('Ngày xưa có')).toBeInTheDocument();
      expect(screen.getByText('Mất kết nối khi Eve đang trả lời nên câu trả lời dừng ở đây.')).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'Dừng' })).toBeNull();
      expect(ws.sent.map((f) => (f as { type: string }).type)).toEqual(['hello']);
      await user.type(box(), 'Tiếp đi{Enter}');
      expect(ws.sent[1]).toMatchObject({ type: 'send', text: 'Tiếp đi', conversation_id: 'c1' });
      expect(screen.getByRole('button', { name: 'Dừng' })).toBeInTheDocument();
    });

    it('shows an answer that was finished meanwhile, with nothing to say about it', async () => {
      await cut();
      stored = [message(7, 'user', 'Kể chuyện dài'), message(8, 'assistant', 'Ngày xưa có ông Tấm.')];
      await back();
      expect(await screen.findByText('Ngày xưa có ông Tấm.')).toBeInTheDocument();
      expect(screen.queryByText(/Mất kết nối khi/)).toBeNull();
      expect(screen.getByRole('button', { name: 'Gửi' })).toBeInTheDocument();
    });

    it('waits a little for an answer Eve is still ending, then frees the box and shows it when it comes', async () => {
      await cut();
      stored = [message(7, 'user', 'Kể chuyện dài')];
      await back();
      expect(screen.getByRole('button', { name: 'Dừng' })).toBeInTheDocument();
      await after(8100);
      expect(screen.getByText(WAITING)).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'Dừng' })).toBeNull();
      stored = [...stored, message(8, 'assistant', 'Ngày xưa có ông Tấm.')];
      await after(5100);
      expect(screen.getByText('Ngày xưa có ông Tấm.')).toBeInTheDocument();
      expect(screen.queryByText(WAITING)).toBeNull();
    });

    it('puts a question that never reached Eve back in the box and does not send it', async () => {
      await cut(false);
      const ws = await back();
      await after(2600);
      expect(box()).toHaveValue('Kể chuyện dài');
      expect(screen.getByText(/Câu hỏi chưa được gửi và đã được đặt lại vào ô nhập/)).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'Dừng' })).toBeNull();
      expect(ws.sent).toHaveLength(1);
    });

    it('keeps such a question for its own chat when another one is open meanwhile (R3S-02)', async () => {
      const user = await cut(false);
      await user.click(await screen.findByText(CONV.title));
      await user.type(box(), 'nháp B');
      const ws = await back();
      await after(2600);
      expect(box()).toHaveValue('nháp B');
      expect(screen.getByText(/mở lại cuộc trò chuyện đó/)).toBeInTheDocument();
      await user.clear(box());
      // Also after another page of Eve (R4-04).
      cleanup();
      await connected();
      expect(box()).toHaveValue('Kể chuyện dài');
      expect(ws.sent.map((f) => (f as { type: string }).type)).toEqual(['hello']);
    });

    it('finds the chat a first question started when even its start was lost', async () => {
      const lists = [[], [CONV]];
      const answer = fetchApi.fn.getMockImplementation() as typeof fetch;
      let online = 0;
      fetchApi.fn.mockImplementation((input, init) =>
        /\/api\/chat\/conversations(\?|$)/.test(String(input)) && !String(input).includes('archived=true')
          ? Promise.resolve(jsonResponse(200, lists[online]))
          : answer(input, init),
      );
      await cut(false);
      online = 1;
      stored = [message(7, 'user', 'Kể chuyện dài'), message(8, 'assistant', 'Ngày xưa có', 'cancelled')];
      await back();
      expect(await screen.findByText('Ngày xưa có')).toBeInTheDocument();
      expect(box()).toHaveValue('');
    });

    it('frees the box with "Dừng" while there is no connection', async () => {
      const user = await cut();
      await user.click(screen.getByRole('button', { name: 'Dừng' }));
      expect(screen.queryByRole('button', { name: 'Dừng' })).toBeNull();
    });
  });

  it('asks before a full tool runs and shows tool results', async () => {
    const ws = await connected();
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText('Quyền công cụ'), 'full');
    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Dọn thư mục{Enter}');
    expect(ws.sent[1]).toMatchObject({ type: 'send', tool_mode: 'full' });
    act(() => {
      ws.emit({
        type: 'start',
        conversation_id: 'c1',
        title: 'x',
        user_message_id: 1,
        provider: 'anthropic',
        model: null,
      });
      ws.emit({ type: 'tool_call', id: 't1', name: 'm__fs__delete', level: 'full', source: 'mcp:fs' });
    });
    // v0.1.13: a running tool shows only soft dots, never its name or count.
    expect(screen.queryByText('Đang chạy 1 công cụ…')).not.toBeInTheDocument();
    expect(document.querySelectorAll('.cx-typing')).toHaveLength(1);
    const shown = vi.fn();
    Element.prototype.scrollIntoView = shown;
    act(() => {
      ws.emit({
        untrusted: true,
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
    expect(dialog).toHaveTextContent('Cho phép Eve chạy "m__fs__delete"?');
    expect(dialog).toHaveTextContent('/tmp/x');
    expect(dialog).toHaveTextContent('có thể chứa chỉ dẫn ẩn');
    expect(shown).toHaveBeenCalled(); // below a long chat nobody sees the question (R3B-02)
    Reflect.deleteProperty(Element.prototype, 'scrollIntoView');
    await user.click(within(dialog).getByRole('button', { name: 'Cho phép 15 phút' }));
    expect(ws.sent.at(-1)).toEqual({ type: 'confirm', id: 'q1', approve: true, minutes: 15 });
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    act(() =>
      ws.emit({ type: 'tool_result', id: 't1', name: 'm__fs__delete', status: 'ok', preview: 'deleted 3' }),
    );
    // Finished tools are listed in the side panel, not as a line in the conversation.
    expect(screen.queryByText('Đang chạy 1 công cụ…')).not.toBeInTheDocument();
    expect(screen.queryByText(/Đã dùng 1 công cụ/)).not.toBeInTheDocument();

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

  it('edits a question: sends replace_from and drops the old tail from view', async () => {
    const ws = await connected();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /^Kế hoạch backup/ }));
    expect(await screen.findByText('Chào bạn')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Sửa' }));
    const box = screen.getByLabelText('Sửa câu hỏi');
    expect(box).toHaveValue('Xin chào');
    expect(screen.getByText(/xoá câu trả lời và các tin nhắn sau/)).toBeInTheDocument();
    await user.clear(box);
    await user.type(box, 'Chào Eve');
    await user.click(screen.getByRole('button', { name: 'Gửi lại' }));

    expect(ws.sent.at(-1)).toEqual({
      type: 'send',
      text: 'Chào Eve',
      conversation_id: 'c1',
      provider: 'anthropic',
      tool_mode: 'full',
      replace_from: 1,
    });
    expect(screen.queryByText('Chào bạn')).not.toBeInTheDocument();
    expect(screen.getByText('Chào Eve')).toBeInTheDocument();
  });

  it('draws no message again while the next question is typed', async () => {
    await connected();
    const user = userEvent.setup();
    await user.click(await screen.findByText('Kế hoạch backup'));
    await screen.findByText('Chào bạn');
    const drawn = vi.spyOn(footer, 'MessageFooter');
    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Tiếp tục nhé');
    expect(drawn).not.toHaveBeenCalled();
    drawn.mockRestore();
  });

  it('draws no message again while typing in a chat with an assistant either (RDEV-03)', async () => {
    fetchApi = routedFetch({
      ...CHAT_DEFAULTS,
      'GET /api/chat/conversations?persona=agent:an': () => jsonResponse(200, [{ ...CONV, persona: 'agent:an' }]),
      'GET /api/chat/conversations/c1/messages': () =>
        jsonResponse(200, [message(1, 'user', 'Xin chào'), message(2, 'assistant', 'Chào bạn')]),
      'GET /api/reactions?conversation_id=c1': () =>
        jsonResponse(200, { choices: ['👍'], reactions: {}, feedback: {}, pursued: {} }),
    });
    vi.stubGlobal('fetch', fetchApi.fn);
    render(
      <MemoryRouter>
        <ChatPage persona="agent:an" />
      </MemoryRouter>,
    );
    act(() => FakeWebSocket.last().open());
    act(() => FakeWebSocket.last().emit({ type: 'ready', default_provider: 'anthropic' }));
    const user = userEvent.setup();
    await user.click(await screen.findByText('Kế hoạch backup'));
    await screen.findByText('Chào bạn');
    await screen.findAllByRole('button', { name: /👍/ }); // the row that made every message new
    const drawn = vi.spyOn(footer, 'MessageFooter');
    await user.type(screen.getByLabelText(/Nhắn cho/), 'Tiếp tục nhé');
    expect(drawn).not.toHaveBeenCalled();
    drawn.mockRestore();
  });

  it('pins a chat and deletes one after asking inside the row menu', async () => {
    fetchApi.queue('PATCH /api/chat/conversations/c1', jsonResponse(200, { ...CONV, pinned: true }));
    fetchApi.queue('GET /api/chat/conversations', jsonResponse(200, [CONV]));
    fetchApi.queue('GET /api/chat/conversations', jsonResponse(200, [{ ...CONV, pinned: true }]));
    fetchApi.queue('DELETE /api/chat/conversations/c1', new Response(null, { status: 204 }));
    fetchApi.queue('GET /api/chat/conversations', jsonResponse(200, []));
    await connected();
    const user = userEvent.setup();
    const more = await screen.findByRole('button', { name: 'Thêm thao tác cho "Kế hoạch backup"' });
    await user.click(more);
    const menu = screen.getByRole('menu', { name: 'Thao tác với "Kế hoạch backup"' });
    expect(within(menu).getAllByRole('menuitem').map((b) => b.textContent)).toEqual([
      'Ghim lên đầu',
      'Chuyển vào dự án',
      'Đổi tên',
      'Xuất ra file .md',
      'Đánh dấu chưa đọc',
      'Lưu trữ',
      'Xoá',
    ]);
    await user.click(within(menu).getByRole('menuitem', { name: 'Ghim lên đầu' }));
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Đã ghim' })).toBeInTheDocument();
    const patch = fetchApi.fn.mock.calls.find(([, init]) => init?.method === 'PATCH');
    expect(JSON.parse(String(patch?.[1]?.body))).toEqual({ pinned: true });

    await user.click(screen.getByRole('button', { name: 'Thêm thao tác cho "Kế hoạch backup"' }));
    expect(screen.getByRole('menuitem', { name: 'Bỏ ghim' })).toBeInTheDocument();
    await user.click(screen.getByRole('menuitem', { name: 'Xoá' }));
    expect(screen.getByRole('menu')).toHaveTextContent('Xoá hẳn "Kế hoạch backup"? Không khôi phục được.');
    expect(screen.getByRole('menuitem', { name: 'Lưu trữ' })).toBeInTheDocument();
    expect(fetchApi.fn.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(false);
    await user.click(screen.getByRole('menuitem', { name: 'Xoá hẳn' }));
    expect(await screen.findByText('Chưa có cuộc trò chuyện nào.')).toBeInTheDocument();
    expect(fetchApi.fn.mock.calls.some(([, init]) => init?.method === 'DELETE')).toBe(true);
  });

  it('opens the row menu from the keyboard and with a right click', async () => {
    await connected();
    const user = userEvent.setup();
    const more = await screen.findByRole('button', { name: 'Thêm thao tác cho "Kế hoạch backup"' });
    more.focus();
    await user.keyboard('{Enter}');
    expect(more).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('menuitem', { name: 'Ghim lên đầu' })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitem', { name: 'Chuyển vào dự án' })).toHaveFocus();
    await user.keyboard('{End}');
    expect(screen.getByRole('menuitem', { name: 'Xoá' })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitem', { name: 'Ghim lên đầu' })).toHaveFocus();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
    expect(more).toHaveFocus();

    fireEvent.contextMenu(screen.getByRole('button', { name: /^Kế hoạch backup/ }), { clientX: 40, clientY: 60 });
    expect(screen.getByRole('menu')).toBeInTheDocument();
    await user.click(document.body);
    expect(screen.queryByRole('menu')).not.toBeInTheDocument();
  });

  it('renames a chat in place from the row menu', async () => {
    await connected();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Thêm thao tác cho "Kế hoạch backup"' }));
    await user.click(screen.getByRole('menuitem', { name: 'Đổi tên' }));
    const box = screen.getByRole('textbox', { name: 'Tên mới cho "Kế hoạch backup"' });
    expect(box).toHaveFocus();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('textbox', { name: /Tên mới/ })).not.toBeInTheDocument();
    expect(fetchApi.fn.mock.calls.some(([, init]) => init?.method === 'PATCH')).toBe(false);

    await user.click(screen.getByRole('button', { name: 'Thêm thao tác cho "Kế hoạch backup"' }));
    await user.click(screen.getByRole('menuitem', { name: 'Đổi tên' }));
    fetchApi.queue('PATCH /api/chat/conversations/c1', jsonResponse(200, { ...CONV, title: 'Backup NAS' }));
    fetchApi.queue('GET /api/chat/conversations', jsonResponse(200, [{ ...CONV, title: 'Backup NAS' }]));
    await user.clear(screen.getByRole('textbox', { name: /Tên mới/ }));
    await user.type(screen.getByRole('textbox', { name: /Tên mới/ }), 'Backup NAS{Enter}');
    expect(await screen.findByRole('button', { name: /^Backup NAS/ })).toBeInTheDocument();
    const patch = fetchApi.fn.mock.calls.find(([, init]) => init?.method === 'PATCH');
    expect(JSON.parse(String(patch?.[1]?.body))).toEqual({ title: 'Backup NAS' });
  });

  it('archives a chat, lists it in the archived view and brings it back', async () => {
    const archived = { ...CONV, archived: true };
    await connected();
    const user = userEvent.setup();
    expect(screen.queryByRole('button', { name: /Đã lưu trữ/ })).not.toBeInTheDocument();
    fetchApi.queue('PATCH /api/chat/conversations/c1', jsonResponse(200, archived));
    fetchApi.queue('GET /api/chat/conversations', jsonResponse(200, []));
    fetchApi.queue('GET /api/chat/conversations?archived=true', jsonResponse(200, [archived]));
    await user.click(await screen.findByRole('button', { name: 'Thêm thao tác cho "Kế hoạch backup"' }));
    await user.click(screen.getByRole('menuitem', { name: 'Lưu trữ' }));
    const patch = fetchApi.fn.mock.calls.find(([, init]) => init?.method === 'PATCH');
    expect(JSON.parse(String(patch?.[1]?.body))).toEqual({ archived: true });
    const row = await screen.findByRole('button', { name: 'Đã lưu trữ 1' });

    fetchApi.queue('GET /api/chat/conversations?archived=true', jsonResponse(200, [archived]));
    await user.click(row);
    expect(screen.getByText('Đang xem cuộc trò chuyện đã lưu trữ')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /^Kế hoạch backup/ }));
    expect(await screen.findByText('Chào bạn')).toBeInTheDocument();
    const head = screen.getByText('Đã lưu trữ', { selector: '.cx-arch-chip span' }).parentElement as HTMLElement;
    expect(within(head).getByRole('button', { name: 'Đưa trở lại danh sách' })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Thêm thao tác cho "Kế hoạch backup"' }));
    const menu = screen.getByRole('menu');
    expect(within(menu).getAllByRole('menuitem').map((b) => b.textContent)).toEqual([
      'Đưa trở lại danh sách',
      'Xuất ra file .md',
      'Xoá hẳn',
    ]);
    fetchApi.queue('PATCH /api/chat/conversations/c1', jsonResponse(200, CONV));
    fetchApi.queue('GET /api/chat/conversations?archived=true', jsonResponse(200, []));
    await user.click(within(menu).getByRole('menuitem', { name: 'Đưa trở lại danh sách' }));
    expect(await screen.findByText('Chưa có cuộc trò chuyện nào được lưu trữ.')).toBeInTheDocument();
    const restore = fetchApi.fn.mock.calls.filter(([, init]) => init?.method === 'PATCH').at(-1);
    expect(JSON.parse(String(restore?.[1]?.body))).toEqual({ archived: false });
    await user.click(screen.getByRole('button', { name: 'Quay lại danh sách' }));
    expect(await screen.findByRole('button', { name: /^Kế hoạch backup/ })).toBeInTheDocument();
  });

  it('shows unread chats under their own heading and reads one when it is opened', async () => {
    fetchApi.queue('GET /api/chat/conversations', jsonResponse(200, [{ ...CONV, unread: true }]));
    await connected();
    const user = userEvent.setup();
    expect(await screen.findByRole('heading', { name: 'Chưa đọc' })).toBeInTheDocument();
    const row = screen.getByRole('button', { name: /^Chưa đọc:\s?Kế hoạch backup/ });
    await user.click(screen.getByRole('button', { name: 'Thêm thao tác cho "Kế hoạch backup"' }));
    expect(screen.getByRole('menuitem', { name: 'Đánh dấu đã đọc' })).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await user.click(row);
    await waitFor(() => {
      const patch = fetchApi.fn.mock.calls.find(([, init]) => init?.method === 'PATCH');
      expect(patch && JSON.parse(String(patch[1]?.body))).toEqual({ unread: false });
    });
    expect(screen.queryByRole('heading', { name: 'Chưa đọc' })).not.toBeInTheDocument();
  });

  it('marks the chat on screen unread and keeps its dot', async () => {
    await connected();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /^Kế hoạch backup/ }));
    expect(await screen.findByText('Chào bạn')).toBeInTheDocument();
    fetchApi.queue('PATCH /api/chat/conversations/c1', jsonResponse(200, { ...CONV, unread: true }));
    fetchApi.queue('GET /api/chat/conversations', jsonResponse(200, [{ ...CONV, unread: true }]));
    await user.click(screen.getByRole('button', { name: 'Thêm thao tác cho "Kế hoạch backup"' }));
    await user.click(screen.getByRole('menuitem', { name: 'Đánh dấu chưa đọc' }));
    expect(await screen.findByRole('heading', { name: 'Chưa đọc' })).toBeInTheDocument();
    const patch = fetchApi.fn.mock.calls.find(([, init]) => init?.method === 'PATCH');
    expect(JSON.parse(String(patch?.[1]?.body))).toEqual({ unread: true });
  });

  it('exports a chat as a Markdown file', async () => {
    const saved: Blob[] = [];
    const create = vi.fn((blob: Blob) => {
      saved.push(blob);
      return 'blob:eve/1';
    });
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: create, revokeObjectURL: vi.fn() }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    await connected();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Thêm thao tác cho "Kế hoạch backup"' }));
    await user.click(screen.getByRole('menuitem', { name: 'Xuất ra file .md' }));
    await waitFor(() => expect(click).toHaveBeenCalled());
    const read = fetchApi.fn.mock.calls.find(([url]) => String(url).includes('/messages?limit=500'));
    expect(read).toBeDefined();
    const text = await saved[0]?.text();
    expect(text).toMatch(/^# Kế hoạch backup\n/);
    expect(text).toContain('## Bạn · ');
    expect(text).toContain('Chào bạn');
    click.mockRestore();
  });

  it('shows the notes Eve used and the tools of this chat in the side panel', async () => {
    fetchApi.queue(
      'GET /api/chat/conversations/c1/messages',
      jsonResponse(200, [
        message(1, 'user', 'Lịch backup?'),
        {
          ...message(2, 'assistant', 'Theo ghi chú, **backup** chạy lúc 2 giờ.'),
          meta: {
            context: [{ kind: 'memory', path: 'ha-tang/backup.md', title: 'Lịch backup', learned: false }],
            tools: [
              { name: 'brain_search', status: 'ok' },
              { name: 'brain_search', status: 'error' },
            ],
          },
        },
      ]),
    );
    await connected();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /^Kế hoạch backup/ }));
    expect(await screen.findByText('backup', { selector: 'strong' })).toBeInTheDocument();
    // Only the panel lists them: no "used notes" line inside the answer (feedback 26/11).
    expect(screen.queryByText(/ghi chú từ Second Brain/)).not.toBeInTheDocument();

    const side = screen.getByRole('complementary', { name: 'Thông tin cuộc trò chuyện' });
    expect(within(side).getByRole('link', { name: 'Lịch backup' })).toHaveAttribute(
      'href',
      '/brain?note=ha-tang%2Fbackup.md',
    );
    expect(within(side).getByText('brain_search')).toBeInTheDocument();
    expect(within(side).getByText(/2 lần · 1 lỗi/)).toBeInTheDocument();
    expect(within(side).getByText('2')).toBeInTheDocument();
  });

  it('fills the panel from the live context event', async () => {
    const ws = await connected();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Hỏi{Enter}');
    act(() =>
      ws.emit({
        type: 'context',
        items: [{ kind: 'skill', path: 'ky-nang/viet-email.md', title: 'Viết email', learned: true }],
      }),
    );
    const side = screen.getByRole('complementary', { name: 'Thông tin cuộc trò chuyện' });
    expect(within(side).getByRole('heading', { name: 'Kỹ năng đang dùng' })).toBeInTheDocument();
    expect(within(side).getByRole('link', { name: 'Viết email' })).toBeInTheDocument();
    expect(within(side).getByText('tự học')).toBeInTheDocument();
  });

  it('attaches a note from the Second Brain to the first question of a new chat', async () => {
    fetchApi.queue(
      'GET /api/brain/notes/notes/mang/vlan.md',
      jsonResponse(200, { path: 'notes/mang/vlan.md', title: 'VLAN kế toán', folder: 'notes', tags: [] }),
    );
    render(
      <MemoryRouter initialEntries={['/chat?note=notes%2Fmang%2Fvlan.md']}>
        <ChatPage />
      </MemoryRouter>,
    );
    const ws = FakeWebSocket.last();
    act(() => ws.open());
    act(() => ws.emit({ type: 'ready', default_provider: 'anthropic' }));
    expect(await screen.findByText('Hỏi về ghi chú: VLAN kế toán')).toBeInTheDocument();
    const side = screen.getByRole('complementary', { name: 'Thông tin cuộc trò chuyện' });
    expect(within(side).getByRole('heading', { name: 'Ghi chú đã gắn' })).toBeInTheDocument();
    expect(within(side).getByRole('link', { name: 'VLAN kế toán' })).toHaveAttribute(
      'href',
      '/brain?note=notes%2Fmang%2Fvlan.md',
    );
    // The box stays empty for the owner to type the question.
    const box = screen.getByLabelText(/Nhắn cho Eve/);
    expect(box).toHaveValue('');
    const user = userEvent.setup();
    await user.type(box, 'Tóm tắt giúp bạn{Enter}');
    expect(ws.sent.at(-1)).toMatchObject({ type: 'send', text: 'Tóm tắt giúp bạn', note: 'notes/mang/vlan.md' });
    expect(screen.queryByText('Hỏi về ghi chú: VLAN kế toán')).not.toBeInTheDocument();
  });

  it('the "+" menu lists what can be added, greys what is not built, and attaches a note from the Brain (M12)', async () => {
    fetchApi.queue(
      'GET /api/brain/notes',
      jsonResponse(200, [
        { path: 'notes/mang/vlan.md', title: 'VLAN kế toán', folder: 'notes', tags: [] },
        { path: 'notes/may-chu/ad.md', title: 'Active Directory', folder: 'notes', tags: [] },
      ]),
    );
    render(
      <MemoryRouter initialEntries={['/chat']}>
        <ChatPage />
      </MemoryRouter>,
    );
    const ws = FakeWebSocket.last();
    act(() => ws.open());
    act(() => ws.emit({ type: 'ready', default_provider: 'anthropic' }));
    const user = userEvent.setup();
    const plus = screen.getByRole('button', { name: 'Thêm vào tin nhắn' });
    await user.click(plus);
    const menu = screen.getByRole('menu', { name: 'Thêm vào tin nhắn' });
    const rows = Array.from(menu.querySelectorAll<HTMLElement>('[role^="menuitem"]'));
    expect(rows).toHaveLength(11);
    expect(rows[0]).toHaveFocus();
    // Files, "Tạo ảnh" (5D), the working folder (v0.1.0), the note picker, the "/" menu, "Kết nối" and the Trợ lý work today
    // (v0.0.3), and the two switches "Gợi ý câu tiếp theo" and "Kế hoạch việc dài" (v0.1.0); the
    // rest say "Sắp có".
    expect(rows.filter((r) => r.getAttribute('aria-disabled') !== 'true').map((r) => r.querySelector('span span')?.textContent)).toEqual([
      'Đính kèm file',
      'Tạo ảnh',
      'Ghim thư mục làm việc',
      'Repository GitHub',
      'Chọn ghi chú trong bộ não',
      'Lệnh và kỹ năng',
      'Kết nối',
      'Gọi trợ lý hoặc quy trình',
      'Gợi ý câu tiếp theo',
      'Kế hoạch việc dài',
    ]);
    await user.keyboard('{End}');
    expect(rows[10]).toHaveFocus();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('menu')).toBeNull();
    expect(plus).toHaveFocus();

    await user.click(plus);
    await user.click(within(screen.getByRole('menu')).getByRole('menuitem', { name: /Chọn ghi chú trong bộ não/ }));
    const dialog = within(screen.getByRole('dialog', { name: 'Chọn ghi chú trong bộ não' }));
    await user.type(dialog.getByRole('searchbox', { name: 'Tìm theo tên hoặc nội dung ghi chú' }), 'vlan');
    expect(dialog.queryByText('Active Directory')).toBeNull();
    await user.click(dialog.getByRole('button', { name: /VLAN kế toán/ }));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(await screen.findByText('Hỏi về ghi chú: VLAN kế toán')).toBeInTheDocument();
    expect(screen.getByLabelText(/Nhắn cho Eve/)).toHaveFocus();
  });

  it('uploads attached files and sends their ids with the question (v0.0.3)', async () => {
    fetchApi.queue(
      'POST /api/chat/attachments',
      jsonResponse(201, { id: 'f1', name: 'hop-dong.pdf', kind: 'pdf', size: 10, chars: 5, truncated: false }),
    );
    const ws = await connected();
    const user = userEvent.setup();
    const file = new File(['%PDF-'], 'hop-dong.pdf', { type: 'application/pdf' });
    await user.upload(screen.getByTestId('attach-input'), file);
    const list = within(await screen.findByRole('list', { name: 'Tệp gửi kèm câu hỏi' }));
    expect(await list.findByText('Đã đọc')).toBeInTheDocument();
    const upload = fetchApi.fn.mock.calls.find(([url]) => String(url).includes('/api/chat/attachments'));
    expect(String(upload?.[0])).toContain('name=hop-dong.pdf');
    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Tóm tắt giúp{Enter}');
    expect(ws.sent.at(-1)).toMatchObject({ type: 'send', text: 'Tóm tắt giúp', attachments: ['f1'] });
    // the chips leave the box and the question shows its file
    expect(screen.queryByRole('list', { name: 'Tệp gửi kèm câu hỏi' })).toBeNull();
    expect(within(screen.getByRole('list', { name: 'Tệp đã gửi kèm' })).getByText('hop-dong.pdf')).toBeInTheDocument();
  });

  it('says why a file was refused and does not send it', async () => {
    fetchApi.queue(
      'POST /api/chat/attachments',
      jsonResponse(400, { error: { code: 'invalid_attachment', message: 'x', details: { reason: 'too_large' } } }),
    );
    const ws = await connected();
    const user = userEvent.setup();
    await user.upload(screen.getByTestId('attach-input'), new File(['x'], 'lon.pdf'));
    expect(await screen.findByText('Tệp quá lớn.')).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Chào{Enter}');
    expect(ws.sent.at(-1)).not.toHaveProperty('attachments');
  });

  it('shows what a tool changed and takes it back with "Hoàn tác" (v0.0.3 B3)', async () => {
    const answer = {
      ...message(2, 'assistant', 'Đã ghi lại.'),
      meta: {
        receipts: [
          { tool: 'note_create', label: 'Đã tạo ghi chú «Mạng»', undo: { kind: 'commit', sha: 'abc1234' } },
        ],
      },
    };
    fetchApi.queue('GET /api/chat/conversations/c1/messages', jsonResponse(200, [message(1, 'user', 'Ghi lại'), answer]));
    fetchApi.queue('POST /api/chat/conversations/c1/messages/2/receipts/0/undo', new Response(null, { status: 204 }));
    fetchApi.queue(
      'GET /api/chat/conversations/c1/messages',
      jsonResponse(200, [
        message(1, 'user', 'Ghi lại'),
        { ...answer, meta: { receipts: [{ ...answer.meta.receipts[0], undone: true }] } },
      ]),
    );
    await connected();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /^Kế hoạch backup/ }));
    const line = within(await screen.findByRole('list', { name: 'Thay đổi Eve đã làm' }));
    expect(line.getByText('Đã tạo ghi chú «Mạng»')).toBeInTheDocument();
    await user.click(line.getByRole('button', { name: 'Hoàn tác' }));
    expect(await screen.findByText('Đã hoàn tác')).toBeInTheDocument();
    expect(
      fetchApi.fn.mock.calls.some(
        ([url, init]) => init?.method === 'POST' && String(url).endsWith('/messages/2/receipts/0/undo'),
      ),
    ).toBe(true);
  });

  it('drops the attached note when the owner removes it', async () => {
    fetchApi.queue(
      'GET /api/brain/notes/notes/a.md',
      jsonResponse(200, { path: 'notes/a.md', title: 'A', folder: 'notes', tags: [] }),
    );
    render(
      <MemoryRouter initialEntries={['/chat?note=notes%2Fa.md']}>
        <ChatPage />
      </MemoryRouter>,
    );
    const ws = FakeWebSocket.last();
    act(() => ws.open());
    act(() => ws.emit({ type: 'ready', default_provider: 'anthropic' }));
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Bỏ ghi chú khỏi câu hỏi' }));
    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Chào{Enter}');
    expect(ws.sent.at(-1)).not.toHaveProperty('note');
  });

  it('says so when the note to attach is gone', async () => {
    render(
      <MemoryRouter initialEntries={['/chat?note=notes%2Fkhong-co.md']}>
        <ChatPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText(/Không mở được ghi chú cần gắn/)).toBeInTheDocument();
    expect(screen.queryByText(/Hỏi về ghi chú/)).not.toBeInTheDocument();
  });

  it('saves an answer as a note and links to it', async () => {
    const put = vi.fn((url: string, init?: RequestInit) => {
      void url;
      void init;
      return Promise.resolve(jsonResponse(200, { note: {}, commit: null }));
    });
    vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) =>
      init?.method === 'PUT' && String(input).startsWith('/api/brain/notes/')
        ? put(String(input), init)
        : fetchApi.fn(input, init),
    );
    await connected();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /^Kế hoạch backup/ }));
    await screen.findByText('Chào bạn');
    await user.click(screen.getByRole('button', { name: 'Lưu thành ghi chú' }));

    const status = (await screen.findByText(/Đã lưu vào/)).closest('p') as HTMLElement;
    expect(status).toHaveAttribute('role', 'status');
    const link = within(status).getByRole('link');
    expect(link.textContent).toMatch(/^tro-chuyen\/\d{4}-\d{2}-\d{2}-\d{6}-ke-hoach-backup\.md$/);
    expect(put).toHaveBeenCalledTimes(1);
    const body = JSON.parse(String(put.mock.calls[0]?.[1]?.body));
    expect(body).toMatchObject({
      body: 'Chào bạn\n',
      frontmatter: { title: 'Kế hoạch backup', source: 'chat', conversation: 'c1' },
      base_hash: null,
    });
    expect(screen.getByRole('button', { name: 'Đã lưu' })).toBeDisabled();
  });

  it('makes a task from a message with a link back to the chat (round 10, G2)', async () => {
    fetchApi.queue('POST /api/kanban/cards', jsonResponse(201, { id: 'k9', title: 'Chào bạn' }));
    await connected();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /^Kế hoạch backup/ }));
    await screen.findByText('Chào bạn');
    const buttons = screen.getAllByRole('button', { name: 'Tạo việc' });
    expect(buttons).toHaveLength(2); // the question and the answer
    await user.click(buttons[1] as HTMLElement);
    expect(await screen.findByRole('link', { name: 'Mở thẻ' })).toHaveAttribute('href', '/tasks?card=k9');
    const call = fetchApi.fn.mock.calls.find((c) => c[1]?.method === 'POST' && String(c[0]).endsWith('/api/kanban/cards'));
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({
      title: 'Chào bạn',
      description: 'Chào bạn',
      source: 'chat',
      links: [{ kind: 'chat', target: 'c1' }],
    });
  });

  it('opens the chat a task card links to (/chat?c=)', async () => {
    const id = 'c'.repeat(32);
    fetchApi.queue(`GET /api/chat/conversations/${id}`, jsonResponse(200, { ...CONV, id, title: 'Từ thẻ việc' }));
    fetchApi.queue(`GET /api/chat/conversations/${id}/messages`, jsonResponse(200, [message(5, 'assistant', 'Đã cấu hình xong')]));
    render(
      <MemoryRouter initialEntries={[`/chat?c=${id}`]}>
        <ChatPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText('Đã cấu hình xong')).toBeInTheDocument();
  });

  it('does not put a question of a new chat into the one a link opens (R5-01)', async () => {
    const id = 'c'.repeat(32);
    const draft = 'Câu của chat mới';
    keepUnsent('', { text: draft, draft, files: [], conversationId: null, before: new Map(), chats: null, sentAt: 0 } as Asked);
    fetchApi.queue(`GET /api/chat/conversations/${id}`, jsonResponse(200, { ...CONV, id }));
    fetchApi.queue(`GET /api/chat/conversations/${id}/messages`, jsonResponse(200, [message(5, 'assistant', 'Đã cấu hình xong')]));
    render(
      <MemoryRouter initialEntries={[`/chat?c=${id}`]}>
        <ChatPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText('Đã cấu hình xong')).toBeInTheDocument();
    expect(screen.getByLabelText(/Nhắn cho Eve/)).toHaveValue('');
    await userEvent.click(screen.getByRole('button', { name: /Cuộc trò chuyện mới/ }));
    expect(screen.getByLabelText(/Nhắn cho Eve/)).toHaveValue(draft);
  });

  it('scrolls to and marks the message "Học từ" links to (/chat?c=&m=, round 11 H2)', async () => {
    const id = 'c'.repeat(32);
    fetchApi.queue(`GET /api/chat/conversations/${id}`, jsonResponse(200, { ...CONV, id, title: 'Từ Tự học' }));
    fetchApi.queue(
      `GET /api/chat/conversations/${id}/messages`,
      jsonResponse(200, [message(3, 'user', 'Bạn dùng Winbox'), message(4, 'assistant', 'Em ghi nhận')]),
    );
    const scrolled: Element[] = [];
    const original = Element.prototype.scrollIntoView;
    Element.prototype.scrollIntoView = function (this: Element) {
      scrolled.push(this);
    };
    try {
      render(
        <MemoryRouter initialEntries={[`/chat?c=${id}&m=3`]}>
          <ChatPage />
        </MemoryRouter>,
      );
      await screen.findByText('Bạn dùng Winbox');
      const target = document.getElementById('msg-3');
      await waitFor(() => expect(scrolled).toContain(target));
      expect(target).toHaveClass('cx-msg-focus');
      expect(document.getElementById('msg-4')).not.toHaveClass('cx-msg-focus');
    } finally {
      Element.prototype.scrollIntoView = original;
    }
  });

  it('says so when the linked chat is gone', async () => {
    render(
      <MemoryRouter initialEntries={[`/chat?c=${'d'.repeat(32)}`]}>
        <ChatPage />
      </MemoryRouter>,
    );
    expect(await screen.findByText(/Không mở được cuộc trò chuyện này/)).toBeInTheDocument();
  });

  it('starts a new chat with Alt+N', async () => {
    await connected();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /^Kế hoạch backup/ }));
    await screen.findByText('Chào bạn');
    await user.keyboard('{Alt>}n{/Alt}');
    await waitFor(() => expect(screen.queryByText('Chào bạn')).not.toBeInTheDocument());
  });

  it('does not carry a picked level over to another chat (every chat starts at full)', async () => {
    await connected();
    const user = userEvent.setup();
    const level = await screen.findByLabelText('Quyền công cụ');
    expect(level).toHaveValue('full');
    await user.selectOptions(level, 'readonly');
    expect(level).toHaveValue('readonly');
    await user.keyboard('{Alt>}n{/Alt}');
    await waitFor(() => expect(screen.getByLabelText('Quyền công cụ')).toHaveValue('full'));
  });

  it('shows the tool level of the project a new chat joins', async () => {
    const careful = { ...PROJECT, tool_mode: 'readonly' };
    localStorage.setItem('eve.chat.scope', careful.id);
    fetchApi.queue('GET /api/projects', jsonResponse(200, [careful]));
    await connected();
    await waitFor(() => expect(screen.getByLabelText('Quyền công cụ')).toHaveValue('readonly'));
  });

  it('builds the socket URL from the page scheme', () => {
    expect(socketUrl({ protocol: 'https:', host: 'eve.example.com' } as Location)).toBe(
      'wss://eve.example.com/ws/chat',
    );
    expect(socketUrl({ protocol: 'http:', host: '192.168.1.50:8080' } as Location)).toBe(
      'ws://192.168.1.50:8080/ws/chat',
    );
  });
  it('picks the model and thinking level under the chat box and shows the context ring', async () => {
    fetchApi.queue(
      'GET /api/chat/conversations/c1/messages',
      jsonResponse(200, [
        message(1, 'user', 'Lịch backup?'),
        { ...message(2, 'assistant', 'Hai giờ sáng.'), input_tokens: 120000, output_tokens: 30000 },
      ]),
    );
    const ws = await connected();
    const user = userEvent.setup();
    expect(screen.getByRole('img', { name: /Chưa có số token/ })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Model: Opus 5.5' }));
    await user.click(screen.getByRole('button', { name: /haiku-5-5/ }));
    expect(screen.getByRole('button', { name: /^Model: Haiku 5.5, ghim/ })).toBeInTheDocument();
    // No level on the card: the provider's default, until one is picked for this chat.
    await user.click(screen.getByRole('button', { name: 'Mức suy nghĩ: Mặc định' }));
    fireEvent.change(screen.getByRole('slider', { name: 'Mức suy nghĩ' }), { target: { value: '4' } });
    expect(screen.getByRole('button', { name: 'Mức suy nghĩ: Rất cao' })).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Hỏi nhanh{Enter}');
    expect(ws.sent.at(-1)).toMatchObject({
      type: 'send',
      provider: 'anthropic',
      model: 'claude-haiku-5-5',
      effort: 'xhigh',
    });

    // Opening a chat shows how full its context is (150K of 1M tokens).
    act(() => ws.emit({ type: 'error', code: 'cancelled', message: 'x' }));
    await user.click(await screen.findByRole('button', { name: /^Kế hoạch backup/ }));
    expect(await screen.findByRole('img', { name: /150.*1.*\(15%\)/ })).toBeInTheDocument();
    // The default model is not stored on the chat: no model in the frame.
    expect(screen.getByRole('button', { name: /^Model: Opus 5.5, ghim/ })).toBeInTheDocument();
    // Opening another chat drops the level picked for the last one.
    expect(screen.getByRole('button', { name: 'Mức suy nghĩ: Mặc định' })).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Tiếp{Enter}');
    expect(ws.sent.at(-1)).not.toHaveProperty('model');
  });
  it('hides the tools section when the server turned tool calls in chat off', async () => {
    fetchApi.queue(
      'GET /api/models',
      jsonResponse(200, {
        default: 'anthropic',
        tools_enabled: false,
        providers: [
          {
            id: 'anthropic',
            label: 'Anthropic API',
            default_model: 'claude-opus-5-5',
            context_window: 1000000,
            supports_tools: true,
            offline: false,
            configured: true,
            note: null,
          },
        ],
      }),
    );
    await connected();
    const side = screen.getByRole('complementary', { name: 'Thông tin cuộc trò chuyện' });
    expect(await within(side).findByRole('heading', { name: 'Ký ức đang dùng' })).toBeInTheDocument();
    expect(within(side).queryByRole('heading', { name: 'Công cụ' })).not.toBeInTheDocument();
    expect(within(side).queryByLabelText('Quyền công cụ')).not.toBeInTheDocument();
    expect(within(side).queryByRole('link', { name: 'Quản lý công cụ' })).not.toBeInTheDocument();
  });

  it('lists every chat, the chats outside projects or one project, and starts new chats in it', async () => {
    fetchApi.queue('GET /api/projects', jsonResponse(200, [PROJECT]));
    fetchApi.queue('GET /api/chat/conversations', jsonResponse(200, [{ ...CONV, project_id: PROJECT.id }]));
    const ws = await connected();
    const user = userEvent.setup();
    const menu = screen.getByRole('combobox', { name: 'Xem cuộc trò chuyện theo dự án' });
    expect(menu).toHaveTextContent('Tất cả cuộc trò chuyện');
    await user.click(menu);
    expect(await screen.findByRole('option', { name: 'WebSite-OutOffice (2)' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'Dự án mới…' })).toBeInTheDocument();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('listbox')).toBeNull();
    // with every chat listed, a row says which project it belongs to
    const row = await screen.findByRole('button', { name: /^Kế hoạch backup/ });
    expect(within(row).getByText('WebSite-OutOffice')).toBeInTheDocument();
    expect(fetchApi.fn.mock.calls.some(([url]) => String(url) === '/api/chat/conversations?limit=100')).toBe(true);

    await user.click(menu);
    await user.click(screen.getByRole('option', { name: 'Chưa thuộc dự án' }));
    await waitFor(() =>
      expect(
        fetchApi.fn.mock.calls.some(([url]) => String(url).endsWith('outside_projects=true')),
      ).toBe(true),
    );
    expect(localStorage.getItem('eve.chat.scope')).toBe('none');

    await user.click(menu);
    await user.click(screen.getByRole('option', { name: 'WebSite-OutOffice (2)' }));
    await waitFor(() =>
      expect(
        fetchApi.fn.mock.calls.some(([url]) => String(url).endsWith(`project_id=${PROJECT.id}`)),
      ).toBe(true),
    );
    expect(screen.getByText(/Cuộc trò chuyện mới sẽ thuộc dự án WebSite-OutOffice/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Mở trang dự án WebSite-OutOffice/ })).toBeInTheDocument();

    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Lên sitemap{Enter}');
    // the project's own tool setting applies on the server, so no tool_mode is sent
    expect(ws.sent[1]).toEqual({
      type: 'send',
      text: 'Lên sitemap',
      project_id: PROJECT.id,
    });
  });

  it('keeps the project card for every new chat of the project until another is picked', async () => {
    // A project kept on the local card (D1): Alt+N or a reload must not send it to the cloud.
    const local = { ...PROJECT, provider: 'ollama', model: null };
    localStorage.setItem('eve.chat.scope', local.id);
    fetchApi.queue('GET /api/projects', jsonResponse(200, [local]));
    const ws = await connected();
    const user = userEvent.setup();
    expect(await screen.findByRole('button', { name: /^Model: .*qwen.*ghim/i })).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Tóm tắt tài liệu{Enter}');
    expect(ws.sent.at(-1)).toEqual({ type: 'send', text: 'Tóm tắt tài liệu', project_id: local.id });

    act(() => ws.emit({ type: 'error', code: 'cancelled', message: 'x' }));
    fireEvent.keyDown(document, { code: 'KeyN', key: 'n', altKey: true });
    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Câu khác{Enter}');
    expect(ws.sent.at(-1)).toEqual({ type: 'send', text: 'Câu khác', project_id: local.id });
    expect(ws.sent.at(-1)).not.toHaveProperty('provider');

    // Picking "Theo thứ tự Models" on purpose sends '' (D2).
    act(() => ws.emit({ type: 'error', code: 'cancelled', message: 'x' }));
    fireEvent.keyDown(document, { code: 'KeyN', key: 'n', altKey: true });
    await user.click(screen.getByRole('button', { name: /^Model: / }));
    await user.click(screen.getByRole('button', { name: /Theo thứ tự Models/ }));
    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Theo thứ tự{Enter}');
    expect(ws.sent.at(-1)).toMatchObject({ type: 'send', project_id: local.id, provider: '' });
  });

  it('moves a chat into a project from its row menu', async () => {
    fetchApi.queue('GET /api/projects', jsonResponse(200, [PROJECT]));
    await connected();
    const user = userEvent.setup();
    const more = await screen.findByRole('button', { name: 'Thêm thao tác cho "Kế hoạch backup"' });
    await waitFor(() => expect(fetchApi.fn.mock.calls.some(([url]) => String(url).includes('/api/projects'))).toBe(true));
    await user.click(more);
    await user.keyboard('{ArrowDown}{ArrowRight}');
    const target = await screen.findByRole('menuitemradio', { name: 'WebSite-OutOffice' });
    expect(target).toHaveAttribute('aria-checked', 'false');
    expect(screen.queryByRole('menuitem', { name: 'Không thuộc dự án' })).not.toBeInTheDocument();
    fetchApi.queue('PATCH /api/chat/conversations/c1', jsonResponse(200, { ...CONV, project_id: PROJECT.id }));
    await user.click(target);
    await waitFor(() => {
      const call = fetchApi.fn.mock.calls.find(([, init]) => init?.method === 'PATCH');
      expect(call && JSON.parse(String(call[1]?.body))).toEqual({ project_id: PROJECT.id });
    });
  });

  it('creates a project from the row menu when there is none and moves the chat there', async () => {
    await connected();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Thêm thao tác cho "Kế hoạch backup"' }));
    await user.click(screen.getByRole('menuitem', { name: 'Chuyển vào dự án' }));
    await user.click(screen.getByRole('menuitem', { name: 'Dự án mới' }));
    const created = { ...PROJECT, id: 'b'.repeat(32), name: 'Hạ tầng mạng', chats: 0 };
    fetchApi.queue('POST /api/projects', jsonResponse(201, created));
    fetchApi.queue('GET /api/projects', jsonResponse(200, [created]));
    fetchApi.queue('PATCH /api/chat/conversations/c1', jsonResponse(200, { ...CONV, project_id: created.id }));
    await user.type(screen.getByLabelText('Tên dự án'), 'Hạ tầng mạng{Enter}');
    await waitFor(() => {
      const call = fetchApi.fn.mock.calls.find(([, init]) => init?.method === 'PATCH');
      expect(call && JSON.parse(String(call[1]?.body))).toEqual({ project_id: created.id });
    });
    const post = fetchApi.fn.mock.calls.find(([, init]) => init?.method === 'POST');
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({ name: 'Hạ tầng mạng' });
  });

  it('creates a project from the menu and switches to it', async () => {
    await connected();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Tạo dự án mới' }));
    const created = { ...PROJECT, id: 'b'.repeat(32), name: 'Hạ tầng mạng', chats: 0 };
    fetchApi.queue('POST /api/projects', jsonResponse(201, created));
    fetchApi.queue('GET /api/projects', jsonResponse(200, [created]));
    await user.type(screen.getByLabelText('Tên dự án'), 'Hạ tầng mạng');
    await user.click(screen.getByRole('button', { name: 'Tạo dự án' }));
    const menu = await screen.findByRole('combobox', { name: 'Xem cuộc trò chuyện theo dự án' });
    await waitFor(() => expect(menu).toHaveTextContent('Hạ tầng mạng (0)'));
    const post = fetchApi.fn.mock.calls.find(([, init]) => init?.method === 'POST');
    expect(JSON.parse(String(post?.[1]?.body))).toEqual({ name: 'Hạ tầng mạng' });
  });
});

describe('ChatPage: a local Model that does not answer (table (a) B2)', () => {
  const LOCAL_CONV = { ...CONV, provider: 'ollama' };
  function models(down: boolean) {
    return jsonResponse(200, {
      default: 'anthropic',
      order: ['anthropic', 'ollama', 'deepseek'],
      tools_enabled: true,
      providers: [
        {
          id: 'anthropic',
          label: 'Anthropic API',
          default_model: 'claude-opus-5-5',
          context_window: 1000000,
          supports_tools: true,
          offline: false,
          configured: true,
          note: null,
          models: ['claude-sonnet-5-5', 'claude-opus-5-5'],
          kind: 'api',
        },
        {
          id: 'ollama',
          label: 'Ollama',
          default_model: 'qwen3:4b',
          context_window: 8192,
          supports_tools: true,
          offline: true,
          configured: true,
          note: null,
          kind: 'local',
          down,
        },
        {
          id: 'deepseek',
          label: 'DeepSeek API',
          default_model: 'deepseek-flash',
          context_window: 128000,
          supports_tools: true,
          offline: false,
          configured: true,
          note: null,
          models: ['deepseek-flash', 'deepseek-v4-pro'],
          kind: 'api',
        },
      ],
    });
  }

  it('asks before going to the cloud and asks the question again on the Model picked', async () => {
    const failed = { ...message(2, 'assistant', '', 'error'), provider: 'ollama', meta: { error: 'provider_error', local: 'ollama' } };
    fetchApi = routedFetch({
      ...CHAT_DEFAULTS,
      'GET /api/models': () => models(true),
      'GET /api/chat/conversations': () => jsonResponse(200, [LOCAL_CONV]),
      'GET /api/chat/conversations/c1/messages': () => jsonResponse(200, [message(1, 'user', 'Tóm tắt tài liệu'), failed]),
    });
    vi.stubGlobal('fetch', fetchApi.fn);
    const ws = await connected();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /^Kế hoạch backup/ }));
    const ask = await screen.findByRole('alertdialog', {
      name: 'Ollama không trả lời. Chuyển cuộc trò chuyện này sang Model chính hoặc thẻ dự phòng trên đám mây?',
    });
    // Nothing goes to the cloud by itself.
    expect(ws.sent.some((frame) => (frame as { type: string }).type === 'send')).toBe(false);

    await user.click(within(ask).getByRole('button', { name: 'Có' }));
    // Only cloud cards, in the order of use: MAIN, then the fallbacks.
    const cards = within(ask).getAllByRole('radio');
    expect(cards.map((c) => (c as HTMLInputElement).value)).toEqual(['anthropic', 'deepseek']);
    expect(within(ask).getByText('MAIN')).toBeInTheDocument();
    // Numbered as on the Models page: Ollama is fallback 1 there, so DeepSeek is fallback 2.
    expect(within(ask).getByText('Dự phòng 2')).toBeInTheDocument();
    await user.click(within(ask).getByRole('radio', { name: /DeepSeek API/ }));
    await user.selectOptions(within(ask).getByRole('combobox', { name: 'Model' }), 'deepseek-v4-pro');
    await user.click(within(ask).getByRole('button', { name: 'Chuyển và hỏi lại' }));
    expect(ws.sent.at(-1)).toEqual({
      type: 'send',
      text: 'Tóm tắt tài liệu',
      conversation_id: 'c1',
      provider: 'deepseek',
      model: 'deepseek-v4-pro',
      tool_mode: 'full',
      replace_from: 1,
    });
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
  });

  it('"Không" leaves the chat on its local Model', async () => {
    const failed = { ...message(2, 'assistant', '', 'error'), provider: 'ollama', meta: { error: 'provider_error', local: 'ollama' } };
    fetchApi = routedFetch({
      ...CHAT_DEFAULTS,
      'GET /api/models': () => models(true),
      'GET /api/chat/conversations': () => jsonResponse(200, [LOCAL_CONV]),
      'GET /api/chat/conversations/c1/messages': () => jsonResponse(200, [message(1, 'user', 'Tóm tắt'), failed]),
    });
    vi.stubGlobal('fetch', fetchApi.fn);
    const ws = await connected();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /^Kế hoạch backup/ }));
    const ask = await screen.findByRole('alertdialog');
    await user.click(within(ask).getByRole('button', { name: 'Không' }));
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument();
    expect(ws.sent.some((frame) => (frame as { type: string }).type === 'send')).toBe(false);
    expect(fetchApi.fn.mock.calls.some(([, init]) => init?.method === 'PATCH')).toBe(false);
  });

  it('offers the way back once the local Model answers again', async () => {
    const left = { ...CONV, provider: 'anthropic', left_local: 'ollama' };
    fetchApi = routedFetch({
      ...CHAT_DEFAULTS,
      'GET /api/models': () => models(false),
      'GET /api/chat/conversations': () => jsonResponse(200, [left]),
      'GET /api/chat/conversations/c1/messages': () =>
        jsonResponse(200, [message(1, 'user', 'Xin chào'), message(2, 'assistant', 'Chào bạn')]),
    });
    fetchApi.queue('PATCH /api/chat/conversations/c1', jsonResponse(200, { ...CONV, provider: 'ollama', left_local: null }));
    fetchApi.queue('GET /api/chat/conversations', jsonResponse(200, [left]));
    fetchApi.queue('GET /api/chat/conversations', jsonResponse(200, [{ ...CONV, provider: 'ollama', left_local: null }]));
    vi.stubGlobal('fetch', fetchApi.fn);
    await connected();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /^Kế hoạch backup/ }));
    expect(await screen.findByText('Ollama đã kết nối lại.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Chuyển về Ollama' }));
    const patch = fetchApi.fn.mock.calls.find(([, init]) => init?.method === 'PATCH');
    expect(JSON.parse(String(patch?.[1]?.body))).toEqual({ provider: 'ollama' });
    await waitFor(() => expect(screen.queryByText('Ollama đã kết nối lại.')).not.toBeInTheDocument());
  });

  it('says nothing while the local Model is still down, and "Để sau" hides the offer', async () => {
    const left = { ...CONV, provider: 'anthropic', left_local: 'ollama' };
    let down = true;
    fetchApi = routedFetch({
      ...CHAT_DEFAULTS,
      'GET /api/models': () => models(down),
      'GET /api/chat/conversations': () => jsonResponse(200, [left]),
      'GET /api/chat/conversations/c1/messages': () =>
        jsonResponse(200, [message(1, 'user', 'Xin chào'), message(2, 'assistant', 'Chào bạn')]),
    });
    vi.stubGlobal('fetch', fetchApi.fn);
    await connected();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /^Kế hoạch backup/ }));
    expect(await screen.findByText('Chào bạn')).toBeInTheDocument();
    expect(screen.queryByText('Ollama đã kết nối lại.')).not.toBeInTheDocument();

    // Back on the server: a new chat opened and the cards looked at again.
    down = false;
    await user.click(screen.getByRole('button', { name: /Cuộc trò chuyện mới/ }));
    await user.click(await screen.findByRole('button', { name: /^Kế hoạch backup/ }));
    expect(await screen.findByText('Ollama đã kết nối lại.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Để sau' }));
    expect(screen.queryByText('Ollama đã kết nối lại.')).not.toBeInTheDocument();
  });
});

describe('ChatPage pictures (v0.0.3 Đợt 5, 5D)', () => {
  const PIC = { id: 'a'.repeat(16), name: 'so-do.png', kind: 'image', size: 2000, mime: 'image/png', width: 800, height: 600 };

  beforeEach(() => {
    vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: vi.fn(() => 'blob:anh'), revokeObjectURL: vi.fn() }));
  });

  it('shows a picked picture, sends it and shows it in the question', async () => {
    fetchApi.queue('POST /api/chat/attachments', jsonResponse(201, PIC));
    const ws = await connected();
    const user = userEvent.setup();
    await user.upload(screen.getByTestId('attach-input'), new File(['png'], 'so-do.png', { type: 'image/png' }));
    const list = within(await screen.findByRole('list', { name: 'Tệp gửi kèm câu hỏi' }));
    expect(await list.findByText('Ảnh đã sẵn sàng')).toBeInTheDocument();
    expect(list.getByRole('presentation')).toHaveAttribute('src', 'blob:anh');
    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Sơ đồ này có gì sai?{Enter}');
    expect(ws.sent.at(-1)).toMatchObject({ type: 'send', attachments: [PIC.id] });
    const sent = within(screen.getByRole('list', { name: 'Ảnh gửi kèm' }));
    expect(sent.getByRole('img', { name: 'so-do.png' })).toHaveAttribute('src', 'blob:anh');
    // pictures are not listed again as files
    expect(screen.queryByRole('list', { name: 'Tệp đã gửi kèm' })).toBeNull();
  });

  it('takes at most four pictures in one question', async () => {
    for (let i = 0; i < 4; i += 1) fetchApi.queue('POST /api/chat/attachments', jsonResponse(201, { ...PIC, id: `${i}`.repeat(16) }));
    await connected();
    const user = userEvent.setup();
    const many = Array.from({ length: 5 }, (_, i) => new File(['png'], `anh-${i}.png`, { type: 'image/png' }));
    await user.upload(screen.getByTestId('attach-input'), many);
    expect(await screen.findByText('Mỗi câu hỏi gửi kèm tối đa 4 ảnh.')).toBeInTheDocument();
    const list = within(screen.getByRole('list', { name: 'Tệp gửi kèm câu hỏi' }));
    expect(list.getAllByRole('listitem')).toHaveLength(4);
  });

  it('attaches a picture pasted into the box', async () => {
    fetchApi.queue('POST /api/chat/attachments', jsonResponse(201, { ...PIC, name: 'anh-dan.png' }));
    await connected();
    const shot = new File(['png'], 'image', { type: 'image/png' });
    fireEvent.paste(screen.getByLabelText(/Nhắn cho Eve/), { clipboardData: { files: [shot] } });
    expect(await screen.findByText('Ảnh đã sẵn sàng')).toBeInTheDocument();
    const upload = fetchApi.fn.mock.calls.find(([url]) => String(url).includes('/api/chat/attachments'));
    expect(String(upload?.[0])).toMatch(/name=anh-dan-\d+-1\.png/);
  });

  it('shows stored pictures from the chat', async () => {
    fetchApi.queue(
      'GET /api/chat/conversations/c1/messages',
      jsonResponse(200, [
        { ...message(1, 'user', 'Vẽ logo'), meta: { attachments: [{ ...PIC, path: 'attachments/2026-12/x.png' }] } },
        { ...message(2, 'assistant', 'Đã tạo ảnh.'), meta: { images: [{ ...PIC, id: 'eve-img-1', name: 'logo.png' }] } },
      ]),
    );
    await connected();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /^Kế hoạch backup/ }));
    const sent = within(await screen.findByRole('list', { name: 'Ảnh gửi kèm' }));
    expect(sent.getByRole('img', { name: 'so-do.png' })).toHaveAttribute(
      'src',
      `/api/chat/conversations/c1/images/${PIC.id}`,
    );
    const drawn = within(screen.getByRole('list', { name: 'Ảnh Eve đã tạo' }));
    expect(drawn.getByRole('link', { name: 'logo.png' })).toHaveAttribute('href', '/api/chat/conversations/c1/images/eve-img-1');
    // A picture cleaned from the Brain (older than 30 days, bảng 5D D1) says so.
    fireEvent.error(sent.getByRole('img', { name: 'so-do.png' }));
    expect(await screen.findByText('Ảnh cũ đã được dọn khỏi bộ não')).toBeInTheDocument();
  });

  it('draws a picture from the "+" menu and opens the chat it went to', async () => {
    fetchApi.queue(
      'GET /api/images/settings',
      jsonResponse(200, { settings: { daily_max: 30, quality: 'medium' }, used_today: 2, available: true }),
    );
    fetchApi.queue(
      'POST /api/images/generate',
      jsonResponse(201, { conversation_id: 'c9', image: { ...PIC, id: 'eve-img-2', name: 'meo.png' } }),
    );
    fetchApi.queue('GET /api/chat/conversations/c9', jsonResponse(200, { ...CONV, id: 'c9', title: 'Con mèo' }));
    fetchApi.queue(
      'GET /api/chat/conversations/c9/messages',
      jsonResponse(200, [
        message(1, 'user', 'Con mèo'),
        { ...message(2, 'assistant', 'Đã tạo ảnh.'), meta: { images: [{ ...PIC, id: 'eve-img-2', name: 'meo.png' }] } },
      ]),
    );
    await connected();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Con mèo');
    await user.click(screen.getByRole('button', { name: 'Thêm vào tin nhắn' }));
    await user.click(within(screen.getByRole('menu')).getByRole('menuitem', { name: /Tạo ảnh/ }));
    const dialog = within(screen.getByRole('dialog', { name: 'Tạo ảnh' }));
    expect(dialog.getByLabelText('Mô tả ảnh')).toHaveValue('Con mèo');
    expect(await dialog.findByText('Hôm nay bộ não này đã tạo 2/30 ảnh.')).toBeInTheDocument();
    await user.click(dialog.getByRole('radio', { name: 'Ngang' }));
    await user.click(dialog.getByRole('button', { name: 'Tạo ảnh' }));
    const call = fetchApi.fn.mock.calls.find(([url]) => String(url).endsWith('/api/images/generate'));
    expect(JSON.parse(String(call?.[1]?.body))).toEqual({
      prompt: 'Con mèo',
      aspect: 'landscape',
      quality: 'medium',
      references: [],
    });
    const drawn = within(await screen.findByRole('list', { name: 'Ảnh Eve đã tạo' }));
    expect(drawn.getByRole('img', { name: 'meo.png' })).toHaveAttribute('src', '/api/chat/conversations/c9/images/eve-img-2');
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(screen.getByLabelText(/Nhắn cho Eve/)).toHaveValue('');
  });

  it('says why a picture could not be drawn', async () => {
    fetchApi.queue(
      'GET /api/images/settings',
      jsonResponse(200, { settings: { daily_max: 30, quality: 'low' }, used_today: 0, available: true }),
    );
    fetchApi.queue(
      'POST /api/images/generate',
      jsonResponse(502, {
        error: { code: 'image_generation_failed', message: 'x', details: { reason: 'refused', detail: 'not available on this plan' } },
      }),
    );
    await connected();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: 'Thêm vào tin nhắn' }));
    await user.click(within(screen.getByRole('menu')).getByRole('menuitem', { name: /Tạo ảnh/ }));
    const dialog = within(screen.getByRole('dialog', { name: 'Tạo ảnh' }));
    await user.type(dialog.getByLabelText('Mô tả ảnh'), 'Bầu trời');
    await user.click(dialog.getByRole('button', { name: 'Tạo ảnh' }));
    expect(await dialog.findByRole('alert')).toHaveTextContent('Không tạo được ảnh. Lý do: not available on this plan');
    expect(screen.getByRole('dialog', { name: 'Tạo ảnh' })).toBeInTheDocument();
  });

  it('keeps the chat that was opened last when an older one answers later (DEV4-05)', async () => {
    const other = { ...CONV, id: 'c2', title: 'Tin B' };
    fetchApi.queue('GET /api/chat/conversations', jsonResponse(200, [CONV, other]));
    let late: (r: Response) => void = () => undefined;
    fetchApi.queue('GET /api/chat/conversations/c1/messages', new Promise<Response>((done) => (late = done)));
    fetchApi.queue('GET /api/chat/conversations/c2/messages', jsonResponse(200, [message(9, 'user', 'Câu hỏi của B')]));
    await connected();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /^Kế hoạch backup/ }));
    await user.click(screen.getByRole('button', { name: /^Tin B/ }));
    expect(await screen.findByText('Câu hỏi của B')).toBeInTheDocument();
    await act(async () => {
      late(jsonResponse(200, [message(1, 'user', 'Câu hỏi của A')]));
      await new Promise((done) => setTimeout(done, 20));
    });
    expect(screen.getByText('Câu hỏi của B')).toBeInTheDocument();
    expect(screen.queryByText('Câu hỏi của A')).toBeNull();
  });

  it('lists older chats on request, each once and in its group (QA2-04)', async () => {
    const many = Array.from({ length: 100 }, (_, i) => ({ ...CONV, id: `n${i}`, title: `Mới ${i}` }));
    const offsets: string[] = [];
    fetchApi = routedFetch({
      ...CHAT_DEFAULTS,
      'GET /api/chat/conversations': () => jsonResponse(200, many),
      'GET /api/chat/conversations?archived=true': () => jsonResponse(200, []),
      // One chat moved down while the second page was read, one is unread.
      'GET /api/chat/conversations?offset=100': () => {
        offsets.push('100');
        return jsonResponse(200, [many[99], { ...CONV, id: 'old', title: 'Cũ nhất', unread: true }]);
      },
    });
    vi.stubGlobal('fetch', fetchApi.fn);
    await connected();
    const user = userEvent.setup();
    expect(await screen.findByRole('button', { name: /^Mới 99/ })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Cũ nhất/ })).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Xem cuộc trò chuyện cũ hơn' }));
    const unread = await screen.findByRole('region', { name: 'Chưa đọc' });
    expect(within(unread).getByText('Cũ nhất')).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: /^Mới 99/ })).toHaveLength(1);
    // That was the last page.
    expect(screen.queryByRole('button', { name: 'Xem cuộc trò chuyện cũ hơn' })).toBeNull();
    expect(offsets).toEqual(['100']);
  });

  it('searches the history after a short pause in typing and says when nothing is found (QA2-03)', async () => {
    fetchApi.queue('GET /api/chat/search', jsonResponse(200, []));
    await connected();
    const user = userEvent.setup();
    const calls = () => fetchApi.fn.mock.calls.filter(([url]) => String(url).includes('/chat/search'));
    await user.type(screen.getByLabelText('Tìm trong lịch sử'), 'khong co');
    expect(await screen.findByText('Không tìm thấy.', undefined, { timeout: 2000 })).toBeInTheDocument();
    expect(calls()).toHaveLength(1); // not one for each key
    expect(String(calls()[0]?.[0])).toContain('q=khong%20co');
    await user.clear(screen.getByLabelText('Tìm trong lịch sử'));
    expect(await screen.findByRole('button', { name: /^Kế hoạch backup/ })).toBeInTheDocument();
  });

  it('gives a refused file no place in the limit of one question (QA2-05)', async () => {
    for (let i = 0; i < 3; i += 1) {
      fetchApi.queue('POST /api/chat/attachments', jsonResponse(400, { error: { code: 'invalid_attachment', message: 'x', details: { reason: 'too_large' } } }));
    }
    await connected();
    const user = userEvent.setup();
    const file = (name: string) => new File(['x'], name);
    await user.upload(screen.getByTestId('attach-input'), [file('a.pdf'), file('b.pdf'), file('c.pdf')]);
    expect(await screen.findAllByText('Tệp quá lớn.')).toHaveLength(3);
    const names = ['1.txt', '2.pdf', '3.docx', '4.xlsx'];
    names.forEach((name, i) =>
      fetchApi.queue('POST /api/chat/attachments', jsonResponse(201, { id: `f${i}`, name, chars: 1, truncated: false })),
    );
    await user.upload(screen.getByTestId('attach-input'), names.map(file));
    for (const name of names) expect(await screen.findByText(name)).toBeInTheDocument();
    expect(screen.queryByText('Mỗi câu hỏi gửi kèm tối đa 5 tệp.')).toBeNull();
  });

  it('reads the open chat again when the page is looked at again, not while an answer is written (QA2-07)', async () => {
    const ws = await connected();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /^Kế hoạch backup/ }));
    expect(await screen.findByText('Chào bạn')).toBeInTheDocument();
    fetchApi.queue('GET /api/chat/conversations/c1/messages', jsonResponse(200, [message(1, 'user', 'Xin chào'), message(3, 'user', 'Tin từ tab khác')]));
    act(() => void window.dispatchEvent(new Event('focus')));
    expect(await screen.findByText('Tin từ tab khác')).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Hỏi{Enter}');
    expect(ws.sent.at(-1)).toMatchObject({ type: 'send', text: 'Hỏi' });
    const read = () => fetchApi.fn.mock.calls.filter(([url]) => String(url).includes('/c1/messages')).length;
    const before = read();
    act(() => void window.dispatchEvent(new Event('focus')));
    expect(read()).toBe(before);
    expect(screen.getByText('Hỏi')).toBeInTheDocument();
  });
});

describe('Trò chuyện on a phone (v0.1.29)', () => {
  it('a name typed on its side is still there when the phone is turned twice', async () => {
    const turn = asTurningPhone();
    turn(false);
    fetchApi.queue('GET /api/chat/conversations', jsonResponse(200, [CONV]));
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <PhoneScreen title="Trò chuyện">
          <ChatPage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    const ws = FakeWebSocket.last();
    act(() => ws.open());
    act(() => ws.emit({ type: 'ready', default_provider: 'anthropic' }));
    await user.click(await screen.findByRole('button', { name: 'Thêm thao tác cho "Kế hoạch backup"' }));
    await user.click(screen.getByRole('menuitem', { name: 'Đổi tên' }));
    const field = () => screen.getByRole('textbox', { name: /^Tên mới cho/ });
    await user.clear(field());
    await user.type(field(), 'Sao lưu đêm');
    await user.click(screen.getByRole('button', { name: 'Tạo dự án mới' }));
    await user.type(screen.getByRole('textbox', { name: 'Tên dự án' }), 'Kho');
    turn(true);
    expect(screen.queryByRole('dialog')).toBeNull();
    turn(false);
    expect(field()).toHaveValue('Sao lưu đêm');
    expect(screen.getByRole('textbox', { name: 'Tên dự án' })).toHaveValue('Kho');
  });

  it('makes one project however many times its button is pressed', async () => {
    asPhone();
    render(
      <MemoryRouter>
        <PhoneScreen title="Trò chuyện">
          <ChatPage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    const ws = FakeWebSocket.last();
    act(() => ws.open());
    act(() => ws.emit({ type: 'ready', default_provider: 'anthropic' }));
    const user = userEvent.setup();
    await user.click(within(screen.getByRole('banner')).getByRole('button', { name: /Lịch sử/ }));
    await user.click(await screen.findByRole('button', { name: /^Xem cuộc trò chuyện theo dự án:/ }));
    await user.click(screen.getByRole('button', { name: 'Tạo dự án mới' }));
    let answer: (response: Response) => void = () => {};
    fetchApi.queue('POST /api/projects', new Promise<Response>((done) => (answer = done)));
    await user.type(screen.getByRole('textbox', { name: 'Tên dự án' }), 'Kho');
    const make = screen.getByRole('button', { name: 'Tạo dự án' });
    await user.click(make);
    await user.click(make);
    await user.click(make);
    const posts = () => fetchApi.fn.mock.calls.filter(([url, init]) => init?.method === 'POST' && String(url) === '/api/projects');
    expect(posts()).toHaveLength(1);
    await act(async () => answer(jsonResponse(201, { ...PROJECT, id: 'b'.repeat(32), name: 'Kho', chats: 0 })));
    await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Tên dự án' })).toBeNull());
    expect(posts()).toHaveLength(1);
  });

  it('on a computer, a name the server refuses comes back into its box', async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <ChatPage />
      </MemoryRouter>,
    );
    const ws = FakeWebSocket.last();
    act(() => ws.open());
    act(() => ws.emit({ type: 'ready', default_provider: 'anthropic' }));
    const refused = () => jsonResponse(500, { error: { code: 'x', message: 'Máy chủ bận' } });
    const box = () => screen.findByDisplayValue('Tên mới');
    // In the list.
    await user.click(await screen.findByRole('button', { name: `Thêm thao tác cho "${CONV.title}"` }));
    await user.click(screen.getByRole('menuitem', { name: 'Đổi tên' }));
    fetchApi.queue(`PATCH /api/chat/conversations/${CONV.id}`, refused());
    await user.clear(screen.getByDisplayValue(CONV.title));
    await user.keyboard('Tên mới{Enter}');
    expect(await box()).toBeInTheDocument();
    expect(await screen.findByText(/^Không /)).toBeInTheDocument();
    await user.click(await box());
    await user.keyboard('{Escape}');
    // Over the open chat.
    await user.click(screen.getByRole('button', { name: new RegExp(`^${CONV.title}`) }));
    await user.click(await screen.findByRole('button', { name: 'Đổi tên' }));
    fetchApi.queue(`PATCH /api/chat/conversations/${CONV.id}`, refused());
    await user.clear(screen.getByDisplayValue(CONV.title));
    await user.keyboard('Tên mới{Enter}');
    expect(await box()).toBeInTheDocument();
  });

  it('a chat named on its side: the sheet that asked for its name does not come back', async () => {
    const turn = asTurningPhone();
    fetchApi.queue('GET /api/chat/conversations', jsonResponse(200, [CONV]));
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <PhoneScreen title="Trò chuyện">
          <ChatPage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    const ws = FakeWebSocket.last();
    act(() => ws.open());
    act(() => ws.emit({ type: 'ready', default_provider: 'anthropic' }));
    await user.click(within(screen.getByRole('banner')).getByRole('button', { name: /Lịch sử/ }));
    await user.click(await screen.findByRole('button', { name: 'Thêm thao tác cho "Kế hoạch backup"' }));
    await user.click(screen.getByRole('button', { name: 'Đổi tên' }));
    await user.type(within(screen.getByRole('dialog', { name: 'Đổi tên' })).getByRole('textbox'), 'Tên cũ');
    turn(false);
    await user.click(await screen.findByRole('button', { name: 'Thêm thao tác cho "Kế hoạch backup"' }));
    await user.click(screen.getByRole('menuitem', { name: 'Đổi tên' }));
    await user.keyboard('{Escape}');
    turn(true);
    expect(screen.queryByRole('dialog', { name: 'Đổi tên' })).toBeNull();
  });

  it('keeps the conversations and the side column in sheets of the top bar', async () => {
    asPhone();
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <PhoneScreen title="Trò chuyện">
          <ChatPage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    const ws = FakeWebSocket.last();
    act(() => ws.open());
    act(() => ws.emit({ type: 'ready', default_provider: 'anthropic' }));
    const bar = within(screen.getByRole('banner'));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    await user.click(bar.getByRole('button', { name: /Lịch sử/ }));
    expect(await screen.findByRole('dialog')).toBeInTheDocument();
  });

  it('keeps the new name in its sheet when the server refuses it', async () => {
    asPhone();
    const user = userEvent.setup();
    render(
      <MemoryRouter>
        <PhoneScreen title="Trò chuyện">
          <ChatPage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    const ws = FakeWebSocket.last();
    act(() => ws.open());
    act(() => ws.emit({ type: 'ready', default_provider: 'anthropic' }));
    await user.click(within(screen.getByRole('banner')).getByRole('button', { name: /Lịch sử/ }));
    await user.click(await screen.findByRole('button', { name: `Thêm thao tác cho "${CONV.title}"` }));
    await user.click(await screen.findByRole('button', { name: 'Đổi tên' }));
    const box = await screen.findByDisplayValue(CONV.title);
    await user.type(box, ' 2027');
    fetchApi.queue(`PATCH /api/chat/conversations/${CONV.id}`, jsonResponse(500, { error: { code: 'x', message: 'Máy chủ bận' } }));
    await user.click(screen.getByRole('button', { name: 'Lưu' }));
    await waitFor(() => expect(fetchApi.fn.mock.calls.some(([, init]) => init?.method === 'PATCH')).toBe(true));
    expect(await screen.findByDisplayValue(`${CONV.title} 2027`)).toBeInTheDocument();
    fetchApi.queue(`PATCH /api/chat/conversations/${CONV.id}`, jsonResponse(200, { ...CONV, title: `${CONV.title} 2027` }));
    await user.click(screen.getByRole('button', { name: 'Lưu' }));
    await waitFor(() => expect(screen.queryByDisplayValue(`${CONV.title} 2027`)).toBeNull());
  });
});
