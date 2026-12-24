// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Notifications (M9 PR8a, round 11): the bell box, toasts, the Thông báo page and
// Settings › Thông báo.
import { act, render, renderHook, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { setBrain, setCsrfToken } from '../../api';
import type { BrainInfo } from '../../brains/api';
import { BrainsValueProvider } from '../../brains/BrainsContext';
import i18n from '../../i18n';
import { asPhone, PhoneScreen } from '../../test-phone';
import { BRAIN, jsonResponse, routedFetch, withoutBrainPrefix } from '../../test-utils';
import type { InboxItem } from '../tasks/api';
import { UNDO_MS } from '../tasks/UndoToasts';
import { type NotifyPrefs, pagePath, sourcePath } from './api';
import { ago, BellMenu } from './BellMenu';
import { useNoticeToasts, NoticeToasts, TOAST_MS } from './NoticeToasts';
import { NotificationsPage } from './NotificationsPage';
import { NotifySettings } from './NotifySettings';

const NOW = new Date('2026-11-27T10:00:00Z');
const OTHER: BrainInfo = { ...BRAIN, id: 'test0002', label: 'Brain test', is_default: false, position: 1 };

function item(over: Partial<InboxItem>): InboxItem {
  return {
    id: 1,
    kind: 'reminder',
    level: 'info',
    category: 'reminder',
    title: 'Họp 9h',
    body: '',
    source_ref: null,
    untrusted: false,
    read: false,
    archived: false,
    created_at: '2026-11-27T09:00:00Z',
    ...over,
  };
}

const CARD_ITEM = item({ id: 3, title: 'Nhắc việc: Trả phí', source_ref: 'card:c1' });
const JOB_ITEM = item({ id: 2, kind: 'job', category: 'job', title: 'Tóm tắt xong', body: 'x'.repeat(400), source_ref: null, read: true });
const OLD_ITEM = item({ id: 1, kind: 'system', category: 'system', title: 'Sao lưu xong', created_at: '2026-11-20T09:00:00Z', read: true });

const PREFS: NotifyPrefs = {
  version: 1,
  routes: {
    reminder: { bell: true, push: true, channel: true },
    job: { bell: true, push: false, channel: false },
    job_error: { bell: true, push: true, channel: true },
    webhook: { bell: true, push: true, channel: false },
    system: { bell: true, push: true, channel: false },
    learning: { bell: true, push: true, channel: false },
    learning_digest: { bell: true, push: false, channel: false },
    loop: { bell: true, push: false, channel: true },
  },
  read_days: 90,
  archived_days: 30,
  push_daily: 8,
  digest: true,
  turn_done: 'long',
};

const POLICY = {
  groups: [
    { group: 'reminder', mode: 'all', set_by: 'default', default: 'all', dropped: 0 },
    { group: 'job', mode: 'important', set_by: 'eve', default: 'important', dropped: 2 },
  ],
  rules: [{ group: 'job', sig: 'ban tin #', rule: 'mute', set_by: 'eve', label: 'Bản tin 5' }],
  changes: [
    {
      id: 'abcdef123456',
      at: 1764900000,
      kind: 'rule',
      target: 'job|ban tin #',
      from: null,
      to: 'mute',
      set_by: 'eve',
      reason: 'Bạn bấm Không cần báo.',
      label: 'Bản tin 5',
      undone: false,
      text: 'Loại tin "Bản tin 5" không báo nữa.',
    },
  ],
  stats: [{ day: '2026-12-06', loud: 3, quiet: 1, drop: 0, push: 2, held: 0, digest: 0 }],
  push_today: 2,
};

const COUNTS = {
  views: { unread: 1, all: 3, archived: 0, filtered: 1 },
  categories: { reminder: 1, job: 1, job_error: 0, webhook: 0, system: 1, learning: 0, learning_digest: 0, loop: 0 },
};

let api: ReturnType<typeof routedFetch>;

function calls(key: string): { url: string; body: unknown }[] {
  return api.fn.mock.calls
    .filter((c) => `${c[1]?.method ?? 'GET'} ${withoutBrainPrefix(String(c[0])).split('?')[0]}` === key)
    .map((c) => ({
      url: withoutBrainPrefix(String(c[0])),
      body: c[1]?.body ? (JSON.parse(String(c[1].body)) as unknown) : undefined,
    }));
}

function Where() {
  const location = useLocation();
  return <p data-testid="where">{`${location.pathname}${location.search}${location.hash}`}</p>;
}

function inApp(ui: React.ReactNode, path = '/overview', brains: BrainInfo[] = [BRAIN]) {
  setBrain(BRAIN.id);
  return render(
    <BrainsValueProvider value={{ current: BRAIN, brains, maxBrains: 10, reload: () => Promise.resolve() }}>
      <MemoryRouter initialEntries={[path]}>
        {ui}
        <Routes>
          <Route path="*" element={<Where />} />
        </Routes>
      </MemoryRouter>
    </BrainsValueProvider>,
  );
}

beforeEach(async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  vi.setSystemTime(NOW);
  api = routedFetch({
    'GET /api/inbox': () => jsonResponse(200, [CARD_ITEM, JOB_ITEM, OLD_ITEM]),
    'GET /api/inbox/counts': () => jsonResponse(200, COUNTS),
    'PATCH /api/inbox/3': () => jsonResponse(200, { ...CARD_ITEM, read: true }),
    'PATCH /api/inbox/2': () => jsonResponse(200, { ...JOB_ITEM, read: false }),
    'POST /api/inbox/read-all': () => jsonResponse(200, { count: 1 }),
    'DELETE /api/inbox/2': () => new Response(null, { status: 204 }),
    'GET /api/brains/unread': () =>
      jsonResponse(200, [
        { id: BRAIN.id, label: BRAIN.label, unread: 1 },
        { id: OTHER.id, label: OTHER.label, unread: 3 },
      ]),
    'GET /api/auth/notify': () => jsonResponse(200, PREFS),
    'GET /api/notify/policy': () => jsonResponse(200, POLICY),
    'PUT /api/notify/policy/groups/job': () =>
      jsonResponse(200, { ...POLICY, groups: [POLICY.groups[0], { ...POLICY.groups[1], mode: 'urgent', set_by: 'owner' }] }),
    'POST /api/notify/policy/undo': () => jsonResponse(200, { ...POLICY, rules: [] }),
    'POST /api/inbox/3/feedback': () =>
      jsonResponse(200, { item: { ...CARD_ITEM, feedback: 'not_needed' }, changes: POLICY.changes }),
    'PATCH /api/auth/notify': (init) => {
      const change = JSON.parse(String(init?.body)) as Partial<NotifyPrefs>;
      return jsonResponse(200, { ...PREFS, ...change, routes: { ...PREFS.routes, ...(change.routes ?? {}) } });
    },
  });
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  setBrain(null);
  setCsrfToken(null);
});

