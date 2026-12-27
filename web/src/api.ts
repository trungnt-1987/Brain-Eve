// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Minimal client for the Eve API. Cookies are HttpOnly and same-origin; state-changing
// requests carry the per-session CSRF token returned by /api/auth/login and /session.
import i18next from 'i18next';

import { isGatewayDown, reportFailure, reportResponse } from './pwa/connection';
import { follow } from './sending';

export interface SessionInfo {
  username: string;
  role: string;
  csrf_token: string;
  /** The server locked this session; only unlock, lock and sign-out work until it opens. */
  locked: boolean;
  /** A PIN is set for this account (one PIN for every device). */
  pin_set: boolean;
  /** The PIN can open this session now (set, and quick unlock is on). */
  pin_unlock: boolean;
  /** Minutes without use before the session locks. */
  lock_minutes: number;
  /** Days after a full sign-in during which the PIN works; 0 = PIN unlock is off. */
  quick_unlock_days: number;
  /** Name shown for the account; empty = the sign-in name (M12 D2-31). */
  display_name?: string;
  /** Where the profile picture is served; null = the letter avatar. */
  avatar_url?: string | null;
  /** Sign-in asks for a code from the authenticator app (optional since v0.0.3 Đợt 5, 5B). */
  two_factor?: boolean;
  /** Unused recovery codes; 0 while two-factor is off. */
  recovery_left?: number;
  /** Show the welcome screen (new account, not finished or skipped yet). */
  welcome?: boolean;
  /** The installer made the password: suggest changing it. */
  generated_password?: boolean;
  /** This session is the window of Eve for Windows (ADR 0029), signed in by Windows' account. */
  desktop?: boolean;
  /** Eve for Windows before the first PIN: no PIN and no password, nothing to confirm with. */
  no_secret?: boolean;
  /** Eve for Windows was never used: show its three first steps. */
  first_run?: boolean;
}

/** Answer of the calls that hand out recovery codes, shown once. */
export interface RecoveryCodesResult extends SessionInfo {
  recovery_codes: string[];
}

export interface TwoFactorStart {
  secret: string;
  uri: string;
  /** The URI as an SVG QR code in a data: URL. */
  qr: string;
}

/** What the server said about the session on some request: it locked, or it is gone. */
export type AuthEvent = 'locked' | 'ended';
type AuthListener = (event: AuthEvent) => void;
const authListeners = new Set<AuthListener>();

/** Hear when any API call finds the session locked (423) or ended (401). */
export function onAuthEvent(listener: AuthListener): () => void {
  authListeners.add(listener);
  return () => authListeners.delete(listener);
}

export function notifyAuth(event: AuthEvent): void {
  for (const listener of authListeners) listener(event);
}

const goneListeners = new Set<() => void>();

/** Hear when the Brain this page shows is gone: deleted in another tab or on another device. */
export function onBrainGone(listener: () => void): () => void {
  goneListeners.add(listener);
  return () => goneListeners.delete(listener);
}

// Answers from these paths are about the form being filled in, not about the session.
const AUTH_FORM_PATHS = ['/api/auth/login', '/api/auth/unlock', '/api/auth/session'];

let lastActivitySent = 0;

/** When a request the owner caused last reached the server (it counts as activity). */
export function lastActivity(): number {
  return lastActivitySent;
}

export interface RequestOptions {
  /** Not caused by the owner (polls, reconnects): does not keep the session from locking. */
  background?: boolean;
  /** The page is closing: let the browser finish the request after it (no body over 64 KB). */
  keepalive?: boolean;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly retryAfter: number | null;
  /** `error.details` from the API envelope, e.g. limits used to fill a translated message. */
  readonly details: Record<string, unknown>;

  constructor(
    status: number,
    code: string,
    message: string,
    retryAfter: number | null,
    details: Record<string, unknown> = {},
  ) {
    super(message);
    this.status = status;
    this.code = code;
    this.retryAfter = retryAfter;
    this.details = details;
  }
}

let csrfToken: string | null = null;

// -- which Brain (EVE-092, ADR 0012) ---------------------------------------------------------
// Every Brain has its own data; the server takes the Brain from the URL: /api/b/<id>/...,
// /ws/b/<id>/... The page sets the Brain once at start (it comes from the page URL), and
// request() adds it, so callers keep writing "/api/chat/...".

