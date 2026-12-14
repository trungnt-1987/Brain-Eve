// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { jsonResponse, routedFetch } from '../../test-utils';
import type { ThreadsAccount, ThreadsSignin, ThreadsStatus } from './api';
import { ThreadsCard } from './ThreadsCard';

const EMPTY: ThreadsStatus = {
  redirect_url: 'https://eve.example.com/api/meta/threads/oauth-callback',
  uninstall_url: 'https://eve.example.com/webhooks/threads-app/uninstall',
  delete_url: 'https://eve.example.com/webhooks/threads-app/delete',
  webhook_url: 'https://eve.example.com/webhooks/b/main0001/threads/path',
  verify_token: 'verify-me',
  accounts: [],
};

const ACCOUNT: ThreadsAccount = {
  id: '31400001',
  username: 'chu.trang',
  app_id: '9988776655',
  connected_at: '2026-12-14T00:00:00Z',
  comments: 'inbox',
  bot: '',
};

let status: ThreadsStatus;
let signin: ThreadsSignin;
let chosen: unknown;
let api: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  status = EMPTY;
  signin = { status: 'none', username: '', error: '' };
  chosen = null;
  api = routedFetch({
    'GET /api/meta/threads': () => jsonResponse(200, status),
    'GET /api/meta/threads/signin': () => jsonResponse(200, signin),
    'POST /api/meta/threads/signin/finish': () =>
      jsonResponse(200, { ...EMPTY, accounts: [ACCOUNT] }),
    'POST /api/meta/threads/options': (init?: RequestInit) => {
      chosen = JSON.parse(String(init?.body));
      return jsonResponse(200, { ...EMPTY, accounts: [{ ...ACCOUNT, comments: 'reply' }] });
    },
    'POST /api/meta/threads/check': () =>
      jsonResponse(200, [
        { id: 'token', ok: true, detail: '@chu.trang', repair: false },
        { id: 'renewal', ok: true, detail: '41', repair: false },
        { id: 'received', ok: null, detail: '', repair: false },
      ]),
  });
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('t');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
  window.history.replaceState(null, '', '/');
});

describe('ThreadsCard', () => {
  it('shows every address the Threads app asks for', async () => {
    const user = userEvent.setup();
    render(<ThreadsCard view="library" />);
    await user.click(await screen.findByRole('button', { name: 'Kết nối' }));
    for (const value of [
      EMPTY.redirect_url,
      EMPTY.uninstall_url,
      EMPTY.delete_url,
      EMPTY.webhook_url,
      EMPTY.verify_token,
    ]) {
      expect(screen.getByText(value as string)).toBeInTheDocument();
    }
    expect(screen.getByRole('button', { name: 'Đăng nhập Threads' })).toBeDisabled();
  });

  it('keeps the account only after the owner agrees', async () => {
    const user = userEvent.setup();
    window.history.replaceState(null, '', '/connections?threads=done');
    signin = { status: 'ready', username: 'chu.trang', error: '' };
    render(<ThreadsCard view="mine" />);
    expect(await screen.findByText(/@chu\.trang/)).toBeInTheDocument();
    expect(window.location.search).toBe('');
    await user.click(screen.getByRole('button', { name: 'Lưu kết nối' }));
    expect(await screen.findByRole('group', { name: '@chu.trang' })).toBeInTheDocument();
  });

  it('changes what happens to replies and shows the check', async () => {
    const user = userEvent.setup();
    status = { ...EMPTY, accounts: [ACCOUNT] };
    render(<ThreadsCard view="mine" />);
    const row = await screen.findByRole('group', { name: '@chu.trang' });
    await user.selectOptions(within(row).getByLabelText('Bình luận dưới bài viết'), 'reply');
    await waitFor(() =>
      expect(within(row).getByLabelText('Bình luận dưới bài viết')).toHaveValue('reply'),
    );
    expect(chosen).toEqual({ account_id: ACCOUNT.id, comments: 'reply' });
    await user.click(within(row).getByRole('button', { name: 'Kiểm tra @chu.trang' }));
    const list = await screen.findByRole('list', { name: 'Kết quả kiểm tra @chu.trang' });
    expect(within(list).getByText(/còn hạn 41 ngày/)).toBeInTheDocument();
    expect(screen.getByText(/Chưa nhận được bình luận nào/)).toBeInTheDocument();
  });

  it('stays out of the way while nothing is connected', async () => {
    const { container } = render(<ThreadsCard view="mine" />);
    await waitFor(() => expect(api.fn).toHaveBeenCalledTimes(2));
    expect(container).toBeEmptyDOMElement();
  });
});
