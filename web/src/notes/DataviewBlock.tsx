// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// A ```dataview or ```tasks block that runs (v0.0.3 C7): task lists grouped by note with
// checkboxes that save into the note they come from, note lists, tables, and "+ Việc".
import { Plus } from 'lucide-react';
import { type FormEvent, useCallback, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { addTask, checkTask, invalidateIndex, mdIndex, onIndexChange } from '../brainApi';
import { evaluate, fromFolders, type IndexNote, type IndexTask, parseDataview, parseTasks, type Query, QueryError, run, show } from './dataview';
import './dataview.css';
import './i18n-tasks';

function message(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

function today(): Date {
  return new Date();
}

function todayIso(): string {
  const d = today();
  const p = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

/** One task line with a checkbox that writes to its own note. */
export function TaskLine({ note, task, onDone }: { note: IndexNote; task: IndexTask; onDone: () => void }) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const late = !task.checked && task.due !== undefined && task.due < todayIso();

  async function toggle() {
    setBusy(true);
    try {
      await checkTask(note.path, task.line, !task.checked, task.raw);
      setError(null);
      invalidateIndex();
      onDone();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className={task.checked ? 'dv-task dv-done' : 'dv-task'}>
      <label>
        <input type="checkbox" checked={task.checked} disabled={busy} onChange={() => void toggle()} />{' '}
        <span>{task.text}</span>
      </label>
      {task.due && <span className={late ? 'dv-badge dv-late' : 'dv-badge'}>📅 {task.due}</span>}
      {error && (
        <span className="error" role="alert">
          {' '}
          {t('tasks.dv.changed')}
        </span>
      )}
    </li>
  );
}

function AddTask({ onAdded }: { onAdded: () => void }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState('');
  const [due, setDue] = useState('');
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!text.trim()) return;
    try {
      await addTask(text.trim(), due);
      setText('');
      setDue('');
      setOpen(false);
      setError(null);
      invalidateIndex();
      onAdded();
    } catch (err) {
      setError(message(err));
    }
  }

  if (!open)
    return (
      <button type="button" className="cx-ghost dv-small dv-add" onClick={() => setOpen(true)}>
        <Plus aria-hidden="true" /> {t('tasks.dv.add')}
      </button>
    );
  return (
    <form className="dv-addform" onSubmit={(e) => void submit(e)}>
      <input
        autoFocus
        value={text}
        maxLength={500}
        placeholder={t('tasks.dv.addText')}
        aria-label={t('tasks.dv.addText')}
        onChange={(e) => setText(e.target.value)}
      />
      <input type="date" value={due} aria-label={t('tasks.dv.addDue')} onChange={(e) => setDue(e.target.value)} />
      <button type="submit" className="cx-primary dv-small" disabled={!text.trim()}>
        {t('tasks.dv.addSave')}
      </button>
      <button type="button" className="cx-ghost dv-small" onClick={() => setOpen(false)}>
        {t('tasks.dv.cancel')}
      </button>
      {error && (
        <span className="error" role="alert">
          {error}
        </span>
      )}
    </form>
  );
}

/** A query block. ``onOpenNote`` opens a note of the result (a link). */
export function DataviewBlock({ source, lang, onOpenNote }: { source: string; lang: 'dataview' | 'tasks' | 'dataviewjs'; onOpenNote?: (path: string) => void }) {
  const { t } = useTranslation();
  const [notes, setNotes] = useState<IndexNote[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const parsed = useMemo<{ q: Query | null; error: string | null }>(() => {
    if (lang === 'dataviewjs') return { q: null, error: t('tasks.dv.noJs') };
    try {
      return { q: lang === 'tasks' ? parseTasks(source, today()) : parseDataview(source), error: null };
    } catch (err) {
      return { q: null, error: err instanceof QueryError ? err.message : message(err) };
    }
  }, [lang, source, t]);
  const folders = useMemo(() => (parsed.q ? fromFolders(parsed.q.from) : []), [parsed.q]);
  const refresh = useCallback(() => setTick((n) => n + 1), []);

  useEffect(() => onIndexChange(refresh), [refresh]);

  useEffect(() => {
    if (!parsed.q) return;
    let live = true;
    mdIndex(folders)
      .then((rows) => live && setNotes(rows))
      .catch((err: unknown) => live && setError(message(err)));
    return () => {
      live = false;
    };
  }, [parsed.q, folders, tick]);

  if (parsed.error)
    return (
      <div className="dv-block dv-error" role="alert">
        <p>{t('tasks.dv.bad', { message: parsed.error })}</p>
        <pre>{source}</pre>
      </div>
    );
  const q = parsed.q as Query;
  let rows: ReturnType<typeof run> = [];
  let runError: string | null = null;
  try {
    rows = notes ? run(q, notes, today()) : [];
  } catch (err) {
    runError = message(err);
  }
  const groups = new Map<string, { note: IndexNote; tasks: IndexTask[] }>();
  if (q.kind === 'TASK')
    for (const r of rows) {
      if (!r.task) continue;
      const g = groups.get(r.note.path) ?? { note: r.note, tasks: [] };
      g.tasks.push(r.task);
      groups.set(r.note.path, g);
    }
  const link = (note: IndexNote) =>
    onOpenNote ? (
      <button type="button" className="md-wiki" onClick={() => onOpenNote(note.path)}>
        {note.name.replace(/\.md$/i, '')}
      </button>
    ) : (
      <span>{note.name.replace(/\.md$/i, '')}</span>
    );

  return (
    <div className="dv-block">
      {q.kind === 'TASK' && <AddTask onAdded={refresh} />}
      {q.skipped.length > 0 && <p className="muted">{t('tasks.dv.skipped', { lines: q.skipped.join(' · ') })}</p>}
      {(error ?? runError) && (
        <p className="error" role="alert">
          {error ?? runError}
        </p>
      )}
      {notes === null && !error && <p className="muted">{t('tasks.dv.loading')}</p>}
      {notes !== null && rows.length === 0 && <p className="muted">{t('tasks.dv.empty')}</p>}
      {q.kind === 'TASK' &&
        [...groups.values()].map((g) => (
          <section key={g.note.path} className="dv-group">
            <h5>{link(g.note)}</h5>
            <ul>
              {g.tasks.map((task) => (
                <TaskLine key={`${task.line}-${task.raw}`} note={g.note} task={task} onDone={refresh} />
              ))}
            </ul>
          </section>
        ))}
      {q.kind === 'LIST' && (
        <ul>
          {rows.map((r) => (
            <li key={r.note.path}>{link(r.note)}</li>
          ))}
        </ul>
      )}
      {q.kind === 'TABLE' && rows.length > 0 && (
        <div className="md-table">
          <table>
            <thead>
              <tr>
                {!q.withoutId && <th>{t('tasks.dv.file')}</th>}
                {q.columns.map((c) => (
                  <th key={c.label}>{c.label}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.note.path}>
                  {!q.withoutId && <td>{link(r.note)}</td>}
                  {q.columns.map((c) => (
                    <td key={c.label}>{show(evaluateCell(c.expr, r))}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function evaluateCell(expr: Parameters<typeof evaluate>[0], row: Parameters<typeof evaluate>[1]) {
  return evaluate(expr, row, today());
}