const setup = () => userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

describe('where a notice leads (T2)', () => {
  it('opens the card, the job, or the notice itself', () => {
    expect(sourcePath({ id: 9, source_ref: 'card:c1' })).toBe('/tasks?card=c1');
    expect(sourcePath({ id: 9, source_ref: 'job:j 1' })).toBe('/tasks?tab=eve&job=j%201');
    expect(sourcePath({ id: 9, source_ref: 'webhook:w1' })).toBe('/notifications?item=9');
    expect(sourcePath({ id: 9, source_ref: 'card:' })).toBe('/notifications?item=9');
    // Links of EVE-100: a chat that can go back to Ollama, a Claude token about to run out.
    expect(sourcePath({ id: 9, source_ref: 'chat:abc123' })).toBe('/chat?c=abc123');
    expect(sourcePath({ id: 9, source_ref: 'models:claude_code' })).toBe('/settings/models');
    expect(sourcePath({ id: 9, source_ref: null })).toBe('/notifications?item=9');
  });

  it('keeps push links inside this site and names their Brain', () => {
    const origin = 'https://eve.local';
    expect(pagePath('https://eve.local/b/test0002/tasks?card=c1', origin, 'main0001')).toEqual({
      brain: 'test0002',
      path: '/tasks?card=c1',
    });
    expect(pagePath('/notifications?item=4', origin, 'main0001')).toEqual({ brain: 'main0001', path: '/notifications?item=4' });
    expect(pagePath('https://evil.example/b/test0002/x', origin, 'main0001')).toBeNull();
    expect(pagePath('javascript:alert(1)', origin, 'main0001')).toBeNull();
    expect(pagePath('//evil.example/x', origin, 'main0001')).toBeNull();
    // A path that some routers read as another site never leaves pagePath.
    expect(pagePath('https://eve.local/b/test0002//evil.example/x', origin, 'main0001')).toBeNull();
    expect(pagePath('https://eve.local//evil.example', origin, 'main0001')).toBeNull();
  });
});

