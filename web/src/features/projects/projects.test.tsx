// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asPhone, asTurningPhone, PhoneScreen } from '../../test-phone';
import { answerConfirm, CHAT_DEFAULTS, FakeWebSocket, jsonResponse, routedFetch } from '../../test-utils';
import { TasksPage } from '../tasks/TasksPage';
import { ProjectPage } from './ProjectPage';
import { ProjectsPage } from './ProjectsPage';

const PID = 'a'.repeat(32);
const CID = 'c'.repeat(32);

const PROJECT = {
  id: PID,
  name: 'Mạng văn phòng',
  description: 'FortiGate và VLAN chi nhánh',
  icon: 'network',
  color: 'teal',
  folder: 'mang-van-phong-aaaaaa',
  pinned: true,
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
  chats: 1,
  documents: 2,
  created_at: '2026-11-25T01:00:00Z',
  updated_at: '2026-11-25T02:00:00Z',
};

const DOC = {
  id: 'd'.repeat(32),
  kind: 'file',
  name: 'Bảng giá.docx',
  note_path: null,
  file_type: 'docx',
  size_bytes: 1200,
  summary: 'Bảng giá',
  chars: 100,
  status: 'ready',
  created_at: '2026-12-11T01:00:00Z',
};

const META = {
  icons: ['folder', 'network', 'server'],
  colors: ['blue', 'teal'],
  tool_modes: ['off', 'readonly', 'safe', 'full'],
  source_kinds: ['server', 'gdrive', 'onedrive'],
  source_access: ['read', 'readwrite', 'full'],
  drive_available: false,
  file_types: ['pdf', 'docx', 'xlsx', 'txt', 'md', 'csv'],
  max_file_bytes: 20 * 1024 * 1024,
  trash_days: 30,
};

const CHAT = {
  id: CID,
  title: 'Cấu hình VLAN',
  provider: 'anthropic',
  model: null,
  has_summary: false,
  project_id: PID,
  created_at: '2026-11-25T01:00:00Z',
  updated_at: '2026-11-25T01:00:00Z',
};

let fetchApi: ReturnType<typeof routedFetch>;

function body(call: number): unknown {
  const init = fetchApi.fn.mock.calls[call]?.[1];
  return init?.body ? JSON.parse(String(init.body)) : undefined;
}

function callsTo(method: string, path: string) {
  return fetchApi.fn.mock.calls
    .map((c, i) => ({ url: String(c[0]), init: c[1], i }))
    .filter((c) => (c.init?.method ?? 'GET') === method && c.url.split('?')[0] === path);
}

function firstCall(method: string, path: string) {
  const found = callsTo(method, path)[0];
  if (!found) throw new Error(`no ${method} ${path}`);
  return found;
}

