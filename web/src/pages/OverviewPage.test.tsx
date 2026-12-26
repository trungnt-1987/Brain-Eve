// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../i18n';
import { setCsrfToken } from '../api';
import i18n from '../i18n';
import { at, channel, job } from '../overview/fixtures';
import { asPhone, PhoneScreen } from '../test-phone';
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
    'GET /api/learning/proposals': () => jsonResponse(200, []),
    'GET /api/channels': () =>
      jsonResponse(200, [
        channel('telegram', 'Telegram'),
        channel('zalo_bot', 'Zalo Bot', { poll_failures: 5 }),
        channel('messenger', 'Messenger', { enabled: false }),
      ]),
    'GET /api/models': () =>
      jsonResponse(200, {
        default: 'anthropic',
        providers: [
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
  vi.restoreAllMocks();
});

function renderPage() {
  return render(
    <MemoryRouter initialEntries={['/overview']}>
      <Routes>
        <Route path="/overview" element={<OverviewPage session={SESSION} unread={3} />} />
        <Route path="/chat" element={<ChatProbe />} />
      </Routes>
    </MemoryRouter>,
  );
}

const card = (name: string) => screen.getByRole('region', { name });

describe('OverviewPage', () => {
  it('greets with the display name when one is set, else with the sign-in name', async () => {
    // Known bug of v0.1.27: the greeting kept the sign-in name ("Tester") after a display name
    // was saved, while the sidebar showed the display name.
    const first = renderPage();
    expect(await screen.findByRole('heading', { name: /^Chào buổi (sáng|chiều|tối), Trung$/ })).toBeInTheDocument();
    first.unmount();
    render(
      <MemoryRouter initialEntries={['/overview']}>
        <Routes>
          <Route path="/overview" element={<OverviewPage session={{ ...SESSION, display_name: ' Trần Thị Bình 🌸 ' }} />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByRole('heading', { name: /^Chào buổi (sáng|chiều|tối), Trần Thị Bình 🌸$/ })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /Trung/ })).not.toBeInTheDocument();
  });

  it('names the day of the next background run when it is not today (QA1-11)', async () => {
    fetchMock.queue('GET /api/jobs', jsonResponse(200, [job('b', 'Tóm tắt email', { action: 'prompt', next_run_at: '2099-12-30T22:00:00Z' })]));
    renderPage();
    expect(await screen.findByRole('link', { name: /Tóm tắt email lúc 3[01]\/12\/2099 \d\d:00/ })).toBeInTheDocument();
  });

  it('shows what needs attention, reminders, chatbots and the system', async () => {
    renderPage();
    const todo = card('Việc cần xử lý');
    expect(await within(todo).findByText('Kênh Zalo Bot cần xử lý')).toBeInTheDocument();
    expect(within(todo).getByText('3 thông báo chưa đọc')).toBeInTheDocument();
    const bots = card('Kết nối chatbot');
    expect(within(bots).getByText('1 cần xử lý')).toBeInTheDocument();
    expect(bots).toHaveClass('alarm');
    expect(within(bots).getByText('Không lấy được tin, 5 lần lỗi liên tiếp')).toBeInTheDocument();
    expect(within(card('Việc cần xử lý')).getByText('Không lấy được tin, 5 lần lỗi liên tiếp')).toBeInTheDocument();
    expect(within(card('Nhắc hẹn hôm nay')).getByText('Đọc tin bảo mật')).toBeInTheDocument();
    const system = card('Tình trạng hệ thống');
    expect(await within(system).findByText('Eve 0.0.1')).toBeInTheDocument();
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
    await screen.findByText('Eve 0.0.1');
    fetchMock.fn.mockClear();
    const show = (state: string) => {
      Object.defineProperty(document, 'visibilityState', { value: state, configurable: true });
      document.dispatchEvent(new Event('visibilitychange'));
    };
    show('hidden');
    expect(fetchMock.fn).not.toHaveBeenCalled();
    show('visible'); // the tab is looked at again
    const calls = fetchMock.fn.mock.calls;
    expect(calls.map(([url]) => url)).toContain('/api/kanban');
    // The shell counts the unread notices (DEV4-04).
    expect(calls.map(([url]) => url)).not.toContain('/api/inbox/unread-count');
    for (const [, init] of calls) expect(new Headers(init?.headers).get('X-Eve-Background')).toBe('1');
  });

  it('hands a quick question to the chat as a draft', async () => {
    const user = userEvent.setup();
    renderPage();
    await user.type(screen.getByLabelText('Hỏi nhanh Eve'), 'Kiểm tra FortiGate{Enter}');
    expect(await screen.findByText('draft:Kiểm tra FortiGate')).toBeInTheDocument();
  });

  it('reorders, resizes and hides cards and saves the layout on the server', async () => {
    // jsdom draws nothing: give the grid 1200 px and every card 200 px so a drag has sizes.
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
      const width = this.classList.contains('ov-grid') ? 1200 : 300;
      return { left: 0, top: 0, x: 0, y: 0, width, height: 200, right: width, bottom: 200, toJSON: () => ({}) };
    });
    const user = userEvent.setup();
    const { container } = renderPage();
    await screen.findByText('Eve 0.0.1');
    await user.click(screen.getByRole('button', { name: 'Tuỳ chỉnh bố cục' }));
    await user.click(screen.getByRole('button', { name: 'Đưa thẻ Việc cần xử lý ra sau' }));
    // Drag the chatbot card's corner: cells are (1200 - 23 × 12) / 24 = 38.5 px, 50.5 px apart.
    const handle = container.querySelector('[data-card="bots"] .ov-resize') as HTMLElement;
    fireEvent.pointerDown(handle, { button: 0, pointerId: 1, clientX: 300, clientY: 200 });
    fireEvent.pointerMove(handle, { pointerId: 1, clientX: 504, clientY: 400 });
    fireEvent.pointerUp(handle, { pointerId: 1 });
    // Switch a card off from the "Hiển thị" menu.
    await user.click(screen.getByRole('button', { name: 'Hiển thị' }));
    await user.click(screen.getByRole('checkbox', { name: 'Ghi chú gần đây' }));
    expect(screen.queryByRole('region', { name: 'Ghi chú gần đây' })).not.toBeInTheDocument();
    await waitFor(
      () => {
        const put = fetchMock.fn.mock.calls
          .filter(([url, init]) => url === '/api/auth/layout' && init?.method === 'PUT')
          .at(-1);
        const body = JSON.parse(String(put?.[1]?.body)) as {
          version: number;
          overview: { id: string; span: number; hidden: boolean; rows?: number }[];
        };
        expect(body.version).toBe(2);
        expect(body.overview.map((c) => c.id)).toEqual(['reminders', 'todo', 'bots', 'system', 'notes']);
        // Only the dragged card changed: 10 columns, 8 cells; the others keep the 4 cells
        // their 200 px came to when the first drag began.
        expect(body.overview.find((c) => c.id === 'bots')).toMatchObject({ span: 10, rows: 8 });
        expect(body.overview.find((c) => c.id === 'todo')).toMatchObject({ span: 8, rows: 4 });
        expect(body.overview.find((c) => c.id === 'notes')?.hidden).toBe(true);
      },
      { timeout: 2000 },
    );
    await user.click(screen.getByRole('checkbox', { name: 'Ghi chú gần đây' }));
    expect(screen.getByRole('region', { name: 'Ghi chú gần đây' })).toBeInTheDocument();
    // K3: one card back to just the height its content needs, in whole cells.
    await user.click(screen.getByRole('button', { name: 'Cho thẻ Kết nối chatbot cao vừa nội dung' }));
    expect(Number(card('Kết nối chatbot').style.getPropertyValue('--rows'))).toBeGreaterThanOrEqual(3);
    // "Restore default" goes back to cards as tall as their content.
    await user.click(screen.getByRole('button', { name: 'Khôi phục mặc định' }));
    expect(card('Kết nối chatbot').style.getPropertyValue('--rows')).toBe('');
  });

  it('offers no customising on a phone, where the cards stack in one column', async () => {
    vi.stubGlobal('matchMedia', (query: string) => ({
      matches: false,
      media: query,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
    renderPage();
    await screen.findByText('Eve 0.0.1');
    expect(screen.queryByRole('button', { name: 'Tuỳ chỉnh bố cục' })).not.toBeInTheDocument();
  });

  it('switches the greeting and the question box off and keeps that on the server', async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText('Eve 0.0.1');
    expect(screen.getByLabelText('Hỏi nhanh Eve')).toBeInTheDocument();
    // The "Hiển thị" menu works without entering edit mode; Escape closes it.
    await user.click(screen.getByRole('button', { name: 'Hiển thị' }));
    expect(screen.getByRole('button', { name: 'Hiển thị' })).toHaveAttribute('aria-expanded', 'true');
    await user.click(screen.getByRole('checkbox', { name: 'Ô hỏi nhanh' }));
    await user.click(screen.getByRole('checkbox', { name: 'Lời chào' }));
    expect(screen.queryByLabelText('Hỏi nhanh Eve')).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: /Chào buổi/ })).not.toBeInTheDocument();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('checkbox', { name: 'Ô hỏi nhanh' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Hiển thị' })).toHaveFocus();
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
        version: 2,
        overview: [{ id: 'todo', span: 12, hidden: false, rows: 7 }],
        overview_parts: { greeting: true, ask: false },
      }),
    );
    renderPage();
    await waitFor(() => expect(card('Việc cần xử lý').style.getPropertyValue('--rows')).toBe('7'));
    expect(card('Việc cần xử lý').style.getPropertyValue('--span')).toBe('12');
    // The other cards get the default height in cells, so every card sits on the cells.
    expect(card('Nhắc hẹn hôm nay').style.getPropertyValue('--rows')).toBe('6');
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

  it('names every channel in the language of the page (RQA1-03)', async () => {
    const rows = [
      channel('zalo_personal', 'Zalo cá nhân', { poll_failures: 5 }),
      channel('zalo_personal', 'Zalo cá nhân', { enabled: false }),
    ];
    fetchMock.queue('GET /api/channels', jsonResponse(200, rows));
    renderPage();
    expect(await within(card('Kết nối chatbot')).findAllByText(/^Zalo cá nhân/)).toHaveLength(2);
    await act(async () => void (await i18n.changeLanguage('en')));
    expect(within(card('Chatbot connections')).getAllByText(/^Personal Zalo/)).toHaveLength(2);
    expect(screen.queryByText(/Zalo cá nhân/)).toBeNull();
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
    await screen.findByText('Eve 0.0.1');
    const grid = container.querySelector('.ov-grid');
    expect(grid).toHaveClass('fit');
    expect((grid as HTMLElement).style.height).toBe(`${window.innerHeight - 20}px`);
  });

  it('lets the page scroll as usual on a phone', async () => {
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: false, media: query }) as MediaQueryList);
    const { container } = renderPage();
    await screen.findByText('Eve 0.0.1');
    const grid = container.querySelector('.ov-grid');
    expect(grid).not.toHaveClass('fit');
    expect((grid as HTMLElement).style.height).toBe('');
  });

  it('saves no layout while the saved one could not be loaded, and can try again', async () => {
    fetchMock.queue('GET /api/auth/layout', jsonResponse(500, { error: { code: 'internal', message: 'x' } }));
    const user = userEvent.setup();
    renderPage();
    expect(await screen.findByText(/Chưa tải được bố cục đã lưu/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Hiển thị' }));
    await user.click(screen.getByRole('checkbox', { name: 'Ghi chú gần đây' }));
    await new Promise((r) => setTimeout(r, 800));
    expect(fetchMock.fn.mock.calls.some(([url, init]) => url === '/api/auth/layout' && init?.method === 'PUT')).toBe(
      false,
    );
    await user.click(screen.getByRole('button', { name: 'Thử lại' }));
    await waitFor(() => expect(screen.queryByText(/Chưa tải được bố cục đã lưu/)).not.toBeInTheDocument());
  });

  it('keeps the other cards when one source fails', async () => {
    fetchMock.queue('GET /api/channels', jsonResponse(500, { error: { code: 'internal', message: 'x' } }));
    renderPage();
    expect(await within(card('Kết nối chatbot')).findByText('Chưa tải được.')).toBeInTheDocument();
    expect(await screen.findByText('Eve 0.0.1')).toBeInTheDocument();
  });
});

