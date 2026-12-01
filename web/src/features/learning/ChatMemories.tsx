// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Eve đã nhớ" in the chat's side panel (round 11, H7): what Eve learned from this chat, each
// with Hoàn tác, a "Học thêm" button (works while learning is paused) and a link to Tự học.
// "Học thêm" first lists Eve's suggestions to tick (PR8b table, C1); nothing is written until
// the owner chooses. The panel gives it key={chat.id}, so another chat starts afresh.
import { NotebookPen, Sparkles } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { ApiError, type Conversation } from '../../api';
import {
  cancelPreview,
  deleteMemory,
  keepPreview,
  listMemories,
  previewLearning,
  undoMemory,
  type ExtractResult,
  type LearnedMemory,
  type PreviewResult,
} from '../../learningApi';
import { LearnPicker } from './LearnPicker';
import './i18n';
import './learning.css';

export function ChatMemories({ chat, busy }: { chat: Conversation; busy: boolean }) {
  const { t } = useTranslation();
  const [items, setItems] = useState<LearnedMemory[] | null>(null);
  const [version, setVersion] = useState(0);
  const [learning, setLearning] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [picking, setPicking] = useState<PreviewResult | null>(null);
  const [saving, setSaving] = useState(false);
  const open = useRef<string | null>(null);
  const mounted = useRef(true);
  const inProject = Boolean(chat.project_id);

  // Leaving the chat, or closing or reloading the tab, with the list open closes it on the
  // server too, so the chat is not held for the rest of its 15 minutes (review F8).
  useEffect(() => {
    mounted.current = true;
    const leave = () => {
      const id = open.current;
      open.current = null;
      if (id) void cancelPreview(id, { keepalive: true }).catch(() => undefined);
    };
    window.addEventListener('pagehide', leave);
    return () => {
      mounted.current = false;
      window.removeEventListener('pagehide', leave);
      leave();
    };
  }, []);

  // A chat moved into a project no longer feeds the Brain: drop its open list.
  useEffect(() => {
    if (!inProject || !open.current) return;
    const id = open.current;
    open.current = null;
    setPicking(null);
    void cancelPreview(id).catch(() => undefined);
  }, [inProject]);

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

  const describe = useCallback(
    (result: ExtractResult) => {
      const parts: string[] = [];
      if (result.status === 'ok' || result.status === 'partial') {
        if (result.written.length > 0) parts.push(t('learn.chat.result.ok', { count: result.written.length }));
        if (result.status === 'partial') parts.push(t('learn.chat.result.partial'));
      } else {
        parts.push(t(`learn.chat.result.${result.status}`));
      }
      if (result.proposed.length > 0) parts.push(t('learn.chat.result.proposed', { count: result.proposed.length }));
      if (parts.length === 0) parts.push(t('learn.chat.result.empty'));
      return parts.join(' ');
    },
    [t],
  );

  async function learnNow() {
    setLearning(true);
    setNote(null);
    try {
      const found = await previewLearning(chat.id);
      if (!mounted.current) {
        // The owner left while Eve was reading: nobody will tick this list.
        if (found.preview_id) void cancelPreview(found.preview_id, { keepalive: true }).catch(() => undefined);
        return;
      }
      if (found.status === 'review' && found.preview_id && found.items.length > 0) {
        open.current = found.preview_id;
        setPicking(found);
      } else {
        setNote(t(`learn.chat.result.${found.status === 'review' ? 'empty' : found.status}`));
      }
    } catch (err) {
      failed(err);
    } finally {
      setLearning(false);
    }
  }

  async function keep(chosen: number[]) {
    const id = open.current;
    if (!id) return;
    setSaving(true);
    try {
      const result = await keepPreview(id, chosen);
      setNote(describe(result));
      setVersion((v) => v + 1);
    } catch (err) {
      if (err instanceof ApiError && err.code === 'preview_expired') setNote(t('learn.chat.pick.expired'));
      else failed(err);
    } finally {
      open.current = null;
      setPicking(null);
      setSaving(false);
    }
  }

  const close = useCallback(() => {
    if (saving) return;
    const id = open.current;
    open.current = null;
    setPicking(null);
    setNote(t('learn.chat.pick.closed'));
    if (id) void cancelPreview(id).catch(() => undefined);
  }, [saving, t]);

  return (
    <section aria-labelledby="cx-side-learned">
      {/* The "Học thêm" button sits on the title row, in its own colour, with a short label that
          fits beside the title; its full name stays in aria-label and the tooltip (Trung, 28/11). */}
      <div className="lrn-chat-head">
        <h3 id="cx-side-learned">
          <NotebookPen aria-hidden="true" />
          {t('learn.chat.title')}
        </h3>
        {!inProject && (
          <button
            type="button"
            className="lrn-mini lrn-learn-now"
            aria-label={learning ? t('learn.chat.learning') : t('learn.chat.learnNow')}
            title={learning ? t('learn.chat.learning') : t('learn.chat.learnNow')}
            disabled={learning || busy || picking !== null}
            onClick={() => void learnNow()}
          >
            <Sparkles aria-hidden="true" />
            {learning ? t('learn.chat.learningShort') : t('learn.chat.learnNowShort')}
          </button>
        )}
      </div>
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
          {note && (
            <p className="muted" role="status">
              {note}
            </p>
          )}
          {picking && (
            <LearnPicker items={picking.items} saving={saving} onKeep={(c) => void keep(c)} onClose={close} />
          )}
        </>
      )}
      <Link to="/learning?tab=memories" className="cx-side-link">
        {t('learn.chat.page')}
      </Link>
    </section>
  );
}