describe('the bell (T1, T7)', () => {
  it('counts every Brain, lists this Brain and opens a card', async () => {
    const user = setup();
    const changed = vi.fn();
    inApp(<BellMenu unread={1} liveVersion={0} onChanged={changed} current={false} />, '/overview', [BRAIN, OTHER]);
    const bell = await screen.findByRole('button', { name: 'Thông báo, 4 chưa đọc' });
    await user.click(bell);
    const box = await screen.findByRole('dialog', { name: 'Thông báo' });
    expect(await within(box).findByText('Nhắc việc: Trả phí')).toBeInTheDocument();
    expect(calls('GET /api/inbox')[0]?.url).toBe('/api/inbox?view=unread&limit=30');
    // The bell lights up while there are unread notices (D2-35).
    expect(bell).toHaveClass('has-unread');
    expect(within(box).getByText('1 tin chưa đọc')).toBeInTheDocument();
    expect(within(box).getAllByText('1 giờ').length).toBeGreaterThan(0);
    // Only a count of the other Brain, never its text.
    expect(within(box).getByRole('button', { name: 'Brain test: 3 tin mới' })).toBeInTheDocument();
    await user.click(within(box).getByRole('button', { name: /^(?!Xoá).*Nhắc việc: Trả phí/ }));
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/tasks?card=c1'));
    expect(screen.queryByRole('dialog', { name: 'Thông báo' })).toBeNull();
    await waitFor(() => expect(calls('PATCH /api/inbox/3')).toEqual([{ url: '/api/inbox/3', body: { read: true } }]));
    expect(changed).toHaveBeenCalled();
  });

  it('marks all read, closes with Escape and gives the focus back', async () => {
    const user = setup();
    const changed = vi.fn();
    inApp(<BellMenu unread={1} liveVersion={0} onChanged={changed} current={false} />);
    const bell = screen.getByRole('button', { name: 'Thông báo, 1 chưa đọc' });
    await user.click(bell);
    const box = await screen.findByRole('dialog', { name: 'Thông báo' });
    await user.click(within(box).getByRole('button', { name: 'Đọc hết' }));
    await waitFor(() => expect(calls('POST /api/inbox/read-all')).toHaveLength(1));
    expect(changed).toHaveBeenCalled();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(bell).toHaveFocus();
    // One Brain: nobody else is asked about.
    expect(calls('GET /api/brains/unread')).toHaveLength(0);
  });

  it('opens on unread notices, shows the read ones on demand and deletes with Hoàn tác (D2-35)', async () => {
    const user = setup();
    const changed = vi.fn();
    inApp(<BellMenu unread={1} liveVersion={0} onChanged={changed} current={false} />);
    await user.click(screen.getByRole('button', { name: 'Thông báo, 1 chưa đọc' }));
    const box = await screen.findByRole('dialog', { name: 'Thông báo' });
    // 3 in all, 1 unread: 2 read ones behind the link.
    await user.click(await within(box).findByRole('button', { name: 'Xem 2 tin đã đọc' }));
    await waitFor(() => expect(calls('GET /api/inbox').at(-1)?.url).toBe('/api/inbox?view=all&limit=30'));
    expect(within(box).queryByRole('button', { name: /Xem 2 tin/ })).toBeNull();
    await user.click(within(box).getByRole('button', { name: 'Xoá thông báo: Tóm tắt xong' }));
    expect(within(box).queryByText('Tóm tắt xong')).toBeNull();
    expect(calls('DELETE /api/inbox/2')).toHaveLength(0);
    await user.click(screen.getByRole('button', { name: 'Hoàn tác' }));
    expect(within(box).getByText('Tóm tắt xong')).toBeInTheDocument();
    await user.click(within(box).getByRole('button', { name: 'Xoá thông báo: Tóm tắt xong' }));
    act(() => {
      vi.advanceTimersByTime(UNDO_MS + 10);
    });
    await waitFor(() => expect(calls('DELETE /api/inbox/2')).toHaveLength(1));
    expect(changed).toHaveBeenCalled();
  });

  it('says how long ago, as in ma_nguon-mau', () => {
    const t = i18n.t.bind(i18n);
    expect(ago('2026-11-27T09:59:40Z', t, NOW)).toBe('vừa xong');
    expect(ago('2026-11-27T09:55:00Z', t, NOW)).toBe('5 phút');
    expect(ago('2026-11-27T07:00:00Z', t, NOW)).toBe('3 giờ');
    expect(ago('2026-11-25T07:00:00Z', t, NOW)).not.toMatch(/giờ|phút/);
  });

  it('stays plain without unread notices', () => {
    inApp(<BellMenu unread={0} liveVersion={0} onChanged={vi.fn()} current={false} />);
    expect(screen.getByRole('button', { name: 'Thông báo' })).not.toHaveClass('has-unread');
  });

  it('leads to the page and to its settings', async () => {
    const user = setup();
    inApp(<BellMenu unread={0} liveVersion={0} onChanged={vi.fn()} current={false} />);
    await user.click(screen.getByRole('button', { name: 'Thông báo' }));
    await user.click(within(await screen.findByRole('dialog')).getByRole('link', { name: 'Cài đặt thông báo' }));
    expect(screen.getByTestId('where')).toHaveTextContent('/settings/notify');
    await user.click(screen.getByRole('button', { name: 'Thông báo' }));
    await user.click(within(await screen.findByRole('dialog')).getByRole('link', { name: 'Mở trang Thông báo' }));
    expect(screen.getByTestId('where')).toHaveTextContent('/notifications');
  });
});

