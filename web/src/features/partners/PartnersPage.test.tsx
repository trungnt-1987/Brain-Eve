// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, useLocation } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asPhone, asTurningPhone, PhoneScreen } from '../../test-phone';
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
  { id: 'team:4', source: 'team', bucket: 'done', outcome: 'cancelled', title: 'Việc bỏ', detail: 'Trưởng nhóm đã huỷ.', updated_at: '2026-12-05T08:00:00Z', href: '' },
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

function Where() {
  const { pathname, search } = useLocation();
  return <output data-testid="where">{pathname + search}</output>;
}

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

  const onPhone = (path: string) => {
    asPhone();
    render(
      <MemoryRouter initialEntries={[path]}>
        <PhoneScreen title="Trợ lý">
          <PartnersPage />
          <Where />
        </PhoneScreen>
      </MemoryRouter>,
    );
    return userEvent.setup();
  };

  it('on a phone opens on the whole list, not on a chat (v0.1.31)', async () => {
    const user = onPhone('/partners');
    const list = within(await screen.findByRole('navigation', { name: 'Trợ lý' }));
    expect(await list.findByRole('button', { name: /^Người viết/ })).toBeInTheDocument();
    expect(list.getByRole('tab', { name: 'Trợ lý 1' })).toHaveAttribute('aria-selected', 'true');
    // The search box and the filter are there however short the list is.
    expect(list.getByRole('searchbox', { name: 'Tìm theo tên, vai trò, tag' })).toBeInTheDocument();
    expect(list.getByRole('button', { name: 'Tất cả trợ lý' })).toHaveAttribute('aria-pressed', 'true');
    expect(list.getByRole('button', { name: 'Tạo trợ lý' })).toBeInTheDocument();
    expect(list.getByRole('button', { name: 'Nhập (.zip)' })).toBeInTheDocument();
    // No sheet, no chat, and nobody's messages were marked as read.
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(FakeWebSocket.instances).toHaveLength(0);
    expect(calls('POST', '/api/personas/core/opened')).toHaveLength(0);

    await user.type(list.getByRole('searchbox'), 'nguoi');
    await user.click(list.getByRole('button', { name: /^Người viết/ }));
    expect(screen.getByTestId('where')).toHaveTextContent('/partners?p=agent%3Aviet-bai');
    expect(await screen.findByRole('heading', { level: 2, name: 'Người viết' })).toBeInTheDocument();
    await waitFor(() => expect(calls('POST', '/api/personas/agent%3Aviet-bai/opened')).toHaveLength(1));

    await user.click(screen.getByRole('button', { name: 'Danh sách trợ lý' }));
    expect(screen.getByTestId('where')).toHaveTextContent(/^\/partners$/);
    expect(await screen.findByRole('button', { name: 'Nhập (.zip)' })).toBeInTheDocument();
    // As it was left.
    expect(screen.getByRole('searchbox')).toHaveValue('nguoi');
  });

  it('on a phone creates an assistant from the list and opens its chat', async () => {
    const user = onPhone('/partners');
    await user.click(await screen.findByRole('button', { name: 'Tạo trợ lý' }));
    const box = within(screen.getByRole('dialog', { name: 'Tạo trợ lý' }));
    await user.type(await box.findByLabelText('Tên'), 'Kiểm chứng');
    fetchApi.queue('POST /api/agents', jsonResponse(201, { slug: 'viet-bai', commit: 'abc' }));
    await user.click(box.getByRole('button', { name: 'Tạo trợ lý' }));
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/partners?p=agent%3Aviet-bai'));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('on a phone changes the assistant from the title of its chat (v0.1.29)', async () => {
    const user = onPhone('/partners?p=core');
    await user.click(document.querySelector('.pb-sub-btn') as HTMLElement);
    const list = within(screen.getByRole('dialog'));
    expect(await list.findByRole('button', { name: 'Thao tác khác: Người viết' })).toBeInTheDocument();
    await user.click(list.getByRole('button', { name: /Tạo trợ lý/ }));
    expect(await screen.findByLabelText('Tên')).toBeInTheDocument();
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

  it('drops the filter of a tag that is gone, also for when the tag exists again (v0.1.31)', async () => {
    page();
    const user = userEvent.setup();
    const filter = await screen.findByRole('combobox', { name: 'Tất cả trợ lý' });
    const pin = async () => {
      const before = calls('GET', '/api/agents').length;
      await user.click(await screen.findByRole('button', { name: 'Thao tác với Người viết' }));
      await user.click(screen.getByRole('menuitem', { name: 'Ghim lên đầu' }));
      await waitFor(() => expect(calls('GET', '/api/agents').length).toBeGreaterThan(before));
    };
    fetchApi.fn.mockClear();
    await waitFor(() => expect(within(filter).getAllByRole('option').length).toBeGreaterThan(2));
    await user.selectOptions(filter, 'Marketing');
    fetchApi.queue('GET /api/agents', jsonResponse(200, { agents: [{ ...AGENT, tags: [] }], tags: [], core: CORE }));
    await pin();
    await waitFor(() => expect(filter).toHaveValue(''));
    expect(screen.getByRole('button', { name: 'Thao tác với Người viết' })).toBeInTheDocument();
    await pin();
    await waitFor(() => expect(within(filter).getAllByRole('option').length).toBeGreaterThan(2));
    expect(filter).toHaveValue('');
  });

  it('keeps the filter on a tag that gets a new name, though the list comes later (QA7-01)', async () => {
    page();
    const user = userEvent.setup();
    const filter = await screen.findByRole('combobox', { name: 'Tất cả trợ lý' });
    await waitFor(() => expect(within(filter).getAllByRole('option').length).toBeGreaterThan(2));
    await user.selectOptions(filter, 'Marketing');
    vi.stubGlobal('prompt', () => 'Bài viết');
    let answer: (response: Response) => void = () => undefined;
    fetchApi.queue('POST /api/agents/tags/rename', jsonResponse(200, { changed: 1 }));
    fetchApi.queue('GET /api/agents', new Promise<Response>((done) => (answer = done)));
    await user.click(screen.getByRole('button', { name: 'Đổi tên tag' }));
    await waitFor(() => expect(calls('POST', '/api/agents/tags/rename')).toHaveLength(1));
    await act(async () => {
      await new Promise((done) => setTimeout(done, 30));
      answer(jsonResponse(200, { agents: [{ ...AGENT, tags: ['Bài viết'] }], tags: [{ name: 'Bài viết', count: 1 }], core: CORE }));
    });
    await waitFor(() => expect(filter).toHaveValue('Bài viết'));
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

  it('says why an assistant that is in a team was not deleted, and keeps saying it (QA5-003)', async () => {
    answerConfirm(true);
    fetchApi.queue(
      'DELETE /api/agents/viet-bai',
      jsonResponse(409, {
        error: { code: 'conflict', message: 'this assistant is used by a chatbot or a team', details: { used_by: ['Team Phòng Nội dung'] } },
      }),
    );
    page();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Thao tác với Người viết' }));
    await user.click(screen.getByRole('menuitem', { name: 'Xoá' }));
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('Chưa xoá được trợ lý «Người viết» vì đang được dùng ở: Team Phòng Nội dung.');
    // The list was read again after the refusal: the reason is still there.
    await waitFor(() => expect(calls('GET', '/api/agents').length).toBeGreaterThan(1));
    expect(screen.getByRole('alert')).toHaveTextContent('Team Phòng Nội dung');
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

  it('follows a run that goes on in the background and can stop it (QA5-002)', async () => {
    const run = {
      id: 'a'.repeat(32), slug: 'blog', name: 'Viết blog', number: 4, source: 'chat', status: 'running', input: 'x',
      output: '', error: '', steps: [], seconds: 0, conversation_id: 'w1', started_at: '2026-12-22T10:00:00Z', finished_at: null,
    }; // prettier-ignore
    fetchApi.queue('GET /api/workflows/blog/runs', jsonResponse(200, [run]));
    fetchApi.queue(`POST /api/workflows/runs/${run.id}/stop`, jsonResponse(200, { stopped: true }));
    fetchApi.queue('GET /api/workflows/blog/runs', jsonResponse(200, [{ ...run, status: 'stopped', seconds: 6 }]));
    page('/partners?p=workflow:blog');
    const user = userEvent.setup();
    expect(await screen.findByText('Đang chạy nền, không cần giữ trang mở.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Dừng lần chạy #4' }));
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Dừng lần chạy #4' })).not.toBeInTheDocument());
    expect(screen.getByText(/Đã dừng/)).toBeInTheDocument();
  });

  it('shows the jobs of the assistant with a filter, and the number that wait for the owner', async () => {
    page('/partners?p=agent:viet-bai');
    const user = userEvent.setup();
    const work = await screen.findByRole('tab', { name: /Công việc/ });
    await waitFor(() => expect(within(work).getByLabelText('1 việc cần xử lý')).toBeInTheDocument());
    await user.click(work);
    expect(await screen.findByText('Soạn bảng giá')).toBeInTheDocument();
    expect(screen.getByText('Trả lời trong 5 phút')).toBeInTheDocument();
    // A cancelled job never reads "Đã xong" (QA3-17).
    expect(screen.getByText('Việc bỏ').closest('li')).toHaveTextContent('Đã huỷ');
    expect(screen.getByText('Việc bỏ').closest('li')).not.toHaveTextContent('Đã xong');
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

  it('comes back to "Cài đặt" and the System prompt being typed when a phone is turned twice', async () => {
    const turn = asTurningPhone();
    turn(false);
    page('/partners?p=agent:viet-bai');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('tab', { name: 'Cài đặt' }));
    const prompt = () => screen.findByRole('textbox', { name: /System prompt/ });
    await user.type(await prompt(), ' Trả lời ngắn.');
    const text = (await prompt() as HTMLTextAreaElement).value;
    turn(true);
    turn(false);
    expect(await screen.findByRole('tab', { name: 'Cài đặt' })).toHaveAttribute('aria-selected', 'true');
    expect(await prompt()).toHaveValue(text);
  });

  it('a phone turned twice shows the same tab of the side sheet again', async () => {
    const turn = asTurningPhone();
    render(
      <MemoryRouter initialEntries={['/partners?p=agent:viet-bai']}>
        <PhoneScreen title="Trợ lý">
          <PartnersPage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Lịch sử trò chuyện' }));
    const tab = async () => within(await screen.findByRole('dialog')).findByRole('tab', { name: /^Công việc/ });
    await user.click(await tab());
    turn(false);
    turn(true);
    expect(await tab()).toHaveAttribute('aria-selected', 'true');
  });

  it('on a phone, asks before a pasted link is dropped with the documents panel', async () => {
    asPhone();
    render(
      <MemoryRouter initialEntries={['/partners?p=agent:viet-bai']}>
        <PhoneScreen title="Trợ lý">
          <PartnersPage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Thao tác của trang' }));
    await user.click(await screen.findByRole('button', { name: /^Cài đặt trợ lý/ }));
    await user.click(await screen.findByRole('button', { name: /Mở tài liệu/ }));
    const panel = await screen.findByRole('dialog', { name: /Tài liệu của Người viết/ });
    await user.click(within(panel).getByRole('button', { name: 'Thêm tài liệu' }));
    await user.click(within(panel).getByRole('tab', { name: 'Dán link' }));
    await user.type(within(panel).getByLabelText('Địa chỉ https://'), 'https://eveone.vn');
    const ask = answerConfirm(false, true);
    await user.keyboard('{Escape}');
    await waitFor(() => expect(ask).toHaveBeenCalledTimes(1));
    expect(within(panel).getByLabelText('Địa chỉ https://')).toHaveValue('https://eveone.vn');
    await user.click(within(panel).getByRole('button', { name: 'Đóng' }));
    await waitFor(() => expect(screen.queryByRole('dialog', { name: /Tài liệu của Người viết/ })).toBeNull());
    expect(ask).toHaveBeenCalledTimes(2);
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

describe("an assistant's history by project (#15)", () => {
  const PA = 'a'.repeat(32);
  const PB = 'b'.repeat(32);
  const project = (id: string, name: string, pinned: boolean, icon = 'folder') => ({
    id,
    name,
    description: '',
    icon,
    color: 'blue',
    folder: name,
    pinned,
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
    chats: 0,
    documents: 0,
    created_at: '2026-12-01T00:00:00Z',
    updated_at: '2026-12-01T00:00:00Z',
  });
  const chat = (id: string, title: string, projectId: string | null, unread = false) => ({
    id,
    title,
    provider: null,
    model: null,
    has_summary: false,
    persona: 'agent:viet-bai',
    project_id: projectId,
    unread,
    created_at: '2026-12-05T09:00:00Z',
    updated_at: '2026-12-05T09:00:00Z',
  });
  let projects: ReturnType<typeof project>[];
  let chats: ReturnType<typeof chat>[];
  const OTHER = { ...AGENT, slug: 'tom-tat', name: 'Người tóm tắt', unread: 0 };
  let agents: (typeof AGENT)[];

  beforeEach(() => {
    localStorage.clear();
    projects = [project(PB, 'Sách', false), project(PA, 'Website', true, 'code')];
    agents = [AGENT];
    chats = [chat('c1', 'Trang chủ', PA, true), chat('c2', 'Bảng giá', PA), chat('c3', 'Linh tinh', null)];
    fetchApi = routedFetch({
      ...CHAT_DEFAULTS,
      'GET /api/agents': () => jsonResponse(200, { agents, tags: [], core: CORE }),
      'GET /api/agents/tom-tat': () => jsonResponse(200, { ...DETAIL, ...OTHER }),
      'GET /api/agents/tom-tat/lessons': () => jsonResponse(200, []),
      'GET /api/agents/tom-tat/jobs': () => jsonResponse(200, { jobs: [] }),
      'POST /api/personas/agent:tom-tat/opened': () => new Response(null, { status: 204 }),
      'GET /api/chat/conversations?persona=agent:tom-tat': () => jsonResponse(200, []),
      'GET /api/workflows': () => jsonResponse(200, []),
      'GET /api/agents/viet-bai': () => jsonResponse(200, DETAIL),
      'GET /api/agents/viet-bai/lessons': () => jsonResponse(200, []),
      'GET /api/agents/viet-bai/jobs': () => jsonResponse(200, { jobs: [] }),
      'GET /api/skills': () => jsonResponse(200, []),
      'POST /api/personas/agent:viet-bai/opened': () => new Response(null, { status: 204 }),
      'GET /api/chat/conversations?persona=agent:viet-bai': () => jsonResponse(200, chats),
      'GET /api/projects': () => jsonResponse(200, projects),
      'GET /api/chat/conversations/c1/messages': () => jsonResponse(200, []),
      'GET /api/chat/conversations/c1/work-folder': () => jsonResponse(200, { folder: null }),
    });
    vi.stubGlobal('fetch', fetchApi.fn);
  });

  const filterButton = () => screen.findByRole('button', { name: /^Lọc theo dự án:/ });
  const listed = () => [...document.querySelectorAll('.pt-chat-list .pt-chat-open > span:first-of-type')].map((e) => e.textContent);

  it('on a phone makes one project however many times its button is pressed (v0.1.29)', async () => {
    asPhone();
    render(
      <MemoryRouter initialEntries={['/partners?p=agent:viet-bai']}>
        <PhoneScreen title="Trợ lý">
          <PartnersPage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Thao tác của trang' }));
    await user.click(await screen.findByRole('button', { name: /^Lịch sử/ }));
    await user.click(await filterButton());
    await user.click(await screen.findByRole('button', { name: 'Tạo dự án mới' }));
    let answer: (response: Response) => void = () => {};
    fetchApi.queue('POST /api/projects', new Promise<Response>((done) => (answer = done)));
    await user.type(screen.getByRole('textbox', { name: 'Tên dự án mới' }), 'Kho');
    const make = screen.getByRole('button', { name: 'Tạo' });
    await user.click(make);
    await user.click(make);
    expect(calls('POST', '/api/projects')).toHaveLength(1);
    await act(async () => answer(jsonResponse(201, { ...projects[0], id: 'moi', name: 'Kho' })));
    await waitFor(() => expect(screen.queryByRole('textbox', { name: 'Tên dự án mới' })).toBeNull());
    expect(calls('POST', '/api/projects')).toHaveLength(1);
  });

  it('filters by project with counts, unread dots, pinned first, and remembers it per assistant', async () => {
    page('/partners?p=agent:viet-bai');
    const user = userEvent.setup();
    expect(await screen.findByText('Linh tinh')).toBeInTheDocument();
    // Every chat is listed, each with the project it is in.
    expect(document.querySelectorAll('.pt-chat-tag')).toHaveLength(2);
    await user.click(await filterButton());
    const menu = screen.getByRole('menu', { name: 'Lọc hội thoại theo dự án' });
    const items = within(menu).getAllByRole('menuitemradio');
    expect(items.map((i) => i.querySelector('.pt-pf-name')?.textContent)).toEqual(['Tất cả hội thoại', 'Chưa xếp nhóm', 'Website', 'Sách']);
    expect(within(items[2] as HTMLElement).getByLabelText('2 hội thoại')).toBeInTheDocument();
    expect(within(items[2] as HTMLElement).getByLabelText('Có tin chưa đọc')).toBeInTheDocument();
    expect(within(items[2] as HTMLElement).getByLabelText('Đã ghim')).toBeInTheDocument();
    expect(within(items[3] as HTMLElement).getByLabelText('0 hội thoại')).toBeInTheDocument();
    expect(within(items[3] as HTMLElement).queryByLabelText('Có tin chưa đọc')).toBeNull();
    await user.click(items[2] as HTMLElement);
    expect(screen.queryByRole('menu', { name: 'Lọc hội thoại theo dự án' })).toBeNull();
    expect(await filterButton()).toHaveAccessibleName('Lọc theo dự án: Website');
    expect(screen.queryByText('Linh tinh')).toBeNull();
    expect(screen.getByText('Trang chủ')).toBeInTheDocument();
    expect(document.querySelectorAll('.pt-chat-tag')).toHaveLength(0);
    expect(localStorage.getItem('eve.partners.projectFilter.viet-bai')).toBe(PA);

    await user.click(await filterButton());
    await user.click(within(screen.getByRole('menu')).getByRole('menuitemradio', { name: /Chưa xếp nhóm/ }));
    expect(await screen.findByText('Linh tinh')).toBeInTheDocument();
    expect(screen.queryByText('Trang chủ')).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Bỏ lọc, xem tất cả hội thoại' }));
    expect(await screen.findByText('Trang chủ')).toBeInTheDocument();
    expect(localStorage.getItem('eve.partners.projectFilter.viet-bai')).toBeNull();
  });

  it('closes the menu with Esc and falls back to every chat for a project that is gone', async () => {
    localStorage.setItem('eve.partners.projectFilter.viet-bai', 'c'.repeat(32));
    page('/partners?p=agent:viet-bai');
    const user = userEvent.setup();
    expect(await screen.findByText('Linh tinh')).toBeInTheDocument();
    expect(await filterButton()).toHaveAccessibleName('Lọc theo dự án: Tất cả hội thoại');
    await user.click(await filterButton());
    expect(screen.getByRole('menu', { name: 'Lọc hội thoại theo dự án' })).toBeInTheDocument();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('menu', { name: 'Lọc hội thoại theo dự án' })).toBeNull();
    expect(await filterButton()).toHaveFocus();
  });

  it('creates a project from the menu and selects it; a new chat then joins it', async () => {
    const made = project('d'.repeat(32), 'Hội thảo', false);
    fetchApi.queue('POST /api/projects', jsonResponse(201, made));
    const ws = page('/partners?p=agent:viet-bai');
    const user = userEvent.setup();
    // The button sits beside the filter, outside its menu.
    await user.click(await screen.findByRole('button', { name: 'Tạo dự án mới' }));
    projects = [...projects, made];
    await user.type(screen.getByRole('textbox', { name: 'Tên dự án mới' }), 'Hội thảo{Enter}');
    await waitFor(() => expect(calls('POST', '/api/projects')).toHaveLength(1));
    expect(JSON.parse(String(calls('POST', '/api/projects')[0]?.[1]?.body))).toEqual({ name: 'Hội thảo' });
    await waitFor(async () => expect(await filterButton()).toHaveAccessibleName('Lọc theo dự án: Hội thảo'));
    expect(screen.getByText('Chưa có hội thoại nào ở đây.')).toBeInTheDocument();

    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Lên kế hoạch{Enter}');
    expect(ws.sent.find((f) => (f as { type: string }).type === 'send')).toMatchObject({
      persona: 'agent:viet-bai',
      project_id: made.id,
    });
  });

  it('starts a chat outside projects when every chat is listed', async () => {
    const ws = page('/partners?p=agent:viet-bai');
    const user = userEvent.setup();
    expect(await screen.findByText('Linh tinh')).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Chào{Enter}');
    const sent = ws.sent.find((f) => (f as { type: string }).type === 'send') as { project_id?: string };
    expect(sent.project_id).toBeUndefined();
  });

  it('moves a chat into a project from its "..." menu', async () => {
    fetchApi.queue('PATCH /api/chat/conversations/c3', jsonResponse(200, { ...chats[2], project_id: PB }));
    page('/partners?p=agent:viet-bai');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Thao tác với "Linh tinh"' }));
    await user.click(within(await screen.findByRole('menu')).getByRole('menuitem', { name: /Chuyển vào dự án/ }));
    await user.click(within(await screen.findByRole('menu')).getByRole('menuitemradio', { name: /Sách/ }));
    await waitFor(() => expect(calls('PATCH', '/api/chat/conversations/c3')).toHaveLength(1));
    expect(JSON.parse(String(calls('PATCH', '/api/chat/conversations/c3')[0]?.[1]?.body))).toEqual({ project_id: PB });
  });

  it("pins, renames and deletes a project; the server takes this assistant's chats out with it", async () => {
    fetchApi.queue(`PATCH /api/projects/${PB}`, jsonResponse(200, { ...projects[0], pinned: true }));
    fetchApi.queue(`PATCH /api/projects/${PA}`, jsonResponse(200, { ...projects[1], name: 'Web mới' }));
    fetchApi.queue('PATCH /api/chat/conversations/c2', jsonResponse(200, { ...chats[1], project_id: null }));
    fetchApi.queue(`POST /api/projects/${PA}/trash`, jsonResponse(200, { ...projects[1], deleted_at: '2026-12-18T00:00:00Z' }));
    page('/partners?p=agent:viet-bai');
    const user = userEvent.setup();
    await user.click(await filterButton());
    await user.click(screen.getByRole('menuitem', { name: 'Thao tác với dự án "Sách"' }));
    const sub = screen.getByRole('menu', { name: 'Thao tác với dự án "Sách"' });
    for (const item of ['Ghim', 'Mở Hướng dẫn', 'Mở File', 'Mở Link', 'Đổi icon', 'Đổi tên', 'Xoá'])
      expect(within(sub).getByRole('menuitem', { name: item })).toBeInTheDocument();
    await user.click(within(sub).getByRole('menuitem', { name: 'Ghim' }));
    await waitFor(() => expect(calls('PATCH', `/api/projects/${PB}`)).toHaveLength(1));
    expect(JSON.parse(String(calls('PATCH', `/api/projects/${PB}`)[0]?.[1]?.body))).toEqual({ pinned: true });

    await user.click(screen.getByRole('menuitem', { name: 'Thao tác với dự án "Website"' }));
    await user.click(screen.getByRole('menuitem', { name: 'Đổi tên' }));
    const name = screen.getByRole('textbox', { name: 'Tên mới của dự án "Website"' });
    expect(name).toHaveAttribute('maxLength', '120');
    await user.clear(name);
    await user.type(name, 'Web mới{Enter}');
    await waitFor(() => expect(calls('PATCH', `/api/projects/${PA}`)).toHaveLength(1));
    expect(JSON.parse(String(calls('PATCH', `/api/projects/${PA}`)[0]?.[1]?.body))).toEqual({ name: 'Web mới' });

    await user.click(screen.getByRole('menuitem', { name: 'Thao tác với dự án "Website"' }));
    await user.click(screen.getByRole('menuitem', { name: 'Xoá' }));
    expect(screen.getByText(/2 hội thoại của trợ lý này sẽ được đưa ra ngoài dự án/)).toBeInTheDocument();
    await user.type(screen.getByLabelText('Mã 6 số để xác nhận'), '123456');
    projects = [projects[0] as ReturnType<typeof project>];
    chats = chats.map((c) => ({ ...c, project_id: c.project_id === PA ? null : c.project_id }));
    await user.click(screen.getByRole('button', { name: 'Xoá' }));
    await waitFor(() => expect(calls('POST', `/api/projects/${PA}/trash`)).toHaveLength(1));
    // One request: the server checks the code, then detaches every chat of this assistant (QA W1).
    expect(JSON.parse(String(calls('POST', `/api/projects/${PA}/trash`)[0]?.[1]?.body))).toEqual({
      code: '123456',
      detach_persona: 'agent:viet-bai',
    });
    expect(calls('PATCH', '/api/chat/conversations/c1')).toHaveLength(0);
    expect(calls('DELETE', '/api/chat/conversations/c1')).toHaveLength(0);
  });

  it('a wrong code moves no chat out of the project and keeps the question open', async () => {
    fetchApi.queue(`POST /api/projects/${PA}/trash`, jsonResponse(400, { error: { code: 'wrong_code', message: 'wrong' } }));
    page('/partners?p=agent:viet-bai');
    const user = userEvent.setup();
    await user.click(await filterButton());
    await user.click(screen.getByRole('menuitem', { name: 'Thao tác với dự án "Website"' }));
    await user.click(screen.getByRole('menuitem', { name: 'Xoá' }));
    await user.type(screen.getByLabelText('Mã 6 số để xác nhận'), '000000');
    await user.click(screen.getByRole('button', { name: 'Xoá' }));
    await waitFor(() => expect(calls('POST', `/api/projects/${PA}/trash`)).toHaveLength(1));
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(fetchApi.fn.mock.calls.filter(([, init]) => init?.method === 'PATCH')).toHaveLength(0);
  });

  it('loads the saved filter of the next assistant even when it is the same project (QA re-check)', async () => {
    agents = [AGENT, OTHER];
    localStorage.setItem('eve.partners.projectFilter.viet-bai', PA);
    localStorage.setItem('eve.partners.projectFilter.tom-tat', PA);
    page('/partners?p=agent:viet-bai');
    const user = userEvent.setup();
    await waitFor(() =>
      expect(calls('GET', `/api/chat/conversations?limit=100&persona=agent%3Aviet-bai&project_id=${PA}`).length).toBeGreaterThan(0),
    );
    await user.click(within(await screen.findByRole('navigation', { name: 'Trợ lý' })).getByText('Người tóm tắt'));
    await waitFor(() =>
      expect(calls('GET', `/api/chat/conversations?limit=100&persona=agent%3Atom-tat&project_id=${PA}`).length).toBeGreaterThan(0),
    );
  });

  it('counts each project over every chat from the server and lists a filter from the server', async () => {
    fetchApi.queue(
      'GET /api/chat/persona-projects',
      jsonResponse(200, [
        { project_id: PA, count: 140, unread: 0, archived: 3 },
        { project_id: PB, count: 2, unread: 1, archived: 0 },
        { project_id: null, count: 7, unread: 0, archived: 0 },
      ]),
    );
    page('/partners?p=agent:viet-bai');
    const user = userEvent.setup();
    expect(await screen.findByText('Linh tinh')).toBeInTheDocument();
    await waitFor(() => expect(calls('GET', '/api/chat/persona-projects?persona=agent%3Aviet-bai').length).toBeGreaterThan(0));
    await user.click(await filterButton());
    const items = within(screen.getByRole('menu', { name: 'Lọc hội thoại theo dự án' })).getAllByRole('menuitemradio');
    expect(within(items[0] as HTMLElement).getByLabelText('149 hội thoại')).toBeInTheDocument();
    expect(within(items[0] as HTMLElement).getByLabelText('Có tin chưa đọc')).toBeInTheDocument();
    expect(within(items[1] as HTMLElement).getByLabelText('7 hội thoại')).toBeInTheDocument();
    expect(within(items[2] as HTMLElement).getByLabelText('140 hội thoại')).toBeInTheDocument();
    // The local list says c1 (in Website) is unread; the server's count, over all chats, wins.
    expect(within(items[2] as HTMLElement).queryByLabelText('Có tin chưa đọc')).toBeNull();
    expect(within(items[3] as HTMLElement).getByLabelText('Có tin chưa đọc')).toBeInTheDocument();
    await user.click(items[3] as HTMLElement);
    // Picking a project lists that project's chats from the server, archived ones too.
    await waitFor(() =>
      expect(calls('GET', `/api/chat/conversations?limit=100&persona=agent%3Aviet-bai&project_id=${PB}`).length).toBeGreaterThan(0),
    );
    await waitFor(() =>
      expect(
        calls('GET', `/api/chat/conversations?limit=100&persona=agent%3Aviet-bai&archived=true&project_id=${PB}`).length,
      ).toBeGreaterThan(0),
    );
    await user.click(await filterButton());
    await user.click(within(screen.getByRole('menu')).getByRole('menuitemradio', { name: /Chưa xếp nhóm/ }));
    await waitFor(() =>
      expect(calls('GET', '/api/chat/conversations?limit=100&persona=agent%3Aviet-bai&outside_projects=true').length).toBeGreaterThan(0),
    );
  });

  it("an old chat keeps the tool mode it was started with; a new chat takes the assistant's default", async () => {
    fetchApi.queue('GET /api/agents', jsonResponse(200, { agents: [{ ...AGENT, tool_mode: 'safe' }], tags: [], core: CORE }));
    chats = [{ ...chats[0], tool_mode: 'readonly' } as ReturnType<typeof chat>, chats[1] as ReturnType<typeof chat>, chats[2] as ReturnType<typeof chat>];
    const ws = page('/partners?p=agent:viet-bai');
    const user = userEvent.setup();
    await user.click(await screen.findByText('Trang chủ'));
    await waitFor(() => expect(calls('GET', '/api/chat/conversations/c1/messages').length).toBeGreaterThan(0));
    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Tiếp{Enter}');
    const sends = () => ws.sent.filter((f) => (f as { type: string }).type === 'send') as { tool_mode?: string; conversation_id?: string }[];
    await waitFor(() => expect(sends()).toHaveLength(1));
    expect(sends()[0]).toMatchObject({ conversation_id: 'c1', tool_mode: 'readonly' });
  });

  it("a new chat with the assistant takes its default tool mode", async () => {
    fetchApi.queue('GET /api/agents', jsonResponse(200, { agents: [{ ...AGENT, tool_mode: 'safe' }], tags: [], core: CORE }));
    const ws = page('/partners?p=agent:viet-bai');
    const user = userEvent.setup();
    expect(await screen.findByText('Linh tinh')).toBeInTheDocument();
    await user.type(screen.getByLabelText(/Nhắn cho Eve/), 'Chào{Enter}');
    const sent = ws.sent.find((f) => (f as { type: string }).type === 'send') as { tool_mode?: string; conversation_id?: string };
    expect(sent.conversation_id).toBeUndefined();
    expect(sent.tool_mode).toBe('safe');
  });

  it('a title hit opens the chat and jumps to no message', async () => {
    const hit = {
      message_id: 0,
      conversation_id: 'c1',
      conversation_title: 'Trang chủ',
      role: 'title',
      snippet: [{ text: 'Trang chủ', match: true }],
      created_at: '2026-12-05T09:00:00Z',
      project_id: PA,
    };
    fetchApi.queue('GET /api/chat/search', jsonResponse(200, [hit]));
    page('/partners?p=agent:viet-bai');
    const user = userEvent.setup();
    expect(await screen.findByText('Linh tinh')).toBeInTheDocument();
    await user.type(screen.getByRole('searchbox', { name: 'Tìm trong hội thoại của trợ lý này…' }), 'TRANG CHU');
    const results = await screen.findByRole('list', { name: 'Kết quả tìm' });
    await user.click(within(results).getByRole('button', { name: /Trang chủ/ }));
    await waitFor(() => expect(calls('GET', '/api/chat/conversations/c1/messages').length).toBeGreaterThan(0));
    expect(document.getElementById('msg-0')).toBeNull();
    expect(fetchApi.fn.mock.calls.some(([url]) => /[?&]m=0\b|before_id=0/.test(String(url)))).toBe(false);
  });

  it('moves through the filter menu with the arrow keys, Home and End, and closes it on Tab', async () => {
    page('/partners?p=agent:viet-bai');
    const user = userEvent.setup();
    expect(await screen.findByText('Linh tinh')).toBeInTheDocument();
    await user.click(await filterButton());
    const menu = screen.getByRole('menu', { name: 'Lọc hội thoại theo dự án' });
    const radios = within(menu).getAllByRole('menuitemradio');
    // It opens on the chosen filter.
    expect(radios[0]).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(radios[1]).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(radios[2]).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(screen.getByRole('menuitem', { name: 'Thao tác với dự án "Website"' })).toHaveFocus();
    await user.keyboard('{ArrowUp}');
    expect(radios[2]).toHaveFocus();
    await user.keyboard('{End}');
    expect(screen.getByRole('menuitem', { name: 'Thao tác với dự án "Sách"' })).toHaveFocus();
    await user.keyboard('{ArrowDown}');
    expect(radios[0]).toHaveFocus(); // it wraps
    await user.keyboard('{End}{Home}');
    expect(radios[0]).toHaveFocus();
    await user.keyboard('{Tab}');
    expect(screen.queryByRole('menu', { name: 'Lọc hội thoại theo dự án' })).toBeNull();
  });

  it('searches this assistant\'s chats on the server after a pause, and opens a hit', async () => {
    const hit = {
      message_id: 5,
      conversation_id: 'c1',
      conversation_title: 'Trang chủ',
      role: 'user',
      snippet: [
        { text: 'nói về ', match: false },
        { text: 'phượng', match: true },
      ],
      created_at: '2026-12-05T09:00:00Z',
      project_id: PA,
    };
    fetchApi.queue('GET /api/chat/search', jsonResponse(200, [hit]));
    page('/partners?p=agent:viet-bai');
    const user = userEvent.setup();
    expect(await screen.findByText('Linh tinh')).toBeInTheDocument();
    const box = screen.getByRole('searchbox', { name: 'Tìm trong hội thoại của trợ lý này…' });
    await user.type(box, 'phượng');
    expect(calls('GET', '/api/chat/search?q=ph%C6%B0%E1%BB%A3ng&persona=agent%3Aviet-bai')).toHaveLength(0);
    const results = await screen.findByRole('list', { name: 'Kết quả tìm' });
    const searches = fetchApi.fn.mock.calls.filter(([url]) => String(url).includes('/api/chat/search'));
    expect(searches).toHaveLength(1);
    expect(String(searches[0]?.[0])).toContain('q=ph%C6%B0%E1%BB%A3ng&persona=agent%3Aviet-bai');
    expect(within(results).getByText('phượng').tagName).toBe('MARK');
    expect(screen.queryByText('Linh tinh')).toBeNull();
    await user.click(within(results).getByRole('button', { name: /Trang chủ/ }));
    await waitFor(() => expect(calls('GET', '/api/chat/conversations/c1/messages').length).toBeGreaterThan(0));
    await user.click(screen.getByRole('button', { name: 'Xoá ô tìm' }));
    expect(await screen.findByText('Linh tinh')).toBeInTheDocument();
    expect(listed()).toContain('Bảng giá');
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

  it('names the workflows that use an assistant before deleting it (QA3-04)', async () => {
    const confirm = answerConfirm(false);
    fetchApi.queue('GET /api/agents/viet-bai', jsonResponse(200, { ...AGENT, workflows: ['Bản tin tuần', 'Duyệt bài'] }));
    page('/partners');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Thao tác với Người viết' }));
    await user.click(screen.getByRole('menuitem', { name: 'Xoá' }));
    await waitFor(() =>
      expect(confirm).toHaveBeenCalledWith(expect.objectContaining({ body: expect.stringContaining('"Bản tin tuần", "Duyệt bài"') })),
    );
  });
});
