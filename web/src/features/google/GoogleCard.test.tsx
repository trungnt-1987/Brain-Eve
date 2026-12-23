// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asTurningPhone } from '../../test-phone';
import { answerConfirm, jsonResponse, routedFetch } from '../../test-utils';
import type { GoogleSignin, GoogleStatus } from './api';
import { GoogleCard } from './GoogleCard';

const EMPTY: GoogleStatus = {
  redirect_url: 'https://eve.example.com/api/google/oauth-callback',
  client_id: null,
  services: [
    { id: 'gmail', product: 'Gmail' },
    { id: 'calendar', product: 'Google Calendar' },
  ],
  accounts: [],
  tools: 0,
  errors: [],
};

const CONNECTED: GoogleStatus = {
  ...EMPTY,
  client_id: '123-abc.apps.googleusercontent.com',
  accounts: [
    {
      email: 'chu@example.com',
      services: ['gmail'],
      partial: [],
      connected_at: '2026-12-14T00:00:00Z',
      expired: false,
    },
  ],
  tools: 30,
};

const NONE: GoogleSignin = { status: 'none', email: '', error: '' };

let status: GoogleStatus;
let signin: GoogleSignin;
let api: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  status = EMPTY;
  signin = NONE;
  api = routedFetch({
    'GET /api/google': () => jsonResponse(200, status),
    'GET /api/google/signin': () => jsonResponse(200, signin),
    'POST /api/google/signin': () =>
      jsonResponse(200, { authorization_url: 'https://evil.example/phish' }),
    'POST /api/google/signin/finish': () => jsonResponse(200, CONNECTED),
    'POST /api/google/disconnect': () => jsonResponse(200, EMPTY),
  });
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('t');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
  window.history.replaceState(null, '', '/');
});

describe('GoogleCard', () => {
  it('on a phone, a question that was left does not come back with the sheet', async () => {
    const turn = asTurningPhone();
    status = CONNECTED;
    const user = userEvent.setup();
    render(<GoogleCard view="mine" />);
    const open = async () => user.click(await screen.findByRole('button', { name: /^Google Workspace/ }));
    await open();
    await user.click(screen.getByRole('button', { name: /^Ngắt kết nối/ }));
    expect(screen.getByText(/^Ngắt kết nối chu@example.com/)).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    turn(false);
    turn(true);
    expect(screen.queryByRole('dialog')).toBeNull();
    await open();
    expect(screen.queryByText(/^Ngắt kết nối chu@example.com/)).toBeNull();
  });

  it('on a phone, asks before the client is lost while the PIN is asked for', async () => {
    const turn = asTurningPhone();
    turn(true);
    const ask = answerConfirm(false, true);
    const user = userEvent.setup();
    render(<GoogleCard view="library" />);
    await user.click(await screen.findByRole('button', { name: /Google Workspace/ }));
    await user.type(screen.getByLabelText('Client ID'), '123-abc.apps.googleusercontent.com');
    await user.type(screen.getByLabelText('Client secret'), 'typed-secret');
    await user.click(screen.getByRole('button', { name: 'Đăng nhập Google' }));
    await user.keyboard('{Escape}');
    expect(ask).toHaveBeenCalledOnce();
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    await user.keyboard('{Escape}');
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
  });

  it('ticks every service to begin with and needs the client before signing in', async () => {
    const user = userEvent.setup();
    render(<GoogleCard view="library" />);
    await user.click(await screen.findByRole('button', { name: 'Kết nối' }));
    for (const box of screen.getAllByRole('checkbox')) expect(box).toBeChecked();
    const go = screen.getByRole('button', { name: 'Đăng nhập Google' });
    expect(go).toBeDisabled();
    expect(screen.getByText(EMPTY.redirect_url as string)).toBeInTheDocument();
    await user.type(screen.getByLabelText('Client ID'), '123-abc.apps.googleusercontent.com');
    await user.type(screen.getByLabelText('Client secret'), 'typed-secret');
    expect(go).toBeEnabled();
    for (const box of screen.getAllByRole('checkbox')) await user.click(box);
    expect(go).toBeDisabled();
  });

  it('never follows an address that is not Google', async () => {
    const user = userEvent.setup();
    status = { ...EMPTY, client_id: CONNECTED.client_id };
    render(<GoogleCard view="library" />);
    await user.click(await screen.findByRole('button', { name: 'Kết nối' }));
    await user.click(screen.getByRole('button', { name: 'Đăng nhập Google' }));
    const prompt = document.querySelector('input[type="password"]') as HTMLInputElement;
    await user.type(prompt, 'owner-password');
    await user.click(screen.getByRole('button', { name: 'Đăng nhập Google' }));
    expect(await screen.findByText('Không thực hiện được. Vui lòng thử lại.')).toBeInTheDocument();
  });

  it('saves an account only after a click, naming it first', async () => {
    const user = userEvent.setup();
    window.history.replaceState(null, '', '/connections?google=done');
    signin = { status: 'ready', email: 'chu@example.com', error: '' };
    render(<GoogleCard view="mine" />);
    const card = await screen.findByRole('region', { name: 'Google Workspace' });
    expect(within(card).getByText(/chu@example.com/)).toBeInTheDocument();
    expect(window.location.search).toBe('');
    await user.click(within(card).getByRole('button', { name: 'Lưu kết nối' }));
    expect(await within(card).findByText('chu@example.com')).toBeInTheDocument();
    expect(within(card).getByText('Gmail')).toBeInTheDocument();
  });

  it('stays out of the way while nothing is connected', async () => {
    const { container } = render(<GoogleCard view="mine" />);
    await waitFor(() => expect(api.fn).toHaveBeenCalledTimes(2));
    expect(container).toBeEmptyDOMElement();
  });

  it('says when an account must sign in again', async () => {
    status = { ...CONNECTED, accounts: CONNECTED.accounts.map((a) => ({ ...a, expired: true })) };
    render(<GoogleCard view="mine" />);
    expect(await screen.findByText(/không còn hiệu lực/)).toBeInTheDocument();
  });

  it('explains a failed sign-in in plain words', async () => {
    signin = { status: 'failed', email: '', error: 'no_scope' };
    render(<GoogleCard view="mine" />);
    expect(await screen.findByText(/Chưa có quyền nào được cấp/)).toBeInTheDocument();
  });
});
