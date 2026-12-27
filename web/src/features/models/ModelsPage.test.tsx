// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import '../../i18n';
import { ApiError, setCsrfToken } from '../../api';
import i18n from '../../i18n';
import { asPhone, asTurningPhone } from '../../test-phone';
import { jsonResponse, routedFetch } from '../../test-utils';
import type { ModelsAccount, ModelsCard, ModelsPageData } from './api';
import { accountStates, expiryLine, modelsError, moved } from './common';
import { bridgeHost } from './OllamaTab';
import { ModelsPage } from './ModelsPage';

const KEY: ModelsAccount = {
  id: 'main',
  label: '',
  enabled: true,
  has_key: true,
  hint: '1111',
  expires_at: null,
  resting_until: null,
  resting_kind: null,
};

function card(over: Partial<ModelsCard>): ModelsCard {
  return {
    id: 'openai',
    label: 'OpenAI',
    kind: 'api',
    connected: false,
    position: null,
    multi: true,
    needs_endpoint: false,
    key_optional: false,
    supports_tools: true,
    effort_supported: true,
    live_list: true,
    notice: null,
    notice_acked: false,
    model: null,
    default_model: 'gpt-5',
    effort: null,
    endpoint: null,
    custom_models: [],
    accounts: [],
    ...over,
  };
}

const ANTHROPIC = card({
  id: 'anthropic',
  label: 'Anthropic API',
  connected: true,
  position: 0,
  default_model: 'claude-opus-5-5',
  effort: 'medium',
  accounts: [
    KEY,
    { ...KEY, id: 'ab12cd34', label: 'Key dự phòng', hint: '2222', resting_until: '2099-01-01T10:05:00+07:00', resting_kind: 'limit' },
  ],
});
const GROQ = card({ id: 'groq', label: 'Groq', connected: true, position: 1, default_model: 'openai/gpt-oss-120b', effort_supported: false, accounts: [{ ...KEY, hint: '3333' }] });
const DEEPSEEK = card({
  id: 'deepseek',
  label: 'DeepSeek',
  default_model: 'deepseek-flash',
  notice: 'DeepSeek runs its API on servers in China.',
});
const CLAUDE = card({ id: 'claude_code', label: 'Claude Code', kind: 'plan', live_list: false, default_model: 'claude-opus-5-5' });
const GATEWAY = card({ id: 'openai_compat', label: 'OpenAI Compatible', kind: 'gateway', multi: false, needs_endpoint: true, key_optional: true, effort_supported: false });
const OLLAMA = card({ id: 'ollama', label: 'Ollama (offline)', kind: 'local', multi: false, needs_endpoint: true, default_model: 'qwen3:4b', effort_supported: true });

const PAGE: ModelsPageData = {
  order: ['anthropic', 'groq'],
  main: 'anthropic',
  cards: [CLAUDE, ANTHROPIC, GROQ, DEEPSEEK, OLLAMA, GATEWAY],
  background: { auto: true, provider: null, model: null, effort: 'off', running_provider: 'anthropic', running_model: 'claude-haiku-5-5', picks: { light: 'claude-haiku-5-5', mid: 'claude-sonnet-5-5', ladder: [], checked_at: null } },
};

let api: ReturnType<typeof routedFetch>;

beforeEach(async () => {
  api = routedFetch({
    'GET /api/models/page': () => jsonResponse(200, PAGE),
    'PUT /api/models/order': () => jsonResponse(200, PAGE),
    'PUT /api/models/anthropic/card': () => jsonResponse(200, PAGE),
    'PUT /api/models/anthropic/accounts/order': () => jsonResponse(200, PAGE),
    'PUT /api/models/background': () => jsonResponse(200, PAGE),
    'GET /api/models/anthropic/models': () =>
      jsonResponse(200, { models: [{ id: 'claude-opus-5-5', description: '' }, { id: 'claude-haiku-5-5', description: '' }], live: true, error: null }),
    'POST /api/models/deepseek/accounts': () => jsonResponse(201, KEY),
    'POST /api/models/anthropic/test': () => jsonResponse(200, { ok: true, models: 7 }),
  });
  vi.stubGlobal('fetch', api.fn);
  setCsrfToken('tok');
  await i18n.changeLanguage('vi');
});

afterEach(() => {
  vi.unstubAllGlobals();
  setCsrfToken(null);
});

function calls(key: string) {
  return api.fn.mock.calls.filter(([url, init]) => `${init?.method ?? 'GET'} ${String(url).split('?')[0]}` === key);
}

function body(key: string, index = 0): unknown {
  return JSON.parse(String(calls(key)[index]?.[1]?.body));
}

function renderPage() {
  return render(
    <MemoryRouter>
      <ModelsPage />
    </MemoryRouter>,
  );
}

