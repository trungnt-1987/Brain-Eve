// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// One message of the chat screen: who and when, the text (Markdown for Eve's answers) and the
// actions (copy, edit the question, save as a note, ask again). What Eve used is in the panel.
import {
  Check,
  Copy,
  NotebookPen,
  Pencil,
  RotateCcw,
  User,
  Wrench,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import type { ChatMessage, ContextNote } from '../api';
import { EveSymbol } from '../shell/Logo';
import { copyText } from './copy';
import { Markdown } from './Markdown';
import { MessageError, MessageFooter } from './MessageFooter';

export interface LiveTool {
  id: string;
  name: string;
  status: string | null;
  preview: string;
}

interface Props {
  message: ChatMessage;
  /** The answer still being written: text so far, tools running, notes used. */
  live?: { tools: LiveTool[]; compacting: boolean; context: ContextNote[] };
  locale: string;
  busy: boolean;
  /** Edit this question (user messages that are already stored). */
  onEdit?: (message: ChatMessage, text: string) => void;
  /** Ask the question before this answer again. */
  onRegenerate?: () => void;
  onSaveNote?: (message: ChatMessage) => Promise<string | null>;
}

/**
 * While Eve answers, one short line says tools are running. Notes and tools used are listed in
 * the right panel (About this chat), so a finished answer carries no such lines (feedback 26/11).
 */
function RunningTools({ tools }: { tools: LiveTool[] }) {
  const { t } = useTranslation();
  const running = tools.filter((tool) => tool.status === null).length;
  if (running === 0) return null;
  return (
    <p className="cx-used" role="status">
      <Wrench aria-hidden="true" />
      {t('chat.toolsRunning', { count: running })}
    </p>
  );
}

export function MessageView({ message, live, locale, busy, onEdit, onRegenerate, onSaveNote }: Props) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  const [saved, setSaved] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const box = useRef<HTMLTextAreaElement | null>(null);
  const mine = message.role === 'user';
  const time = new Date(message.created_at).toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' });

  useEffect(() => {
    if (editing !== null) box.current?.focus();
  }, [editing]);

  async function copy() {
    if (await copyText(message.content)) {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    }
  }

  async function save() {
    if (!onSaveNote) return;
    setSaved(await onSaveNote(message));
  }

  return (
    <article
      className={`cx-msg cx-msg-${message.role} cx-msg-${message.status}${live ? ' cx-msg-live' : ''}`}
      aria-busy={live ? 'true' : undefined}
    >
      <div className="cx-avatar" aria-hidden="true">
        {mine ? <User /> : <EveSymbol size={28} />}
      </div>
      <div className="cx-msg-body">
        <header>
          <b>{mine ? t('chat.you') : 'Eve'}</b>
          <time dateTime={message.created_at}>{time}</time>
          {!mine && message.model && <span className="muted">· {message.model}</span>}
        </header>
        {live && <RunningTools tools={live.tools} />}
        {live?.compacting && <p className="muted">{t('chat.compacting')}</p>}

        {editing !== null ? (
          <form
            className="cx-edit"
            onSubmit={(e) => {
              e.preventDefault();
              if (editing.trim()) onEdit?.(message, editing.trim());
              setEditing(null);
            }}
          >
            <label className="visually-hidden" htmlFor={`edit-${message.id}`}>
              {t('chat.editLabel')}
            </label>
            <textarea
              id={`edit-${message.id}`}
              ref={box}
              value={editing}
              maxLength={32000}
              rows={Math.min(8, editing.split('\n').length + 1)}
              onChange={(e) => setEditing(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Escape') setEditing(null);
              }}
            />
            <p className="muted">{t('chat.editNote')}</p>
            <div className="cx-edit-actions">
              <button type="button" className="cx-ghost" onClick={() => setEditing(null)}>
                {t('common.cancel')}
              </button>
              <button type="submit" className="cx-primary" disabled={!editing.trim() || busy}>
                {t('chat.resend')}
              </button>
            </div>
          </form>
        ) : mine ? (
          <p className="cx-user-text">{message.content}</p>
        ) : message.content ? (
          <Markdown text={message.content} />
        ) : live ? (
          <p className="cx-typing" aria-label={t('chat.writing')}>
            <span />
            <span />
            <span />
          </p>
        ) : null}

        {!mine && !live && (
          <>
            <MessageError message={message} />
            <MessageFooter message={message} />
          </>
        )}

        {!live && editing === null && message.id > 0 && (
          <div className="cx-actions">
            <button type="button" onClick={() => void copy()} aria-label={t('chat.copyMessage')} title={t('chat.copy')}>
              {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
              <span>{copied ? t('chat.copied') : t('chat.copy')}</span>
            </button>
            {mine && onEdit && (
              <button type="button" onClick={() => setEditing(message.content)} disabled={busy}>
                <Pencil aria-hidden="true" />
                <span>{t('chat.edit')}</span>
              </button>
            )}
            {!mine && message.content && onSaveNote && (
              <button type="button" onClick={() => void save()} disabled={saved !== null}>
                <NotebookPen aria-hidden="true" />
                <span>{saved ? t('chat.savedNote') : t('chat.saveNote')}</span>
              </button>
            )}
            {!mine && onRegenerate && (
              <button type="button" onClick={onRegenerate} disabled={busy}>
                <RotateCcw aria-hidden="true" />
                <span>{message.status === 'error' ? t('chat.retry') : t('chat.regenerate')}</span>
              </button>
            )}
          </div>
        )}
        {saved && (
          <p className="cx-saved" role="status">
            {t('chat.savedAs')} <Link to={`/brain?note=${encodeURIComponent(saved)}`}>{saved}</Link>
          </p>
        )}
      </div>
    </article>
  );
}
