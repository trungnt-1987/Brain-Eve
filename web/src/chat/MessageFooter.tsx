// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The small line under an assistant message that did not finish (stopped, failed) and, for a
// failed answer, the reason in words. Shared by the main chat and project chats. Model and token
// counts are not shown per answer (review C3, 26/11): the token ring under the chat box has the total.
import { useTranslation } from 'react-i18next';

import type { ChatMessage } from '../api';

const KINDS = new Set(['limit', 'auth', 'down', 'model', 'request', 'other']);

type Translate = ReturnType<typeof useTranslation>['t'];

/** The line that says why an answer failed: by the card's kind of failure when the server
 * knows it (M12: a refused sign-in, a limit, a model the account may not use...), else by code. */
export function errorText(t: Translate, code?: string, kind?: string, fallback?: string): string {
  if ((!code || code === 'provider_error') && kind && KINDS.has(kind)) return t(`chat.errorKind.${kind}`);
  return code
    ? t(`chat.error.${code}`, { defaultValue: fallback || t('chat.error.provider_error') })
    : t('chat.error.provider_error');
}

/** The provider's own reason (already masked and cut short by the server), or null. */
export function errorReason(t: Translate, detail?: string, status?: number): string | null {
  const text = (detail ?? '').trim();
  const code = typeof status === 'number' && status >= 100 && status < 600 ? status : null;
  if (text && code) return t('chat.errorReason.status', { detail: text, status: code });
  if (text) return t('chat.errorReason.plain', { detail: text });
  if (code) return t('chat.errorReason.statusOnly', { status: code });
  return null;
}

/** Why an answer failed, from what the server stored with it. */
export function MessageError({ message }: { message: ChatMessage }) {
  const { t } = useTranslation();
  if (message.status !== 'error') return null;
  const meta = message.meta;
  const reason = errorReason(t, meta?.error_detail, meta?.error_status);
  return (
    <>
      <p className="msg-reason" role="note">
        {errorText(t, meta?.error, meta?.error_kind)}
      </p>
      {reason && (
        <p className="msg-reason-detail muted" data-testid="msg-reason-detail">
          {reason}
        </p>
      )}
    </>
  );
}

/** "Đang dùng X vì Y hết lượt" (EVE-100, C1/D1): one quiet line per card change, above the
 * answer, as in ma_nguon-mau. ``labels`` names the cards; an unknown id shows as it is. */
export function MessageReroute({ message, labels = {} }: { message: ChatMessage; labels?: Record<string, string> }) {
  const { t } = useTranslation();
  const lines = message.meta?.reroute ?? [];
  if (message.role !== 'assistant' || lines.length === 0) return null;
  const name = (id: string) => labels[id] ?? id;
  return (
    <>
      {lines.map((line, index) => (
        <p key={`${line.from}-${line.to}-${index}`} className="msg-reroute" role="note">
          {t(`chat.reroute.${line.reason}`, {
            to: name(line.to),
            from: name(line.from),
            defaultValue: t('chat.reroute.other', { to: name(line.to), from: name(line.from) }),
          })}
        </p>
      ))}
    </>
  );
}

/** The status of an answer that did not finish; nothing for a complete one. */
export function MessageFooter({ message }: { message: ChatMessage }) {
  const { t } = useTranslation();
  if (message.status === 'complete') return null;
  // A failed answer already says why above (MessageError); a bare "lỗi" adds nothing.
  if (message.status === 'error' && (message.meta?.error_detail || message.meta?.error_status)) return null;
  const stopped = (message.meta?.tools ?? []).filter((tool) => tool.status === 'stopped').map((tool) => tool.name);
  return (
    <>
      {stopped.length > 0 && (
        <p className="cx-memory-claim" role="note">
          {t('chat.toolStopped', { names: [...new Set(stopped)].join(', ') })}
        </p>
      )}
      <footer className="muted">{t(`chat.status.${message.status}`)}</footer>
    </>
  );
}