describe('Tổng quan on a phone (v0.1.29)', () => {
  it('has no layout editing; what is shown is chosen in a sheet', async () => {
    asPhone();
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={['/overview']}>
        <PhoneScreen title="Tổng quan">
          <OverviewPage session={SESSION} />
        </PhoneScreen>
      </MemoryRouter>,
    );
    expect(await screen.findByRole('region', { name: 'Việc cần xử lý' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /[Tt]uỳ chỉnh/ })).not.toBeInTheDocument();
    await user.click(within(screen.getByRole('banner')).getByRole('button', { name: 'Thao tác của trang' }));
    await user.click(screen.getByRole('button', { name: 'Chọn mục hiển thị' }));
    await user.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Việc cần xử lý' }));
    expect(screen.queryByRole('region', { name: 'Việc cần xử lý' })).not.toBeInTheDocument();
  });

  it('says good morning until noon (QA1-01)', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      vi.setSystemTime(new Date(2026, 11, 26, 11, 4));
      const first = renderPage();
      expect(await screen.findByRole('heading', { name: 'Chào buổi sáng, Trung' })).toBeInTheDocument();
      first.unmount();
      vi.setSystemTime(new Date(2026, 11, 26, 12, 0));
      renderPage();
      expect(await screen.findByRole('heading', { name: 'Chào buổi chiều, Trung' })).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });
});
