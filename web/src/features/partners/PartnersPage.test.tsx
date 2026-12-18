// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { answerConfirm, CHAT_DEFAULTS, FakeWebSocket, jsonResponse, routedFetch } from '../../test-utils';
import { agentToolMode, PartnersPage, sortRows } from './PartnersPage';

const CORE = { provider: null, model: null, last_activity: null, unread: 0, muted: false, muted_until: null, mute_forever: false };
const AGENT = {
  slug: 'viet-bai',
  name: 'Người viết',
  role: 'Viết bài blog',
  skills: [],
  tags: ['Marketing'],
  provider: '',
  model: '',
  files: 0,
  links: 0,
  last_activity: '2026-12-05T10:00:00Z',
  unread: 2,
  pinned: false,
  muted: false,
  muted_until: null,
  mute_forever: false,
};
const DETAIL = {
  ...AGENT,
  prompt: 'Viết ngắn gọn.',
  content_hash: 'h1',
  file_list: [{ path: 'notes/bang-gia.md', name: 'Bảng giá', pinned: true, exists: true }],
  link_list: [],
  memory: '',
  memory_path: 'memory/agents/viet-bai/MEMORY.md',
  workflows: [],
};
const LESSON = {
  id: 7,
  text: 'Không dùng markdown khi nhắn Zalo',
  scope: '*',
  where: 'all',
  source: 'owner',
  created_at: '2026-12-05T09:00:00Z',
};
const JOBS = [
  { id: 'team:3', source: 'team', bucket: 'needs_you', title: 'Soạn bảng giá', detail: 'Đang chờ: approval', updated_at: '2026-12-05T09:30:00Z', href: '/teams?team=t1' },
  { id: 'goal:5', source: 'goal', bucket: 'running', title: 'Trả lời trong 5 phút', detail: '', updated_at: '2026-12-05T09:00:00Z', href: '' },
];
const FLOW = {
  slug: 'blog',
  name: 'Viết blog',
  description: 'Nghiên cứu rồi viết',
  group: 'Chung',
  active: true,
  steps: [{ agent: 'viet-bai', agent_name: 'Người viết', task: 'Viết về {{input}}', verify_agent: '', verify_name: '', max_retries: 1 }],
  content_hash: 'w1',
  last_activity: null,
  unread: 0,
  pinned: false,
  missing_agents: [],
};

