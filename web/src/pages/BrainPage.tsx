// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';

import { ApiError } from '../api';
import {
  deleteNote,
  getGraph,
  listNotes,
  readNote,
  saveNote,
  searchNotes,
  type GraphData,
  type Note,
  type NoteSummary,
  type SearchHit,
} from '../brainApi';
import { GraphView } from '../components/GraphView';

type Tab = 'notes' | 'graph';

export function BrainPage() {
  const { t } = useTranslation();
  const [tab, setTab] = useState<Tab>('notes');
  const [notes, setNotes] = useState<NoteSummary[]>([]);
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [query, setQuery] = useState('');
  const [current, setCurrent] = useState<Note | null>(null);
  const [draft, setDraft] = useState('');
  const [newPath, setNewPath] = useState('');
  const [graph, setGraph] = useState<GraphData | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  // Only the latest search may update the list: an older, slower response must not overwrite it.
  const searchSeq = useRef(0);

  const refresh = useCallback(async () => {
    setNotes(await listNotes());
  }, []);

  useEffect(() => {
    let active = true;
    listNotes()
      .then((items) => {
        if (active) setNotes(items);
      })
      .catch(() => {
        if (active) setMessage(t('brain.error.load'));
      });
    return () => {
      active = false;
    };
  }, [t]);

  // Deep link from the Overview's "recent notes": /brain?note=<path>.
  const [params] = useSearchParams();
  const linked = params.get('note');
  useEffect(() => {
    if (!linked) return;
    let active = true;
    readNote(linked)
      .then((note) => {
        if (!active) return;
        setCurrent(note);
        setDraft(note.body);
        setTab('notes');
      })
      .catch(() => {
        if (active) setMessage(t('brain.error.load'));
      });
    return () => {
      active = false;
    };
  }, [linked, t]);

  useEffect(() => {
    if (tab === 'graph') getGraph().then(setGraph).catch(() => setMessage(t('brain.error.load')));
  }, [tab, t]);

  async function open(path: string) {
    setMessage(null);
    try {
      const note = await readNote(path);
      setCurrent(note);
      setDraft(note.body);
      setTab('notes');
    } catch {
      setMessage(t('brain.error.load'));
    }
  }

  async function runSearch(event: React.FormEvent) {
    event.preventDefault();
    const q = query.trim();
    const seq = ++searchSeq.current;
    if (!q) {
      setHits(null);
      return;
    }
    try {
      const result = await searchNotes(q);
      if (seq === searchSeq.current) setHits(result);
    } catch {
      if (seq === searchSeq.current) setMessage(t('brain.error.load'));
    }
  }

  async function save() {
    if (!current) return;
    try {
      const result = await saveNote(current.path, draft, current.frontmatter, current.content_hash || null);
      setCurrent({ ...result.note, backlinks: current.backlinks });
      setMessage(result.commit ? t('brain.saved') : t('brain.unchanged'));
      await refresh();
    } catch (error) {
      setMessage(error instanceof ApiError && error.status === 409 ? t('brain.error.conflict') : t('brain.error.save'));
    }
  }

  async function create(event: React.FormEvent) {
    event.preventDefault();
    let path = newPath.trim();
    if (!path) return;
    if (!path.toLowerCase().endsWith('.md')) path += '.md';
    if (!path.includes('/')) path = `notes/${path}`;
    try {
      const name = (path.split('/').pop() ?? path).replace(/\.md$/i, '');
      await saveNote(path, `# ${name}\n`, {}, null);
      setNewPath('');
      await refresh();
      await open(path);
    } catch {
      setMessage(t('brain.error.save'));
    }
  }

  async function remove() {
    if (!current) return;
    // Same safeguard as chats and reminders; git history still keeps the old version.
    if (!window.confirm(t('brain.confirmDelete', { path: current.path }))) return;
    await deleteNote(current.path);
    setCurrent(null);
    setMessage(t('brain.deleted'));
    await refresh();
  }

  const list = hits ?? notes;
  return (
    <section className="brain">
      <nav className="brain-tabs">
        <button type="button" aria-pressed={tab === 'notes'} onClick={() => setTab('notes')}>
          {t('brain.tab.notes')}
        </button>
        <button type="button" aria-pressed={tab === 'graph'} onClick={() => setTab('graph')}>
          {t('brain.tab.graph')}
        </button>
      </nav>
      {message && <p role="status">{message}</p>}
      {tab === 'graph' && graph && <GraphView data={graph} onSelect={(p) => void open(p)} />}
      {tab === 'notes' && (
        <div className="brain-grid">
          <aside>
            <form onSubmit={(e) => void runSearch(e)}>
              <input
                aria-label={t('brain.search')}
                placeholder={t('brain.search')}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </form>
            <ul className="note-list">
              {list.map((item) => (
                <li key={item.path}>
                  <button type="button" className="link" onClick={() => void open(item.path)}>
                    {item.title}
                  </button>
                  <small>{item.path}</small>
                  {'snippet' in item && <small>{item.snippet}</small>}
                </li>
              ))}
              {list.length === 0 && <li>{t('brain.empty')}</li>}
            </ul>
            <form onSubmit={(e) => void create(e)}>
              <input
                aria-label={t('brain.newPath')}
                placeholder={t('brain.newPath')}
                value={newPath}
                onChange={(e) => setNewPath(e.target.value)}
              />
              <button type="submit">{t('brain.create')}</button>
            </form>
          </aside>
          <article>
            {current ? (
              <>
                <h2>{current.title}</h2>
                <small>{current.path}</small>
                <textarea
                  aria-label={t('brain.body')}
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  rows={18}
                />
                <div className="actions">
                  <button type="button" onClick={() => void save()}>
                    {t('brain.save')}
                  </button>
                  <button type="button" className="secondary" onClick={() => void remove()}>
                    {t('brain.delete')}
                  </button>
                </div>
                {current.backlinks.length > 0 && (
                  <p>
                    {t('brain.backlinks')}:{' '}
                    {current.backlinks.map((b) => (
                      <button key={b} type="button" className="link" onClick={() => void open(b)}>
                        {b}
                      </button>
                    ))}
                  </p>
                )}
              </>
            ) : (
              <p>{t('brain.pick')}</p>
            )}
          </article>
        </div>
      )}
    </section>
  );
}