describe('Models page helpers', () => {
  it('moves ids, tells account states and token expiry', () => {
    expect(moved(['a', 'b', 'c'], 'c', -1)).toEqual(['a', 'c', 'b']);
    expect(moved(['a', 'b'], 'a', -1)).toEqual(['a', 'b']);
    const now = Date.parse('2026-11-29T00:00:00Z');
    const states = accountStates(
      card({ accounts: [{ ...KEY, enabled: false }, { ...KEY, id: 'b', resting_until: '2026-11-29T01:00:00Z' }, { ...KEY, id: 'c' }, { ...KEY, id: 'd' }] }),
      now,
    );
    expect(states).toEqual({ main: 'off', b: 'resting', c: 'using', d: 'ready' });
    const t = i18n.t.bind(i18n);
    expect(expiryLine({ ...KEY, expires_at: '2026-12-05' }, t, now)?.level).toBe('soon');
    expect(expiryLine({ ...KEY, expires_at: '2026-11-01' }, t, now)?.level).toBe('expired');
    expect(expiryLine({ ...KEY, expires_at: '2027-11-01' }, t, now)?.level).toBe('ok');
    // A token made today for a year: 365 days, not 366, whatever the hour.
    const noon = new Date(2026, 10, 29, 15, 30).getTime();
    expect(expiryLine({ ...KEY, expires_at: '2027-11-29' }, t, noon)?.text).toBe('hết hạn 29/11/2027, còn 365 ngày');
  });
});

