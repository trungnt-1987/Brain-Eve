// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The small line under an assistant message that did not finish (stopped, failed) and, for a
// failed answer, the reason in words. Shared by the main chat and project chats. Model and token
// counts are not shown per answer (review C3, 26/11): the token ring under the chat box has the total.
import { useTranslation } from 'react-i18next';

import type { ChatMessage } from '../api';

/** Why an answer failed, from the error code the server stored with it. */
export function MessageError({ message }: { message: ChatMessage }) {
  const { t } = useTranslation();
  if (message.status !== 'error') return null;
  const code = message.meta?.error;
  const text = code
    ? t(`chat.error.${code}`, { defaultValue: t('chat.error.provider_error') })
    : t('chat.error.provider_error');
  return (
    <p className="msg-reason" role="note">
      {text}
    </p>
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
  return <footer className="muted">{t(`chat.status.${message.status}`)}</footer>;
}
