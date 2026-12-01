// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// One message of the chat screen: who and when, the text (Markdown for Eve's answers) and the
// actions (copy, edit the question, save as a note, make a task of it). What Eve used is in
// the panel.
import {
  Check,
  ClipboardPlus,
  Copy,
  NotebookPen,
  Pencil,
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
import { MessageError, MessageFooter, MessageReroute } from './MessageFooter';
import { formatTime } from '../ui/datetime';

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
  onSaveNote?: (message: ChatMessage) => Promise<string | null>;
  /** "Tạo việc" (round 10, G2): a card on Nhiệm vụ with a link back to this chat; gives its id. */
  onCreateTask?: (message: ChatMessage) => Promise<string | null>;
  /** Card names for the line saying another card answered (EVE-100). */
  labels?: Record<string, string>;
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

export function MessageView({ message, live, busy, onEdit, onSaveNote, onCreateTask, labels }: Props) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  const [saved, setSaved] = useState<string | null>(null);
  const [task, setTask] = useState<string | null>(null);
  const [making, setMaking] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const box = useRef<HTMLTextAreaElement | null>(null);
  const mine = message.role === 'user';
  const time = formatTime(message.created_at);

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
      id={message.id > 0 ? `msg-${message.id}` : undefined}
      className={`cx-msg cx-msg-${message.role} cx-msg-${message.status}${live ? ' cx-msg-live' : ''}`}
      aria-busy={live ? 'true' : undefined}
    >
      <div className="cx-avatar" aria-hidden="true">
        {mine ? <User /> : <EveSymbol size={28} />}
      </div>
      <div className="cx-msg-body">
        <header>
          <b>{mine ? t('chat.you') : 'Eve'}</b>
          {/* The model is named on hover only, as in ma_nguon-mau (review C3, 26/11). */}
          <time dateTime={message.created_at} title={!mine && message.model ? message.model : undefined}>
            {time}
          </time>
        </header>
        <MessageReroute message={message} labels={labels} />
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
            {message.content && onCreateTask && (
              <button
                type="button"
                onClick={() => {
                  setMaking(true);
                  void onCreateTask(message)
                    .then(setTask)
                    .finally(() => setMaking(false));
                }}
                disabled={task !== null || making}
              >
                <ClipboardPlus aria-hidden="true" />
                <span>{task ? t('chat.taskMade') : t('chat.makeTask')}</span>
              </button>
            )}
          </div>
        )}
        {saved && (
          <p className="cx-saved" role="status">
            {t('chat.savedAs')} <Link to={`/brain?note=${encodeURIComponent(saved)}`}>{saved}</Link>
          </p>
        )}
        {task && (
          <p className="cx-saved" role="status">
            {t('chat.taskMadeLong')} <Link to={`/tasks?card=${encodeURIComponent(task)}`}>{t('chat.openTask')}</Link>
          </p>
        )}
      </div>
    </article>
  );
}
