// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Eve đã nhớ" in the chat's side panel (round 11, H7): what Eve learned from this chat, each
// with Hoàn tác, a "Học ngay" button (works while learning is paused) and a link to Tự học.
// The panel gives it key={chat.id}, so another chat starts afresh.
import { NotebookPen, Sparkles } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import type { Conversation } from '../../api';
import { deleteMemory, extractNow, listMemories, undoMemory, type LearnedMemory } from '../../learningApi';
import './i18n';
import './learning.css';

export function ChatMemories({ chat, busy }: { chat: Conversation; busy: boolean }) {
  const { t } = useTranslation();
  const [items, setItems] = useState<LearnedMemory[] | null>(null);
  const [version, setVersion] = useState(0);
  const [learning, setLearning] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const inProject = Boolean(chat.project_id);

  useEffect(() => {
    if (inProject) return undefined;
    let active = true;
    listMemories(chat.id)
      .then((rows) => {
        if (active) setItems(rows);
      })
      .catch(() => {
        if (active) setItems([]);
      });
    return () => {
      active = false;
    };
  }, [chat.id, inProject, version]);

  const failed = (err: unknown) =>
    setNote(t('learn.failed', { message: err instanceof Error ? err.message : String(err) }));

  async function drop(memory: LearnedMemory) {
    try {
      // Only a memory as Eve wrote it can be reverted; one the owner edited is deleted.
      if (memory.status === 'active') await undoMemory(memory.id);
      else await deleteMemory(memory.id);
      setItems((rows) => rows && rows.filter((m) => m.id !== memory.id));
      setNote(t('learn.chat.done', { title: memory.title }));
    } catch (err) {
      failed(err);
    }
  }

  async function learnNow() {
    setLearning(true);
    setNote(null);
    try {
      const result = await extractNow(chat.id);
      const parts: string[] = [];
      if (result.status === 'ok' || result.status === 'partial') {
        if (result.written.length > 0) parts.push(t('learn.chat.result.ok', { count: result.written.length }));
        if (result.status === 'partial') parts.push(t('learn.chat.result.partial'));
      } else {
        parts.push(t(`learn.chat.result.${result.status}`));
      }
      if (result.proposed.length > 0) parts.push(t('learn.chat.result.proposed', { count: result.proposed.length }));
      if (parts.length === 0) parts.push(t('learn.chat.result.empty'));
      setNote(parts.join(' '));
      setVersion((v) => v + 1);
    } catch (err) {
      failed(err);
    } finally {
      setLearning(false);
    }
  }

  return (
    <section aria-labelledby="cx-side-learned">
      <h3 id="cx-side-learned">
        <NotebookPen aria-hidden="true" />
        {t('learn.chat.title')}
      </h3>
      {inProject ? (
        <p className="muted">{t('learn.chat.project')}</p>
      ) : (
        <>
          {items !== null && items.length === 0 && <p className="muted">{t('learn.chat.empty')}</p>}
          {items !== null && items.length > 0 && (
            <ul className="cx-notes lrn-chat-list">
              {items.map((m) => (
                <li key={m.id}>
                  <Link to={`/learning?tab=memories&memory=${m.id}`} title={m.body ?? undefined}>
                    {m.title}
                  </Link>
                  <button
                    type="button"
                    className="lrn-mini"
                    aria-label={t('learn.chat.undoLabel', { title: m.title })}
                    onClick={() => void drop(m)}
                  >
                    {t('learn.chat.undo')}
                  </button>
                </li>
              ))}
            </ul>
          )}
          <button
            type="button"
            className="lrn-mini lrn-learn-now"
            disabled={learning || busy}
            onClick={() => void learnNow()}
          >
            <Sparkles aria-hidden="true" />
            {learning ? t('learn.chat.learning') : t('learn.chat.learnNow')}
          </button>
          {note && (
            <p className="muted" role="status">
              {note}
            </p>
          )}
        </>
      )}
      <Link to="/learning?tab=memories" className="cx-side-link">
        {t('learn.chat.page')}
      </Link>
    </section>
  );
}