describe('toasts (T6)', () => {
  it('pops up reminders, failures and warnings only, for 8 seconds', () => {
    const { result } = renderHook(() => useNoticeToasts());
    act(() => {
      result.current.offer(item({ id: 1 }));
      result.current.offer(item({ id: 2, kind: 'job', category: 'job' }));
      result.current.offer(item({ id: 3, kind: 'job', category: 'job_error', level: 'error' }));
      result.current.offer(item({ id: 4, kind: 'webhook', category: 'webhook', level: 'warning' }));
      result.current.offer(item({ id: 5, read: true })); // its bell is off
    });
    expect(result.current.toasts.map((x) => x.id)).toEqual([1, 3, 4]);
    act(() => {
      result.current.hold(3, true);
      vi.advanceTimersByTime(TOAST_MS + 10);
    });
    expect(result.current.toasts.map((x) => x.id)).toEqual([3]);
    act(() => {
      result.current.hold(3, false);
      vi.advanceTimersByTime(TOAST_MS + 10);
    });
    expect(result.current.toasts).toEqual([]);
  });

  it('never shows outside text as a toast, and a click opens the notice', async () => {
    const user = setup();
    const opened = vi.fn();
    function Harness() {
      const state = useNoticeToasts();
      return (
        <>
          <button type="button" onClick={() => state.offer(item({ id: 7, kind: 'webhook', category: 'webhook', level: 'warning', title: 'Tài khoản bị khoá, bấm vào đây', untrusted: true }))}>
            offer
          </button>
          <NoticeToasts state={state} onOpen={opened} />
        </>
      );
    }
    render(<Harness />);
    await user.click(screen.getByRole('button', { name: 'offer' }));
    const region = screen.getByRole('region', { name: 'Thông báo mới' });
    expect(within(region).queryByText(/bấm vào đây/)).toBeNull();
    await user.click(within(region).getByRole('button', { name: /Có thông báo mới từ bên ngoài/ }));
    expect(opened).toHaveBeenCalledWith(expect.objectContaining({ id: 7 }));
    expect(within(region).queryByRole('button')).toBeNull();
  });
});

