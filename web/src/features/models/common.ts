// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Helpers shared by the Models page parts: error lines, role names, account states.
import type { TFunction } from 'i18next';

import { ApiError } from '../../api';
import { formatDate, formatTime } from '../../ui/datetime';
import type { ModelsAccount, ModelsCard } from './api';

/** Effort levels, fastest first (same names as the server). */
export const EFFORTS = ['off', 'low', 'medium', 'high', 'xhigh', 'ultra'] as const;

/** A plan token turns yellow in its last two weeks (ma_nguon-mau). */
const SOON_MS = 14 * 24 * 3600 * 1000;

/** One line in the owner's language for a failed Models call. */
export function modelsError(err: unknown, t: TFunction): string {
  if (!(err instanceof ApiError)) return t('models.error.failed');
  if (err.code === 'models_test_failed') {
    const kind = typeof err.details.kind === 'string' ? err.details.kind : 'other';
    return t(`models.error.test.${kind}`, { defaultValue: t('models.error.test.other') });
  }
  if (err.code === 'notice_required') return t('models.error.notice');
  if (err.code === 'rate_limited') return t('models.error.rateLimited', { seconds: err.retryAfter ?? 60 });
  // What the owner can put right in the form (QA1-08); a reason without words shows below.
  const said = typeof err.details.reason === 'string' ? t(`models.error.reason.${err.details.reason}`, { defaultValue: '' }) : '';
  if (err.code === 'invalid_models_setting' && said) return said;
  if (err.code === 'invalid_models_setting') {
    if (err.details.reason === 'key_again') return t('models.error.keyAgain');
    return t('models.error.setting', { message: err.message });
  }
  if (err.code === 'program_missing') return t('chat.error.program_missing');
  if (err.code === 'provider_unavailable') return t('models.error.unavailable', { message: err.message });
  // "Kết nối Claude" (part (c)).
  if (err.code === 'models_signin_unavailable') return t('models.signin.unavailable');
  if (err.code === 'models_signin_failed') {
    const reason = typeof err.details.reason === 'string' ? err.details.reason : 'ended';
    const said = typeof err.details.said === 'string' && err.details.said ? ` (${err.details.said})` : '';
    return t(`models.signin.failed.${reason}`, { defaultValue: t('models.signin.failed.ended') }) + said;
  }
  if (err.code === 'chatgpt_signin_failed') {
    const reason = typeof err.details.reason === 'string' ? err.details.reason : 'ended';
    return t(`models.chatgpt.failed.${reason}`, { defaultValue: t('models.chatgpt.failed.ended') });
  }
  return t('models.error.failed');
}

/** "MAIN", "Dự phòng 1"... for a place in the order of use. */
export function roleName(position: number, t: TFunction): string {
  return position === 0 ? t('models.order.main') : t('models.order.fallback', { n: position });
}

export type AccountState = 'using' | 'ready' | 'off' | 'resting' | 'noKey';

function resting(account: ModelsAccount, now: number): boolean {
  return Boolean(account.resting_until && Date.parse(account.resting_until) > now);
}

/** What each account of a card is doing now: the first usable one answers ("đang dùng"). */
export function accountStates(card: ModelsCard, now = Date.now()): Record<string, AccountState> {
  const out: Record<string, AccountState> = {};
  let used = false;
  for (const account of card.accounts) {
    if (!account.enabled) out[account.id] = 'off';
    else if (!account.has_key && !account.session && !card.key_optional) out[account.id] = 'noKey';
    else if (resting(account, now)) out[account.id] = 'resting';
    else {
      out[account.id] = used ? 'ready' : 'using';
      used = true;
    }
  }
  return out;
}

/** "Hết lượt, mở lại 14:05" for a resting account. */
export function restLine(account: ModelsAccount, t: TFunction): string {
  const kind = account.resting_kind ?? 'limit';
  return t(`models.account.resting.${kind}`, {
    time: account.resting_until ? formatTime(account.resting_until) : '',
    defaultValue: t('models.account.resting.limit', { time: '' }),
  });
}

/** Expiry of a plan token: null when it has none. */
export function expiryLine(account: ModelsAccount, t: TFunction, now = Date.now()): { text: string; level: 'ok' | 'soon' | 'expired' } | null {
  if (!account.expires_at) return null;
  const at = Date.parse(`${account.expires_at}T23:59:59`);
  const date = formatDate(account.expires_at);
  // The date and the days left, as in ma_nguon-mau: whole days from today to that date, so a
  // token made today for one year shows 365.
  const today = new Date(now);
  today.setHours(0, 0, 0, 0);
  const days = Math.max(0, Math.round((Date.parse(`${account.expires_at}T00:00:00`) - today.getTime()) / 86_400_000));
  if (at < now) return { text: t('models.account.expired', { date }), level: 'expired' };
  if (at - now < SOON_MS) return { text: t('models.account.expiresSoon', { date, count: days }), level: 'soon' };
  return { text: t('models.account.expires', { date, count: days }), level: 'ok' };
}

/** A year from today, as the date input wants it: a Claude Code token lasts one year. */
export function inOneYear(now = new Date()): string {
  const next = new Date(now);
  next.setFullYear(next.getFullYear() + 1);
  return next.toISOString().slice(0, 10);
}

/** Name of an account for its buttons: its label, or "Key ••••1234". */
export function accountName(account: ModelsAccount, t: TFunction, plan: boolean): string {
  if (account.label) return account.label;
  if (account.session && account.email) return account.email;
  const base = plan ? t('models.account.tokenLabel') : t('models.account.keyLabel');
  return account.hint ? `${base} ••••${account.hint}` : base;
}

/** Move one id up (-1) or down (+1) in a list; the same list when it cannot move. */
export function moved(ids: string[], id: string, step: -1 | 1): string[] {
  const at = ids.indexOf(id);
  const to = at + step;
  if (at < 0 || to < 0 || to >= ids.length) return ids;
  const next = [...ids];
  next.splice(at, 1);
  next.splice(to, 0, id);
  return next;
}
