// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Eve đã nhớ" (round 11, H2/H3): what Eve learned, grouped by kind, with a search box. A card
// opens a drawer on the right to correct the text (saved as you type, like notes), undo the
// learning or delete it; a delete waits 8 seconds behind "Hoàn tác" before it is sent.
import { BookOpen, Search, Sparkles, Trash2, Undo2, X } from 'lucide-react';
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type Dispatch,
  type ReactNode,
  type RefObject,
  type SetStateAction,
} from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { ApiError } from '../../api';
import {
  deleteMemory,
  editMemory,
  getMigration,
  undoMemory,
  undoMigration,
  type LearnedMemory,
  type Migration,
} from '../../learningApi';
import { fold } from '../../notes/search';
import { PhoneHead } from '../../shell/phone/PhoneBar';
import { formatDate } from '../../ui/datetime';
import { EmptyState } from '../../ui/EmptyState';
import { PhoneChips, PhoneFacts, PhoneItem } from '../../ui/phoneKit';
import { Said, Sheet, SheetRows } from '../../ui/Sheet';
import { useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import type { Undo } from '../tasks/UndoToasts';

/** The kinds the server learns (eve/learning/extract.py), in the order the page shows them. */
/** Kinds of memory as in ma_nguon-mau (v0.0.3 Đợt 5, N4); older memories show under the new names. */
export const CATEGORIES = ['user', 'preference', 'business', 'decision', 'reference', 'instruction'] as const;
const OLD_KINDS: Record<string, string> = { profile: 'user', project: 'business', fact: 'business' };
const kindOf = (m: LearnedMemory) => OLD_KINDS[m.category] ?? m.category;
export const AUTOSAVE_MS = 2000;

export function confidenceLevel(value: number): 'high' | 'mid' | 'low' {
  if (value >= 0.85) return 'high';
  if (value >= 0.7) return 'mid';
  return 'low';
}

/** The words of a memory on its card, without the Markdown marks (QA2-22). */
function excerpt(text: string): string {
  return text
    .replace(/^\s{0,3}(?:#{1,6}|>)\s+/gm, '')
    .replace(/\[([^\]\n]+)\]\([^)\n]*\)/g, '$1')
    .replace(/\*\*(\S|\S.*?\S)\*\*/g, '$1')
    .replace(/`([^`\n]+)`/g, '$1');
}

/** Where "Học từ" goes: the chat, scrolled to the first message Eve learned it from. */
export function sourceLink(memory: LearnedMemory): string | null {
  if (!memory.conversation_id || memory.conversation_title === null) return null;
  const first = memory.message_ids.length > 0 ? Math.min(...memory.message_ids) : null;
  const c = encodeURIComponent(memory.conversation_id);
  return first === null ? `/chat?c=${c}` : `/chat?c=${c}&m=${first}`;
}

function Source({ memory, plain = false }: { memory: LearnedMemory; /** Only the name of the chat. */ plain?: boolean }) {
  const { t } = useTranslation();
  if (!memory.conversation_id) return null;
  const to = sourceLink(memory);
  if (!to) return <span>{t('learn.memories.fromGone')}</span>;
  const title = memory.conversation_title || t('learn.activity.runUntitled');
  return (
    <Link to={to} onClick={(e) => e.stopPropagation()}>
      {plain ? title : t('learn.memories.from', { title })}
    </Link>
  );
}

function sortNewest(list: LearnedMemory[]): LearnedMemory[] {
  return [...list].sort((a, b) => b.id - a.id);
}

type SaveState = 'saved' | 'dirty' | 'saving' | 'conflict' | 'error';
/** Marks the one refusal that has its own sentence (server code ``secret_in_memory``). */
const SECRET = '\u0000secret';

interface DrawerProps {
  memory: LearnedMemory;
  onClose: () => void;
  onSaved: (memory: LearnedMemory) => void;
  onDelete: (memory: LearnedMemory) => void;
  onUndo: (memory: LearnedMemory) => void;
}

function MemoryDrawer({ memory, onClose, onSaved, onDelete, onUndo }: DrawerProps) {
  const { t } = useTranslation();
  const phone = usePhone();
  // A phone turned while a save runs: the box drawn anew goes on with the same text, hash and answer.
  const kept = `memory.${memory.id}`;
  const [text, setText] = useKept(`${kept}.text`, memory.body ?? '');
  const [state, setState] = useKept<SaveState>(`${kept}.state`, 'saved');
  const [touched, setTouched] = useKept(`${kept}.touched`, false);
  const [problem, setProblem] = useKept<string | null>(`${kept}.problem`, null);
  const [baseRef] = useKept<RefObject<LearnedMemory>>(`${kept}.base`, () => ({ current: memory }));
  const [draftRef] = useKept<RefObject<string>>(`${kept}.draft`, () => ({ current: memory.body ?? '' }));
  const [chainRef] = useKept<RefObject<Promise<unknown>>>(`${kept}.chain`, () => ({ current: Promise.resolve() }));
  const timer = useRef<number | null>(null);

  const save = useCallback(() => {
    if (timer.current !== null) window.clearTimeout(timer.current);
    timer.current = null;
    // Saves never overlap, so each one carries the hash the previous one returned.
    const run = chainRef.current.then(async () => {
      const current = baseRef.current;
      const next = draftRef.current;
      if (next === (current.body ?? '')) {
        setState('saved');
        return;
      }
      if (!next.trim() || !current.content_hash) return;
      setState('saving');
      try {
        const saved = await editMemory(current.id, next, current.content_hash);
        const merged = { ...saved, conversation_title: current.conversation_title };
        baseRef.current = merged;
        onSaved(merged);
        setProblem(null);
        setState(draftRef.current === (saved.body ?? '') ? 'saved' : 'dirty');
      } catch (err) {
        if (err instanceof ApiError && err.status === 409) {
          setState('conflict');
        } else {
          setState('error');
          if (err instanceof ApiError && err.code === 'secret_in_memory') setProblem(SECRET);
          else setProblem(err instanceof Error ? err.message : String(err));
        }
      }
    });
    chainRef.current = run.catch(() => undefined);
    return run;
  }, [onSaved, baseRef, draftRef, chainRef, setState, setProblem]);

  function typed(value: string) {
    draftRef.current = value;
    setText(value);
    setTouched(true);
    setState('dirty');
    if (timer.current !== null) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => void save(), AUTOSAVE_MS);
  }

  // Leaving the drawer saves what is typed.
  useEffect(
    () => () => {
      if (timer.current !== null) void save();
    },
    [save],
  );

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    // The sheet of a phone answers Esc by itself.
    if (phone) return;
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [onClose, phone]);

  const level = confidenceLevel(memory.confidence);
  const saveText: Record<SaveState, string> = {
    saved: t('learn.drawer.saved'),
    dirty: t('learn.drawer.dirty'),
    saving: t('learn.drawer.saving'),
    conflict: t('learn.drawer.conflict'),
    error: problem === SECRET ? t('learn.drawer.secret') : t('learn.drawer.error', { message: problem ?? '' }),
  };
  if (phone) {
    return (
      <Sheet title={memory.title} className="lrn-one" onClose={onClose}>
        {memory.exists ? (
          <div className="lrn-one-text">
            <textarea
              rows={6}
              aria-label={t('learn.drawer.body')}
              value={text}
              maxLength={20000}
              onChange={(e) => typed(e.target.value)}
              onBlur={() => void save()}
            />
            {touched && (
              <p className={`tk-save tk-save-${state}`} role="status">
                {saveText[state]}
              </p>
            )}
          </div>
        ) : (
          <p className="sheet-text lrn-fail">{t('learn.memories.missing')}</p>
        )}
        <PhoneFacts
          facts={[
            [t('learn.phone.kind'), t(`learning.category.${memory.category}`, { defaultValue: memory.category })],
            [t('learn.phone.trust'), <span className={`lrn-conf lrn-conf-${level}`}>{t(`learn.memories.confidence.${level}`)}</span>],
            [t('learn.phone.at'), formatDate(memory.created_at)],
            ...(memory.conversation_id ? ([[t('learn.phone.from'), <Source memory={memory} plain />]] as [string, ReactNode][]) : []),
            [t('learn.drawer.path'), <code>{memory.path}</code>],
          ]}
        />
        <SheetRows
          onClose={onClose}
          items={[
            ...(memory.exists
              ? [{ icon: BookOpen, label: t('learn.drawer.openNote'), to: `/brain?note=${encodeURIComponent(memory.path)}` }]
              : []),
            ...(memory.status === 'active'
              ? [{ icon: Undo2, label: t('learn.phone.undo'), sub: t('learn.drawer.undoHint'), onSelect: () => onUndo(baseRef.current) }]
              : []),
            '-',
            { icon: Trash2, label: t('learn.drawer.delete'), danger: true, onSelect: () => onDelete(baseRef.current) },
          ]}
        />
      </Sheet>
    );
  }
  return (
    <aside className="tk-drawer lrn-drawer" aria-label={t('learn.drawer.title')}>
      <div className="tk-drawer-bar">
        <h2>{memory.title}</h2>
        <span className="spacer" />
        <button type="button" className="tk-icon" aria-label={t('learn.drawer.close')} onClick={onClose}>
          <X aria-hidden="true" />
        </button>
      </div>
      <p className="lrn-meta">
        {t(`learning.category.${memory.category}`, { defaultValue: memory.category })} ·{' '}
        <span className={`lrn-conf lrn-conf-${level}`}>{t(`learn.memories.confidence.${level}`)}</span> ·{' '}
        {t('learn.memories.learned', { when: formatDate(memory.created_at) })}
      </p>
      <p className="lrn-meta">
        <Source memory={memory} />
      </p>
      {memory.exists ? (
        <label className="tk-field">
          <span>{t('learn.drawer.body')}</span>
          <textarea rows={8} value={text} maxLength={20000} onChange={(e) => typed(e.target.value)} onBlur={() => void save()} />
        </label>
      ) : (
        <p className="lrn-warn">{t('learn.memories.missing')}</p>
      )}
      {memory.exists && (
        <p className={`tk-save tk-save-${state}`} role="status">
          {touched ? saveText[state] : ''}
        </p>
      )}
      <p className="lrn-meta lrn-path">
        {t('learn.drawer.path')}: <code>{memory.path}</code>
        {memory.exists && (
          <>
            {' · '}
            <Link to={`/brain?note=${encodeURIComponent(memory.path)}`}>{t('learn.drawer.openNote')}</Link>
          </>
        )}
      </p>
      <div className="lrn-actions">
        {memory.status === 'active' && (
          <button
            type="button"
            className="tk-btn secondary"
            aria-describedby="lrn-undo-hint"
            onClick={() => onUndo(baseRef.current)}
          >
            {t('learn.drawer.undo')}
          </button>
        )}
        <button type="button" className="tk-btn secondary lrn-danger" onClick={() => onDelete(baseRef.current)}>
          {t('learn.drawer.delete')}
        </button>
      </div>
      {memory.status === 'active' && (
        <p id="lrn-undo-hint" className="lrn-meta">
          {t('learn.drawer.undoHint')}
        </p>
      )}
    </aside>
  );
}

interface Props {
  memories: LearnedMemory[];
  setMemories: Dispatch<SetStateAction<LearnedMemory[] | null>>;
  undo: Undo;
  /** ?memory=<id> (from the chat's side panel): open it at once. */
  initial?: number | null;
}

export function MemoriesTab({ memories, setMemories, undo, initial = null }: Props) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState<string>('all');
  const [openId, setOpenId] = useKept<number | null>('learn.memory.open', initial);
  const [note, setNote] = useKeptNote<string | null>('learn.memory.open.note', null);

  const words = fold(query.trim());
  const found = useMemo(
    () =>
      words
        ? memories.filter((m) => fold(`${m.title} ${m.body ?? ''} ${m.conversation_title ?? ''}`).includes(words))
        : memories,
    [memories, words],
  );
  const kinds = useMemo(() => {
    const known: string[] = [...CATEGORIES];
    for (const m of memories) if (!known.includes(kindOf(m))) known.push(kindOf(m));
    return known
      .map((c) => ({ id: c, count: found.filter((m) => kindOf(m) === c).length }))
      .filter((k) => k.count > 0 || k.id === category);
  }, [memories, found, category]);
  const shown = category === 'all' ? found : found.filter((m) => kindOf(m) === category);
  const groups = kinds
    .map((k) => ({ id: k.id, items: shown.filter((m) => kindOf(m) === k.id) }))
    .filter((g) => g.items.length > 0);
  const open = memories.find((m) => m.id === openId) ?? null;

  const saved = useCallback(
    (next: LearnedMemory) => setMemories((list) => list && list.map((m) => (m.id === next.id ? next : m))),
    [setMemories],
  );
  const close = useCallback(() => setOpenId(null), [setOpenId]);

  const remove = useCallback(
    (memory: LearnedMemory) => {
      setOpenId(null);
      setMemories((list) => list && list.filter((m) => m.id !== memory.id));
      const restore = () =>
        setMemories((list) => list && sortNewest([...list.filter((m) => m.id !== memory.id), memory]));
      undo.push({
        text: t('learn.deleted', { title: memory.title }),
        undo: restore,
        commit: async ({ leaving }) => {
          try {
            await deleteMemory(memory.id, { keepalive: leaving });
          } catch (err) {
            restore();
            throw err;
          }
        },
      });
    },
    [setMemories, setOpenId, t, undo],
  );

  const revert = useCallback(
    async (memory: LearnedMemory) => {
      try {
        await undoMemory(memory.id);
        setOpenId(null);
        setMemories((list) => list && list.filter((m) => m.id !== memory.id));
        undo.push({ text: t('learn.undone', { title: memory.title }) });
        setNote(null);
      } catch (err) {
        setNote(t('learn.failed', { message: err instanceof Error ? err.message : String(err) }));
      }
    },
    [setMemories, setOpenId, t, undo, setNote],
  );

  const drawer = open && (
    <MemoryDrawer
      key={open.id}
      memory={open}
      onClose={close}
      onSaved={saved}
      onDelete={remove}
      onUndo={(m) => void revert(m)}
    />
  );

  if (phone) {
    return (
      <>
        <PhoneHead search={{ value: query, onChange: setQuery, label: t('learn.memories.search') }} />
        <MigrationNote />
        {memories.length > 0 && (
          <PhoneChips
            label={t('learn.phone.kinds')}
            value={category}
            onChange={setCategory}
            chips={[
              { id: 'all', label: t('learn.memories.all'), count: found.length },
              ...kinds.map((k) => ({ id: k.id, label: t(`learning.category.${k.id}`, { defaultValue: k.id }), count: k.count })),
            ]}
          />
        )}
        {note && (
          <Said>
            <p className="error" role="alert">
              {note}
            </p>
          </Said>
        )}
        {memories.length === 0 && <p className="ph-empty">{t('learn.memories.empty')}</p>}
        {memories.length > 0 && groups.length === 0 && <p className="ph-empty">{t('learn.memories.noMatch')}</p>}
        {groups.map((group) => (
          <section key={group.id} aria-labelledby={`lrn-g-${group.id}`}>
            <h2 className={category === 'all' ? 'ph-h' : 'visually-hidden'} id={`lrn-g-${group.id}`}>
              {t(`learning.category.${group.id}`, { defaultValue: group.id })}
            </h2>
            <ul className="ph-list">
              {group.items.map((m) => (
                <PhoneItem
                  key={m.id}
                  title={m.title}
                  sub={m.body === null ? t('learn.memories.missing') : excerpt(m.body)}
                  wrap
                  onOpen={() => setOpenId(m.id)}
                  go
                />
              ))}
            </ul>
          </section>
        ))}
        {drawer}
      </>
    );
  }

  return (
    <div className={open ? 'lrn-memories lrn-with-drawer' : 'lrn-memories'}>
      <div className="lrn-main">
        <MigrationNote />
        <div className="lrn-search">
          <Search aria-hidden="true" />
          <input
            type="search"
            aria-label={t('learn.memories.search')}
            placeholder={t('learn.memories.search')}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </div>
        {memories.length > 0 && (
          <div className="tk-filters" role="group" aria-label={t('learn.memories.search')}>
            <button type="button" className="tk-chip" aria-pressed={category === 'all'} onClick={() => setCategory('all')}>
              {t('learn.memories.all')} <span className="tk-count">{found.length}</span>
            </button>
            {kinds.map((k) => (
              <button
                key={k.id}
                type="button"
                className="tk-chip"
                aria-pressed={category === k.id}
                onClick={() => setCategory(k.id)}
              >
                {t(`learning.category.${k.id}`, { defaultValue: k.id })} <span className="tk-count">{k.count}</span>
              </button>
            ))}
          </div>
        )}
        {note && (
          <p className="lrn-note lrn-note-bad" role="alert">
            {note}
          </p>
        )}
        {memories.length === 0 && <EmptyState icon={Sparkles} title={t('learn.memories.empty')} />}
        {memories.length > 0 && groups.length === 0 && <p className="lrn-empty">{t('learn.memories.noMatch')}</p>}
        {groups.map((group) => (
          <section key={group.id} className="lrn-group" aria-labelledby={`lrn-g-${group.id}`}>
            <h3 id={`lrn-g-${group.id}`}>
              {t(`learning.category.${group.id}`, { defaultValue: group.id })}{' '}
              <span className="tk-count">{group.items.length}</span>
            </h3>
            <ul className="lrn-cards">
              {group.items.map((m) => {
                const level = confidenceLevel(m.confidence);
                return (
                  <li key={m.id}>
                    <article
                      className={`lrn-card lrn-memory${m.id === openId ? ' on' : ''}`}
                      onClick={() => setOpenId(m.id)}
                    >
                      <h4>
                        <button
                          type="button"
                          className="lrn-card-title"
                          aria-label={t('learn.memories.open', { title: m.title })}
                          onClick={(e) => {
                            e.stopPropagation();
                            setOpenId(m.id);
                          }}
                        >
                          {m.title}
                        </button>
                      </h4>
                      <p className="lrn-clamp">{m.body === null ? t('learn.memories.missing') : excerpt(m.body)}</p>
                      <p className="lrn-meta">
                        <span className={`lrn-conf lrn-conf-${level}`}>{t(`learn.memories.confidence.${level}`)}</span>
                        {m.status === 'edited' && <span>· {t('learn.memories.edited')}</span>}
                        {m.status === 'superseded' && <span>· {t('learn.memories.superseded')}</span>}
                        {m.origin === 'eve-chat' && <span>· {t('learn.memories.fromChat')}</span>}
                        <span>· {t('learn.memories.learned', { when: formatDate(m.created_at) })}</span>
                      </p>
                      {m.conversation_id && (
                        <p className="lrn-meta">
                          <Source memory={m} />
                        </p>
                      )}
                    </article>
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
      </div>
      {drawer}
    </div>
  );
}

/** "Eve đã chuyển N ghi nhớ sang cách phân loại mới · Hoàn tác" for 30 days after the move (N4). */
function MigrationNote() {
  const { t } = useTranslation();
  const [info, setInfo] = useState<Migration | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    getMigration()
      .then((m) => {
        if (!live) return;
        // shown for 30 days after the move (read once, when loaded)
        const recent = m !== null && Date.now() - new Date(m.at).getTime() <= 30 * 24 * 3600 * 1000;
        setInfo(m && (m.undone || recent) ? m : null);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);
  if (!info || info.files <= 0) return null;
  return (
    <p className="lrn-note" role="status">
      {info.undone ? t('learn.migration.undone') : t('learn.migration.done', { count: info.files })}{' '}
      {!info.undone && (
        <button
          type="button"
          className="lrn-link"
          onClick={async () => {
            try {
              await undoMigration();
              setInfo({ ...info, undone: true });
              setError(null);
            } catch (err) {
              setError(t('learn.failed', { message: err instanceof Error ? err.message : String(err) }));
            }
          }}
        >
          {t('learn.migration.undo')}
        </button>
      )}
      {error && <span> {error}</span>}
    </p>
  );
}
