// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { jsonResponse, routedFetch } from '../../test-utils';
import type { MetaCheck, MetaPage, MetaSignin, MetaStatus } from './api';
import { MetaCard } from './MetaCard';

const EMPTY: MetaStatus = {
  redirect_url: 'https://eve.example.com/api/meta/oauth-callback',
  privacy_url: 'https://eve.example.com/privacy/meta',
  app_id: null,
  pages: [],
};

const PAGE: MetaPage = {
  id: '555000111',
  name: 'Trang Một',
  instagram_name: 'trang.mot',
  has_instagram: true,
  connected_at: '2026-12-14T00:00:00Z',
  comments: 'inbox',
  private_reply: false,
  instagram: true,
  use: '',
  bot: '',
  account_id: '',
};

const NONE: MetaSignin = { status: 'none', pages: [], error: '' };
const CHECKS: MetaCheck[] = [
  { id: 'token', ok: true, detail: '', repair: false },
  { id: 'posts', ok: null, detail: 'pages_manage_posts', repair: false },
  { id: 'webhook', ok: false, detail: '', repair: true },
];

let status: MetaStatus;
let signin: MetaSignin;
let bodies: Record<string, unknown>;
let api: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  status = EMPTY;
  signin = NONE;
  bodies = {};
  const keep = (name: string, answer: () => unknown) => (init?: RequestInit) => {
    bodies[name] = JSON.parse(String(init?.body ?? 'null'));
    return jsonResponse(200, answer());
  };
  api = routedFetch({
    'GET /api/meta': () => jsonResponse(200, status),
    'GET /api/meta/signin': () => jsonResponse(200, signin),
    'POST /api/meta/signin': () =>
      jsonResponse(200, { authorization_url: 'https://evil.example/phish' }),
    'POST /api/meta/signin/finish': keep('finish', () => ({ ...EMPTY, pages: [PAGE] })),
    'POST /api/meta/pages/options': keep('options', () => status),
    'POST /api/meta/pages/use': keep('use', () => ({
      ...EMPTY,
      pages: [{ ...PAGE, use: 'chatbot' }],
    })),
    'POST /api/meta/pages/check': () => jsonResponse(200, CHECKS),
    'POST /api/meta/pages/repair': () =>
      jsonResponse(200, CHECKS.map((row) => ({ ...row, ok: true, repair: false }))),
  });
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('t');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
  window.history.replaceState(null, '', '/');
});

describe('MetaCard', () => {
  it('shows the addresses to paste and needs the app before signing in', async () => {
    const user = userEvent.setup();
    render(<MetaCard view="library" />);
    await user.click(await screen.findByRole('button', { name: 'Kết nối' }));
    expect(screen.getByText(EMPTY.redirect_url as string)).toBeInTheDocument();
    expect(screen.getByText(EMPTY.privacy_url as string)).toBeInTheDocument();
    const go = screen.getByRole('button', { name: 'Đăng nhập Facebook' });
    expect(go).toBeDisabled();
    await user.type(screen.getByLabelText('App ID'), '1122334455');
    await user.type(screen.getByLabelText('App secret'), 'typed-secret');
    expect(go).toBeEnabled();
  });

  it('never follows an address that is not Facebook', async () => {
    const user = userEvent.setup();
    status = { ...EMPTY, app_id: '1122334455' };
    render(<MetaCard view="library" />);
    await user.click(await screen.findByRole('button', { name: 'Kết nối' }));
    await user.click(screen.getByRole('button', { name: 'Đăng nhập Facebook' }));
    const prompt = document.querySelector('input[type="password"]') as HTMLInputElement;
    await user.type(prompt, 'owner-password');
    await user.click(screen.getByRole('button', { name: 'Đăng nhập Facebook' }));
    expect(await screen.findByText('Không thực hiện được. Vui lòng thử lại.')).toBeInTheDocument();
  });

  it('connects only the Pages that stay ticked', async () => {
    const user = userEvent.setup();
    window.history.replaceState(null, '', '/connections?meta=done');
    signin = {
      status: 'ready',
      error: '',
      pages: [
        { id: PAGE.id, name: PAGE.name, instagram: '' },
        { id: '555000222', name: 'Trang Hai', instagram: '' },
      ],
    };
    render(<MetaCard view="mine" />);
    const boxes = await screen.findAllByRole('checkbox');
    for (const box of boxes) expect(box).toBeChecked();
    expect(window.location.search).toBe('');
    await user.click(screen.getByRole('checkbox', { name: 'Trang Hai' }));
    await user.click(screen.getByRole('button', { name: 'Lưu kết nối' }));
    expect(await screen.findByRole('group', { name: 'Trang Một' })).toBeInTheDocument();
    expect(bodies.finish).toEqual({ page_ids: [PAGE.id] });
  });

  it('stays out of the way while nothing is connected', async () => {
    const { container } = render(<MetaCard view="mine" />);
    await waitFor(() => expect(api.fn).toHaveBeenCalledTimes(2));
    expect(container).toBeEmptyDOMElement();
  });

  it('gives a free Page to the Chatbots, then shows what it does with comments', async () => {
    const user = userEvent.setup();
    status = { ...EMPTY, pages: [PAGE] };
    render(<MetaCard view="mine" />);
    const row = await screen.findByRole('group', { name: 'Trang Một' });
    await user.click(within(row).getByRole('button', { name: 'Dùng cho Chatbot' }));
    expect(bodies.use).toEqual({ page_id: PAGE.id, use: 'chatbot', label: '' });
    const choice = await within(row).findByLabelText('Bình luận dưới bài viết');
    expect(choice).toHaveValue('inbox');
    // A Page at work cannot be disconnected from here.
    expect(within(row).queryByRole('button', { name: 'Ngắt kết nối Trang Một' })).toBeNull();
    await user.selectOptions(choice, 'reply');
    expect(bodies.options).toEqual({ page_id: PAGE.id, comments: 'reply' });
  });

  it('checks a Page and offers the repair only when it can help', async () => {
    const user = userEvent.setup();
    status = { ...EMPTY, pages: [{ ...PAGE, use: 'chatbot' }] };
    render(<MetaCard view="mine" />);
    await user.click(await screen.findByRole('button', { name: 'Kiểm tra Trang Một' }));
    const list = await screen.findByRole('list', { name: 'Kết quả kiểm tra Trang Một' });
    expect(within(list).getAllByRole('listitem')).toHaveLength(3);
    expect(within(list).getByText(/pages_manage_posts/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Sửa webhook của Trang Một' }));
    await waitFor(() =>
      expect(screen.queryByRole('button', { name: 'Sửa webhook của Trang Một' })).toBeNull(),
    );
  });

  it('explains a failed sign-in in plain words', async () => {
    signin = { status: 'failed', pages: [], error: 'no_page' };
    render(<MetaCard view="mine" />);
    expect(await screen.findByText(/Không có Trang nào được chia sẻ/)).toBeInTheDocument();
  });
});