beforeEach(async () => {
  FakeWebSocket.instances = [];
  fetchApi = routedFetch({
    ...CHAT_DEFAULTS,
    'GET /api/projects/meta': () => jsonResponse(200, META),
    'GET /api/projects': () => jsonResponse(200, [PROJECT]),
    [`GET /api/projects/${PID}`]: () => jsonResponse(200, PROJECT),
    [`GET /api/projects/${PID}/instructions`]: () => jsonResponse(200, { body: 'Trả lời ngắn', content_hash: '1'.repeat(64) }),
    [`GET /api/projects/${PID}/documents`]: () => jsonResponse(200, []),
    [`GET /api/projects/${PID}/memories`]: () => jsonResponse(200, []),
    'GET /api/brain/notes': () => jsonResponse(200, []),
    'GET /api/chat/conversations': () => jsonResponse(200, [CHAT]),
    [`GET /api/chat/conversations/${CID}/messages`]: () => jsonResponse(200, []),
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

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/projects" element={<ProjectsPage />} />
        <Route path="/projects/:projectId" element={<ProjectPage />} />
        <Route path="/tasks" element={<TasksPage />} />
      </Routes>
    </MemoryRouter>,
  );
}

describe('ProjectsPage', () => {
  it('lists project cards and creates a project', async () => {
    const user = userEvent.setup();
    fetchApi.queue('POST /api/projects', jsonResponse(201, { ...PROJECT, id: 'b'.repeat(32), name: 'Mới' }));
    renderAt('/projects');
    const card = await screen.findByRole('link', { name: /^Mạng văn phòng/ });
    expect(card).toHaveAttribute('href', `/projects/${PID}`);
    expect(within(card).getByText('1 hội thoại · 2 tài liệu', { exact: false })).toBeInTheDocument();
    expect(within(card).getByLabelText('Đã ghim')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Dự án mới' }));
    const dialog = screen.getByRole('dialog', { name: 'Tạo dự án' });
    await user.type(within(dialog).getByLabelText('Tên dự án'), 'Mới');
    await user.click(within(dialog).getByRole('button', { name: 'Máy chủ' }));
    await user.click(within(dialog).getByRole('button', { name: 'Xanh ngọc' }));
    await user.click(within(dialog).getByRole('button', { name: 'Tạo dự án' }));
    const post = firstCall('POST', '/api/projects');
    expect(JSON.parse(String(post.init?.body))).toEqual({ name: 'Mới', description: '', icon: 'server', color: 'teal' });
    expect((post.init?.headers as Record<string, string>)['X-CSRF-Token']).toBe('tok');
  });

  it('keeps the focus inside "Tạo dự án" and gives it back to the button that opened it (QA7-010)', async () => {
    const user = userEvent.setup();
    renderAt('/projects');
    await screen.findByRole('link', { name: /^Mạng văn phòng/ });
    const opener = screen.getByRole('button', { name: 'Dự án mới' });
    opener.focus();
    await user.keyboard('{Enter}');
    const dialog = screen.getByRole('dialog', { name: 'Tạo dự án' });
    expect(within(dialog).getByLabelText('Tên dự án')).toHaveFocus();
    for (let i = 0; i < 45; i += 1) {
      await user.tab();
      expect(dialog.contains(document.activeElement)).toBe(true);
    }
    await user.tab({ shift: true });
    expect(dialog.contains(document.activeElement)).toBe(true);
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog', { name: 'Tạo dự án' })).toBeNull();
    expect(opener).toHaveFocus();
  });

  it('restores a project from the trash', async () => {
    const user = userEvent.setup();
    renderAt('/projects');
    await screen.findByRole('link', { name: /Mạng văn phòng/ });
    fetchApi.queue(
      'GET /api/projects',
      jsonResponse(200, [{ ...PROJECT, deleted_at: '2026-11-25T03:00:00Z', purge_at: '2026-12-25T03:00:00Z' }]),
    );
    await user.click(screen.getByRole('tab', { name: 'Thùng rác' }));
    expect(await screen.findByText(/Xoá hẳn vào/)).toBeInTheDocument();
    expect(String(fetchApi.fn.mock.calls.at(-1)?.[0])).toContain('view=trash');
    fetchApi.queue(`POST /api/projects/${PID}/restore`, jsonResponse(200, PROJECT));
    await user.click(screen.getByRole('button', { name: 'Khôi phục' }));
    await waitFor(() => expect(callsTo('POST', `/api/projects/${PID}/restore`)).toHaveLength(1));
  });
});

describe('ProjectPage', () => {
  async function openProject(path = `/projects/${PID}`) {
    renderAt(path);
    expect(await screen.findByRole('heading', { name: 'Mạng văn phòng' })).toBeInTheDocument();
    // The chat socket may open a tick after the heading (memory and settings tabs): wait for it.
    const ws = await waitFor(() => FakeWebSocket.last());
    act(() => ws.open());
    act(() => ws.emit({ type: 'ready', default_provider: 'anthropic' }));
    return ws;
  }

  it('starts a chat inside the project and shows sources and the saved memory', async () => {
    const user = userEvent.setup();
    const ws = await openProject();
    expect(await screen.findByRole('button', { name: /Cấu hình VLAN/ })).toBeInTheDocument();
    await user.type(screen.getByLabelText('Hỏi Eve trong dự án này…'), 'VLAN camera là gì?{Enter}');
    expect(ws.sent[1]).toEqual({ type: 'send', text: 'VLAN camera là gì?', project_id: PID });

    act(() => {
      ws.emit({ type: 'start', conversation_id: CID, title: 'VLAN', user_message_id: 1, provider: 'anthropic', model: null });
      ws.emit({ type: 'sources', sources: [{ document_id: 'd1', name: 'so-do-mang.pdf', kind: 'file', parts: [2, 5] }] });
      ws.emit({ type: 'delta', text: 'VLAN 20.' });
      ws.emit({ type: 'memory_saved', status: 'saved', id: 'm1', text: 'VLAN 20 dành cho camera', project_id: PID });
    });
    expect(screen.getByText('VLAN camera là gì?')).toBeInTheDocument();
    expect(screen.getByText(/so-do-mang\.pdf/)).toHaveTextContent('so-do-mang.pdf (đoạn 2, 5)');
    // Đợt 5 (G9): the list is every document given to Eve, not the answer's own source.
    expect(screen.getByText('Tài liệu đã đưa cho Eve tham khảo:')).toBeInTheDocument();
    expect(screen.queryByText(/^Nguồn:/)).not.toBeInTheDocument();
    expect(screen.getByText('Eve đã ghi nhớ: VLAN 20 dành cho camera')).toBeInTheDocument();

    fetchApi.queue(`DELETE /api/projects/${PID}/memories/m1`, jsonResponse(204, null));
    await user.click(screen.getByRole('button', { name: 'Hoàn tác' }));
    expect(await screen.findByText('Đã bỏ ghi nhớ này.')).toBeInTheDocument();
    expect(callsTo('DELETE', `/api/projects/${PID}/memories/m1`)).toHaveLength(1);
  });

  it('continues an open chat without sending the project again', async () => {
    const user = userEvent.setup();
    fetchApi.queue(
      `GET /api/chat/conversations/${CID}/messages`,
      jsonResponse(200, [
        {
          id: 1,
          role: 'assistant',
          content: 'Theo tài liệu…',
          provider: 'anthropic',
          model: 'claude-opus-5-5',
          input_tokens: 1,
          output_tokens: 1,
          tokens_estimated: false,
          status: 'complete',
          meta: { sources: [{ document_id: 'd2', name: 'Ghi chú VLAN', kind: 'note', parts: [] }], memories: [] },
          created_at: '2026-11-25T01:00:00Z',
        },
      ]),
    );
    const ws = await openProject(`/projects/${PID}?c=${CID}`);
    expect(await screen.findByText('Theo tài liệu…')).toBeInTheDocument();
    expect(screen.getByText('Ghi chú VLAN')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Hỏi Eve trong dự án này…'), 'tiếp{Enter}');
    expect(ws.sent[1]).toEqual({ type: 'send', text: 'tiếp', conversation_id: CID });
  });

  it('keeps a Model picked before the first question for the rest of the new chat (v0.1.16 QA)', async () => {
    const user = userEvent.setup();
    const ws = await openProject();
    const NEW = 'b'.repeat(32);
    fetchApi.queue(`GET /api/chat/conversations/${NEW}/messages`, jsonResponse(200, []));
    await user.click(await screen.findByRole('button', { name: /^Model: / }));
    await user.click(within(screen.getByRole('dialog', { name: 'Chọn model' })).getByRole('button', { name: 'sonnet-5-5' }));
    await user.type(screen.getByLabelText('Hỏi Eve trong dự án này…'), 'một{Enter}');
    expect(ws.sent[1]).toMatchObject({ project_id: PID, provider: 'anthropic', model: 'claude-sonnet-5-5' });
    act(() => {
      ws.emit({ type: 'start', conversation_id: NEW, title: 'một', user_message_id: 1, provider: 'anthropic', model: 'claude-sonnet-5-5' });
      ws.emit({ type: 'done', conversation_id: NEW, message_id: 2, status: 'complete', stop_reason: 'end', model: 'claude-sonnet-5-5' } as never);
    });
    await waitFor(() => expect(screen.getByLabelText('Hỏi Eve trong dự án này…')).toBeEnabled());
    await user.type(screen.getByLabelText('Hỏi Eve trong dự án này…'), 'hai{Enter}');
    await waitFor(() => expect(ws.sent.length).toBeGreaterThan(2));
    expect(ws.sent.at(-1)).toMatchObject({ text: 'hai', conversation_id: NEW, provider: 'anthropic', model: 'claude-sonnet-5-5' });
  });

  it('picks a Model and Effort for the open chat only, with the context ring (v0.1.16 #13)', async () => {
    const user = userEvent.setup();
    const ws = await openProject(`/projects/${PID}?c=${CID}`);
    await user.click(await screen.findByRole('button', { name: /^Model: / }));
    await user.click(within(screen.getByRole('dialog', { name: 'Chọn model' })).getByRole('button', { name: 'sonnet-5-5' }));
    expect(screen.getByRole('button', { name: /^Mức suy nghĩ: / })).toBeInTheDocument();
    await user.type(screen.getByLabelText('Hỏi Eve trong dự án này…'), 'tiếp{Enter}');
    expect(ws.sent[1]).toMatchObject({
      type: 'send',
      text: 'tiếp',
      conversation_id: CID,
      provider: 'anthropic',
      model: 'claude-sonnet-5-5',
    });
    expect(document.querySelector('.proj-composer-bar .cx-ring')).toHaveAttribute('role', 'img');
  });

  it('saves instructions with the hash it read', async () => {
    const user = userEvent.setup();
    await openProject();
    const box = await screen.findByDisplayValue('Trả lời ngắn');
    await user.type(box, ', dùng bảng.');
    fetchApi.queue(
      `PUT /api/projects/${PID}/instructions`,
      jsonResponse(200, { body: 'Trả lời ngắn, dùng bảng.', content_hash: '2'.repeat(64) }),
    );
    await user.click(screen.getByRole('button', { name: 'Lưu hướng dẫn' }));
    expect(await screen.findByText('Đã lưu.')).toBeInTheDocument();
    const put = firstCall('PUT', `/api/projects/${PID}/instructions`);
    expect(body(put.i)).toEqual({ body: 'Trả lời ngắn, dùng bảng.', content_hash: '1'.repeat(64) });
  });

  it('adds a Google Docs link and says how to share a private one', async () => {
    const user = userEvent.setup();
    const link = 'https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit';
    await openProject(`/projects/${PID}?tab=documents`);
    fetchApi.queue(
      `POST /api/projects/${PID}/documents/google`,
      jsonResponse(422, { error: { code: 'invalid_document', message: 'x', details: { reason: 'google_private' } } }),
    );
    const box = await screen.findByLabelText('Thêm tài liệu Google Docs hoặc Google Sheets');
    await user.type(box, link);
    await user.click(screen.getAllByRole('button', { name: 'Thêm' })[0] as HTMLElement);
    expect(await screen.findByText(/Bất kỳ ai có đường liên kết/, { selector: '[role=alert]' })).toBeInTheDocument();
    expect(body(firstCall('POST', `/api/projects/${PID}/documents/google`).i)).toEqual({ url: link });
    fetchApi.queue(`POST /api/projects/${PID}/documents/google`, jsonResponse(201, DOC));
    await user.click(screen.getAllByRole('button', { name: 'Thêm' })[0] as HTMLElement);
    await waitFor(() => expect(callsTo('POST', `/api/projects/${PID}/documents/google`)).toHaveLength(2));
    await waitFor(() => expect(box).toHaveValue(''));
  });

  it('uploads a file as the raw body and shows a refusal reason', async () => {
    const user = userEvent.setup();
    await openProject(`/projects/${PID}?tab=documents`);
    expect(await screen.findByText('Chưa có tài liệu nào.')).toBeInTheDocument();
    fetchApi.queue(
      `POST /api/projects/${PID}/documents`,
      jsonResponse(400, { error: { code: 'invalid_document', message: 'file refused', details: { reason: 'macro_not_allowed' } } }),
    );
    const file = new File(['PK'], 'bao-cao.docx', {
      type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    });
    await user.upload(screen.getByLabelText('Tải tệp lên'), file);
    expect(await screen.findByText('bao-cao.docx: Tệp có macro (VBA) nên bị từ chối.')).toBeInTheDocument();
    const post = firstCall('POST', `/api/projects/${PID}/documents`);
    expect(post.url).toContain('name=bao-cao.docx');
    const headers = post.init?.headers as Record<string, string>;
    expect(headers['Content-Type']).toBe('application/octet-stream');
    expect(headers['X-CSRF-Token']).toBe('tok');
    expect(post.init?.body).toBe(file);
  });

  it('adds and deletes project memory', async () => {
    const user = userEvent.setup();
    answerConfirm(true);
    const memory = {
      id: 'm2',
      text: 'Chi nhánh dùng 10.20.0.0/16',
      source: 'owner',
      conversation_id: null,
      created_at: '2026-11-25T01:00:00Z',
      content_hash: '3'.repeat(64),
    };
    await openProject(`/projects/${PID}?tab=memory`);
    fetchApi.queue(`POST /api/projects/${PID}/memories`, jsonResponse(201, memory));
    fetchApi.queue(`GET /api/projects/${PID}/memories`, jsonResponse(200, [memory]));
    await user.type(await screen.findByLabelText('Thêm ghi nhớ'), memory.text);
    await user.click(screen.getByRole('button', { name: 'Thêm ghi nhớ' }));
    expect(await screen.findByText(memory.text)).toBeInTheDocument();
    expect(screen.getByText('Người dùng ghi')).toBeInTheDocument();
    fetchApi.queue(`DELETE /api/projects/${PID}/memories/m2`, jsonResponse(204, null));
    await user.click(screen.getByRole('button', { name: 'Xoá' }));
    await waitFor(() => expect(callsTo('DELETE', `/api/projects/${PID}/memories/m2`)).toHaveLength(1));
  });

  it('has no Drive source or access levels and needs a TOTP code to delete', async () => {
    const user = userEvent.setup();
    await openProject(`/projects/${PID}?tab=settings`);
    expect(await screen.findByRole('checkbox', { name: 'Chỉ dùng ghi nhớ của dự án' })).toBeInTheDocument();
    expect(screen.queryByRole('radio', { name: /Google Drive/ })).toBeNull();
    expect(screen.queryByRole('radio', { name: /OneDrive/ })).toBeNull();
    expect(screen.queryByRole('radio', { name: /Toàn quyền/ })).toBeNull();

    fetchApi.queue(`PATCH /api/projects/${PID}`, jsonResponse(200, { ...PROJECT, memory_only: true }));
    await user.click(screen.getByRole('checkbox', { name: 'Chỉ dùng ghi nhớ của dự án' }));
    const patch = firstCall('PATCH', `/api/projects/${PID}`);
    expect(body(patch.i)).toEqual({ memory_only: true });

    await user.click(screen.getByRole('button', { name: 'Chuyển vào Thùng rác' }));
    const confirm = screen.getByRole('button', { name: 'Xác nhận xoá' });
    expect(confirm).toBeDisabled();
    fetchApi.queue(
      `POST /api/projects/${PID}/trash`,
      jsonResponse(400, { error: { code: 'wrong_code', message: 'the code is not valid' } }),
    );
    await user.type(screen.getByLabelText('Mã xác thực 6 số trong ứng dụng xác thực'), '12a3456');
    expect(confirm).toBeEnabled();
    await user.click(confirm);
    expect(await screen.findByText(/Mã xác thực không đúng/)).toBeInTheDocument();
    const trash = firstCall('POST', `/api/projects/${PID}/trash`);
    expect(body(trash.i)).toEqual({ code: '123456' });
  });
});

describe('global Tasks page', () => {
  it('labels cards with their project and filters by project', async () => {
    const user = userEvent.setup();
    const card = (id: string, title: string, project: string | null) => ({
      id,
      title,
      description: '',
      column: 'todo',
      position: 0,
      priority: 'normal',
      labels: [],
      due_at: null,
      source: 'owner',
      version: 1,
      completed_at: null,
      project_id: project,
      created_at: '2026-11-25T01:00:00Z',
      updated_at: '2026-11-25T01:00:00Z',
    });
    fetchApi.queue(
      'GET /api/kanban',
      jsonResponse(200, { backlog: [], todo: [card('k1', 'Đổi VLAN', PID), card('k2', 'Mua chuột', null)], doing: [], done: [] }),
    );
    fetchApi.queue('GET /api/projects', jsonResponse(200, [PROJECT]));
    fetchApi.queue('GET /api/projects', jsonResponse(200, []));
    renderAt('/tasks');
    expect(await screen.findByText('Đổi VLAN')).toBeInTheDocument();
    const label = await screen.findByRole('link', { name: 'Mạng văn phòng' });
    expect(label).toHaveAttribute('href', `/projects/${PID}`);
    await user.selectOptions(screen.getByLabelText('Dự án'), 'none');
    expect(screen.queryByText('Đổi VLAN')).toBeNull();
    expect(screen.getByText('Mua chuột')).toBeInTheDocument();
  });
});

describe('Dự án on a phone (v0.1.29)', () => {
  it('lists projects as rows with pin and archive in the menu of each', async () => {
    asPhone();
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/projects']}>
        <PhoneScreen title="Dự án">
          <ProjectsPage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    expect(await screen.findByRole('link', { name: /^Mạng văn phòng/ })).toHaveAttribute('href', `/projects/${PID}`);
    await user.click(screen.getByRole('button', { name: 'Thao tác khác: Mạng văn phòng' }));
    fetchApi.queue(`PATCH /api/projects/${PID}`, jsonResponse(200, { ...PROJECT, pinned: false }));
    await user.click(within(screen.getByRole('dialog', { name: 'Mạng văn phòng' })).getByRole('button', { name: 'Bỏ ghim' }));
    await waitFor(() => expect(callsTo('PATCH', `/api/projects/${PID}`)).toHaveLength(1));
  });

  const project = (path: string) =>
    render(
      <MemoryRouter initialEntries={[path]}>
        <PhoneScreen title="Dự án">
          <Routes>
            <Route path="/projects/:projectId" element={<ProjectPage />} />
          </Routes>
        </PhoneScreen>
      </MemoryRouter>,
    );
  /** An answer that waits until the test lets it go. */
  function later(route: string, response: Response) {
    let go: () => void = () => undefined;
    fetchApi.queue(route, new Promise<Response>((resolve) => (go = () => resolve(response))));
    return () => act(async () => go());
  }

  it('answers the first question of a new chat, though it opens as a screen of its own meanwhile', async () => {
    asPhone();
    const user = userEvent.setup();
    project(`/projects/${PID}?tab=chats`);
    const ws = await waitFor(() => FakeWebSocket.last());
    act(() => ws.open());
    act(() => ws.emit({ type: 'ready', default_provider: 'anthropic' }));
    await user.type(await screen.findByRole('textbox', { name: 'Hỏi Eve trong dự án này…' }), 'VLAN nào cho camera?');
    await user.click(screen.getByRole('button', { name: 'Gửi' }));
    act(() => ws.emit({ type: 'start', conversation_id: CID, title: 'VLAN', user_message_id: 1, provider: 'anthropic', model: null }));
    act(() => ws.emit({ type: 'delta', text: 'VLAN 20.' }));
    expect(await screen.findByText('VLAN 20.')).toBeInTheDocument();
    // The same chat on the same line: a second one would have hung up on the answer.
    expect(FakeWebSocket.instances).toHaveLength(1);
    expect(ws.readyState).toBe(FakeWebSocket.OPEN);
  });

  it('frees the box when the connection drops mid-answer and shows what was stored (RQA1-04)', async () => {
    asPhone();
    const user = userEvent.setup();
    project(`/projects/${PID}?tab=chats`);
    const ws = await waitFor(() => FakeWebSocket.last());
    act(() => ws.open());
    act(() => ws.emit({ type: 'ready', default_provider: 'anthropic' }));
    await user.type(await screen.findByRole('textbox', { name: 'Hỏi Eve trong dự án này…' }), 'VLAN nào cho camera?');
    await user.click(screen.getByRole('button', { name: 'Gửi' }));
    act(() => ws.emit({ type: 'start', conversation_id: CID, title: 'VLAN', user_message_id: 1, provider: 'anthropic', model: null }));
    act(() => ws.emit({ type: 'delta', text: 'VLAN' }));
    const row = { provider: null, model: null, input_tokens: 0, output_tokens: 0, tokens_estimated: false, created_at: '2026-11-18T00:00:00Z' };
    fetchApi.queue(
      `GET /api/chat/conversations/${CID}/messages`,
      jsonResponse(200, [
        { ...row, id: 1, role: 'user', content: 'VLAN nào cho camera?', status: 'complete' },
        { ...row, id: 2, role: 'assistant', content: 'VLAN 20 dành', status: 'cancelled' },
      ]),
    );
    act(() => ws.drop(1012));
    await waitFor(() => expect(FakeWebSocket.instances).toHaveLength(2), { timeout: 3000 });
    const again = FakeWebSocket.last();
    act(() => again.open());
    act(() => again.emit({ type: 'ready', default_provider: 'anthropic' }));
    expect(await screen.findByText('VLAN 20 dành')).toBeInTheDocument();
    expect(screen.getByText('Mất kết nối khi Eve đang trả lời nên câu trả lời dừng ở đây.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Gửi' })).toBeInTheDocument();
    expect(again.sent).toHaveLength(1);
  });

  it('keeps the instructions being typed while another part of the project is looked at', async () => {
    asPhone();
    const user = userEvent.setup();
    project(`/projects/${PID}?tab=instructions`);
    const box = await screen.findByDisplayValue('Trả lời ngắn');
    await user.type(box, ' thôi');
    await user.click(screen.getByRole('tab', { name: 'Tài liệu' }));
    expect(screen.queryByDisplayValue('Trả lời ngắn thôi')).toBeNull();
    await user.click(screen.getByRole('tab', { name: 'Hướng dẫn' }));
    expect(await screen.findByDisplayValue('Trả lời ngắn thôi')).toBeInTheDocument();
  });

  it('says that a save failed also when the phone was turned meanwhile, and keeps the form open', async () => {
    const turn = asTurningPhone();
    const user = userEvent.setup();
    project(`/projects/${PID}?tab=documents`);
    const refused = jsonResponse(422, { error: { code: 'invalid_document', message: 'x', details: { reason: 'google_private' } } });
    const answer = later(`POST /api/projects/${PID}/documents/google`, refused);
    await user.click(await screen.findByRole('button', { name: /^Thêm tài liệu/ }));
    await user.click(await screen.findByRole('button', { name: /^Dán liên kết Google/ }));
    await user.type(await screen.findByRole('textbox', { name: /Google/ }), 'https://docs.google.com/document/d/1/edit');
    await user.click(screen.getByRole('button', { name: 'Thêm' }));
    turn(false);
    turn(true);
    await answer();
    expect(await screen.findByText(/Bất kỳ ai có đường liên kết/, { selector: '[role=alert]' })).toBeInTheDocument();
    expect(screen.getByRole('textbox', { name: /Google/ })).toHaveValue('https://docs.google.com/document/d/1/edit');
  });

  it('an answer that comes late leaves the next link and its sheet alone', async () => {
    asPhone();
    const user = userEvent.setup();
    project(`/projects/${PID}?tab=documents`);
    const add = async (link: string) => {
      await user.click(await screen.findByRole('button', { name: /^Thêm tài liệu/ }));
      await user.click(await screen.findByRole('button', { name: /^Dán liên kết Google/ }));
      await user.type(await screen.findByRole('textbox', { name: /Google/ }), link);
    };
    const answer = later(`POST /api/projects/${PID}/documents/google`, jsonResponse(201, {}));
    await add('https://docs.google.com/document/d/1/edit');
    await user.click(screen.getByRole('button', { name: 'Thêm' }));
    answerConfirm(true);
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    await add('https://docs.google.com/document/d/2/edit');
    await answer();
    expect(screen.getByRole('textbox', { name: /Google/ })).toHaveValue('https://docs.google.com/document/d/2/edit');
  });

  it('keeps "Tên, biểu tượng, màu" open with the reason when it was not saved', async () => {
    asPhone();
    const user = userEvent.setup();
    project(`/projects/${PID}?tab=settings`);
    await user.click(await screen.findByRole('button', { name: /^Tên, biểu tượng, màu/ }));
    const name = within(screen.getByRole('dialog')).getByRole('textbox', { name: 'Tên dự án' });
    await user.type(name, ' 2');
    fetchApi.queue(`PATCH /api/projects/${PID}`, jsonResponse(500, { error: { code: 'x', message: 'Máy chủ bận' } }));
    await user.click(screen.getByRole('button', { name: 'Lưu thay đổi' }));
    expect(await within(screen.getByRole('dialog')).findByRole('alert')).toBeInTheDocument();
    fetchApi.queue(`PATCH /api/projects/${PID}`, jsonResponse(200, { ...PROJECT, name: 'Mạng văn phòng 2' }));
    await user.click(screen.getByRole('button', { name: 'Lưu thay đổi' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it('keeps what is typed when the phone is turned, and asks before it is dropped', async () => {
    const turn = asTurningPhone();
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/projects']}>
        <PhoneScreen title="Dự án">
          <ProjectsPage />
        </PhoneScreen>
      </MemoryRouter>,
    );
    await user.click(await screen.findByRole('button', { name: 'Dự án mới' }));
    await user.type(within(screen.getByRole('dialog')).getByRole('textbox', { name: 'Tên dự án' }), 'Kho Hà Nội');
    turn(false);
    expect(within(screen.getByRole('dialog')).getByRole('textbox', { name: 'Tên dự án' })).toHaveValue('Kho Hà Nội');
    turn(true);
    expect(within(screen.getByRole('dialog')).getByRole('textbox', { name: 'Tên dự án' })).toHaveValue('Kho Hà Nội');
    answerConfirm(false);
    await user.keyboard('{Escape}');
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    answerConfirm(true);
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });
});
