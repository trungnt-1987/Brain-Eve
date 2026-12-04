// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Client for /api/models/* (EVE-100): the Models page. Shared by every Brain, so the paths are
// never Brain-prefixed. No key or token ever comes back: an account shows its last four
// characters at most.
import { request } from '../../api';

export type CardKind = 'api' | 'plan' | 'local' | 'gateway';
export type RestKind = 'limit' | 'auth' | 'down' | 'model';

export interface ModelsAccount {
  id: string;
  label: string;
  enabled: boolean;
  has_key: boolean;
  /** Last four characters of the key, or null. */
  hint: string | null;
  /** Plan tokens (Claude Code): the day the token stops working. */
  expires_at: string | null;
  /** The account rests until then after a limit, a sign-in error or an outage. */
  resting_until: string | null;
  resting_kind: RestKind | null;
  /** Claude Code (M12 D2-17): signed in to claude.ai with a full session; its token is the backup. */
  session?: boolean;
  /** The claude.ai account and plan of that session. */
  email?: string;
  plan?: string;
  /** Claude refused the session: runs use the backup token until the next sign-in. */
  session_lost?: boolean;
}

export interface ModelsCard {
  id: string;
  label: string;
  kind: CardKind;
  connected: boolean;
  /** Place in the order of use (0 = MAIN), null when not connected. */
  position: number | null;
  /** Several keys or accounts on one card. */
  multi: boolean;
  needs_endpoint: boolean;
  key_optional: boolean;
  supports_tools: boolean;
  effort_supported: boolean;
  live_list: boolean;
  /** Signs in with the account in a browser (ChatGPT, M12 D2-11): no key to paste. */
  oauth?: boolean;
  /** Where the data goes (DeepSeek): shown before connecting, needs "Tôi đã hiểu". */
  notice: string | null;
  notice_acked: boolean;
  /** Model picked on the card; null: the default model. */
  model: string | null;
  default_model: string;
  effort: string | null;
  endpoint: string | null;
  custom_models: string[];
  accounts: ModelsAccount[];
}

export interface ModelsBackground {
  auto: boolean;
  provider: string | null;
  model: string | null;
  effort: string | null;
  running_provider: string | null;
  running_model: string | null;
  picks: { light: string; mid: string; ladder: string[]; checked_at: string | null } | null;
}

export interface ModelsPageData {
  order: string[];
  main: string | null;
  cards: ModelsCard[];
  background: ModelsBackground;
  /** Put in the Ollama address box while none is saved (the Docker host, else localhost). */
  ollama_suggested?: string | null;
}

export interface ModelRow {
  id: string;
  description: string;
}

export interface ModelList {
  models: ModelRow[];
  /** Read from the provider just now (or within five minutes); false: the built-in list. */
  live: boolean;
  error: string | null;
}

const card = (id: string) => `/api/models/${encodeURIComponent(id)}`;
const account = (id: string, acc: string) => `${card(id)}/accounts/${encodeURIComponent(acc)}`;

export function getModelsPage(): Promise<ModelsPageData> {
  return request<ModelsPageData>('GET', '/api/models/page');
}

/** The card's models; ``refresh`` reads them from the provider again (rate limited). */
export function listCardModels(id: string, refresh = false): Promise<ModelList> {
  return request<ModelList>('GET', `${card(id)}/models${refresh ? '?refresh=true' : ''}`);
}

export interface AccountIn {
  value: string;
  label?: string;
  expires_at?: string | null;
  ack?: boolean;
}

/** Add a key or plan token: the server tests it first and saves it only when the test passes. */
export function addAccount(id: string, body: AccountIn): Promise<ModelsAccount> {
  return request<ModelsAccount>('POST', `${card(id)}/accounts`, body);
}

export function changeKey(
  id: string,
  acc: string,
  body: { value: string; expires_at?: string | null; ack?: boolean },
): Promise<ModelsAccount> {
  return request<ModelsAccount>('PUT', `${account(id, acc)}/key`, body);
}

export function patchAccount(
  id: string,
  acc: string,
  body: { enabled?: boolean; label?: string },
): Promise<ModelsAccount> {
  return request<ModelsAccount>('PATCH', account(id, acc), body);
}

export function removeAccount(id: string, acc: string): Promise<void> {
  return request<undefined>('DELETE', account(id, acc));
}

export function orderAccounts(id: string, ids: string[]): Promise<ModelsPageData> {
  return request<ModelsPageData>('PUT', `${card(id)}/accounts/order`, { ids });
}

/** "Kiểm tra lại": test the card as saved. */
export function testCard(id: string): Promise<{ ok: boolean; models: number }> {
  return request<{ ok: boolean; models: number }>('POST', `${card(id)}/test`);
}

/** New order of use; the first card becomes MAIN. */
export function setOrder(ids: string[]): Promise<ModelsPageData> {
  return request<ModelsPageData>('PUT', '/api/models/order', { ids });
}

