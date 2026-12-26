// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The note panel beside the graph (mockup v4): read the note as Markdown, or edit it with
// autosave (round 9 N1), tags (N6), the note's history with "restore this version" (N4), the
// notes linking here, and "Ask Eve about this note" (N7).
import { Bot, Eye, FileText, History, Pencil, Plus, Tag, Trash2, X } from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../api';
import { checkTask, type HistoryEntry, invalidateIndex, type Note, noteHistory, noteVersion, readNote, saveNote } from '../brainApi';
import { Markdown, type NoteTasks, type WikiLinks } from '../chat/Markdown';
import './i18n-tasks';
import { RelatedTasks } from '../features/tasks/RelatedTasks';
import { BarButton, PhoneHead } from '../shell/phone/PhoneBar';
import { formatDate, formatDateTime } from '../ui/datetime';
import { PhoneItem } from '../ui/phoneKit';
import { Said, Sheet, SheetRows } from '../ui/Sheet';
import { useKept } from '../ui/useKept';
import { usePhone } from '../ui/usePhone';
import { useTurn } from '../ui/useTurn';
import { dropDraft, loadDraft, saveDraft } from './drafts';
import { type LinkChoice, NoteEditor } from './NoteEditor';

export type NoteMode = 'view' | 'edit';
type SaveState = 'saved' | 'dirty' | 'saving' | 'error' | 'conflict';

/** Wait this long after the last key before saving (round 9 N1). */
export const AUTOSAVE_MS = 2000;

interface Props {
  brain: string;
  note: Note;
  modifiedAt: string | null | undefined;
  /** Folder shown on the pill, and its colour index. */
  folder: string;
  color: number;
  mode: NoteMode;
  onMode: (mode: NoteMode) => void;
  wiki: WikiLinks;
  choices: readonly LinkChoice[];
  knownTags: readonly string[];
  titleOf: (path: string) => string;
  onOpen: (path: string) => void;
  onSaved: (note: Note) => void;
  onDelete: (note: Note) => void;
  onAskEve: (note: Note) => void;
  onClose: () => void;
  /** Lets the page wait for a pending save before it opens another note. */
  flushRef: React.MutableRefObject<(() => Promise<void>) | null>;
}

function tagsOf(frontmatter: Record<string, unknown>): string[] {
  const raw = frontmatter.tags;
  if (Array.isArray(raw)) return raw.filter((t): t is string => typeof t === 'string');
  if (typeof raw === 'string') return raw.split(/[,\s]+/).filter(Boolean);
  return [];
}