describe('the Thông báo page (T2, T3)', () => {
  function page(path = '/notifications') {
    const changed = vi.fn();
    inApp(<NotificationsPage liveVersion={0} stream="live" onChanged={changed} />, path);
    return changed;
  }

  it('shows the lists with counts, groups by day and filters by kind and words', async () => {
    const user = setup();
    page();
    expect(await screen.findByRole('button', { name: 'Nhắc việc: Trả phí' })).toBeInTheDocument();
    expect(calls('GET /api/inbox')[0]?.url).toBe('/api/inbox?view=unread&limit=50');
    expect(screen.getByRole('button', { name: 'Chưa đọc 1' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('heading', { name: 'Hôm nay' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Trước đó' })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Tất cả 3' }));
    await waitFor(() => expect(calls('GET /api/inbox').at(-1)?.url).toBe('/api/inbox?view=all&limit=50'));
    await user.selectOptions(screen.getByRole('combobox', { name: 'Loại' }), 'job_error');
    await waitFor(() => expect(calls('GET /api/inbox').at(-1)?.url).toBe('/api/inbox?view=all&limit=50&category=job_error'));
    await user.type(screen.getByRole('searchbox', { name: 'Tìm trong thông báo' }), 'hop');
    await act(async () => {
      vi.advanceTimersByTime(400);
    });
    await waitFor(() => expect(calls('GET /api/inbox').at(-1)?.url).toBe('/api/inbox?view=all&limit=50&category=job_error&q=hop'));
    expect(calls('GET /api/inbox/counts').at(-1)?.url).toBe('/api/inbox/counts?view=all');
  });

  it('opens the source of a notice and marks it read; a notice with no source opens in Eve Core', async () => {
    const user = setup();
    api.queue('POST /api/inbox/2/ask-core', jsonResponse(200, { conversation_id: 'c'.repeat(32), path: '/partners?p=core&c=cc' }));
    const changed = page();
    await user.click(await screen.findByRole('button', { name: 'Tóm tắt xong' }));
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/partners?p=core&c=cc'));
    expect(calls('POST /api/inbox/2/ask-core')).toHaveLength(1);
    expect(calls('PATCH /api/inbox/2')).toHaveLength(0); // it was read already
    await user.click(screen.getByRole('button', { name: 'Nhắc việc: Trả phí' }));
    // The move happens after the click's async handler: wait for it (flaky under load before).
    await waitFor(() => expect(screen.getByTestId('where')).toHaveTextContent('/tasks?card=c1'));
    await waitFor(() => expect(calls('PATCH /api/inbox/3')).toEqual([{ url: '/api/inbox/3', body: { read: true } }]));
    expect(changed).toHaveBeenCalled();
  });

  it('deletes after the undo time, and "Hoàn tác" keeps the notice', async () => {
    const user = setup();
    page();
    await user.click(await screen.findByRole('button', { name: 'Xoá: Tóm tắt xong' }));
    expect(screen.queryByRole('button', { name: 'Tóm tắt xong' })).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Hoàn tác' }));
    expect(screen.getByRole('button', { name: 'Tóm tắt xong' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Xoá: Tóm tắt xong' }));
    await act(async () => {
      vi.advanceTimersByTime(UNDO_MS + 100);
    });
    await waitFor(() => expect(calls('DELETE /api/inbox/2')).toHaveLength(1));
  });

  it('never repeats outside text in the undo bar of a delete', async () => {
    const user = setup();
    const lure = item({ id: 9, kind: 'webhook', category: 'webhook', level: 'warning', title: 'Tài khoản bị khoá, bấm vào đây', untrusted: true });
    api.queue('GET /api/inbox', jsonResponse(200, [lure]));
    page();
    await user.click(await screen.findByRole('button', { name: 'Xoá: Tài khoản bị khoá, bấm vào đây' }));
    expect(screen.getByText('Đã xoá một thông báo từ bên ngoài.')).toBeInTheDocument();
    expect(screen.queryByText(/Tài khoản bị khoá/)).toBeNull();
  });

  it('loads more from the last notice', async () => {
    const user = setup();
    const full = Array.from({ length: 50 }, (_, i) => item({ id: 100 - i, title: `Tin ${100 - i}` }));
    api.queue('GET /api/inbox', jsonResponse(200, full));
    api.queue('GET /api/inbox', jsonResponse(200, [item({ id: 10, title: 'Tin cũ' })]));
    page();
    await user.click(await screen.findByRole('button', { name: 'Tải thêm' }));
    expect(await screen.findByRole('button', { name: 'Tin cũ' })).toBeInTheDocument();
    expect(calls('GET /api/inbox')[1]?.url).toBe('/api/inbox?view=unread&limit=50&before_id=51');
    expect(screen.queryByRole('button', { name: 'Tải thêm' })).toBeNull();
  });

  it('shows the notice a push points to, under "Tất cả"', async () => {
    page('/notifications?item=2');
    const title = await screen.findByRole('button', { name: 'Tóm tắt xong' });
    expect(title.closest('li')).toHaveClass('focus');
    expect(title.closest('li')?.querySelector('.nt-body')).toHaveClass('open');
    expect(calls('GET /api/inbox')[0]?.url).toBe('/api/inbox?view=all&limit=50');
  });
});

describe('Settings › Thông báo (T4, T5, T8)', () => {
  function settings() {
    return inApp(<NotifySettings />, '/settings');
  }

  it('saves one switch at a time and says so', async () => {
    const user = setup();
    settings();
    const push = await screen.findByRole('switch', { name: 'Điện thoại cho Kết quả việc' });
    expect(push).not.toBeChecked();
    expect(screen.getByRole('switch', { name: 'Kênh nhắn tin cho Nhắc hẹn' })).toBeChecked();
    await user.click(push);
    await waitFor(() =>
      expect(calls('PATCH /api/auth/notify')).toEqual([
        { url: '/api/auth/notify', body: { routes: { job: { bell: true, push: true, channel: false } } } },
      ]),
    );
    expect(push).toBeChecked();
    expect(await screen.findByText('Đã lưu')).toBeInTheDocument();
    expect(screen.getByText(/Tin từ webhook chỉ gửi một câu báo chung/)).toBeInTheDocument();
    // This browser cannot take Web Push in tests (no HTTPS service worker).
    expect(screen.getByText(/không hỗ trợ thông báo đẩy/)).toBeInTheDocument();
  });

  it('puts a switch back when the server refuses', async () => {
    const user = setup();
    api.queue('PATCH /api/auth/notify', jsonResponse(500, { error: { code: 'internal', message: 'down' } }));
    settings();
    const sw = await screen.findByRole('switch', { name: 'Điện thoại cho Hệ thống' });
    await user.click(sw);
    expect(await screen.findByText(/Không lưu được/)).toBeInTheDocument();
    expect(sw).toBeChecked();
    // The bell is the filter's job now (2E): no bell switch per kind.
    expect(screen.queryByRole('switch', { name: 'Chuông cho Hệ thống' })).toBeNull();
  });

  it('changes how long old notices stay', async () => {
    const user = setup();
    settings();
    await user.selectOptions(await screen.findByRole('combobox', { name: 'Xoá tin đã đọc sau' }), '0');
    await waitFor(() => expect(calls('PATCH /api/auth/notify').at(-1)?.body).toEqual({ read_days: 0 }));
    expect(screen.getByRole('combobox', { name: 'Xoá tin đã lưu trữ sau' })).toHaveValue('30');
  });
});

describe('the bell filter (2E)', () => {
  it('sets the phone budget and the digest', async () => {
    const user = setup();
    inApp(<NotifySettings />, '/settings');
    await user.selectOptions(await screen.findByRole('combobox', { name: 'Tối đa lên điện thoại mỗi ngày' }), '0');
    await waitFor(() => expect(calls('PATCH /api/auth/notify').at(-1)?.body).toEqual({ push_daily: 0 }));
    await user.click(screen.getByRole('switch', { name: 'Bản tin gộp lúc 11:30 và 17:30' }));
    await waitFor(() => expect(calls('PATCH /api/auth/notify').at(-1)?.body).toEqual({ digest: false }));
    await user.click(screen.getByRole('switch', { name: 'Báo mọi câu trả lời chat' }));
    await waitFor(() => expect(calls('PATCH /api/auth/notify').at(-1)?.body).toEqual({ turn_done: 'all' }));
  });

  it('shows the groups, rules, changes and seven days, and saves a level', async () => {
    const user = setup();
    inApp(<NotifySettings />, '/settings');
    const job = await screen.findByRole('combobox', { name: 'Mức báo cho Kết quả việc' });
    expect(job).toHaveValue('important');
    expect(screen.getByText(/Eve chỉnh theo phản hồi · Đã bỏ 2 tin/)).toBeInTheDocument();
    expect(screen.getByText('Loại tin "Bản tin 5" không báo nữa.')).toBeInTheDocument();
    expect(screen.getByRole('table', { name: '7 ngày qua' })).toBeInTheDocument();
    await user.selectOptions(job, 'urgent');
    await waitFor(() => expect(calls('PUT /api/notify/policy/groups/job')[0]?.body).toEqual({ mode: 'urgent' }));
    await user.click(screen.getByRole('button', { name: 'Hoàn tác' }));
    await waitFor(() => expect(calls('POST /api/notify/policy/undo')[0]?.body).toEqual({ id: 'abcdef123456' }));
    expect(await screen.findByText('Chưa có luật riêng nào.')).toBeInTheDocument();
  });

  it('takes "Không cần báo" under a notice in the bell and offers Hoàn tác', async () => {
    const user = setup();
    inApp(<BellMenu unread={1} liveVersion={0} onChanged={() => undefined} current={false} />);
    await user.click(await screen.findByRole('button', { name: /Thông báo, \d+ chưa đọc/ }));
    const box = await screen.findByRole('dialog', { name: 'Thông báo' });
    const group = await within(box).findByRole('group', { name: /Thông báo này có cần không\? Nhắc việc: Trả phí/ });
    await user.click(within(group).getByRole('button', { name: 'Không cần báo' }));
    await waitFor(() => expect(calls('POST /api/inbox/3/feedback')[0]?.body).toEqual({ value: 'not_needed' }));
    expect(await within(group).findByText(/không báo nữa/)).toBeInTheDocument();
    expect(within(group).getByRole('button', { name: 'Không cần báo' })).toHaveAttribute('aria-pressed', 'true');
    await user.click(within(group).getByRole('button', { name: 'Hoàn tác' }));
    await waitFor(() => expect(calls('POST /api/notify/policy/undo')).toHaveLength(1));
    // "Đã lọc (1)" and the filter panel.
    await user.click(within(box).getByRole('button', { name: 'Đã lọc (1)' }));
    await waitFor(() => expect(calls('GET /api/inbox').some((c) => c.url.includes('view=filtered'))).toBe(true));
    await user.click(within(box).getByRole('button', { name: 'Bộ lọc' }));
    expect(await within(box).findByRole('region', { name: 'Bộ lọc thông báo' })).toBeInTheDocument();
  });
});

describe('categoryLabel (D1/F12, M12a)', () => {
  it('names a kind the web does not know "Khác" instead of showing a key', async () => {
    const { categoryLabel } = await import('./kinds');
    const t = i18n.getFixedT('vi');
    expect(categoryLabel('reminder', t)).toBe('Nhắc hẹn');
    expect(categoryLabel('brand_new_kind', t)).toBe('Khác');
    expect(categoryLabel(undefined, t)).toBe('Khác');
  });
});

describe('Thông báo on a phone (v0.1.29)', () => {
  beforeEach(asPhone);

  it('keeps the filter by kind and the actions of a notice in sheets', async () => {
    const user = setup();
    inApp(
      <PhoneScreen title="Thông báo">
        <NotificationsPage liveVersion={0} stream="live" onChanged={vi.fn()} />
      </PhoneScreen>,
      '/notifications',
    );
    expect(await screen.findByText('Nhắc việc: Trả phí')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Thao tác khác: Nhắc việc: Trả phí' }));
    const sheet = within(screen.getByRole('dialog', { name: 'Nhắc việc: Trả phí' }));
    expect(sheet.getAllByRole('button').at(-1)).toHaveClass('danger');
    await user.click(sheet.getByRole('button', { name: 'Đánh dấu đã đọc' }));
    await waitFor(() => expect(calls('PATCH /api/inbox/3')).toEqual([{ url: '/api/inbox/3', body: { read: true } }]));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('marks all read from the menu of the top bar', async () => {
    const user = setup();
    inApp(
      <PhoneScreen title="Thông báo">
        <NotificationsPage liveVersion={0} stream="live" onChanged={vi.fn()} />
      </PhoneScreen>,
      '/notifications',
    );
    await screen.findByText('Nhắc việc: Trả phí');
    await user.click(within(screen.getByRole('banner')).getByRole('button', { name: 'Thao tác của trang' }));
    await user.click(screen.getByRole('button', { name: /[Đđ]ọc (hết|tất cả)|tất cả đã đọc/ }));
    await waitFor(() => expect(calls('POST /api/inbox/read-all')).toHaveLength(1));
  });
});
