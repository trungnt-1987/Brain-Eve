// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Right-hand tabs of a project page: instructions, documents and memory (round 5, W1-W4).
import { confirm } from '../../ui/confirm';
import { FileText, Link2, NotebookText, Pencil, Plus, Search, Trash2, Upload } from 'lucide-react';
import { type DragEvent, type FormEvent, useEffect, useReducer, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { listNotes, type NoteSummary } from '../../brainApi';
import {
  addMemory,
  deleteDocument,
  deleteMemory,
  editMemory,
  getInstructions,
  addGoogleDocument,
  linkNote,
  listDocuments,
  listMemories,
  patchDocument,
  type Project,
  type ProjectDocument,
  type ProjectMemory,
  type ProjectsMeta,
  saveInstructions,
  uploadDocument,
} from './api';
import { formatWhen, projectError } from './common';
import { fold } from '../../notes/search';
import { PageNote } from '../../shell/phone/PhoneBar';
import { PhoneAdd, PhoneItem } from '../../ui/phoneKit';
import { ActionSheet, Said, Sheet } from '../../ui/Sheet';
import { useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';

const MAX_INSTRUCTION_CHARS = 20000;
const MAX_DOCUMENTS = 100;

// -- instructions ----------------------------------------------------------------------------

interface InstructionsProps {
  project: Project;
  /** What is typed, null while it is the saved text. Held by the page: another tab does not drop it. */
  draft: string | null;
  setDraft: (text: string | null) => void;
}

export function InstructionsPanel({ project, draft, setDraft }: InstructionsProps) {
  const { t } = useTranslation();
  const [saved, setSaved] = useState<{ body: string; hash: string } | null>(null);
  const [status, setStatus] = useKeptNote<string | null>(`project.${project.id}.instructions.status`, null);
  const [error, setError] = useKept<string | null>(`project.${project.id}.instructionsError`, null);
  const [busy, setBusy] = useState(false);
  const phone = usePhone();
  const body = draft ?? saved?.body ?? '';

  useEffect(() => {
    let active = true;
    getInstructions(project.id)
      .then((found) => {
        if (!active) return;
        setSaved({ body: found.body, hash: found.content_hash });
      })
      .catch((err: unknown) => {
        if (active) setError(projectError(err, t));
      });
    return () => {
      active = false;
    };
  }, [project.id, t, setError]);

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!saved) return;
    setBusy(true);
    setError(null);
    try {
      const next = await saveInstructions(project.id, body, saved.hash);
      setSaved({ body: next.body, hash: next.content_hash });
      setDraft(null);
      setStatus(t('projects.instructions.saved'));
      setError(null);
    } catch (err) {
      setError(projectError(err, t));
      if (err instanceof ApiError && err.status === 409) {
        const fresh = await getInstructions(project.id);
        setDraft(null);
        setSaved({ body: fresh.body, hash: fresh.content_hash });
      }
    } finally {
      setBusy(false);
    }
  }

  const changed = saved !== null && body !== saved.body;

  if (phone) {
    return (
      <form className="proj-ph-instr" onSubmit={(e) => void save(e)}>
        <PageNote text={t('projects.instructions.help')}>{null}</PageNote>
        <textarea
          aria-label={t('projects.tabs.instructions')}
          maxLength={MAX_INSTRUCTION_CHARS}
          placeholder={t('projects.instructions.placeholder')}
          value={body}
          onChange={(e) => {
            setDraft(e.target.value);
            setStatus(null);
          }}
        />
        {error && (
          <Said>
            <p className="error" role="alert">
              {error}
            </p>
          </Said>
        )}
        <div className="proj-ph-foot">
          <span>{t('projects.instructions.chars', { count: body.length, max: MAX_INSTRUCTION_CHARS })}</span>
          {status && !changed && <span role="status">{status}</span>}
          <button type="submit" disabled={busy || !changed}>
            {t('projects.phone.save')}
          </button>
        </div>
      </form>
    );
  }

  return (
    <form className="proj-pane proj-instr-pane" onSubmit={(e) => void save(e)}>
      <p className="muted">{t('projects.instructions.help')}</p>
      <label className="visually-hidden" htmlFor="proj-instructions">
        {t('projects.tabs.instructions')}
      </label>
      <textarea
        id="proj-instructions"
        className="proj-instructions"
        rows={14}
        maxLength={MAX_INSTRUCTION_CHARS}
        placeholder={t('projects.instructions.placeholder')}
        value={body}
        onChange={(e) => {
          setDraft(e.target.value);
          setStatus(null);
        }}
      />
      <div className="proj-row proj-instr-foot">
        <span className="muted">
          {t('projects.instructions.chars', { count: body.length, max: MAX_INSTRUCTION_CHARS })}
        </span>
        <span className="spacer" />
        {status && !changed && <span className="ok-text">{status}</span>}
        <button type="submit" disabled={busy || !changed}>
          {t('projects.instructions.save')}
        </button>
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}

// -- documents -------------------------------------------------------------------------------

function sizeLabel(bytes: number): string {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  if (bytes >= 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${bytes} B`;
}

export function DocumentsPanel({
  project,
  meta,
  onChanged,
}: {
  project: Project;
  meta: ProjectsMeta | null;
  onChanged: () => void;
}) {
  const { t } = useTranslation();
  const [docs, setDocs] = useState<ProjectDocument[]>([]);
  const [notes, setNotes] = useState<NoteSummary[]>([]);
  const [notePath, setNotePath] = useState('');
  const [googleUrl, setGoogleUrl] = useKept(`project.${project.id}.google`, '');
  const [googleBusy, setGoogleBusy] = useState(false);
  const [uploading, setUploading] = useState<string | null>(null);
  const [editing, setEditing] = useKept<{ id: string; summary: string } | null>(`project.${project.id}.summary`, null);
  const [dragging, setDragging] = useState(false);
  const phone = usePhone();
  /** Phone: what "Thêm tài liệu" is asking for. */
  const [adding, setAdding] = useKept<'menu' | 'note' | { google: number } | null>(`project.${project.id}.adding`, null);
  // Kept over a turn of the phone: an answer that comes later is said in the screen drawn since.
  const [error, setError] = useKept<string | null>(`project.${project.id}.docsError`, null);
  const [version, reload] = useReducer((n: number) => n + 1, 0);
  const input = useRef<HTMLInputElement | null>(null);
  const maxBytes = meta?.max_file_bytes ?? 20 * 1024 * 1024;
  const accept = (meta?.file_types ?? ['pdf', 'docx', 'xlsx', 'txt', 'md', 'csv']).map((x) => `.${x}`).join(',');

  useEffect(() => {
    let active = true;
    listDocuments(project.id)
      .then((rows) => {
        if (active) setDocs(rows);
      })
      .catch((err: unknown) => {
        if (active) setError(projectError(err, t, maxBytes));
      });
    return () => {
      active = false;
    };
  }, [project.id, version, t, maxBytes, setError]);

  useEffect(() => {
    let active = true;
    listNotes()
      .then((rows) => {
        if (active) setNotes(rows.filter((n) => !n.path.startsWith('projects/')));
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);

  async function upload(files: FileList | File[]) {
    for (const file of Array.from(files)) {
      if (file.size > maxBytes) {
        setError(`${file.name}: ${t('projects.errors.too_large', { mb: Math.round(maxBytes / 1048576) })}`);
        continue;
      }
      setUploading(file.name);
      try {
        await uploadDocument(project.id, file);
        setError(null);
      } catch (err) {
        setError(`${file.name}: ${projectError(err, t, maxBytes)}`);
      }
    }
    setUploading(null);
    if (input.current) input.current.value = '';
    reload();
    onChanged();
  }

  async function run(action: () => Promise<unknown>) {
    setError(null);
    try {
      await action();
      setError(null);
    } catch (err) {
      setError(projectError(err, t, maxBytes));
    }
    reload();
    onChanged();
  }

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    if (event.dataTransfer.files.length > 0) void upload(event.dataTransfer.files);
  }

  async function addNote(event: FormEvent) {
    event.preventDefault();
    const path = notePath.trim();
    if (!path) return;
    await run(async () => {
      await linkNote(project.id, path);
      setNotePath('');
    });
  }

  async function addGoogle(event: FormEvent) {
    event.preventDefault();
    const url = googleUrl.trim();
    if (!url) return;
    const asked = typeof adding === 'object' ? adding?.google : undefined;
    setGoogleBusy(true);
    await run(async () => {
      await addGoogleDocument(project.id, url);
      // The sheet may have been closed and opened again for another link before the answer came.
      setGoogleUrl((now) => (now.trim() === url ? '' : now));
      setAdding((now) => (typeof now === 'object' && now?.google === asked ? null : now));
    });
    setGoogleBusy(false);
  }

  if (phone) {
    const wanted = fold(notePath.trim());
    const open = editing ? docs.find((d) => d.id === editing.id) : undefined;
    return (
      <>
        <PageNote
          text={
            <>
              <p>{t('projects.documents.help', { mb: Math.round(maxBytes / 1048576), max: MAX_DOCUMENTS })}</p>
              <p>{t('projects.documents.notInGit')}</p>
            </>
          }
        >
          {null}
        </PageNote>
        <input
          ref={input}
          type="file"
          multiple
          hidden
          accept={accept}
          onChange={(e) => {
            if (e.target.files && e.target.files.length > 0) void upload(e.target.files);
          }}
        />
        {error && (
          <Said>
            <p className="error" role="alert">
              {error}
            </p>
          </Said>
        )}
        {uploading && (
          <p className="muted" role="status">
            {t('projects.documents.uploading', { name: uploading })}
          </p>
        )}
        {docs.length === 0 ? (
          <p className="ph-empty">{t('projects.documents.empty')}</p>
        ) : (
          <ul className="ph-list">
            {docs.map((d) => (
              <PhoneItem
                key={d.id}
                icon={d.kind === 'note' ? NotebookText : FileText}
                title={d.name}
                sub={
                  <>
                    {d.kind === 'note' ? t('projects.phone.note') : `${d.file_type.toUpperCase()} · ${sizeLabel(d.size_bytes)}`}
                    {d.status === 'missing' ? <em> · {t('projects.documents.missing')}</em> : d.summary && ` · ${d.summary}`}
                  </>
                }
                onOpen={d.kind === 'file' ? () => setEditing({ id: d.id, summary: d.summary }) : undefined}
                to={d.kind === 'note' && d.note_path ? `/brain?note=${encodeURIComponent(d.note_path)}` : undefined}
                menu={[
                  ...(d.kind === 'file'
                    ? [{ icon: Pencil, label: t('projects.documents.editSummary'), onSelect: () => setEditing({ id: d.id, summary: d.summary }) }]
                    : []),
                  '-' as const,
                  {
                    icon: Trash2,
                    label: t('projects.documents.delete'),
                    danger: true,
                    onSelect: () => {
                      void confirm({
                        body: t('projects.documents.confirmDelete', { name: d.name }),
                        confirmLabel: t('projects.documents.delete'),
                        tone: 'danger',
                      }).then((ok) => {
                        if (ok) void run(() => deleteDocument(project.id, d.id));
                      });
                    },
                  },
                ].filter((item, index) => index > 0 || item !== '-')}
                menuName={d.name}
              />
            ))}
          </ul>
        )}
        <button type="button" className={`ph-more${docs.length === 0 ? ' top' : ''}`} aria-haspopup="dialog" onClick={() => setAdding('menu')}>
          <Plus aria-hidden="true" />
          {t('projects.phone.addDocument')}
        </button>
        {adding === 'menu' && (
          <ActionSheet
            title={t('projects.phone.addDocument')}
            onClose={() => setAdding(null)}
            items={[
              { icon: Upload, label: t('projects.documents.upload'), sub: t('projects.phone.types'), onSelect: () => input.current?.click() },
              { icon: NotebookText, label: t('projects.documents.linkNote'), onSelect: () => setAdding('note') },
              { icon: Link2, label: t('projects.phone.google'), onSelect: () => setAdding({ google: Date.now() }) },
            ]}
          />
        )}
        {adding === 'note' && (
          <Sheet
            title={t('projects.documents.linkNote')}
            tall
            onClose={() => {
              setAdding(null);
              setNotePath('');
            }}
          >
            <div className="ph-find">
              <Search aria-hidden="true" />
              <input
                type="search"
                aria-label={t('projects.documents.notePlaceholder')}
                placeholder={t('projects.documents.notePlaceholder')}
                value={notePath}
                onChange={(e) => setNotePath(e.target.value)}
              />
            </div>
            <ul className="ph-list">
              {notes
                .filter((n) => !wanted || fold(`${n.title} ${n.path}`).includes(wanted))
                .slice(0, 40)
                .map((n) => (
                  <PhoneItem
                    key={n.path}
                    icon={NotebookText}
                    title={n.title}
                    sub={n.path}
                    onOpen={() => {
                      setAdding(null);
                      setNotePath('');
                      void run(() => linkNote(project.id, n.path));
                    }}
                  />
                ))}
            </ul>
          </Sheet>
        )}
        {typeof adding === 'object' && adding && (
          <Sheet
            title={t('projects.phone.google')}
            className="fold"
            unsaved={googleUrl.trim() !== ''}
            onClose={() => {
              setAdding(null);
              setGoogleUrl('');
            }}
          >
            <form
              className="ph-form"
              onSubmit={(e) => void addGoogle(e)}
            >
              <input
                type="url"
                autoFocus
                aria-label={t('projects.documents.googlePlaceholder')}
                placeholder={t('projects.documents.googlePlaceholder')}
                maxLength={600}
                value={googleUrl}
                onChange={(e) => setGoogleUrl(e.target.value)}
              />
              <p className="muted">{t('projects.documents.googleHelp')}</p>
              <button type="submit" disabled={!googleUrl.trim() || googleBusy}>
                {t('projects.documents.add')}
              </button>
            </form>
          </Sheet>
        )}
        {editing && open && (
          <Sheet title={open.name} className="fold" onClose={() => setEditing(null)}>
            <form
              className="ph-form"
              onSubmit={(e) => {
                e.preventDefault();
                void run(async () => {
                  await patchDocument(project.id, open.id, editing.summary);
                  setEditing(null);
                });
              }}
            >
              <label>
                {t('projects.documents.summary')}
                <textarea rows={4} maxLength={500} value={editing.summary} onChange={(e) => setEditing({ id: open.id, summary: e.target.value })} />
              </label>
              <button type="submit">{t('projects.documents.save')}</button>
            </form>
          </Sheet>
        )}
      </>
    );
  }

  return (
    <div className="proj-pane">
      <p className="muted">
        {t('projects.documents.help', { mb: Math.round(maxBytes / 1048576), max: MAX_DOCUMENTS })}
      </p>
      <div
        className={`proj-drop${dragging ? ' on' : ''}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
      >
        <input
          ref={input}
          type="file"
          multiple
          accept={accept}
          className="visually-hidden"
          id="proj-upload"
          onChange={(e) => {
            if (e.target.files && e.target.files.length > 0) void upload(e.target.files);
          }}
        />
        <label htmlFor="proj-upload" className="secondary proj-upload-btn">
          <Upload aria-hidden="true" />
          {t('projects.documents.upload')}
        </label>
        <span className="muted">{uploading ? t('projects.documents.uploading', { name: uploading }) : t('projects.documents.drop')}</span>
      </div>
      <p className="muted small">{t('projects.documents.notInGit')}</p>

      <label className="proj-field-label" htmlFor="proj-google-url">
        {t('projects.documents.linkGoogle')}
      </label>
      <form className="proj-row" onSubmit={(e) => void addGoogle(e)}>
        <input
          id="proj-google-url"
          type="url"
          placeholder={t('projects.documents.googlePlaceholder')}
          maxLength={600}
          value={googleUrl}
          onChange={(e) => setGoogleUrl(e.target.value)}
        />
        <button type="submit" className="secondary" disabled={!googleUrl.trim() || googleBusy}>
          <Plus aria-hidden="true" />
          {t('projects.documents.add')}
        </button>
      </form>
      <p className="muted small">{t('projects.documents.googleHelp')}</p>

      <label className="proj-field-label" htmlFor="proj-note-path">
        {t('projects.documents.linkNote')}
      </label>
      <form className="proj-row" onSubmit={(e) => void addNote(e)}>
        <input
          id="proj-note-path"
          list="proj-note-list"
          placeholder={t('projects.documents.notePlaceholder')}
          maxLength={400}
          value={notePath}
          onChange={(e) => setNotePath(e.target.value)}
        />
        <datalist id="proj-note-list">
          {notes.slice(0, 500).map((n) => (
            <option key={n.path} value={n.path}>
              {n.title}
            </option>
          ))}
        </datalist>
        <button type="submit" className="secondary" disabled={!notePath.trim()}>
          <Plus aria-hidden="true" />
          {t('projects.documents.add')}
        </button>
      </form>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {docs.length === 0 && <p className="muted">{t('projects.documents.empty')}</p>}
      <ul className="proj-list">
        {docs.map((d) => (
          <li key={d.id} className={`proj-doc status-${d.status}`}>
            <div className="proj-doc-head">
              {d.kind === 'note' ? <NotebookText aria-hidden="true" /> : <FileText aria-hidden="true" />}
              <strong className="proj-doc-name" title={d.note_path ?? d.name}>
                {d.name}
              </strong>
              <span className="tag">{d.kind === 'note' ? 'note' : d.file_type.toUpperCase()}</span>
            </div>
            <p className="muted small">
              {d.kind === 'note' ? t('projects.documents.note') : sizeLabel(d.size_bytes)}
              {' · '}
              {t('projects.documents.chars', { count: d.chars })}
            </p>
            {d.status === 'missing' && <p className="error small">{t('projects.documents.missing')}</p>}
            {editing?.id === d.id ? (
              <form
                className="proj-edit"
                onSubmit={(e) => {
                  e.preventDefault();
                  void run(async () => {
                    await patchDocument(project.id, d.id, editing.summary);
                    setEditing(null);
                  });
                }}
              >
                <label className="visually-hidden" htmlFor={`sum-${d.id}`}>
                  {t('projects.documents.summary')}
                </label>
                <textarea
                  id={`sum-${d.id}`}
                  rows={3}
                  maxLength={500}
                  value={editing.summary}
                  onChange={(e) => setEditing({ id: d.id, summary: e.target.value })}
                />
                <div className="proj-row">
                  <span className="spacer" />
                  <button type="button" className="secondary" onClick={() => setEditing(null)}>
                    {t('projects.documents.cancel')}
                  </button>
                  <button type="submit">{t('projects.documents.save')}</button>
                </div>
              </form>
            ) : (
              <p className="proj-doc-summary">{d.summary}</p>
            )}
            {editing?.id !== d.id && (
              <div className="proj-row">
                <span className="spacer" />
                {d.kind === 'file' && (
                  <button
                    type="button"
                    className="icon-btn"
                    title={t('projects.documents.editSummary')}
                    aria-label={t('projects.documents.editSummary')}
                    onClick={() => setEditing({ id: d.id, summary: d.summary })}
                  >
                    <Pencil aria-hidden="true" />
                  </button>
                )}
                <button
                  type="button"
                  className="icon-btn"
                  title={t('projects.documents.delete')}
                  aria-label={t('projects.documents.delete')}
                  onClick={() => {
                    void confirm({ body: t('projects.documents.confirmDelete', { name: d.name }), confirmLabel: t('projects.documents.delete'), tone: 'danger' }).then((ok) => {
                      if (ok) void run(() => deleteDocument(project.id, d.id));
                    });
                  }}
                >
                  <Trash2 aria-hidden="true" />
                </button>
              </div>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

// -- memory ----------------------------------------------------------------------------------

export function MemoryPanel({ project, refresh }: { project: Project; refresh: number }) {
  const { t } = useTranslation();
  const [items, setItems] = useState<ProjectMemory[]>([]);
  const phone = usePhone();
  const [draft, setDraft] = useKept(`project.${project.id}.remember`, '');
  const [editing, setEditing] = useKept<{ id: string; text: string; hash: string } | null>(`project.${project.id}.memory`, null);
  const [error, setError] = useKept<string | null>(`project.${project.id}.memoryError`, null);
  const [version, reload] = useReducer((n: number) => n + 1, 0);

  useEffect(() => {
    let active = true;
    listMemories(project.id)
      .then((rows) => {
        if (active) setItems(rows);
      })
      .catch((err: unknown) => {
        if (active) setError(projectError(err, t));
      });
    return () => {
      active = false;
    };
  }, [project.id, version, refresh, t, setError]);

  async function run(action: () => Promise<unknown>) {
    setError(null);
    try {
      await action();
      setError(null);
    } catch (err) {
      setError(projectError(err, t));
    }
    reload();
  }

  if (phone) {
    return (
      <>
        <PageNote text={t('projects.memory.help')}>{null}</PageNote>
        <div className="proj-ph-add">
          <PhoneAdd
            label={t('projects.phone.remember')}
            max={2000}
            text={draft}
            onText={setDraft}
            onAdd={(text) => void run(() => addMemory(project.id, text))}
          />
        </div>
        {error && (
          <Said>
            <p className="error" role="alert">
              {error}
            </p>
          </Said>
        )}
        {items.length === 0 ? (
          <p className="ph-empty">{t('projects.memory.empty')}</p>
        ) : (
          <ul className="ph-list">
            {items.map((m) => (
              <PhoneItem
                key={m.id}
                className="long three"
                title={m.text}
                sub={`${m.source === 'eve' ? t('projects.memory.byEve') : t('projects.memory.byOwner')} · ${formatWhen(m.created_at)}`}
                onOpen={() => setEditing({ id: m.id, text: m.text, hash: m.content_hash })}
                menu={[
                  { icon: Pencil, label: t('projects.memory.edit'), onSelect: () => setEditing({ id: m.id, text: m.text, hash: m.content_hash }) },
                  '-',
                  {
                    icon: Trash2,
                    label: t('projects.memory.delete'),
                    danger: true,
                    onSelect: () => {
                      void confirm({
                        body: t('projects.memory.confirmDelete'),
                        confirmLabel: t('projects.memory.delete'),
                        tone: 'danger',
                      }).then((ok) => {
                        if (ok) void run(() => deleteMemory(project.id, m.id));
                      });
                    },
                  },
                ]}
                menuName={m.text}
              />
            ))}
          </ul>
        )}
        {editing && (
          <Sheet title={t('projects.memory.edit')} className="fold" onClose={() => setEditing(null)}>
            <form
              className="ph-form"
              onSubmit={(e) => {
                e.preventDefault();
                void run(async () => {
                  await editMemory(project.id, editing.id, editing.text, editing.hash);
                  setEditing(null);
                });
              }}
            >
              <textarea
                aria-label={t('projects.memory.edit')}
                rows={5}
                maxLength={2000}
                value={editing.text}
                onChange={(e) => setEditing({ ...editing, text: e.target.value })}
              />
              <button type="submit" disabled={!editing.text.trim()}>
                {t('projects.memory.save')}
              </button>
            </form>
          </Sheet>
        )}
      </>
    );
  }

  return (
    <div className="proj-pane">
      <p className="muted">{t('projects.memory.help')}</p>
      <form
        className="proj-add-memory"
        onSubmit={(e) => {
          e.preventDefault();
          const text = draft.trim();
          if (!text) return;
          void run(async () => {
            await addMemory(project.id, text);
            setDraft('');
          });
        }}
      >
        <label className="visually-hidden" htmlFor="proj-memory-new">
          {t('projects.memory.add')}
        </label>
        <textarea
          id="proj-memory-new"
          rows={2}
          maxLength={2000}
          placeholder={t('projects.memory.placeholder')}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
        />
        <div className="proj-row">
          <span className="spacer" />
          <button type="submit" disabled={!draft.trim()}>
            {t('projects.memory.add')}
          </button>
        </div>
      </form>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {items.length === 0 && <p className="muted">{t('projects.memory.empty')}</p>}
      <ul className="proj-list">
        {items.map((m) => (
          <li key={m.id} className="proj-memory">
            {editing?.id === m.id ? (
              <form
                className="proj-edit"
                onSubmit={(e) => {
                  e.preventDefault();
                  void run(async () => {
                    await editMemory(project.id, m.id, editing.text, editing.hash);
                    setEditing(null);
                  });
                }}
              >
                <label className="visually-hidden" htmlFor={`mem-${m.id}`}>
                  {t('projects.memory.edit')}
                </label>
                <textarea
                  id={`mem-${m.id}`}
                  rows={3}
                  maxLength={2000}
                  value={editing.text}
                  onChange={(e) => setEditing({ ...editing, text: e.target.value })}
                />
                <div className="proj-row">
                  <span className="spacer" />
                  <button type="button" className="secondary" onClick={() => setEditing(null)}>
                    {t('projects.memory.cancel')}
                  </button>
                  <button type="submit">{t('projects.memory.save')}</button>
                </div>
              </form>
            ) : (
              <>
                <p className="proj-memory-text">{m.text}</p>
                <div className="proj-row">
                  <span className={`tag ${m.source === 'eve' ? 'tag-eve' : ''}`}>
                    {m.source === 'eve' ? t('projects.memory.byEve') : t('projects.memory.byOwner')}
                  </span>
                  <span className="muted small">{formatWhen(m.created_at)}</span>
                  <span className="spacer" />
                  <button
                    type="button"
                    className="icon-btn"
                    title={t('projects.memory.edit')}
                    aria-label={t('projects.memory.edit')}
                    onClick={() => setEditing({ id: m.id, text: m.text, hash: m.content_hash })}
                  >
                    <Pencil aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    className="icon-btn"
                    title={t('projects.memory.delete')}
                    aria-label={t('projects.memory.delete')}
                    onClick={() => {
                      void confirm({ body: t('projects.memory.confirmDelete'), confirmLabel: t('projects.memory.delete'), tone: 'danger' }).then((ok) => {
                        if (ok) void run(() => deleteMemory(project.id, m.id));
                      });
                    }}
                  >
                    <Trash2 aria-hidden="true" />
                  </button>
                </div>
              </>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