/** "#Mạng LAN" -> "Mạng-LAN": tags have no spaces or leading "#" (Obsidian rules). */
export function cleanTag(raw: string): string {
  return raw.trim().replace(/^#+/, '').replace(/\s+/g, '-').slice(0, 60);
}

/** Who made a history entry: the name the server puts in brackets at the end. */
function actorOf(message: string): string | null {
  return /\(([^()]+)\)\s*$/.exec(message)?.[1] ?? null;
}

function kindOf(message: string): string {
  const verb = /^eve: (\w+)/.exec(message)?.[1] ?? '';
  return ['save', 'update', 'edit', 'restore', 'delete'].includes(verb) ? verb : 'other';
}

export function NotePanel(props: Props) {
  const { brain, note, mode, onMode, wiki, onSaved, flushRef } = props;
  const { t } = useTranslation();
  const [body, setBody] = useState(note.body);
  const [tags, setTags] = useState<string[]>(() => tagsOf(note.frontmatter));
  const [state, setState] = useState<SaveState>('saved');
  const [restored, setRestored] = useState(false);
  const [tagInput, setTagInput] = useKept(`note.${note.path}.tag`, '');
  const phone = usePhone();
  const [tagging, setTagging] = useKept(`note.${note.path}.tagging`, false);
  const [history, setHistory] = useState<HistoryEntry[] | null>(null);
  const [version, setVersion] = useState<{ entry: HistoryEntry; note: Note } | null>(null);
  const versionTurn = useTurn();
  const [problem, setProblem] = useState<string | null>(null);

  // What the server has: the hash to send with the next save, and the note's other fields.
  const base = useRef(note);
  // "path + hash" of the copy the panel shows; our own saves update it, so only a new note or a
  // newer copy from elsewhere resets what is being typed.
  const shown = useRef<string | null>(null);
  const adopt = (saved: Note) => {
    base.current = saved;
    shown.current = `${saved.path}\n${saved.content_hash}`;
  };
  const latest = useRef({ body: note.body, tags: tagsOf(note.frontmatter) });
  const timer = useRef<number | null>(null);
  const saving = useRef<Promise<void> | null>(null);
  const again = useRef(false);
  /** The panel is closed: a save that still runs is for the server only. */
  const gone = useRef(false);

  /** One save of what is typed now; false when it failed (the owner then chooses what next). */
  const saveOnce = useCallback(async (): Promise<boolean> => {
    const current = base.current;
    const { body: text, tags: nextTags } = latest.current;
    if (text === current.body && sameTags(nextTags, tagsOf(current.frontmatter))) {
      setState('saved');
      dropDraft(brain, current.path);
      return true;
    }
    setState('saving');
    const frontmatter = { ...current.frontmatter };
    if (nextTags.length) frontmatter.tags = nextTags;
    else delete frontmatter.tags;
    try {
      const result = await saveNote(current.path, text, frontmatter, current.content_hash || null, { session: true });
      const saved = { ...result.note, backlinks: current.backlinks };
      adopt(saved);
      if (!gone.current) onSaved(saved);
      const settled = latest.current.body === text && sameTags(latest.current.tags, nextTags);
      if (settled) dropDraft(brain, current.path);
      setState(settled ? 'saved' : 'dirty');
      setRestored(false);
      return true;
    } catch (error) {
      setState(error instanceof ApiError && error.status === 409 ? 'conflict' : 'error');
      return false;
    }
  }, [brain, onSaved]);

  /** Save now. Saves never overlap: one asked for while another runs follows it. */
  const save = useCallback(async (): Promise<void> => {
    if (timer.current !== null) {
      window.clearTimeout(timer.current);
      timer.current = null;
    }
    if (saving.current) {
      again.current = true;
      return saving.current;
    }
    const run = (async () => {
      try {
        let ok = true;
        do {
          again.current = false;
          ok = await saveOnce();
        } while (ok && again.current);
      } finally {
        saving.current = null;
      }
    })();
    saving.current = run;
    await run;
  }, [saveOnce]);

  // A new note opened in the panel: start from the server copy, or from a draft of it.
  useEffect(() => {
    if (shown.current === `${note.path}\n${note.content_hash}`) return;
    adopt(note);
    const draft = loadDraft(brain, note.path, note.content_hash);
    const old = draft !== null && draft.body !== note.body;
    const start = old ? draft.body : note.body;
    setBody(start);
    latest.current = { body: start, tags: tagsOf(note.frontmatter) };
    setTags(tagsOf(note.frontmatter));
    setRestored(old);
    setState(old ? 'dirty' : 'saved');
    // Words that never reached the server go there now, like words just typed.
    if (old) timer.current = window.setTimeout(() => void save(), AUTOSAVE_MS);
    setHistory(null);
    setVersion(null);
    setProblem(null);
    // Only when another note (or a newer copy from elsewhere) is opened.
  }, [brain, note.path, note.content_hash]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    flushRef.current = async () => {
      if (timer.current !== null || saving.current) await save();
    };
    return () => {
      flushRef.current = null;
    };
  }, [flushRef, save]);

  // A task box ticked in the read view (C7): words not yet saved go first, then the line is
  // changed on the server (one commit) and the panel shows the note as it is now.
  // The handlers change on every render of the page; the Markdown must not, or every link and
  // box in it would be rebuilt (and a click could land on one that was just replaced).
  const handlers = useRef({ save, onSaved, onOpen: props.onOpen });
  useEffect(() => {
    handlers.current = { save, onSaved, onOpen: props.onOpen };
  });
  const noteTasks = useMemo<NoteTasks>(
    () => ({
      path: note.path,
      onOpenNote: (path: string) => handlers.current.onOpen(path),
      onToggle: (line, checked, raw) => {
        const { save, onSaved } = handlers.current;
        void (async () => {
          try {
            await save();
            const path = base.current.path;
            await checkTask(path, line, checked, raw);
            invalidateIndex();
            const fresh = { ...(await readNote(path)), backlinks: base.current.backlinks };
            adopt(fresh);
            latest.current = { body: fresh.body, tags: tagsOf(fresh.frontmatter) };
            setBody(fresh.body);
            setState('saved');
            onSaved(fresh);
            setProblem(null);
          } catch (error) {
            setProblem(error instanceof ApiError && error.status === 409 ? t('tasks.dv.changed') : String(error));
          }
        })();
      },
    }),
    [note.path, t],
  );

  // Leaving the page with words not yet on the server: the browser asks (they are in the draft).
  useEffect(() => {
    if (state !== 'dirty' && state !== 'saving') return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [state]);

  // Another screen is opened before the pause is over: the last words are saved on the way out.
  useEffect(() => {
    gone.current = false;
    return () => {
      gone.current = true;
      if (timer.current !== null) void handlers.current.save();
    };
  }, []);

  function changed(next: { body?: string; tags?: string[] }) {
    latest.current = { ...latest.current, ...next };
    if (next.body !== undefined) setBody(next.body);
    if (next.tags !== undefined) setTags(next.tags);
    saveDraft(brain, base.current.path, { base: base.current.content_hash, body: latest.current.body });
    if (state === 'conflict') return; // wait for the owner's choice
    setState('dirty');
    if (timer.current !== null) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => void save(), next.tags !== undefined ? 0 : AUTOSAVE_MS);
  }

  /** Conflict: take the server copy (the words typed here are dropped) or keep them. */
  async function resolveConflict(keepMine: boolean) {
    try {
      const fresh = await readNote(base.current.path);
      if (keepMine) {
        adopt(fresh);
        setState('dirty');
        await save();
      } else {
        dropDraft(brain, fresh.path);
        adopt(fresh);
        latest.current = { body: fresh.body, tags: tagsOf(fresh.frontmatter) };
        setBody(fresh.body);
        setTags(tagsOf(fresh.frontmatter));
        setState('saved');
        onSaved(fresh);
      }
    } catch {
      setState('error');
    }
  }

  async function openHistory() {
    setProblem(null);
    if (history) {
      setHistory(null);
      setVersion(null);
      return;
    }
    if (timer.current !== null || saving.current) await save();
    try {
      setHistory(await noteHistory(base.current.path));
    } catch {
      setProblem(t('sb.history.loadFailed'));
    }
  }

  async function showVersion(entry: HistoryEntry) {
    const mine = versionTurn();
    setProblem(null);
    try {
      const note = await noteVersion(base.current.path, entry.sha);
      if (mine()) setVersion({ entry, note });
    } catch {
      if (mine()) setProblem(t('sb.history.versionFailed'));
    }
  }

  async function restore() {
    if (!version) return;
    try {
      const result = await saveNote(
        base.current.path,
        version.note.body,
        version.note.frontmatter,
        base.current.content_hash || null,
        { restoredFrom: version.entry.sha },
      );
      const saved = { ...result.note, backlinks: base.current.backlinks };
      adopt(saved);
      latest.current = { body: saved.body, tags: tagsOf(saved.frontmatter) };
      setBody(saved.body);
      setTags(tagsOf(saved.frontmatter));
      dropDraft(brain, saved.path);
      setState('saved');
      onSaved(saved);
      setVersion(null);
      setHistory(await noteHistory(saved.path));
      setProblem(t('sb.history.restored'));
    } catch (error) {
      setProblem(error instanceof ApiError && error.status === 409 ? t('sb.save.conflict') : t('sb.history.restoreFailed'));
    }
  }

  function addTag() {
    const tag = cleanTag(tagInput);
    setTagInput('');
    if (!tag || tags.includes(tag)) return;
    changed({ tags: [...tags, tag] });
  }

  const status = useMemo(() => {
    switch (state) {
      case 'saving':
        return t('sb.save.saving');
      case 'dirty':
        return t('sb.save.dirty');
      case 'error':
        return t('sb.save.error');
      case 'conflict':
        return t('sb.save.conflict');
      default:
        return t('sb.save.saved');
    }
  }, [state, t]);

  // What is drawn comes from the props: the page passes every copy the panel saved.
  const current = note;
  const trouble = (
    <>
      {state === 'conflict' && (
        <div className="sb-conflict">
          <button type="button" className="secondary" onClick={() => void resolveConflict(false)}>
            {t('sb.save.takeTheirs')}
          </button>
          <button type="button" className="secondary" onClick={() => void resolveConflict(true)}>
            {t('sb.save.keepMine')}
          </button>
        </div>
      )}
      {state === 'error' && (
        <button type="button" className="secondary" onClick={() => void save()}>
          {t('sb.save.retry')}
        </button>
      )}
      {problem && <Said><p className="sb-problem" role="alert">{problem}</p></Said>}
    </>
  );
  const versions = history && (version ? (
    <>
      <p className="sb-meta">
        {t('sb.history.versionOf', { date: formatDateTime(version.entry.date) })}
      </p>
      <div className="sb-actions">
        <button type="button" onClick={() => void restore()}>
          {t('sb.history.restore')}
        </button>
        <button type="button" className="secondary" onClick={() => setVersion(null)}>
          {t('sb.history.back')}
        </button>
      </div>
      <div className="sb-version">
        <Markdown text={version.note.body} />
      </div>
    </>
  ) : (
    <ol className="sb-history-list">
      {history.map((entry) => (
        <li key={entry.sha}>
          <button type="button" onClick={() => void showVersion(entry)}>
            <span>{t(`sb.history.kind.${kindOf(entry.message)}`)}</span>
            <small>
              {formatDateTime(entry.date)} · {actorOf(entry.message) ?? t('sb.history.byEve')}
            </small>
          </button>
        </li>
      ))}
      {history.length === 0 && <li className="sb-meta">{t('sb.history.empty')}</li>}
    </ol>
  ));
  const editor = (
    <NoteEditor
      value={body}
      onChange={(value) => changed({ body: value })}
      onSaveNow={() => void save()}
      choices={props.choices}
      label={t('sb.note.body')}
    />
  );
  const reading = (
    <div className="sb-view">
      {body.trim() ? <Markdown text={body} wiki={wiki} tasks={noteTasks} /> : <p className="sb-meta">{t('sb.note.emptyBody')}</p>}
    </div>
  );

  if (phone) {
    return (
      <article className={`sb-ph-note${mode === 'edit' ? ' editing' : ''}`} aria-label={t('sb.note.label', { title: current.title })}>
        <PhoneHead
          title={current.title}
          sub={`${props.folder || t('sb.note.root')} · ${state === 'conflict' || state === 'error' ? t('sb.phone.unsaved') : status}`}
          back={{ label: t('sb.note.close'), onClick: props.onClose }}
          bell={false}
          noHelp
          menu={[
            { icon: Bot, label: t('sb.note.ask'), onSelect: () => props.onAskEve(current) },
            { icon: Tag, label: t('sb.tags.label'), onSelect: () => setTagging(true) },
            { icon: History, label: t('sb.history.open'), onSelect: () => void openHistory() },
            '-',
            { icon: Trash2, label: t('sb.note.delete'), danger: true, onSelect: () => props.onDelete(current) },
          ]}
        >
          <BarButton
            icon={mode === 'edit' ? Eye : Pencil}
            main
            label={mode === 'edit' ? t('sb.note.view') : t('sb.note.edit')}
            onClick={() => onMode(mode === 'edit' ? 'view' : 'edit')}
          />
        </PhoneHead>
        <p className="visually-hidden" role="status">
          {status}
        </p>
        {(state === 'conflict' || state === 'error' || problem || (restored && state === 'dirty')) && (
          <div className="sb-ph-trouble">
            {(state === 'conflict' || state === 'error') && <p className="sb-problem">{status}</p>}
            {restored && state === 'dirty' && <p className="sb-meta">{t('sb.save.restoredDraft')}</p>}
            {trouble}
          </div>
        )}
        {mode === 'edit' ? (
          editor
        ) : (
          <>
            {reading}
            <div className="sb-ph-tags" role="group" aria-label={t('sb.tags.label')}>
              {tags.map((tag) => (
                <button key={tag} type="button" className="ph-chip" aria-haspopup="dialog" onClick={() => setTagging(true)}>
                  <span>#{tag}</span>
                </button>
              ))}
              <button type="button" className="ph-chip" aria-label={t('sb.tags.add')} aria-haspopup="dialog" onClick={() => setTagging(true)}>
                <Plus aria-hidden="true" />
                {t('sb.phone.tag')}
              </button>
            </div>
            {current.backlinks.length > 0 && (
              <>
                <h2 className="ph-h">{t('sb.note.backlinks')}</h2>
                <ul className="ph-list">
                  {current.backlinks.map((path) => (
                    <PhoneItem
                      key={path}
                      mark={<FileText aria-hidden="true" className="quiet" />}
                      title={props.titleOf(path)}
                      go
                      onOpen={() => props.onOpen(path)}
                    />
                  ))}
                </ul>
              </>
            )}
            <RelatedTasks path={current.path} />
          </>
        )}
        {history && (
          <Sheet
            title={t('sb.history.title')}
            tall
            onClose={() => {
              setHistory(null);
              setVersion(null);
            }}
          >
            <div className="sb-ph-versions">{versions}</div>
          </Sheet>
        )}
        {tagging && (
          <TagSheet
            tags={tags}
            typed={tagInput}
            onTyped={setTagInput}
            known={props.knownTags}
            onToggle={(tag) => changed({ tags: tags.includes(tag) ? tags.filter((x) => x !== tag) : [...tags, tag] })}
            onClose={() => {
              setTagging(false);
              setTagInput('');
            }}
          />
        )}
      </article>
    );
  }

  return (
    <article className="sb-note" aria-label={t('sb.note.label', { title: current.title })}>
      <div className="sb-note-bar">
        <span className="sb-pill">
          <i className={`sb-dot cat-${props.color}`} aria-hidden="true" />
          {props.folder || t('sb.note.root')}
        </span>
        <span className="sb-meta">
          {props.modifiedAt && t('sb.note.modified', { date: formatDate(props.modifiedAt) })}
          {props.modifiedAt && ' · '}
          {t('sb.note.links', { count: current.links.length })}
        </span>
        <span className="sb-grow" />
        <span className="pill-seg sb-seg" role="group" aria-label={t('sb.note.mode')}>
          <button type="button" aria-pressed={mode === 'view'} onClick={() => onMode('view')}>
            {t('sb.note.view')}
          </button>
          <button type="button" aria-pressed={mode === 'edit'} onClick={() => onMode('edit')}>
            {t('sb.note.edit')}
          </button>
        </span>
        <button type="button" className="ibtn" aria-pressed={history !== null} aria-label={t('sb.history.open')} title={t('sb.history.open')} onClick={() => void openHistory()}>
          <History aria-hidden="true" />
        </button>
        <button type="button" className="ibtn" aria-label={t('sb.note.ask')} title={t('sb.note.ask')} onClick={() => props.onAskEve(current)}>
          <Bot aria-hidden="true" />
        </button>
        <button type="button" className="ibtn" aria-label={t('sb.note.delete')} title={t('sb.note.delete')} onClick={() => props.onDelete(current)}>
          <Trash2 aria-hidden="true" />
        </button>
        <button type="button" className="ibtn" aria-label={t('sb.note.close')} title={t('sb.note.close')} onClick={props.onClose}>
          <X aria-hidden="true" />
        </button>
      </div>

      <h2 className="sb-title">{current.title}</h2>
      <div className="sb-tags" aria-label={t('sb.tags.label')}>
        {tags.map((tag) => (
          <span key={tag} className="sb-tag">
            #{tag}
            <button type="button" aria-label={t('sb.tags.remove', { tag })} onClick={() => changed({ tags: tags.filter((x) => x !== tag) })}>
              <X aria-hidden="true" />
            </button>
          </span>
        ))}
        <input
          className="sb-tag-input"
          aria-label={t('sb.tags.add')}
          placeholder={t('sb.tags.add')}
          list={`sb-tags-${brain}`}
          value={tagInput}
          onChange={(e) => setTagInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ',') {
              e.preventDefault();
              addTag();
            }
          }}
          onBlur={() => tagInput.trim() && addTag()}
        />
        <datalist id={`sb-tags-${brain}`}>
          {props.knownTags.filter((k) => !tags.includes(k)).map((k) => (
            <option key={k} value={k} />
          ))}
        </datalist>
      </div>

      <p className={`sb-save sb-save-${state}`} role="status">
        {restored && state === 'dirty' ? t('sb.save.restoredDraft') : status}
      </p>
      {trouble}

      {history ? (
        <section className="sb-history" aria-label={t('sb.history.title')}>
          <h3>{t('sb.history.title')}</h3>
          {versions}
        </section>
      ) : mode === 'edit' ? (
        editor
      ) : (
        reading
      )}

      <h3>{t('sb.note.backlinks')}</h3>
      <div className="sb-backlinks">
        {current.backlinks.map((path) => (
          <button key={path} type="button" onClick={() => props.onOpen(path)}>
            {props.titleOf(path)}
          </button>
        ))}
        {current.backlinks.length === 0 && <span className="sb-meta">{t('sb.note.noBacklinks')}</span>}
      </div>
      <RelatedTasks path={current.path} />
    </article>
  );
}