let fetchApi: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  FakeWebSocket.instances = [];
  fetchApi = routedFetch({
    ...CHAT_DEFAULTS,
    'GET /api/agents': () => jsonResponse(200, { agents: [AGENT], tags: [{ name: 'Marketing', count: 1 }], core: CORE }),
    'GET /api/workflows': () => jsonResponse(200, [FLOW]),
    'GET /api/agents/viet-bai': () => jsonResponse(200, DETAIL),
    'GET /api/agents/viet-bai/lessons': () => jsonResponse(200, [LESSON]),
    'GET /api/agents/viet-bai/jobs': () => jsonResponse(200, { jobs: JOBS }),
    'GET /api/workflows/blog/runs': () => jsonResponse(200, []),
    'GET /api/skills': () => jsonResponse(200, []),
    'POST /api/personas/core/opened': () => new Response(null, { status: 204 }),
    'POST /api/personas/agent:viet-bai/opened': () => new Response(null, { status: 204 }),
    'POST /api/personas/workflow:blog/opened': () => new Response(null, { status: 204 }),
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

function page(path = '/partners') {
  render(
    <MemoryRouter initialEntries={[path]}>
      <PartnersPage />
    </MemoryRouter>,
  );
  const ws = FakeWebSocket.last();
  act(() => ws.open());
  act(() => ws.emit({ type: 'ready', default_provider: 'anthropic' }));
  return ws;
}

const calls = (method: string, path: string) =>
  fetchApi.fn.mock.calls.filter(([url, init]) => String(url).endsWith(path) && (init?.method ?? 'GET') === method);

describe('PartnersPage', () => {
  it('sorts pinned first, then the latest, then the unused by name', () => {
    const rows = [
      { key: 'a', name: 'B', sub: '', last: null, unread: 0, pinned: false, muted: false },
      { key: 'b', name: 'A', sub: '', last: null, unread: 0, pinned: false, muted: false },
      { key: 'c', name: 'C', sub: '', last: '2026-12-05T10:00:00Z', unread: 0, pinned: false, muted: false },
      { key: 'd', name: 'D', sub: '', last: '2026-12-01T10:00:00Z', unread: 0, pinned: true, muted: false },
    ];
    expect(sortRows(rows).map((r) => r.key)).toEqual(['d', 'c', 'b', 'a']);
  });

  it('lists Eve Core and the assistants, and a new chat goes to the one picked', async () => {
    const ws = page();
    const user = userEvent.setup();
    const list = await screen.findByRole('navigation', { name: 'Trợ lý' });
    expect(within(list).getByText('Eve Core')).toBeInTheDocument();
    expect(await within(list).findByText('Người viết')).toBeInTheDocument();
    expect(within(list).getByLabelText('2 tin chưa đọc')).toBeInTheDocument();
    expect(screen.getByText(/Eve Core biết toàn bộ trợ lý/)).toBeInTheDocument();

    await user.click(within(list).getByText('Người viết'));
    expect(await screen.findByText(/Trò chuyện riêng với Người viết/)).toBeInTheDocument();
    // The history tab shows first; the settings and the work are one click away.
    expect(await screen.findByRole('tab', { name: 'Lịch sử', selected: true })).toBeInTheDocument();
    await user.click(screen.getByRole('tab', { name: 'Cài đặt' }));
    expect(await screen.findByDisplayValue('Viết ngắn gọn.')).toBeInTheDocument();
    await user.click(screen.getByRole('tab', { name: /Công việc/ }));
    expect(screen.getByText('Không dùng markdown khi nhắn Zalo')).toBeInTheDocument();
    await user.click(screen.getByRole('tab', { name: 'Lịch sử' }));
    await waitFor(() => expect(calls('GET', '/api/chat/conversations?limit=100&persona=agent%3Aviet-bai').length).toBeGreaterThan(0));

    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Viết thử một đoạn{Enter}');
    expect(ws.sent.find((f) => (f as { type: string }).type === 'send')).toMatchObject({
      text: 'Viết thử một đoạn',
      persona: 'agent:viet-bai',
    });
  });

  it('gives each chat of an assistant the "..." menu of the chat list (v0.1.16 #18)', async () => {
    const chat = {
      id: 'c1',
      title: 'Bài một',
      provider: null,
      model: null,
      has_summary: false,
      persona: 'agent:viet-bai',
      created_at: '2026-12-05T09:00:00Z',
      updated_at: '2026-12-05T09:00:00Z',
    };
    fetchApi.queue('GET /api/chat/conversations', jsonResponse(200, [chat]));
    fetchApi.queue('GET /api/chat/conversations', jsonResponse(200, [chat]));
    fetchApi.queue('PATCH /api/chat/conversations/c1', jsonResponse(200, { ...chat, pinned: true }));
    fetchApi.queue('PATCH /api/chat/conversations/c1', jsonResponse(200, { ...chat, title: 'Bài hai' }));
    page('/partners?p=agent:viet-bai');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Thao tác với "Bài một"' }));
    const menu = await screen.findByRole('menu');
    for (const item of ['Ghim lên đầu', 'Chuyển vào dự án', 'Xuất ra file .md', 'Đánh dấu chưa đọc', 'Lưu trữ', 'Xoá'])
      expect(within(menu).getByRole('menuitem', { name: new RegExp(item) })).toBeInTheDocument();
    expect(within(menu).queryByText(/Chia sẻ/)).toBeNull();
    await user.click(within(menu).getByRole('menuitem', { name: /Ghim lên đầu/ }));
    await waitFor(() => expect(calls('PATCH', '/api/chat/conversations/c1')).toHaveLength(1));
    expect(JSON.parse(String(calls('PATCH', '/api/chat/conversations/c1')[0]?.[1]?.body))).toEqual({ pinned: true });

    await user.click(await screen.findByRole('button', { name: 'Thao tác với "Bài một"' }));
    await user.click(within(await screen.findByRole('menu')).getByRole('menuitem', { name: /Đổi tên/ }));
    const input = screen.getByRole('textbox', { name: 'Tên mới cho "Bài một"' });
    await user.clear(input);
    await user.type(input, 'Bài hai{Enter}');
    await waitFor(() => expect(calls('PATCH', '/api/chat/conversations/c1')).toHaveLength(2));
    expect(JSON.parse(String(calls('PATCH', '/api/chat/conversations/c1')[1]?.[1]?.body))).toEqual({ title: 'Bài hai' });
  });

  it('opens the form on a phone, where the right column is closed', async () => {
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: true, media: query }) as MediaQueryList);
    page();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /Tạo trợ lý/ }));
    expect(document.querySelector('.cx')).toHaveAttribute('data-panel', 'side');
  });

  it('creates an assistant from the form', async () => {
    fetchApi.queue('POST /api/agents', jsonResponse(201, { slug: 'kiem-chung', commit: 'abc' }));
    page();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /Tạo trợ lý/ }));
    await user.click(screen.getAllByRole('button', { name: 'Tạo trợ lý' }).at(-1) as HTMLElement);
    expect(await screen.findByText('Chưa nhập tên trợ lý.')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByLabelText('Tên')).toHaveAttribute('aria-invalid', 'true'));
    await user.type(screen.getByLabelText('Tên'), 'Kiểm chứng');
    await user.type(screen.getByLabelText('Vai trò'), 'Soi lỗi');
    expect(screen.getByLabelText('Vai trò')).toHaveAttribute('placeholder', 'Mô tả ngắn');
    await user.selectOptions(screen.getByLabelText('Quyền dùng công cụ'), 'readonly');
    await user.click(screen.getAllByRole('button', { name: 'Tạo trợ lý' }).at(-1) as HTMLElement);
    await waitFor(() => expect(calls('POST', '/api/agents')).toHaveLength(1));
    const body = JSON.parse(String(calls('POST', '/api/agents')[0]?.[1]?.body)) as { name: string; role: string };
    expect(body).toMatchObject({ name: 'Kiểm chứng', role: 'Soi lỗi', tool_mode: 'readonly' });
  });

  it('revokes a lesson with Hoàn tác', async () => {
    fetchApi.queue('DELETE /api/agents/viet-bai/lessons/7', jsonResponse(200, LESSON));
    fetchApi.queue('POST /api/agents/viet-bai/lessons/7/restore', jsonResponse(200, LESSON));
    page('/partners?p=agent:viet-bai');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('tab', { name: /Công việc/ }));
    await screen.findByText('Không dùng markdown khi nhắn Zalo');
    await user.click(screen.getByRole('button', { name: 'Thu hồi' }));
    expect(await screen.findByText('Đã thu hồi một bài học')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Hoàn tác' }));
    await waitFor(() => expect(calls('POST', '/api/agents/viet-bai/lessons/7/restore')).toHaveLength(1));
  });

  it('asks before deleting an assistant, as in the sample', async () => {
    const confirm = answerConfirm(false);
    page();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Thao tác với Người viết' }));
    await user.click(screen.getByRole('menuitem', { name: 'Xoá' }));
    expect(confirm).toHaveBeenCalledWith(
      expect.objectContaining({ body: expect.stringContaining('Xoá trợ lý "Người viết"?') }),
    );
    expect(calls('DELETE', '/api/agents/viet-bai')).toHaveLength(0);
  });

  it('shows a workflow run step by step', async () => {
    const ws = page('/partners?p=workflow:blog');
    const user = userEvent.setup();
    expect(await screen.findByText(/Gửi một tin để chạy quy trình "Viết blog"/)).toBeInTheDocument();
    expect(screen.getByText(/\{\{input\}\} của bước đầu/)).toBeInTheDocument();
    // A workflow runs on each assistant's own Model: no Model menu in its chat box.
    expect(screen.queryByRole('button', { name: /^Model:/ })).not.toBeInTheDocument();
    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'AI cho SME{Enter}');
    expect(ws.sent.find((f) => (f as { type: string }).type === 'send')).toMatchObject({ persona: 'workflow:blog' });
    act(() => {
      ws.emit({ type: 'start', conversation_id: 'w1', title: 'AI cho SME', user_message_id: 1, provider: null, model: null });
      ws.emit({ type: 'workflow', event: 'start', run_id: 'r1', number: 1, steps: [{ i: 0, agent: 'viet-bai', agent_name: 'Người viết' }] });
      ws.emit({ type: 'workflow', event: 'step', i: 0, status: 'running', agent_name: 'Người viết' });
    });
    const progress = await screen.findByRole('region', { name: 'Tiến độ lần chạy #1' });
    expect(within(progress).getByText('Đang chạy')).toBeInTheDocument();
    act(() => ws.emit({ type: 'workflow', event: 'step', i: 0, status: 'done', verified: null, attempts: 1 }));
    expect(within(progress).getByText('Xong')).toBeInTheDocument();
  });

  it('shows the jobs of the assistant with a filter, and the number that wait for the owner', async () => {
    page('/partners?p=agent:viet-bai');
    const user = userEvent.setup();
    const work = await screen.findByRole('tab', { name: /Công việc/ });
    await waitFor(() => expect(within(work).getByLabelText('1 việc cần xử lý')).toBeInTheDocument());
    await user.click(work);
    expect(await screen.findByText('Soạn bảng giá')).toBeInTheDocument();
    expect(screen.getByText('Trả lời trong 5 phút')).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText('Trạng thái'), 'running');
    expect(screen.queryByText('Soạn bảng giá')).not.toBeInTheDocument();
    expect(screen.getByText('Trả lời trong 5 phút')).toBeInTheDocument();
  });

  it('saves the mascot picked for an assistant and its thinking level', async () => {
    fetchApi.queue('PUT /api/agents/viet-bai', jsonResponse(200, { slug: 'viet-bai', commit: 'c1' }));
    page('/partners?p=agent:viet-bai');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('tab', { name: 'Cài đặt' }));
    await user.click(await screen.findByRole('button', { name: 'Đổi hình đại diện' }));
    await user.click(screen.getByRole('button', { name: 'Robot' }));
    await user.click(screen.getByRole('button', { name: 'Đeo kính' }));
    await user.click(screen.getByRole('button', { name: 'Hồng' }));
    await user.click(screen.getByRole('button', { name: 'Cười' }));
    await user.selectOptions(screen.getByLabelText('Mức suy luận'), 'xhigh');
    await user.click(screen.getByRole('button', { name: 'Lưu thay đổi' }));
    await waitFor(() => expect(calls('PUT', '/api/agents/viet-bai')).toHaveLength(1));
    const body = JSON.parse(String(calls('PUT', '/api/agents/viet-bai')[0]?.[1]?.body)) as { avatar: string; reasoning: string };
    expect(body).toMatchObject({ avatar: 'mascot:1:6:5:1', reasoning: 'xhigh' });
  });

  it('opens the documents of the assistant with four ways to add one', async () => {
    fetchApi.queue('POST /api/agents/viet-bai/links', jsonResponse(200, { slug: 'viet-bai', commit: 'c2' }));
    page('/partners?p=agent:viet-bai');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('tab', { name: 'Cài đặt' }));
    await user.click(await screen.findByRole('button', { name: /Mở tài liệu/ }));
    const panel = await screen.findByRole('dialog', { name: /Tài liệu của Người viết/ });
    expect(within(panel).getByText('Bảng giá')).toBeInTheDocument();
    await user.click(within(panel).getByRole('button', { name: 'Thêm tài liệu' }));
    for (const name of ['Tìm trong brain', 'Tải từ máy lên', 'Dán link', 'Repository GitHub'])
      expect(within(panel).getByRole('tab', { name })).toBeInTheDocument();
    await user.click(within(panel).getByRole('tab', { name: 'Dán link' }));
    await user.type(within(panel).getByLabelText('Địa chỉ https://'), 'https://eveone.vn');
    await user.click(within(panel).getByRole('button', { name: 'Gắn link' }));
    await waitFor(() => expect(calls('POST', '/api/agents/viet-bai/links')).toHaveLength(1));
    expect(JSON.parse(String(calls('POST', '/api/agents/viet-bai/links')[0]?.[1]?.body))).toMatchObject({ url: 'https://eveone.vn' });
  });

  it('says GitHub is not connected instead of listing repositories', async () => {
    fetchApi.queue('GET /api/github', jsonResponse(200, { connected: false, state: 'none', login: null, kind: null, backup_uses_it: false }));
    page('/partners?p=agent:viet-bai');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('tab', { name: 'Cài đặt' }));
    await user.click(await screen.findByRole('button', { name: /Mở tài liệu/ }));
    const panel = await screen.findByRole('dialog');
    await user.click(within(panel).getByRole('button', { name: 'Thêm tài liệu' }));
    await user.click(within(panel).getByRole('tab', { name: 'Repository GitHub' }));
    expect(await within(panel).findByText(/Chưa kết nối GitHub/)).toBeInTheDocument();
  });
});

describe('agentToolMode', () => {
  const row = (slug: string, tool_mode: string) =>
    ({ slug, name: slug, role: '', skills: [], tags: [], provider: '', model: '', files: 0, links: 0, tool_mode }) as never;
  it('gives a chat with an assistant its saved tool use', () => {
    expect(agentToolMode('agent:a', [row('a', 'readonly')])).toBe('readonly');
    expect(agentToolMode('agent:a', [row('a', '')])).toBeUndefined();
    expect(agentToolMode('agent:a', [row('a', 'root')])).toBeUndefined();
    expect(agentToolMode('core', [row('a', 'off')])).toBeUndefined();
  });
});
