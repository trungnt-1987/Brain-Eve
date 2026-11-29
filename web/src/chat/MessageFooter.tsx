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

/** The status of an answer that did not finish; nothing for a complete one. */
export function MessageFooter({ message }: { message: ChatMessage }) {
  const { t } = useTranslation();
  if (message.status === 'complete') return null;
  return <footer className="muted">{t(`chat.status.${message.status}`)}</footer>;
}