export function setCardSetting(
  id: string,
  body: { model: string | null; effort: string | null },
): Promise<ModelsPageData> {
  return request<ModelsPageData>('PUT', `${card(id)}/card`, body);
}

export function setBackground(body: {
  auto: boolean;
  provider: string | null;
  model: string | null;
  effort: string | null;
}): Promise<ModelsPageData> {
  return request<ModelsPageData>('PUT', '/api/models/background', body);
}

/** Address (and key, and model names) of Ollama or a gateway, tested first. */
export function setEndpoint(
  id: string,
  body: { url: string; key?: string | null; models?: string[] },
): Promise<ModelList> {
  return request<ModelList>('PUT', `${card(id)}/endpoint`, body);
}

/** "Kết nối Claude" (part (c)): where the running ``claude setup-token`` is. */
export interface SignInState {
  /** ``idle``, ``waiting`` (the link is open), ``ended`` or (ChatGPT) ``done``. */
  state: 'idle' | 'waiting' | 'ended' | 'done';
  link: string;
  account: string | null;
  /** Whether the server can run ``claude setup-token`` (else the owner pastes a token). */
  available: boolean;
  /** The sign-in's id: the box sends it back, so it only ever acts on its own sign-in. */
  run: string;
  /** ChatGPT: the code to type at ``link``. */
  user_code?: string;
  /** ChatGPT: why the sign-in ended. */
  reason?: string;
  /** ChatGPT: ``device`` (type ``user_code`` at ``link``) or ``browser`` (sign in at ``link``). */
  way?: 'device' | 'browser';
}

/** Run ``claude setup-token`` on the server; with ``account`` its token replaces that one's. */
export function startSignin(id: string, body: { account?: string; label?: string }): Promise<SignInState> {
  return request<SignInState>('POST', `${card(id)}/signin`, body);
}

/** The code claude.ai showed: the token is tested and saved, never sent back. */
export function sendSigninCode(id: string, code: string, run: string): Promise<ModelsAccount> {
  return request<ModelsAccount>('POST', `${card(id)}/signin/code`, { code, run });
}

/** ChatGPT "qua trình duyệt" (M12 D2-39): the link to OpenAI's own sign-in page. */
export function startBrowserSignin(id: string, body: { account?: string; label?: string }): Promise<SignInState> {
  return request<SignInState>('POST', `${card(id)}/signin/browser`, body);
}

/** The address the browser ended on (localhost:1455/auth/callback?code=…): the server saves the account. */
export function sendSigninCallback(id: string, url: string, run: string): Promise<SignInState> {
  return request<SignInState>('POST', `${card(id)}/signin/callback`, { url, run });
}

export function signinState(id: string, run: string): Promise<SignInState> {
  // A look every few seconds is not the owner at work: it must not hold off the auto-lock.
  return request<SignInState>('GET', `${card(id)}/signin?run=${encodeURIComponent(run)}`, undefined, { background: true });
}

export function stopSignin(id: string, run: string): Promise<undefined> {
  return request<undefined>('DELETE', `${card(id)}/signin?run=${encodeURIComponent(run)}`);
}

/** "Ngắt kết nối" in a card's menu: every key or token (and address) of the card goes. */
export function disconnectCard(id: string): Promise<void> {
  return request<undefined>('POST', `${card(id)}/disconnect`);
}

/** "Dùng lại ngay": the card's keys stop resting. */
export function wakeCard(id: string): Promise<ModelsPageData> {
  return request<ModelsPageData>('POST', `${card(id)}/wake`);
}

export function removeEndpoint(id: string): Promise<void> {
  return request<undefined>('DELETE', `${card(id)}/endpoint`);
}

/** Models pulled on the Ollama host (names only). */
export function listOllamaModels(): Promise<string[]> {
  return request<string[]>('GET', '/api/models/ollama/models');
}

/** "Kết nối Claude" step 1 (M12 D2-17): the full claude.ai sign-in (``claude auth login``). */
export function startLogin(id: string, body: { account?: string; label?: string }): Promise<SignInState> {
  return request<SignInState>('POST', `${card(id)}/login`, body);
}

/** The code claude.ai showed: the session is saved and the account comes back. */
export function sendLoginCode(id: string, code: string, run: string): Promise<ModelsAccount> {
  return request<ModelsAccount>('POST', `${card(id)}/login/code`, { code, run });
}

export function loginState(id: string, run: string): Promise<SignInState> {
  return request<SignInState>('GET', `${card(id)}/login?run=${encodeURIComponent(run)}`, undefined, { background: true });
}

export function stopLogin(id: string, run: string): Promise<undefined> {
  return request<undefined>('DELETE', `${card(id)}/login?run=${encodeURIComponent(run)}`);
}