describe('ModelsPage', () => {
  it('lists the order of use with MAIN first, its keys and their states', async () => {
    renderPage();
    const main = await screen.findByRole('listitem', { name: 'MAIN: Anthropic API' });
    expect(screen.getByRole('listitem', { name: 'Dự phòng 1: Groq' })).toBeInTheDocument();
    expect(within(main).getByText('Key ••••1111')).toBeInTheDocument();
    expect(within(main).getByText('đang dùng')).toBeInTheDocument();
    expect(within(main).getByText(/^Hết lượt, mở lại/)).toBeInTheDocument();
    // Groq takes no Effort: no Effort chip on its card.
    const groq = screen.getByRole('listitem', { name: 'Dự phòng 1: Groq' });
    expect(within(groq).queryByLabelText('Mức suy nghĩ của Groq')).not.toBeInTheDocument();
    expect(within(main).getByLabelText('Mức suy nghĩ của Anthropic API')).toHaveValue('medium');
    // No value of a key anywhere on the page, only its last four characters.
    expect(document.body.textContent).not.toMatch(/sk-/);
  });

  it('reorders cards with the arrow buttons and keys within a card', async () => {
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Đưa Groq lên' }));
    await waitFor(() => expect(calls('PUT /api/models/order')).toHaveLength(1));
    expect(body('PUT /api/models/order')).toEqual({ ids: ['groq', 'anthropic'] });
    expect(await screen.findByText('Groq giờ là MAIN.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Đưa Anthropic API lên' })).toBeDisabled();

    await user.click(screen.getByRole('button', { name: 'Đưa Key dự phòng lên' }));
    await waitFor(() => expect(calls('PUT /api/models/anthropic/accounts/order')).toHaveLength(1));
    expect(body('PUT /api/models/anthropic/accounts/order')).toEqual({ ids: ['ab12cd34', 'main'] });
  });

  it('has a ⋯ menu on each card: Đặt làm MAIN, Dùng lại ngay, việc nền, Ngắt kết nối', async () => {
    api.queue('POST /api/models/anthropic/wake', jsonResponse(200, PAGE));
    api.queue('POST /api/models/groq/disconnect', new Response(null, { status: 204 }));
    const user = userEvent.setup();
    renderPage();
    // MAIN has no "Đặt làm MAIN"; its resting key can be used again at once.
    await user.click(await screen.findByRole('button', { name: 'Tuỳ chọn thẻ Anthropic API' }));
    expect(screen.queryByRole('button', { name: 'Đặt làm MAIN' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Dùng lại ngay' }));
    await waitFor(() => expect(calls('POST /api/models/anthropic/wake')).toHaveLength(1));

    await user.click(screen.getByRole('button', { name: 'Tuỳ chọn thẻ Anthropic API' }));
    await user.click(screen.getByRole('button', { name: 'Dùng cho việc nền' }));
    await waitFor(() => expect(calls('PUT /api/models/background')).toHaveLength(1));
    expect(body('PUT /api/models/background')).toEqual({ auto: false, provider: 'anthropic', model: null, effort: 'off' });

    await user.click(screen.getByRole('button', { name: 'Tuỳ chọn thẻ Groq' }));
    expect(screen.queryByRole('button', { name: 'Dùng lại ngay' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Đặt làm MAIN' }));
    await waitFor(() => expect(calls('PUT /api/models/order')).toHaveLength(1));
    expect(body('PUT /api/models/order')).toEqual({ ids: ['groq', 'anthropic'] });

    // Ngắt kết nối asks again first.
    await user.click(screen.getByRole('button', { name: 'Tuỳ chọn thẻ Groq' }));
    await user.click(screen.getByRole('button', { name: 'Ngắt kết nối' }));
    expect(calls('POST /api/models/groq/disconnect')).toHaveLength(0);
    const ask = screen.getByText(/Ngắt kết nối Groq\?/).closest('[role="group"]') as HTMLElement;
    await user.click(within(ask).getByRole('button', { name: 'Ngắt kết nối' }));
    await waitFor(() => expect(calls('POST /api/models/groq/disconnect')).toHaveLength(1));
    expect(await screen.findByText('Đã ngắt kết nối Groq.')).toBeInTheDocument();
  });

  it('picks a model from the live list and an Effort on a card', async () => {
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: /^Model của Anthropic API/ }));
    const pop = screen.getByRole('dialog', { name: 'Model của Anthropic API' });
    expect(await within(pop).findByText('Danh sách lấy trực tiếp từ Anthropic API.')).toBeInTheDocument();
    expect(within(pop).getByRole('button', { name: 'mặc định (claude-opus-5-5)' })).toHaveAttribute('aria-current', 'true');
    await user.click(within(pop).getByRole('button', { name: 'claude-haiku-5-5' }));
    await waitFor(() => expect(calls('PUT /api/models/anthropic/card')).toHaveLength(1));
    expect(body('PUT /api/models/anthropic/card')).toEqual({ model: 'claude-haiku-5-5', effort: 'medium' });

    await user.selectOptions(screen.getByLabelText('Mức suy nghĩ của Anthropic API'), 'high');
    await waitFor(() => expect(calls('PUT /api/models/anthropic/card')).toHaveLength(2));
    expect(body('PUT /api/models/anthropic/card', 1)).toEqual({ model: null, effort: 'high' });
  });

  it('tests a card again and says how many models it read', async () => {
    const user = userEvent.setup();
    renderPage();
    const main = await screen.findByRole('listitem', { name: 'MAIN: Anthropic API' });
    await user.click(within(main).getByRole('button', { name: 'Kiểm tra lại' }));
    expect(await screen.findByText('Kết nối tốt, đọc được 7 model.')).toBeInTheDocument();
  });

  it('connects DeepSeek only after "Tôi đã hiểu" and never keeps the typed key', async () => {
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Kết nối thêm nhà cung cấp (3)' }));
    await user.click(screen.getByRole('button', { name: /^DeepSeek/ }));
    const form = screen.getByRole('group', { name: 'Kết nối DeepSeek' });
    expect(within(form).getByRole('note')).toHaveTextContent(/Trung Quốc/);
    const key = within(form).getByLabelText('Key');
    expect(key).toHaveAttribute('type', 'password');
    await user.type(key, 'sk-deepseek-secret-9999');
    const save = within(form).getByRole('button', { name: 'Kiểm tra và lưu' });
    expect(save).toBeDisabled();
    await user.click(within(form).getByRole('checkbox', { name: 'Tôi đã hiểu' }));
    await user.click(save);
    await waitFor(() => expect(calls('POST /api/models/deepseek/accounts')).toHaveLength(1));
    expect(body('POST /api/models/deepseek/accounts')).toEqual({
      value: 'sk-deepseek-secret-9999',
      label: '',
      expires_at: null,
      ack: true,
    });
    expect(await screen.findByText('Đã kiểm tra và lưu.')).toBeInTheDocument();
    expect(document.body.innerHTML).not.toContain('sk-deepseek-secret-9999');
  });

  it('asks for "Tôi đã hiểu" on a DeepSeek key set from the command line before a new key', async () => {
    // Set with ``eve secret set``: connected, but the China notice was never acknowledged.
    const cli = { ...DEEPSEEK, connected: true, position: 2, accounts: [{ ...KEY, hint: '4444' }] };
    api.queue('GET /api/models/page', jsonResponse(200, { ...PAGE, order: [...PAGE.order, 'deepseek'], cards: [CLAUDE, ANTHROPIC, GROQ, cli, OLLAMA, GATEWAY] }));
    api.queue('PUT /api/models/deepseek/accounts/main/key', jsonResponse(200, KEY));
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Tuỳ chọn của Key ••••4444' }));
    await user.click(screen.getByRole('button', { name: 'Đổi key' }));
    const key = screen.getByLabelText('Key');
    // browsers must not offer to keep the key in their password manager
    expect(key).toHaveAttribute('autocomplete', 'new-password');
    const form = key.closest('form') as HTMLFormElement;
    expect(within(form).getByRole('note')).toHaveTextContent(/Trung Quốc/);
    await user.type(key, 'sk-deepseek-new-5678');
    const save = within(form).getByRole('button', { name: 'Kiểm tra và lưu' });
    expect(save).toBeDisabled();
    await user.click(within(form).getByRole('checkbox', { name: 'Tôi đã hiểu' }));
    await user.click(save);
    await waitFor(() => expect(calls('PUT /api/models/deepseek/accounts/main/key')).toHaveLength(1));
    expect(body('PUT /api/models/deepseek/accounts/main/key')).toEqual({ value: 'sk-deepseek-new-5678', expires_at: null, ack: true });
  });

  it('keeps a way back for the only key of a card once it is switched off (QA1-07)', async () => {
    const off = { ...GROQ, connected: false, position: null, accounts: [{ ...KEY, hint: '3333', enabled: false }] };
    const after = { ...PAGE, order: ['anthropic'], cards: [CLAUDE, ANTHROPIC, off, DEEPSEEK, OLLAMA, GATEWAY] };
    api.queue('PATCH /api/models/groq/accounts/main', jsonResponse(200, off.accounts[0]));
    api.queue('PATCH /api/models/groq/accounts/main', jsonResponse(200, KEY));
    api.queue('GET /api/models/page', jsonResponse(200, PAGE));
    api.queue('GET /api/models/page', jsonResponse(200, after));
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Tuỳ chọn của Key ••••3333' }));
    await user.click(screen.getByRole('button', { name: 'Tắt' }));
    expect(await screen.findByText(/Groq tạm rời Thứ tự dùng; bật lại hoặc gỡ ở "Kết nối thêm nhà cung cấp"/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Kết nối thêm nhà cung cấp (4)' }));
    await user.click(screen.getByRole('button', { name: 'Groq' }));
    const form = screen.getByRole('group', { name: 'Kết nối Groq' });
    expect(within(form).queryByText('Chưa kết nối')).not.toBeInTheDocument();
    await user.click(within(form).getByRole('button', { name: 'Tuỳ chọn của Key ••••3333' }));
    await user.click(within(form).getByRole('button', { name: 'Gỡ' }));
    expect(within(form).getByText(/Gỡ Key ••••3333 khỏi Groq\?/)).toBeInTheDocument();
    await user.click(within(form).getByRole('button', { name: 'Bật' }));
    await waitFor(() => expect(calls('PATCH /api/models/groq/accounts/main')).toHaveLength(2));
    expect(body('PATCH /api/models/groq/accounts/main', 0)).toEqual({ enabled: false });
    expect(body('PATCH /api/models/groq/accounts/main', 1)).toEqual({ enabled: true });
  });

  it('says why a key was refused, in words', async () => {
    api.queue(
      'POST /api/models/deepseek/accounts',
      jsonResponse(422, { error: { code: 'models_test_failed', message: 'bad key', details: { kind: 'auth' } } }),
    );
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Kết nối thêm nhà cung cấp (3)' }));
    await user.click(screen.getByRole('button', { name: /^DeepSeek/ }));
    const form = screen.getByRole('group', { name: 'Kết nối DeepSeek' });
    await user.type(within(form).getByLabelText('Key'), 'sk-wrong');
    await user.click(within(form).getByRole('checkbox', { name: 'Tôi đã hiểu' }));
    await user.click(within(form).getByRole('button', { name: 'Kiểm tra và lưu' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Key sai, hết hạn hoặc đã bị thu hồi.');

    api.queue(
      'POST /api/models/deepseek/accounts',
      jsonResponse(400, {
        error: { code: 'invalid_models_setting', message: 'on the card', details: { reason: 'key_on_card' } },
      }),
    );
    await user.click(within(form).getByRole('button', { name: 'Kiểm tra và lưu' }));
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('Key này đã có trên thẻ.'));
  });

  it('shows the Claude Code ways as radios and a token key with its expiry', async () => {
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Kết nối thêm nhà cung cấp (3)' }));
    await user.click(screen.getByRole('button', { name: /^Claude Code/ }));
    const form = screen.getByRole('group', { name: 'Kết nối Claude Code' });
    // M12 D2-32: no "owner only" line; D2-33: the ways are radios under "Cách kết nối".
    expect(within(form).queryByText(/Chỉ dùng cho cá nhân chủ máy/)).not.toBeInTheDocument();
    expect(within(form).getByRole('group', { name: 'Cách kết nối' })).toBeInTheDocument();
    expect(within(form).getByRole('radio', { name: 'Đăng nhập tài khoản' })).toBeChecked();
    expect(within(form).getByText('Bước 1/2: đăng nhập đầy đủ claude.ai')).toBeInTheDocument();
    expect(within(form).getByRole('button', { name: 'Đăng nhập claude.ai' })).toBeEnabled();
    // Two ways: sign in (first) or paste a token (M12 D2-10).
    await user.click(within(form).getByRole('radio', { name: 'Nhập token key' }));
    expect(within(form).getByRole('radio', { name: 'Nhập token key' })).toBeChecked();
    expect(within(form).getByLabelText('Token')).toHaveAttribute('type', 'password');
    // A token lasts a year: the expiry starts a year from today.
    const expiry = within(form).getByLabelText('Ngày hết hạn') as HTMLInputElement;
    expect(expiry.value).toBe(`${new Date().getFullYear() + 1}${new Date().toISOString().slice(4, 10)}`);
  });

  it('connects Claude in two steps: the claude.ai session first, then the backup token', async () => {
    const link = 'https://claude.ai/oauth/authorize?code=true&state=s1';
    api.queue('POST /api/models/claude_code/login', jsonResponse(200, { state: 'waiting', link, account: null, available: true, run: 'run-0123456789ab' }));
    api.queue(
      'POST /api/models/claude_code/login/code',
      jsonResponse(201, { ...KEY, id: 'main', hint: null, has_key: false, session: true, email: 'trung@example.com', plan: 'Max' }),
    );
    api.queue('POST /api/models/claude_code/signin', jsonResponse(200, { state: 'waiting', link, account: 'main', available: true, run: 'run-abcdef012345' }));
    api.queue('POST /api/models/claude_code/signin/code', jsonResponse(201, { ...KEY, id: 'main', hint: null, expires_at: '2027-11-29', session: true }));
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Kết nối thêm nhà cung cấp (3)' }));
    await user.click(screen.getByRole('button', { name: /^Claude Code/ }));
    const form = screen.getByRole('group', { name: 'Kết nối Claude Code' });
    // Step 1: the full sign-in.
    await user.click(within(form).getByRole('button', { name: 'Đăng nhập claude.ai' }));
    const open = await within(form).findByRole('link', { name: 'Mở trang đăng nhập claude.ai' });
    expect(open).toHaveAttribute('href', link);
    expect(open).toHaveAttribute('rel', 'noopener noreferrer');
    expect(body('POST /api/models/claude_code/login')).toEqual({ label: '' });
    await user.type(within(form).getByLabelText('Dán mã trang claude.ai đưa'), 'GoodCode1234#s1');
    await user.click(within(form).getByRole('button', { name: 'Đăng nhập' }));
    expect(body('POST /api/models/claude_code/login/code')).toEqual({ code: 'GoodCode1234#s1', run: 'run-0123456789ab' });
    // Step 2 starts by itself for that account.
    expect(await within(form).findByText('Bước 1 xong: đã đăng nhập trung@example.com (Max).')).toBeInTheDocument();
    expect(await within(form).findByRole('link', { name: 'Mở trang đăng nhập claude.ai' })).toBeInTheDocument();
    expect(body('POST /api/models/claude_code/signin')).toEqual({ account: 'main' });
    await user.type(within(form).getByLabelText('Dán mã trang claude.ai đưa'), 'GoodCode5678#s2');
    await user.click(within(form).getByRole('button', { name: 'Lấy token' }));
    expect(body('POST /api/models/claude_code/signin/code')).toEqual({ code: 'GoodCode5678#s2', run: 'run-abcdef012345' });
    expect(await screen.findByText('Đã kết nối Claude Code. Token dùng tới 29/11/2027.')).toBeInTheDocument();
  });

  it('says why a code was refused, offers a new link and the token instead', async () => {
    api.queue('POST /api/models/claude_code/login', jsonResponse(200, { state: 'waiting', link: 'https://claude.ai/oauth/authorize?x=1', account: null, available: true, run: 'run-0123456789ab' }));
    api.queue(
      'POST /api/models/claude_code/login/code',
      jsonResponse(422, { error: { code: 'models_signin_failed', message: 'x', details: { reason: 'refused', said: 'OAuth error: Invalid code' } } }),
    );
    api.queue('POST /api/models/claude_code/signin', jsonResponse(200, { state: 'waiting', link: 'https://claude.ai/oauth/authorize?y=1', account: null, available: true, run: 'run-abcdef012345' }));
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Kết nối thêm nhà cung cấp (3)' }));
    await user.click(screen.getByRole('button', { name: /^Claude Code/ }));
    const form = screen.getByRole('group', { name: 'Kết nối Claude Code' });
    await user.click(within(form).getByRole('button', { name: 'Đăng nhập claude.ai' }));
    await user.type(await within(form).findByLabelText('Dán mã trang claude.ai đưa'), 'WrongCode99');
    await user.click(within(form).getByRole('button', { name: 'Đăng nhập' }));
    expect(await within(form).findByRole('alert')).toHaveTextContent(/Claude không nhận mã này.*Invalid code/);
    expect(within(form).queryByRole('link', { name: 'Mở trang đăng nhập claude.ai' })).not.toBeInTheDocument();
    expect(within(form).getByRole('button', { name: 'Đăng nhập claude.ai' })).toBeInTheDocument();
    // "Dùng token thay": the token alone, as before.
    await user.click(within(form).getByRole('button', { name: 'Dùng token thay' }));
    expect(await within(form).findByRole('link', { name: 'Mở trang đăng nhập claude.ai' })).toHaveAttribute('href', 'https://claude.ai/oauth/authorize?y=1');
    expect(body('POST /api/models/claude_code/signin')).toEqual({ label: '' });
  });

  it('shows the claude.ai account of a signed-in Claude Code account, never nagging about a backup token', async () => {
    const plan = card({
      ...CLAUDE,
      connected: true,
      position: 2,
      accounts: [{ ...KEY, id: 'main', label: '', hint: null, has_key: false, expires_at: null, session: true, email: 'trung@example.com', plan: 'Max' }],
    });
    api.queue('GET /api/models/page', jsonResponse(200, { ...PAGE, order: ['anthropic', 'groq', 'claude_code'], cards: [plan, ANTHROPIC, GROQ, DEEPSEEK, OLLAMA, GATEWAY] }));
    api.queue('POST /api/models/claude_code/login', jsonResponse(200, { state: 'waiting', link: 'https://claude.ai/oauth/authorize?x=1', account: 'main', available: true, run: 'run-0123456789ab' }));
    const user = userEvent.setup();
    renderPage();
    expect(await screen.findByText('trung@example.com')).toBeInTheDocument();
    expect(screen.getByText('claude.ai · Max')).toBeInTheDocument();
    // Owner 10/12/2026: a backup token is the user's choice, never pushed (menu item only).
    expect(screen.queryByText(/Chưa có token dự phòng/)).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Tuỳ chọn của trung@example.com' }));
    expect(screen.getByRole('button', { name: 'Lấy token dự phòng' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Đổi tài khoản claude.ai' }));
    expect(await screen.findByRole('link', { name: 'Mở trang đăng nhập claude.ai' })).toBeInTheDocument();
    expect(body('POST /api/models/claude_code/login')).toEqual({ account: 'main' });
  });

  it('gets a new token for one Claude Code account from its menu', async () => {
    const plan = card({ ...CLAUDE, connected: true, position: 2, accounts: [{ ...KEY, id: 'main', label: 'Gói Max', expires_at: '2026-12-03' }] });
    api.queue('GET /api/models/page', jsonResponse(200, { ...PAGE, order: ['anthropic', 'groq', 'claude_code'], cards: [plan, ANTHROPIC, GROQ, DEEPSEEK, OLLAMA, GATEWAY] }));
    api.queue('POST /api/models/claude_code/signin', jsonResponse(200, { state: 'waiting', link: 'https://claude.ai/oauth/authorize?x=1', account: 'main', available: true, run: 'run-0123456789ab' }));
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Tuỳ chọn của Gói Max' }));
    await user.click(screen.getByRole('button', { name: 'Lấy token mới' }));
    expect(await screen.findByRole('link', { name: 'Mở trang đăng nhập claude.ai' })).toBeInTheDocument();
    expect(body('POST /api/models/claude_code/signin')).toEqual({ account: 'main' });
  });

  it('shows the providers as tiles with a logo, in one row, and the ways to connect below', async () => {
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Kết nối thêm nhà cung cấp (3)' }));
    const tiles = screen.getByRole('group', { name: 'Nhà cung cấp' });
    expect(within(tiles).getAllByRole('button').map((b) => b.textContent)).toEqual(['Claude Code', 'DeepSeek', 'OpenAI Compatible']);
    expect(tiles.querySelectorAll('.md-logo')).toHaveLength(3);
    await user.click(within(tiles).getByRole('button', { name: 'OpenAI Compatible' }));
    const form = screen.getByRole('group', { name: 'Kết nối OpenAI Compatible' });
    expect(within(form).getByText('Địa chỉ cổng')).toBeInTheDocument();
    expect(within(form).getByText(/thẻ được thêm vào cuối Thứ tự dùng/)).toBeInTheDocument();
  });

  it('shows the steps to connect Ollama Cloud and Muse beside their key box (v0.1.18)', async () => {
    const cloud = card({ id: 'ollama_cloud', label: 'Ollama Cloud', default_model: '', effort_supported: false });
    const muse = card({ id: 'muse', label: 'Muse', default_model: 'muse-spark-1.3', effort_supported: false });
    api.queue('GET /api/models/page', jsonResponse(200, { ...PAGE, cards: [ANTHROPIC, GROQ, cloud, muse, OLLAMA] }));
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Kết nối thêm nhà cung cấp (2)' }));
    await user.click(screen.getByRole('button', { name: /^Ollama Cloud/ }));
    const form = screen.getByRole('group', { name: 'Kết nối Ollama Cloud' });
    expect(within(form).getByText('Hướng dẫn kết nối')).toBeInTheDocument();
    expect(within(form).getByText(/Settings > API Keys/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /^Muse/ }));
    expect(within(screen.getByRole('group', { name: 'Kết nối Muse' })).getByText(/Vào dev\.meta\.ai/)).toBeInTheDocument();
  });

  it('suggests the Docker bridge only for an address that is not this machine', () => {
    expect(bridgeHost('http://172.18.0.1:11434')).toBe('172.18.0.1');
    expect(bridgeHost('http://localhost:11434')).toBeNull();
    expect(bridgeHost(null)).toBeNull();
  });

  it('signs in to ChatGPT with a code typed at auth.openai.com, never a token', async () => {
    const chatgpt = card({ id: 'chatgpt', label: 'ChatGPT', kind: 'plan', live_list: false, oauth: true, default_model: 'gpt-5.5' });
    api.queue('GET /api/models/page', jsonResponse(200, { ...PAGE, cards: [CLAUDE, chatgpt, ANTHROPIC, GROQ, DEEPSEEK, OLLAMA, GATEWAY] }));
    api.queue('POST /api/models/chatgpt/signin', jsonResponse(200, { state: 'waiting', link: 'https://auth.openai.com/codex/device', account: null, available: true, run: 'run-0123456789ab', user_code: 'ABCD-1234', reason: '' }));
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Kết nối thêm nhà cung cấp (4)' }));
    await user.click(screen.getByRole('button', { name: 'ChatGPT' }));
    const form = screen.getByRole('group', { name: 'Kết nối ChatGPT' });
    expect(within(form).getByRole('note')).toHaveTextContent(
      'Cách đăng nhập này CHƯA CHÍNH THỨC, OpenAI có thể đổi hoặc chặn bất cứ lúc nào và có thể khoá tài khoản dùng sai điều khoản.',
    );
    expect(within(form).queryByLabelText('Token')).not.toBeInTheDocument();
    expect(within(form).queryByRole('radio', { name: 'Nhập token key' })).not.toBeInTheDocument();
    await user.click(within(form).getByRole('button', { name: 'Đăng nhập ChatGPT' }));
    expect(await within(form).findByText('ABCD-1234')).toBeInTheDocument();
    const open = within(form).getByRole('link', { name: 'Mở auth.openai.com' });
    expect(open).toHaveAttribute('href', 'https://auth.openai.com/codex/device');
    expect(open).toHaveAttribute('rel', 'noopener noreferrer');
    expect(body('POST /api/models/chatgpt/signin')).toEqual({ label: '' });
  });

  it('signs in to ChatGPT in the browser: the pasted address goes to the server once', async () => {
    const chatgpt = card({ id: 'chatgpt', label: 'ChatGPT', kind: 'plan', live_list: true, oauth: true, default_model: 'gpt-5.5' });
    api.queue('GET /api/models/page', jsonResponse(200, { ...PAGE, cards: [CLAUDE, chatgpt, ANTHROPIC, GROQ, DEEPSEEK, OLLAMA, GATEWAY] }));
    const link = 'https://auth.openai.com/oauth/authorize?response_type=code&state=s1';
    api.queue('POST /api/models/chatgpt/signin/browser', jsonResponse(200, { state: 'waiting', link, account: null, available: true, run: 'run-0123456789ab', user_code: '', reason: '', way: 'browser' }));
    api.queue('POST /api/models/chatgpt/signin/callback', jsonResponse(422, { error: { code: 'chatgpt_signin_failed', message: 'x', details: { reason: 'paste' } } }));
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Kết nối thêm nhà cung cấp (4)' }));
    await user.click(screen.getByRole('button', { name: 'ChatGPT' }));
    const form = screen.getByRole('group', { name: 'Kết nối ChatGPT' });
    await user.click(within(form).getByRole('radio', { name: /^Qua trình duyệt/ }));
    await user.click(within(form).getByRole('button', { name: 'Đăng nhập ChatGPT' }));
    const open = await within(form).findByRole('link', { name: 'Mở trang đăng nhập' });
    expect(open).toHaveAttribute('href', link);
    expect(open).toHaveAttribute('rel', 'noopener noreferrer');
    expect(body('POST /api/models/chatgpt/signin/browser')).toEqual({ label: '' });
    await user.type(within(form).getByLabelText('Địa chỉ trang cuối'), 'nonsense');
    await user.click(within(form).getByRole('button', { name: 'Hoàn tất đăng nhập' }));
    expect(await within(form).findByRole('alert')).toHaveTextContent('Đây không phải địa chỉ trang cuối');
    // A wrong paste keeps the sign-in waiting, so the owner pastes again.
    expect(within(form).getByLabelText('Địa chỉ trang cuối')).toBeInTheDocument();
    expect(body('POST /api/models/chatgpt/signin/callback')).toEqual({ url: 'nonsense', run: 'run-0123456789ab' });
  });

  it("never shows a browser sign-in link that is not OpenAI's page", async () => {
    const chatgpt = card({ id: 'chatgpt', label: 'ChatGPT', kind: 'plan', live_list: true, oauth: true, default_model: 'gpt-5.5' });
    api.queue('GET /api/models/page', jsonResponse(200, { ...PAGE, cards: [CLAUDE, chatgpt, ANTHROPIC, GROQ, DEEPSEEK, OLLAMA, GATEWAY] }));
    api.queue('POST /api/models/chatgpt/signin/browser', jsonResponse(200, { state: 'waiting', link: 'https://evil.example/x', account: null, available: true, run: 'run-0123456789ab', way: 'browser' }));
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Kết nối thêm nhà cung cấp (4)' }));
    await user.click(screen.getByRole('button', { name: 'ChatGPT' }));
    const form = screen.getByRole('group', { name: 'Kết nối ChatGPT' });
    await user.click(within(form).getByRole('radio', { name: /^Qua trình duyệt/ }));
    await user.click(within(form).getByRole('button', { name: 'Đăng nhập ChatGPT' }));
    expect(await within(form).findByRole('alert')).toHaveTextContent('OpenAI không nhận lần đăng nhập này');
    expect(within(form).queryByRole('link', { name: 'Mở trang đăng nhập' })).not.toBeInTheDocument();
  });

  it('switches the background model to a fixed card', async () => {
    const user = userEvent.setup();
    renderPage();
    expect(await screen.findByText('Model nhẹ: claude-haiku-5-5 · Model vừa: claude-sonnet-5-5')).toBeInTheDocument();
    expect(screen.getByText('Đang chạy trước: Anthropic API · claude-haiku-5-5')).toBeInTheDocument();
    await user.click(screen.getByRole('radio', { name: 'Chọn cố định' }));
    await waitFor(() => expect(calls('PUT /api/models/background')).toHaveLength(1));
    expect(body('PUT /api/models/background')).toEqual({ auto: false, provider: 'anthropic', model: null, effort: 'off' });
  });

  it('names the model picked on the card as the default of a fixed background card (QA1-06)', async () => {
    const page = {
      ...PAGE,
      cards: PAGE.cards.map((c) => (c.id === 'anthropic' ? { ...c, model: 'claude-haiku-5-5' } : c)),
      background: { ...PAGE.background, auto: false, provider: 'anthropic', model: null },
    };
    api.queue('GET /api/models/page', jsonResponse(200, page));
    renderPage();
    const block = (await screen.findByText('Model việc nền', { selector: 'h3' })).closest('section') as HTMLElement;
    expect(within(block).getByText('mặc định (claude-haiku-5-5)')).toBeInTheDocument();
  });

  it('has an Ollama tab that takes the address first', async () => {
    const user = userEvent.setup();
    renderPage();
    const tab = await screen.findByRole('tab', { name: 'Máy riêng (Ollama)' });
    await user.click(tab);
    expect(tab).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByLabelText('Địa chỉ Ollama')).toHaveAttribute('type', 'url');
    // UI-048: the button stays pressable; an empty or malformed address is named under the field.
    await user.click(screen.getByRole('button', { name: 'Kiểm tra và lưu' }));
    expect(screen.getByLabelText('Địa chỉ Ollama')).toHaveAttribute('aria-invalid', 'true');
    expect(screen.getByText('Chưa nhập Địa chỉ Ollama.')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Địa chỉ Ollama'), 'may-chu-ollama');
    await user.click(screen.getByRole('button', { name: 'Kiểm tra và lưu' }));
    expect(screen.getByText(/Đường dẫn chưa đúng dạng/)).toBeInTheDocument();
    expect(calls('PUT /api/models/ollama/endpoint')).toHaveLength(0);
  });

  it('says in the UI language why an address or a key was refused (QA1-08)', () => {
    const refused = (reason: string) => new ApiError(400, 'invalid_models_setting', 'this address is not allowed', null, { reason });
    expect(modelsError(refused('address_blocked'), i18n.t.bind(i18n))).toMatch(/^Địa chỉ này bị chặn/);
    expect(modelsError(refused('key_chars'), i18n.t.bind(i18n))).toMatch(/^Key có dấu cách/);
    // A reason this version has no words for keeps the server's own.
    expect(modelsError(refused('new_one'), i18n.t.bind(i18n))).toBe('Không lưu được: this address is not allowed');
  });

  it('fills in the Ollama address it found, so the owner only presses the button', async () => {
    api.queue('GET /api/models/page', jsonResponse(200, { ...PAGE, ollama_suggested: 'http://172.18.0.1:11434' }));
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('tab', { name: 'Máy riêng (Ollama)' }));
    expect(screen.getByLabelText('Địa chỉ Ollama')).toHaveValue('http://172.18.0.1:11434');
    expect(screen.getByText(/đã điền sẵn địa chỉ/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Kiểm tra và lưu' })).toBeEnabled();
  });

  it('says so when the page cannot be loaded', async () => {
    api.queue('GET /api/models/page', jsonResponse(500, { error: { code: 'internal_error', message: 'x' } }));
    renderPage();
    expect(await screen.findByRole('alert')).toHaveTextContent('Không tải được trang Models.');
  });
});

describe('Models on a phone (v0.1.29)', () => {
  beforeEach(asPhone);

  it('has one row per provider; its Model and keys open in a sheet', async () => {
    const user = userEvent.setup();
    renderPage();
    const row = await screen.findByRole('button', { name: /^Anthropic API/ });
    expect(row).toHaveTextContent('claude-opus-5-5');
    expect(screen.queryByText('Key dự phòng')).not.toBeInTheDocument();
    await user.click(row);
    const sheet = within(screen.getByRole('dialog', { name: 'Anthropic API' }));
    expect(sheet.getAllByText('Key dự phòng').length).toBeGreaterThan(0);
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('keeps a key being typed when the phone is turned, there and back', async () => {
    const turn = asTurningPhone();
    const user = userEvent.setup();
    renderPage();
    const open = async () => {
      await user.click(await screen.findByRole('button', { name: /^Anthropic API/ }));
      await user.click(screen.getByRole('button', { name: /Thêm key/ }));
    };
    const key = () => {
      const box = document.querySelector<HTMLInputElement>('input[type="password"]');
      if (!box) throw new Error('no key box');
      return box;
    };
    await open();
    await user.type(key(), 'dang-go');
    turn(false);
    await waitFor(() => expect(key()).toHaveValue('dang-go'));
    turn(true);
    await waitFor(() => expect(key()).toHaveValue('dang-go'));
    expect(key().closest('[role="dialog"]')).not.toBeNull();
  });

  it('says in the sheet why the background Model was not saved', async () => {
    const user = userEvent.setup();
    renderPage();
    await user.click(await screen.findByRole('button', { name: 'Model việc nền' }));
    const box = screen.getByRole('dialog', { name: 'Model việc nền' });
    api.queue('PUT /api/models/background', jsonResponse(500, { error: { code: 'internal', message: 'x' } }));
    await user.click(within(box).getByRole('radio', { name: /Chọn cố định/ }));
    expect(await within(box).findByRole('alert')).toBeInTheDocument();
  });
});