/** API groups that belong to the whole server, never to one Brain (same list as the server). */
const CORE_API = ['/api/auth', '/api/brains', '/api/models', '/api/push', '/api/health', '/api/system', '/api/backup'];
const BRAIN_ID = /^[a-z0-9]{8}$/;
let brainId: string | null = null;

export function setBrain(id: string | null): void {
  if (id !== null && !BRAIN_ID.test(id)) throw new Error('invalid Brain id');
  brainId = id;
}

export function currentBrain(): string | null {
  return brainId;
}

function underPrefix(path: string, prefix: string): boolean {
  return path === prefix || path.startsWith(`${prefix}/`) || path.startsWith(`${prefix}?`);
}

/** ``path`` with the current Brain in it, for API, WebSocket and event-stream URLs. */
export function brainPath(path: string): string {
  if (brainId === null) return path;
  for (const root of ['/api', '/ws']) {
    if (!underPrefix(path, root)) continue;
    if (root === '/api' && CORE_API.some((p) => underPrefix(path, p))) return path;
    const rest = path.slice(root.length);
    if (rest.startsWith('/b/')) return path;
    return `${root}/b/${brainId}${rest}`;
  }
  return path;
}

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

/** What to say of a refused answer that carries no words of Eve's. HTTP/2 has no status text, so an
 * answer that is not Eve's own (a proxy or tunnel page) used to give an empty message and a banner
 * that said only "Chưa làm được:" (v0.1.23). 502, 503 and 504 from a proxy mean that Eve behind it
 * is stopped for a moment: an update, a restart. */
export function plainMessage(response: Response): string {
  if ([502, 503, 504].includes(response.status) && isGatewayDown(response)) return i18next.t('common.restarting');
  return response.statusText || `HTTP ${response.status}`;
}

/** The ApiError for a refused answer; tells the shell when the session locked or ended. */
async function toApiError(response: Response, path: string): Promise<ApiError> {
  let code = 'http_error';
  let message = plainMessage(response);
  let details: Record<string, unknown> = {};
  try {
    const data = (await response.json()) as {
      error?: { code?: string; message?: string; details?: Record<string, unknown> };
    };
    code = data.error?.code ?? code;
    message = data.error?.message || message;
    details = data.error?.details ?? details;
  } catch {
    // body was not JSON (for example a proxy refusing a large body); keep the defaults. Name the
    // sender when it is a tunnel or proxy, so the owner can tell it from an answer of Eve's.
    const via = response.headers.get('server');
    if (via && /cloudflare/i.test(via)) message = `${message} (Cloudflare)`;
  }
  if (code === 'brain_not_found' && brainPath(path) !== path) {
    message = i18next.t('brains.gone.text');
    for (const listener of goneListeners) listener();
  }
  const retry = response.headers.get('Retry-After');
  const formPath = AUTH_FORM_PATHS.some((p) => path.startsWith(p));
  if (response.status === 423) notifyAuth('locked');
  else if (response.status === 401 && code === 'unauthenticated' && !formPath) notifyAuth('ended');
  return new ApiError(response.status, code, message, retry ? Number(retry) : null, details);
}

/** The longest wait (seconds) after which a read refused with 429 is tried once more. */
const RETRY_AFTER_MAX_S = 10;

export function request<T>(method: string, path: string, body?: unknown, options: RequestOptions = {}): Promise<T> {
  const answer = send<T>(method, path, body, options);
  return method === 'GET' || options.background ? answer : follow(answer);
}

async function send<T>(method: string, path: string, body: unknown, options: RequestOptions): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (method !== 'GET' && csrfToken) headers['X-CSRF-Token'] = csrfToken;
  if (options.background) headers['X-Eve-Background'] = '1';
  else lastActivitySent = Date.now();
  let response: Response;
  for (let attempt = 0; ; attempt += 1) {
    try {
      response = await fetch(brainPath(path), {
        method,
        headers,
        credentials: 'same-origin',
        body: body === undefined ? undefined : JSON.stringify(body),
        ...(options.keepalive ? { keepalive: true } : {}),
      });
    } catch (error) {
      reportFailure(error);
      throw error;
    }
    // "Too many requests" on a read: wait the few seconds the server asks for and read once more,
    // so a busy minute shows the list a moment late instead of an error (v0.1.6). Writes are
    // never repeated on their own.
    const wait = Number(response.headers.get('Retry-After'));
    if (response.status === 429 && method === 'GET' && attempt === 0 && wait > 0 && wait <= RETRY_AFTER_MAX_S) {
      await new Promise((resolve) => setTimeout(resolve, wait * 1000));
      continue;
    }
    break;
  }
  reportResponse(response);
  if (!response.ok) throw await toApiError(response, path);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/** Send raw bytes (a piece of a file) as the request body; the answer is JSON. */