function sameTags(a: readonly string[], b: readonly string[]): boolean {
  return a.length === b.length && a.every((x, i) => x === b[i]);
}

/** Phone: the tags of the note, with the other tags of the Brain to pick from. */
function TagSheet({
  tags,
  known,
  typed,
  onTyped,
  onToggle,
  onClose,
}: {
  tags: readonly string[];
  known: readonly string[];
  typed: string;
  onTyped: (text: string) => void;
  onToggle: (tag: string) => void;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  // The rows keep their order while the sheet is open, so a second press lands on the same one.
  const [first] = useState(tags);
  const rows = [...new Set([...tags.filter((x) => !first.includes(x) && !known.includes(x)), ...first, ...known])].slice(0, 60);
  return (
    <Sheet title={t('sb.tags.label')} className="fold" onClose={onClose}>
      <form
        className="ph-form"
        onSubmit={(event) => {
          event.preventDefault();
          const tag = cleanTag(typed);
          onTyped('');
          if (tag && !tags.includes(tag)) onToggle(tag);
        }}
      >
        <div className="sb-ph-newtag">
          <input
            aria-label={t('sb.tags.add')}
            placeholder={t('sb.phone.newTag')}
            autoComplete="off"
            value={typed}
            onChange={(event) => onTyped(event.target.value)}
          />
          <button type="submit" disabled={!typed.trim()}>
            {t('phone.add')}
          </button>
        </div>
      </form>
      <SheetRows
        onClose={onClose}
        items={rows.map((tag) => ({ id: tag, label: `#${tag}`, checked: tags.includes(tag), stay: true, onSelect: () => onToggle(tag) }))}
      />
    </Sheet>
  );
}
