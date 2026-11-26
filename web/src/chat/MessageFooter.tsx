// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The small line under an assistant message (model, tokens, status) and, for a failed answer,
// the reason in words. Shared by the main chat and project chats.
import { useTranslation } from 'react-i18next';

import type { ChatMessage } from '../api';

/** Why an answer failed, from the error code the server stored with it. */
export function MessageError({ message }: { message: ChatMessage }) {
  const { t } = useTranslation();
  if (message.status !== 'error') return null;
  const code = message.meta?.error;
  const text = code
    ? t(`chat.error.${code}`, { defaultValue: t('chat.error.engine_error') })
    : t('chat.error.engine_error');
  return (
    <p className="msg-reason" role="note">
      {text}
    </p>
  );
}

/** Model, token count and status, leaving out the parts that are empty. */
export function MessageFooter({ message }: { message: ChatMessage }) {
  const { t } = useTranslation();
  const parts: string[] = [];
  if (message.model) parts.push(message.model);
  if (message.input_tokens || message.output_tokens) {
    const estimated = message.tokens_estimated ? ` (${t('chat.estimated')})` : '';
    parts.push(`${message.input_tokens}+${message.output_tokens} tokens${estimated}`);
  }
  if (message.status !== 'complete') parts.push(t(`chat.status.${message.status}`));
  if (parts.length === 0) return null;
  return <footer className="muted">{parts.join(' · ')}</footer>;
}