export function requestBytes<T>(...args: Parameters<typeof sendBytes>): Promise<T> {
  return follow(sendBytes<T>(...args));
}

async function sendBytes<T>(
  method: string,
  path: string,
  body: Blob,
  signal?: AbortSignal,
  contentType = 'application/octet-stream',
  /** Not caused by the owner (the sound of a running recording): the session may still lock. */
  background = false,
): Promise<T> {
  const headers: Record<string, string> = {
    Accept: 'application/json',
    'Content-Type': contentType,
  };
  if (csrfToken) headers['X-CSRF-Token'] = csrfToken;
  if (background) headers['X-Eve-Background'] = '1';
  else lastActivitySent = Date.now();
  let response: Response;
  try {
    response = await fetch(brainPath(path), { method, headers, credentials: 'same-origin', body, signal });
  } catch (error) {
    reportFailure(error);
    throw error;
  }
  reportResponse(response);
  if (!response.ok) throw await toApiError(response, path);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/** POST JSON and get audio back (Đọc to, v0.0.3 Đợt 5, 5E). */
export async function requestAudio(path: string, body: unknown, signal?: AbortSignal): Promise<Blob> {
  const headers: Record<string, string> = { Accept: 'audio/*', 'Content-Type': 'application/json' };
  if (csrfToken) headers['X-CSRF-Token'] = csrfToken;
  lastActivitySent = Date.now();
  let response: Response;
  try {
    response = await fetch(brainPath(path), {
      method: 'POST',
      headers,
      credentials: 'same-origin',
      body: JSON.stringify(body),
      signal,
    });
  } catch (error) {
    reportFailure(error);
    throw error;
  }
  reportResponse(response);
  if (!response.ok) throw await toApiError(response, path);
  return response.blob();
}

export async function getSession(): Promise<SessionInfo | null> {
  try {
    const info = await request<SessionInfo>('GET', '/api/auth/session');
    setCsrfToken(info.csrf_token);
    return info;
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null;
    throw error;
  }
}

/** Sign in. ``totp`` is only needed when the account has two-factor on: without it a right
 * password answers ``totp_required`` and the page asks for the code. */
export async function login(username: string, password: string, totp = ''): Promise<SessionInfo> {
  const info = await request<SessionInfo>('POST', '/api/auth/login', { username, password, totp });
  setCsrfToken(info.csrf_token);
  return info;
}

/** "Quên mật khẩu?": a recovery code of the two-factor sign-in sets a new password. */
export async function recoverPassword(username: string, recoveryCode: string, newPassword: string): Promise<void> {
  await request('POST', '/api/auth/password/recover', {
    username,
    recovery_code: recoveryCode,
    new_password: newPassword,
  });
}

function keep(info: SessionInfo): SessionInfo {
  setCsrfToken(info.csrf_token);
  return info;
}

/** Step 1 of "Bật xác thực 2 lớp": the password, then a new secret to scan. */
export function startTwoFactor(password: string): Promise<TwoFactorStart> {
  return request<TwoFactorStart>('POST', '/api/auth/2fa/start', { password });
}

/** Step 2: a code from the new secret turns two-factor on; recovery codes come back once. */
export async function enableTwoFactor(totp: string): Promise<RecoveryCodesResult> {
  const info = await request<RecoveryCodesResult>('POST', '/api/auth/2fa/enable', { totp });
  setCsrfToken(info.csrf_token);
  return info;
}

/** Turn two-factor off with the password and a current code or a recovery code. */
export async function disableTwoFactor(password: string, totp: string): Promise<SessionInfo> {
  return keep(await request<SessionInfo>('POST', '/api/auth/2fa/disable', { password, totp }));
}

/** A new set of recovery codes after the password; the old set stops working. */
export async function renewRecoveryCodes(password: string): Promise<RecoveryCodesResult> {
  const info = await request<RecoveryCodesResult>('POST', '/api/auth/2fa/recovery', { password });
  setCsrfToken(info.csrf_token);
  return info;
}

/** The welcome screen was finished or skipped. */
export async function finishWelcome(): Promise<SessionInfo> {
  return keep(await request<SessionInfo>('POST', '/api/auth/welcome/done'));
}

/** Lock this session now (the Khoá button, or the idle timer). */
export function lockSession(): Promise<void> {
  return request<undefined>('POST', '/api/auth/lock');
}

export async function unlockWithPin(pin: string): Promise<SessionInfo> {
  return keep(await request<SessionInfo>('POST', '/api/auth/unlock', { pin }));
}

/** Open a locked session with the password alone (M12, owner 03/12: no TOTP code). */
export async function unlockWithPassword(password: string): Promise<SessionInfo> {
  return keep(await request<SessionInfo>('POST', '/api/auth/unlock', { password }));
}

/** Tell the server the owner is using the page, when no other request did lately. */
export function reportActivity(): Promise<void> {
  return request<undefined>('POST', '/api/auth/activity');
}

export function setPin(pin: string, totp: string): Promise<void> {
  return request<undefined>('PUT', '/api/auth/pin', { pin, totp });
}

/** Switch PIN unlock off; no code (M12, owner 03/12). */
export function removePin(): Promise<void> {
  return request<undefined>('POST', '/api/auth/pin/remove', {});
}

/** Save the auto-lock time; 0 switches it off (M12). */
export async function saveLockMinutes(minutes: number): Promise<SessionInfo> {
  return keep(await request<SessionInfo>('PUT', '/api/auth/preferences', { lock_minutes: minutes }));
}

// -- screen layout (M9 PR3), one for every device -----------------------------------------

export interface SavedCard {
  id: string;
  span: number;
  hidden: boolean;
  /** Height in square cells (version 2); missing or null: as tall as the content (M9.2). */
  rows?: number | null;
}

/** Parts above the Overview cards the owner can switch off (M9.2). */
export interface SavedParts {
  greeting: boolean;
  ask: boolean;
}

export interface UiLayout {
  /** 1: spans in twelfths; 2: spans in 24ths on square cells (M9.2). */
  version: 1 | 2;
  overview: SavedCard[] | null;
  overview_parts?: SavedParts | null;
}

export function getLayout(): Promise<UiLayout> {
  return request<UiLayout>('GET', '/api/auth/layout');
}

export function saveLayout(overview: SavedCard[], parts?: SavedParts): Promise<UiLayout> {
  return request<UiLayout>('PUT', '/api/auth/layout', { version: 2, overview, overview_parts: parts ?? null });
}

// -- display choices (M9.2), one for every device ---------------------------------------------

export type DateFormat = 'dmy' | 'ymd' | 'mdy' | 'dmy_dot';
export type Palette = 'eve' | 'forest' | 'amber' | 'violet' | 'ocean' | 'dusk';

/** What the server keeps; ``null`` means "the default". */
export interface DisplayPrefs {
  version: 1;
  language: 'vi' | 'en' | null;
  date_format: DateFormat | null;
  hour12: boolean | null;
  timezone: string | null;
  palette: Palette | null;
  /** The Second Brain graph; false shows the list only (v0.0.3 2D). */
  graph?: boolean | null;
}

export interface DisplayResponse extends DisplayPrefs {
  /** EVE_TIMEZONE, used while no time zone is chosen. */
  server_timezone: string;
}

export function getDisplay(): Promise<DisplayResponse> {
  return request<DisplayResponse>('GET', '/api/auth/display', undefined, { background: true });
}

/** Change only the fields named; the server keeps the rest (null resets one field). */
export function saveDisplay(change: Partial<Omit<DisplayPrefs, 'version'>>): Promise<DisplayResponse> {
  return request<DisplayResponse>('PATCH', '/api/auth/display', change);
}

export async function logout(): Promise<void> {
  try {
    await request<undefined>('POST', '/api/auth/logout');
  } finally {
    setCsrfToken(null);
  }
}

// ---- Providers and chat (M2) ------------------------------------------------------------

export interface ProviderInfo {
  id: string;
  label: string;
  default_model: string;
  context_window: number;
  supports_tools: boolean;
  offline: boolean;
  configured: boolean;
  note: string | null;
  /** Models for the model menu, fastest first (M9 PR4); always holds the default. */
  models?: string[];
  /** Whether the provider takes a thinking level from the Effort slider (M9 PR4). */
  effort?: boolean;
  /** ``api``, ``plan``, ``local`` or ``gateway``, as on the Models page (EVE-100). */
  kind?: string;
  /** Effort set on the card on the Models page; null: the provider's own (round 14 C3). */
  card_effort?: string | null;
  /** A local card that did not answer; Eve tries it again until it does (table (a) B2). */
  down?: boolean;
}

export interface ProviderList {
  /** MAIN: the first card of the order of use. */
  default: string;
  providers: ProviderInfo[];
  /** Connected cards, MAIN first, then the fallbacks (EVE-100). */
  order?: string[];
  /** Whether Eve may call tools in a chat at all (server switch, off since 26/11). */
  tools_enabled?: boolean;
}

/** Why another card answered (EVE-100): the chat's card is out of quota, resting, not
 * connected, or its key failed. */
export interface Reroute {
  from: string;
  to: string;
  model: string | null;
  reason: string;
}

export interface Conversation {
  id: string;
  title: string;
  /** The chat's own card; null: the chat follows the order of the Models page. */
  provider: string | null;
  model: string | null;
  has_summary: boolean;
  /** The project the chat belongs to (EVE-095), or null. */
  project_id?: string | null;
  /** Pinned chats stay at the top of the list (M9 PR4). */
  pinned?: boolean;
  /** Archived chats leave the list but keep their messages (M9 PR4). */
  archived?: boolean;
  /** An answer came in that the owner has not had on screen yet (M9 PR4). */
  unread?: boolean;
  /** The local card the chat left after it failed: the way back is offered once it answers
   * again (table (a) B2). */
  left_local?: string | null;
  /** ``agent:<slug>``, ``workflow:<slug>`` or ``core``: the chat is on the Trợ lý page. */
  persona?: string | null;
  /** The tool mode an assistant's chat keeps (v0.1.16 #14); null: none stored yet. */
  tool_mode?: 'off' | 'readonly' | 'safe' | 'full' | null;
  created_at: string;
  updated_at: string;
}

/** A Second Brain note the answer was given (memory or skill); never the note's text. */
export interface ContextNote {
  /** ``note``: the note the owner attached to the question ("Hỏi Eve về ghi chú này"). */
  kind: 'note' | 'memory' | 'skill';
  path: string;
  title: string;
  learned?: boolean;
}

export interface ChatMessage {
  id: number;
  role: 'user' | 'assistant';
  content: string;
  provider: string | null;
  model: string | null;
  input_tokens: number;
  output_tokens: number;
  tokens_estimated: boolean;
  status: 'complete' | 'cancelled' | 'error';
  /** Project chats: the documents used and memories saved; failed answers: the error code. */
  meta?: {
    sources?: { document_id: string; name: string; kind: 'file' | 'note'; parts: number[] }[];
    memories?: { status: 'saved' | 'proposed'; id: string; text: string }[];
    /** Failed answers: the error code, e.g. "provider_unavailable". */
    error?: string;
    /** Failed answers on a card: its kind of failure (limit, auth, down, model, request, other). */
    error_kind?: string;
    /** Failed answers on a card: the provider's own reason, masked and short (M12). */
    error_detail?: string;
    /** Failed answers on a card: the provider's HTTP status, when it answered with one. */
    error_status?: number;
    /** Second Brain notes the answer was given (M9 PR4). */
    context?: ContextNote[];
    /** Tools the answer used: names and outcomes only (M9 PR4). */
    tools?: { name: string; status: string }[];
    /** Another card answered than the chat's first one, and why (EVE-100). */
    reroute?: Reroute[];
    /** Failed answers on a local card: that card, so the chat asks to go to the cloud (B2). */
    local?: string;
    /** Changes a tool made for this answer, each with "Hoàn tác" (v0.0.3 B3). */
    receipts?: ChatReceipt[];
    /** Guide files the answer was based on, from "Hướng dẫn sử dụng Eve" (v0.1.0). */
    help?: { file: string; title: string; headings: string[] }[];
    /** The last checklist of "Kế hoạch việc dài" in this answer (v0.1.0). */
    plan?: { text: string; status: 'pending' | 'in_progress' | 'completed' }[];
    /** The answer said it remembered or forgot something but nothing changed (v0.0.3 Đợt 5). */
    memory_claim?: boolean;
    /** Files attached to this question (v0.0.3 Wiki); pictures too (5D). */
    attachments?: ChatAttachment[];
    /** Pictures Eve drew for this answer (5D). */
    images?: ChatAttachment[];
    /** A report of a goal the assistant works on (v0.0.3 Q4). */
    goal?: { id: number; revision: number; report: string };
    /** This question was asked with "/plan": the answer only read and proposed (v0.1.0). */
    chat_plan?: boolean;
    /** One round of "/goal" (v0.1.0); "auto" is a round Eve started by itself. */
    chat_goal?: { round: number; auto: boolean; state?: string; note?: string };
    /** A message the assistant sent by itself with Auto on (v0.0.3 Q4). */
    auto?: { kind: string };
    /** Words the owner added while the answer was running (ChatGPT through Codex, 5C). */
    steered?: boolean;
  } | null;
  created_at: string;
}

export interface SearchHit {
  message_id: number;
  conversation_id: string;
  conversation_title: string;
  role: string;
  snippet: { text: string; match: boolean }[];
  created_at: string;
  project_id?: string | null;
}

export function listProviders(): Promise<ProviderList> {
  return request<ProviderList>('GET', '/api/models');
}

/**
 * The owner's chats: ``all``, ``none`` (outside every project) or one project's (its id).
 * The chat screen picks one in its project menu (feedback 26/11).
 */
/** Chats of a scope ("all", "none" or a project id); with ``archived`` only the archived ones. */
/** ``persona``: the chats of one assistant, workflow or Eve Core (Trợ lý page); without it
 * only the main chats, which belong to none of them. */
/** ``personaScope`` (an assistant's history filter, #15): null for every chat, 'none' for the
 * chats outside projects, else a project id; the server filters, so a project's chats are all
 * there even past the newest 100 (QA W4). */
/** ``offset`` skips the chats before it: the server gives CHATS_PAGE at a time (QA2-04). */
export const CHATS_PAGE = 100;

export function listConversations(
  scope = 'none',
  archived = false,
  persona?: string,
  personaScope: string | null = null,
  offset = 0,
): Promise<Conversation[]> {
  const part = `?limit=${CHATS_PAGE}${offset ? `&offset=${offset}` : ''}`;
  if (persona) {
    const filter =
      personaScope === null
        ? ''
        : personaScope === 'none'
          ? '&outside_projects=true'
          : `&project_id=${encodeURIComponent(personaScope)}`;
    const q = `${part}&persona=${encodeURIComponent(persona)}${archived ? '&archived=true' : ''}${filter}`;
    return request<Conversation[]>('GET', `/api/chat/conversations${q}`);
  }
  const query =
    scope === 'all'
      ? part
      : scope === 'none'
        ? `${part}&outside_projects=true`
        : `${part}&project_id=${encodeURIComponent(scope)}`;
  return request<Conversation[]>('GET', `/api/chat/conversations${query}${archived ? '&archived=true' : ''}`);
}

/** One project of an assistant's history (QA W4): ``project_id`` null is "outside projects";
 * ``count`` and ``unread`` are the chats that are not archived, over all of them. */
export interface PersonaProjectCount {
  project_id: string | null;
  count: number;
  unread: number;
  archived: number;
}

export function personaProjectCounts(persona: string): Promise<PersonaProjectCount[]> {
  return request<PersonaProjectCount[]>('GET', `/api/chat/persona-projects?persona=${encodeURIComponent(persona)}`);
}

export function getConversation(conversationId: string): Promise<Conversation> {
  return request<Conversation>('GET', `/api/chat/conversations/${encodeURIComponent(conversationId)}`);
}

/** Messages in time order; ``page`` reads up to ``limit`` messages before ``beforeId``. */
export function listMessages(
  conversationId: string,
  page?: { limit: number; beforeId?: number },
): Promise<ChatMessage[]> {
  const query = page
    ? `?limit=${page.limit}${page.beforeId !== undefined ? `&before_id=${page.beforeId}` : ''}`
    : '';
  return request<ChatMessage[]>(
    'GET',
    `/api/chat/conversations/${encodeURIComponent(conversationId)}/messages${query}`,
  );
}

export function updateConversation(
  conversationId: string,
  patch: {
    title?: string;
    /** '' unpins the chat: it follows the order of the Models page again. */
    provider?: string;
    model?: string;
    pinned?: boolean;
    archived?: boolean;
    unread?: boolean;
  },
): Promise<Conversation> {
  return request<Conversation>(
    'PATCH',
    `/api/chat/conversations/${encodeURIComponent(conversationId)}`,
    patch,
  );
}

export function deleteConversation(conversationId: string): Promise<void> {
  return request<undefined>('DELETE', `/api/chat/conversations/${encodeURIComponent(conversationId)}`);
}

export interface CompactResult {
  summarized: number;
  kept: number;
  model: string | null;
}

/** "/compact": summarise the chat now; the newest two messages stay as they are. */
export function compactConversation(conversationId: string): Promise<CompactResult> {
  return request<CompactResult>('POST', `/api/chat/conversations/${encodeURIComponent(conversationId)}/compact`);
}

export interface UsageTotals {
  input: number;
  output: number;
  turns: number;
  estimated: boolean;
}

export interface ChatUsage {
  today: UsageTotals;
  total: UsageTotals;
  models: { model: string; input: number; output: number }[];
}

/** "/usage": tokens since the start of the caller's day and in all. */
export function chatUsage(since: Date): Promise<ChatUsage> {
  return request<ChatUsage>('GET', `/api/chat/usage?since=${encodeURIComponent(since.toISOString())}`);
}

/** ``persona``: only that assistant's chats, by title (role "title") and by message (#15). */
export function searchMessages(query: string, persona?: string): Promise<SearchHit[]> {
  const scope = persona ? `&persona=${encodeURIComponent(persona)}` : '';
  return request<SearchHit[]>('GET', `/api/chat/search?q=${encodeURIComponent(query)}${scope}`);
}

/** One change a tool made in a chat: what it did, and whether the owner took it back. */
export interface ChatReceipt {
  tool: string;
  label: string;
  undo?: { kind: string; sha?: string; id?: string } | null;
  undone?: boolean;
  /** A page the tool made (a Google Doc, v0.1.35): opened or copied from the line. */
  link?: { title: string; url: string } | null;
}

/** A file staged for a question: its text is read on the server; images come later. */
export interface ChatAttachment {
  id: string;
  name: string;
  /** ``image`` for a picture (v0.0.3 Đợt 5, 5D); otherwise the file's type. */
  kind: string;
  size: number;
  chars?: number;
  truncated?: boolean;
  /** Pictures: the cleaned file's type, its size in pixels and where the Brain keeps it. */
  mime?: string;
  width?: number;
  height?: number;
  path?: string;
  /** In this tab only: the picked file shown before the chat has an id. */
  preview?: string;
}

/** A picture of one of the owner's chats (sent with a question or drawn by Eve). */
export function chatImageUrl(conversationId: string, imageId: string): string {
  return brainPath(`/api/chat/conversations/${encodeURIComponent(conversationId)}/images/${encodeURIComponent(imageId)}`);
}

/** Cài đặt > Tạo ảnh (5D). */
export interface ImageSettings {
  daily_max: number;
  quality: 'low' | 'medium' | 'high';
}

export interface ImagesView {
  settings: ImageSettings;
  used_today: number;
  available: boolean;
}

export function getImageSettings(): Promise<ImagesView> {
  return request<ImagesView>('GET', '/api/images/settings');
}

export function saveImageSettings(settings: ImageSettings): Promise<ImagesView> {
  return request<ImagesView>('PUT', '/api/images/settings', settings);
}

export interface DrawRequest {
  prompt: string;
  aspect: 'square' | 'landscape' | 'portrait';
  quality?: 'low' | 'medium' | 'high';
  references: string[];
  conversation_id?: string;
}

/** "Tạo ảnh" in the "+" menu: draws with ChatGPT and records it in a chat. */
export function drawImage(body: DrawRequest): Promise<{ conversation_id: string; image: ChatAttachment }> {
  return request<{ conversation_id: string; image: ChatAttachment }>('POST', '/api/images/generate', body);
}

/** "Hoàn tác" under an answer: take back the change at ``index`` of that message. */
export function undoReceipt(conversationId: string, messageId: number, index: number): Promise<void> {
  return request<undefined>(
    'POST',
    `/api/chat/conversations/${encodeURIComponent(conversationId)}/messages/${messageId}/receipts/${index}/undo`,
  );
}

/** Stage one file for the next question ("+" > Đính kèm tệp). */
export function uploadAttachment(file: File, signal?: AbortSignal): Promise<ChatAttachment> {
  return requestBytes<ChatAttachment>(
    'POST',
    `/api/chat/attachments?name=${encodeURIComponent(file.name)}`,
    file,
    signal,
  );
}

export function currentCsrfToken(): string | null {
  return csrfToken;
}
