// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../i18n';
import { setCsrfToken } from '../api';
import i18n from '../i18n';
import { at, channel, job } from '../overview/fixtures';
import { jsonResponse, routedFetch, SESSION } from '../test-utils';
import { OverviewPage } from './OverviewPage';

let fetchMock: ReturnType<typeof routedFetch>;

function ChatProbe() {
  const location = useLocation();
  return <p>draft:{(location.state as { draft?: string } | null)?.draft}</p>;
}

beforeEach(async () => {
  const now = new Date();
  fetchMock = routedFetch({
    'GET /api/auth/layout': () => jsonResponse(200, { version: 1, overview: null }),
    'PUT /api/auth/layout': (init) => jsonResponse(200, JSON.parse(String(init?.body))),
    'GET /api/jobs': () =>
      jsonResponse(200, [
        job('a', 'Đọc tin bảo mật', { last_run_at: at(0, 1, now) }),
        job('b', 'Tóm tắt email', {
          action: 'prompt',
          next_run_at: at(23, 58, now),
        }),
      ]),
    'GET /api/jobs/meta': () =>
      jsonResponse(200, {
        timezone: 'Asia/Ho_Chi_Minh',
        now: now.toISOString(),
        scheduler_running: true,
      }),
    'GET /api/kanban': () => jsonResponse(200, { backlog: [], todo: [], doing: [], done: [] }),
    'GET /api/inbox/unread-count': () => jsonResponse(200, { count: 3 }),
    'GET /api/learning/proposals': () => jsonResponse(200, []),
    'GET /api/channels': () =>
      jsonResponse(200, [
        channel('telegram', 'Telegram'),
        channel('zalo_bot', 'Zalo Bot', { poll_failures: 5 }),
        channel('messenger', 'Messenger', { enabled: false }),
      ]),
    'GET /api/engines': () =>
      jsonResponse(200, {
        default: 'anthropic',
        engines: [
          {
            id: 'anthropic',
            label: 'Anthropic',
            default_model: 'claude',
            context_window: 1,
            supports_tools: true,
            offline: false,
            configured: false,
            note: null,
          },
        ],
      }),
    'GET /api/brain/notes': () =>
      jsonResponse(200, [
        {
          path: 'notes/vpn.md',
          title: 'SSL VPN FortiGate',
          folder: 'notes',
          tags: [],
          modified_at: now.toISOString(),
        },
      ]),
    'GET /api/health': () => jsonResponse(200, { status: 'ok', version: '0.0.1' }),
  });
  vi.stubGlobal('fetch', fetchMock.fn);
  setCsrfToken('tok');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function renderPage() {
  return render(
    <MemoryRouter initialEntries={['/overview']}>
      <Routes>
        <Route path="/overview" element={<OverviewPage session={SESSION} />} />
        <Route path="/chat" element={<ChatProbe />} />
      </Routes>
    </MemoryRouter>,
  );
}

const card = (name: string) => screen.getByRole('region', { name });

describe('OverviewPage', () => {
  it('shows what needs attention, reminders, chatbots and the system', async () => {
    renderPage();
    const todo = card('Việc cần anh xử lý');
    expect(await within(todo).findByText('Kênh Zalo Bot cần xử lý')).toBeInTheDocument();
    expect(within(todo).getByText('3 thông báo chưa đọc')).toBeInTheDocument();
    const bots = card('Kết nối chatbot');
    expect(within(bots).getByText('1 cần xử lý')).toBeInTheDocument();
    expect(bots).toHaveClass('alarm');
    expect(within(bots).getByText('Không lấy được tin, 5 lần lỗi liên tiếp')).toBeInTheDocument();
    expect(within(card('Việc cần anh xử lý')).getByText('Không lấy được tin, 5 lần lỗi liên tiếp')).toBeInTheDocument();
    expect(within(card('Nhắc hẹn hôm nay')).getByText('Đọc tin bảo mật')).toBeInTheDocument();
    const system = card('Tình trạng hệ thống');
    expect(await within(system).findByText('Eve One 0.0.1')).toBeInTheDocument();
    expect(within(system).getByText(/Chưa có khoá/)).toBeInTheDocument();
    expect(
      within(card('Ghi chú gần đây')).getByRole('link', {
        name: /^SSL VPN FortiGate/,
      }),
    ).toHaveAttribute('href', '/brain?note=notes%2Fvpn.md');
    expect(screen.getByRole('link', { name: /1 việc nền đang bật/ })).toBeInTheDocument();
  });

  it('refreshes in the background without counting as activity', async () => {
    renderPage();
    await screen.findByText('Eve One 0.0.1');
    const unread = fetchMock.fn.mock.calls.find(([url]) => url === '/api/inbox/unread-count');
    expect(new Headers(unread?.[1]?.headers).get('X-Eve-Background')).toBe('1');
  });

  it('hands a quick question to the chat as a draft', async () => {
    const user = userEvent.setup();
    renderPage();
    await user.type(screen.getByLabelText('Hỏi nhanh Eve'), 'Kiểm tra FortiGate{Enter}');
    expect(await screen.findByText('draft:Kiểm tra FortiGate')).toBeInTheDocument();
  });

  it('reorders, resizes and hides cards and saves the layout on the server', async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText('Eve One 0.0.1');
    await user.click(screen.getByRole('button', { name: 'Tuỳ chỉnh bố cục' }));
    await user.click(screen.getByRole('button', { name: 'Đưa thẻ Việc cần anh xử lý ra sau' }));
    // The resize handle works from the keyboard: right widens by a column, down adds 20 px.
    const handle = screen.getByRole('button', {
      name: 'Đổi cỡ thẻ Kết nối chatbot (đang 4/12)',
    });
    handle.focus();
    await user.keyboard('{ArrowRight}{ArrowDown}');
    // Switch a card off from the "shown on the page" list.
    await user.click(screen.getByRole('checkbox', { name: 'Ghi chú gần đây' }));
    expect(screen.queryByRole('region', { name: 'Ghi chú gần đây' })).not.toBeInTheDocument();
    await waitFor(
      () =>
        expect(
          fetchMock.fn.mock.calls.some(([url, init]) => url === '/api/auth/layout' && init?.method === 'PUT'),
        ).toBe(true),
      { timeout: 2000 },
    );
    const put = fetchMock.fn.mock.calls
      .filter(([url, init]) => url === '/api/auth/layout' && init?.method === 'PUT')
      .at(-1);
    const body = JSON.parse(String(put?.[1]?.body)) as {
      overview: {
        id: string;
        span: number;
        hidden: boolean;
        height?: number;
      }[];
    };
    expect(body.overview.map((c) => c.id)).toEqual(['reminders', 'todo', 'bots', 'system', 'notes']);
    const bots = body.overview.find((c) => c.id === 'bots');
    expect(bots?.span).toBe(5);
    // jsdom has no layout, so the card measured 0 px: the first step lands on the lowest mark.
    expect(bots?.height).toBe(140);
    expect(body.overview.find((c) => c.id === 'notes')?.hidden).toBe(true);
    expect(body.overview.find((c) => c.id === 'todo')).not.toHaveProperty('height');
    await user.click(screen.getByRole('checkbox', { name: 'Ghi chú gần đây' }));
    expect(screen.getByRole('region', { name: 'Ghi chú gần đây' })).toBeInTheDocument();
    // A card with a set height can go back to its content's height.
    await user.click(
      screen.getByRole('button', {
        name: 'Cho thẻ Kết nối chatbot cao theo nội dung',
      }),
    );
    expect(card('Kết nối chatbot').style.height).toBe('');
  });

  it('switches the greeting and the question box off and keeps that on the server', async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText('Eve One 0.0.1');
    expect(screen.getByLabelText('Hỏi nhanh Eve')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Tuỳ chỉnh bố cục' }));
    await user.click(screen.getByRole('checkbox', { name: 'Ô hỏi nhanh' }));
    await user.click(screen.getByRole('checkbox', { name: 'Lời chào' }));
    expect(screen.queryByLabelText('Hỏi nhanh Eve')).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /Chào buổi/ })).not.toBeInTheDocument();
    await waitFor(
      () => {
        const put = fetchMock.fn.mock.calls
          .filter(([url, init]) => url === '/api/auth/layout' && init?.method === 'PUT')
          .at(-1);
        expect(JSON.parse(String(put?.[1]?.body)).overview_parts).toEqual({
          greeting: false,
          ask: false,
        });
      },
      { timeout: 2000 },
    );
  });

  it('shows the saved choices: parts switched off and a card height', async () => {
    fetchMock.queue(
      'GET /api/auth/layout',
      jsonResponse(200, {
        version: 1,
        overview: [{ id: 'todo', span: 6, hidden: false, height: 300 }],
        overview_parts: { greeting: true, ask: false },
      }),
    );
    renderPage();
    await waitFor(() => expect(card('Việc cần anh xử lý').style.height).toBe('300px'));
    expect(screen.queryByLabelText('Hỏi nhanh Eve')).not.toBeInTheDocument();
  });

  it('lists switched-off channels as one line of chips', async () => {
    renderPage();
    const bots = card('Kết nối chatbot');
    await within(bots).findByText('1 cần xử lý');
    // Working channels keep a row; Messenger is off, so it is only a chip under "Đang tắt".
    expect(within(bots).getByText('Đang tắt')).toBeInTheDocument();
    const chips = within(bots)
      .getAllByRole('listitem')
      .filter((li) => li.classList.contains('ov-chip'));
    expect(chips.map((li) => li.textContent)).toEqual(['Messenger']);
  });

  it('shows only a summary and chips when no channel is on', async () => {
    fetchMock.queue(
      'GET /api/channels',
      jsonResponse(200, [
        channel('telegram', 'Telegram', { enabled: false }),
        channel('zalo_bot', 'Zalo Bot', { enabled: false }),
      ]),
    );
    renderPage();
    const bots = card('Kết nối chatbot');
    expect(await within(bots).findByText('Chưa bật kênh nào')).toBeInTheDocument();
    expect(within(bots).queryByText('Đang tắt')).not.toBeInTheDocument();
    expect(within(bots).getByText('Telegram').closest('li')).toHaveClass('ov-chip');
    expect(bots).not.toHaveClass('alarm');
  });

  it('fits the cards to the window on a computer screen', async () => {
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: true, media: query }) as MediaQueryList);
    const { container } = renderPage();
    await screen.findByText('Eve One 0.0.1');
    const grid = container.querySelector('.ov-grid');
    expect(grid).toHaveClass('fit');
    expect((grid as HTMLElement).style.height).toBe(`${window.innerHeight - 20}px`);
  });

  it('lets the page scroll as usual on a phone', async () => {
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: false, media: query }) as MediaQueryList);
    const { container } = renderPage();
    await screen.findByText('Eve One 0.0.1');
    const grid = container.querySelector('.ov-grid');
    expect(grid).not.toHaveClass('fit');
    expect((grid as HTMLElement).style.height).toBe('');
  });

  it('keeps the other cards when one source fails', async () => {
    fetchMock.queue('GET /api/channels', jsonResponse(500, { error: { code: 'internal', message: 'x' } }));
    renderPage();
    expect(await within(card('Kết nối chatbot')).findByText('Chưa tải được.')).toBeInTheDocument();
    expect(await screen.findByText('Eve One 0.0.1')).toBeInTheDocument();
  });
});
