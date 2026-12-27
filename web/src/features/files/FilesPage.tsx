// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Tệp tin (v0.0.3 C6): every file of the open Brain, as ma_nguon-mau's file manager. Browse,
// search by name or content, edit text files, see pictures and PDFs, upload, download, zip a
// folder, rename and delete with Hoàn tác. The server keeps hidden folders and links out.
import { confirm } from '../../ui/confirm';
import {
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  CornerLeftUp,
  Download,
  ExternalLink,
  FileArchive,
  File as FileIcon,
  FilePlus2,
  FileText,
  Folder,
  FolderPlus,
  Home,
  NotebookText,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate, useSearchParams } from 'react-router';

import { ApiError } from '../../api';
import appI18n from '../../i18n';
import { type Column, DataTable } from '../../ui/DataTable';
import { formatDateTime } from '../../ui/datetime';
import { BarButton, PageNote, PhoneHead } from '../../shell/phone/PhoneBar';
import { NameSheet, PhoneChips, PhoneItem } from '../../ui/phoneKit';
import { ActionSheet, Said, type SheetEntry } from '../../ui/Sheet';
import { usePhone } from '../../ui/usePhone';
import { useTurn } from '../../ui/useTurn';
import {
  type Change,
  countText,
  createEntry,
  deleteCheck,
  deleteEntry,
  type FileEntry,
  folderSize,
  formatSize,
  listFolder,
  type Listing,
  openKind,
  rawUrl,
  readText,
  renameEntry,
  saveText,
  searchFiles,
  type TextFile,
  undoChange,
  uploadFile,
  zipUrl,
} from './api';
import './files.css';
import './i18n';

/** Refusals the page can say in the owner's language (QA3-010): the server names the reason
 * in ``error.details.reason``; its English sentence is only the fallback. */
const REASONS = ['name_exists', 'invalid_name', 'path_too_long', 'symlink', 'system_folder'] as const;

function message(err: unknown): string {
  if (err instanceof ApiError) {
    const reason = REASONS.find((r) => r === err.details.reason) ?? (err.code === 'not_found' ? 'not_found' : null);
    if (reason) return appI18n.t(`files.errors.${reason}`);
  }
  return err instanceof Error ? err.message : String(err);
}

function parentOf(path: string): string {
  const cut = path.lastIndexOf('/');
  return cut > 0 ? path.slice(0, cut) : '';
}

function nameOf(path: string): string {
  return path.slice(path.lastIndexOf('/') + 1);
}

interface Notice {
  text: string;
  undo?: string;
  error?: boolean;
}

type Scope = 'name' | 'content';

/** The open text file: what was read, what is typed, and the save state. */
interface Open {
  file: TextFile;
  text: string;
  state: 'saved' | 'saving' | 'unsaved' | 'conflict' | 'failed';
  error?: string;
}

function TextEditor({
  open,
  onChange,
  onSave,
  onReload,
}: {
  open: Open;
  onChange: (text: string) => void;
  onSave: () => void;
  onReload: () => void;
}) {
  const { t, i18n } = useTranslation();
  const counts = countText(open.text, open.file.path.endsWith('.md'));
  const name = nameOf(open.file.path);
  return (
    <div className="fl-editor">
      <textarea
        value={open.text}
        aria-label={t('files.editor.label', { name })}
        spellCheck={false}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
            e.preventDefault();
            onSave();
          }
        }}
      />
      <div className="fl-status">
        <span title={t('files.editor.countsHint', { count: counts.noSpace })}>
          {t('files.editor.counts', {
            words: counts.words.toLocaleString(i18n.language),
            chars: counts.chars.toLocaleString(i18n.language),
          })}
        </span>
        <span role="status" className={open.state === 'conflict' || open.state === 'failed' ? 'error' : 'muted'}>
          {open.state === 'saving' && t('files.editor.saving')}
          {open.state === 'saved' && t('files.editor.saved')}
          {open.state === 'unsaved' && t('files.editor.unsaved')}
          {open.state === 'conflict' && t('files.editor.changed')}
          {open.state === 'failed' && t('files.editor.saveFailed', { message: open.error ?? '' })}
        </span>
        {open.state === 'conflict' ? (
          <button type="button" className="secondary btn-sm" onClick={onReload}>
            {t('files.editor.reloadFile')}
          </button>
        ) : (
          <button type="button" className="btn-sm" disabled={open.state === 'saved' || open.state === 'saving'} onClick={onSave}>
            {t('files.save')}
          </button>
        )}
      </div>
    </div>
  );
}

export function FilesPage() {
  const { t, i18n } = useTranslation();
  const phone = usePhone();
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const folder = params.get('path') ?? '';
  const filePath = params.get('file');
  const [listing, setListing] = useState<Listing | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [scope, setScope] = useState<Scope>('name');
  const [results, setResults] = useState<FileEntry[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [creating, setCreating] = useState<'dir' | 'file' | null>(null);
  const [newName, setNewName] = useState('');
  const [renaming, setRenaming] = useState<{ path: string; name: string } | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [open, setOpen] = useState<Open | null>(null);
  const [binary, setBinary] = useState(false);
  const [gone, setGone] = useState(false);
  const viewRef = useRef<HTMLElement>(null);
  const [history, setHistory] = useState<{ list: string[]; at: number }>({ list: [], at: -1 });
  const upload = useRef<HTMLInputElement>(null);
  /** Phone: the sheet of "+", and whether the search box is open. */
  const [adding, setAdding] = useState(false);
  const [finding, setFinding] = useState(false);
  const openRef = useRef<Open | null>(null);
  openRef.current = open;

  const go = useCallback(
    (next: { path?: string; file?: string | null }) => {
      const p = new URLSearchParams(params);
      if (next.path !== undefined) {
        if (next.path) p.set('path', next.path);
        else p.delete('path');
      }
      if (next.file !== undefined) {
        if (next.file) p.set('file', next.file);
        else p.delete('file');
      }
      setParams(p);
    },
    [params, setParams],
  );

  const listTurn = useTurn();
  const load = useCallback(async () => {
    const mine = listTurn();
    try {
      const next = await listFolder(folder);
      if (!mine()) return; // another folder was opened meanwhile
      setListing(next);
      setFailed(null);
    } catch (err) {
      if (mine()) setFailed(t('files.loadFailed', { message: message(err) }));
    }
  }, [folder, listTurn, t]);

  useEffect(() => {
    void load();
  }, [load]);

  // Search as the owner types (a short pause), by name or in the text of files.
  useEffect(() => {
    const words = query.trim();
    if (!words || (scope === 'content' && words.length < 2)) {
      setResults(null);
      return;
    }
    let live = true;
    setSearching(true);
    const timer = window.setTimeout(() => {
      searchFiles(words, scope)
        .then((rows) => live && setResults(rows))
        .catch((err: unknown) => live && setNotice({ text: message(err), error: true }))
        .finally(() => live && setSearching(false));
    }, 300);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [query, scope]);

  const save = useCallback(async () => {
    const cur = openRef.current;
    if (!cur || cur.state === 'saved' || cur.state === 'saving' || cur.state === 'conflict') return;
    setOpen({ ...cur, state: 'saving' });
    try {
      await saveText(cur.file.path, cur.text, cur.file.content_hash);
      const fresh = await readText(cur.file.path);
      setOpen((now) => (now && now.file.path === cur.file.path ? { file: fresh, text: now.text === cur.text ? fresh.text : now.text, state: now.text === cur.text ? 'saved' : 'unsaved' } : now));
    } catch (err) {
      const conflict = err instanceof ApiError && err.status === 409;
      setOpen((now) => (now ? { ...now, state: conflict ? 'conflict' : 'failed', error: message(err) } : now));
    }
  }, []);

  // Open the file named in the address: text in the editor, the rest by its kind.
  useEffect(() => {
    setGone(false);
    if (!filePath) {
      setOpen(null);
      setBinary(false);
      return;
    }
    const kind = openKind(nameOf(filePath));
    setBinary(false);
    if (kind !== 'text' && kind !== 'note') {
      setOpen(null);
      return;
    }
    let live = true;
    readText(filePath)
      .then((file) => live && setOpen({ file, text: file.text, state: 'saved' }))
      .catch((err: unknown) => {
        if (!live) return;
        setOpen(null);
        // A link to a file that is no longer there says so; it is not "a file to download"
        // (QA7-006).
        if (err instanceof ApiError && err.status === 404) setGone(true);
        else setBinary(true);
      });
    return () => {
      live = false;
    };
  }, [filePath]);

  // On a narrow screen the viewer sits under the whole list: bring it into view when a file
  // opens, or the tap looks like nothing happened (QA7-005). Once more when its text has come:
  // the empty viewer is short, so the page could not scroll far enough the first time. Side by
  // side there is nothing to do.
  const shownPath = open?.file.path;
  useEffect(() => {
    const view = viewRef.current;
    if (!filePath || !view || !window.matchMedia?.('(max-width: 1199px)').matches) return;
    view.scrollIntoView?.({ block: 'start' });
    view.focus({ preventScroll: true });
  }, [filePath, shownPath, binary, gone]);

  async function openFile(path: string, record = true) {
    // Leaving a file with unsaved text saves it first (ma_nguon-mau autosaves on switch).
    if (openRef.current && openRef.current.state === 'unsaved') await save();
    if (record) {
      setHistory((h) => {
        const list = [...h.list.slice(0, h.at + 1), path].slice(-50);
        return { list, at: list.length - 1 };
      });
    }
    go({ path: parentOf(path), file: path });
  }

  function step(delta: number) {
    const at = history.at + delta;
    const path = history.list[at];
    if (path === undefined) return;
    setHistory({ ...history, at });
    void openFile(path, false);
  }

  async function act(work: () => Promise<Change>, done: (c: Change) => string) {
    setNotice(null);
    try {
      const change = await work();
      setNotice({ text: done(change), undo: change.commit ?? undefined });
      await load();
      return change;
    } catch (err) {
      setNotice({ text: message(err), error: true });
      return null;
    }
  }

  async function create(typed: string) {
    const name = typed.trim();
    if (!name || !creating) return;
    const kind = creating;
    const change = await act(() => createEntry(folder, name, kind), (c) => t('files.created', { name: nameOf(c.path) }));
    if (change) {
      setCreating(null);
      setNewName('');
      if (kind === 'file') void openFile(change.path);
    }
  }

  async function rename(typed: string) {
    const name = typed.trim();
    if (!renaming || !name) return;
    const from = renaming.path;
    const change = await act(() => renameEntry(from, name), (c) => t('files.renamed', { name: nameOf(c.path) }));
    if (change) {
      setRenaming(null);
      if (filePath === from) go({ file: change.path });
    }
  }

  async function remove(entry: FileEntry) {
    // What git does not hold (a file above 25 MB, a folder kept out of the history) cannot be
    // undone: the question says so before the delete, not after (QA3-009).
    let lost: number;
    try {
      lost = (await deleteCheck(entry.path)).unrecoverable;
    } catch (err) {
      setNotice({ text: message(err), error: true });
      return;
    }
    const body =
      entry.kind === 'dir'
        ? lost > 0
          ? t('files.confirmDeleteDirLost', { name: entry.name, count: lost })
          : t('files.confirmDeleteDir', { name: entry.name })
        : t(lost > 0 ? 'files.confirmDeleteLost' : 'files.confirmDelete', { name: entry.name });
    if (!(await confirm({ body, confirmLabel: t('files.delete'), tone: 'danger' }))) return;
    await act(
      () => deleteEntry(entry.path),
      (c) => t(c.commit ? 'files.deleted' : 'files.deletedNoUndo', { name: entry.name }),
    );
    if (filePath && (filePath === entry.path || filePath.startsWith(`${entry.path}/`))) go({ file: null });
  }

  async function undo(sha: string) {
    try {
      await undoChange(sha);
      setNotice({ text: t('files.undone') });
      await load();
    } catch (err) {
      setNotice({ text: message(err), error: true });
    }
  }

  async function sendFiles(files: FileList | null) {
    if (!files || !listing) return;
    const list = Array.from(files);
    let done = 0;
    for (const file of list) {
      if (file.size > listing.upload_max_bytes) {
        setNotice({ text: t('files.tooLarge', { name: file.name, max: formatSize(listing.upload_max_bytes, i18n.language) }), error: true });
        continue;
      }
      setNotice({ text: t('files.uploading', { done, total: list.length }) });
      try {
        await uploadFile(folder, file);
        done += 1;
      } catch (err) {
        setNotice({ text: message(err), error: true });
      }
    }
    if (done) setNotice({ text: t('files.uploaded', { count: done }) });
    if (upload.current) upload.current.value = '';
    await load();
  }

  async function zip(path: string) {
    try {
      const size = await folderSize(path);
      if (size.files === 0) {
        setNotice({ text: t('files.zipEmpty') });
        return;
      }
      if (size.too_large) {
        setNotice({ text: t('files.zipTooLarge', { files: '20.000', size: '2 GB' }), error: true });
        return;
      }
      if (
        size.ask_first &&
        !(await confirm({ body: t('files.zipAsk', { files: size.files, size: formatSize(size.bytes, i18n.language) }) }))
      )
        return;
      window.location.assign(zipUrl(path));
    } catch (err) {
      setNotice({ text: message(err), error: true });
    }
  }

  const crumbs = useMemo(() => {
    const parts = folder ? folder.split('/') : [];
    return parts.map((part, i) => ({ name: part, path: parts.slice(0, i + 1).join('/') }));
  }, [folder]);

  const rows = results ?? listing?.entries ?? [];
  // Gone: the server said so for a text file, or the folder on screen is the file's own and
  // does not list it (a picture, a PDF).
  const isGone =
    gone || (!!filePath && !!listing && listing.path === parentOf(filePath) && !listing.entries.some((e) => e.path === filePath));
  const viewing = filePath && !isGone ? openKind(nameOf(filePath)) : null;
  const back = history.list[history.at - 1];
  const forward = history.list[history.at + 1];

  const uploadInput = <input ref={upload} type="file" multiple hidden onChange={(e) => void sendFiles(e.target.files)} />;
  const tools = (
    <>
    <button type="button" className="secondary btn-sm" disabled={!folder} title={t('files.upHint')} onClick={() => go({ path: parentOf(folder) })}>
      <ArrowUp aria-hidden="true" /> {t('files.up')}
    </button>
    <button type="button" className="secondary btn-sm" title={t('files.newFolderHint')} onClick={() => setCreating('dir')}>
      <FolderPlus aria-hidden="true" /> {t('files.newFolder')}
    </button>
    <button type="button" className="secondary btn-sm" title={t('files.newFileHint')} onClick={() => setCreating('file')}>
      <FilePlus2 aria-hidden="true" /> {t('files.newFile')}
    </button>
    <button type="button" className="secondary btn-sm" title={t('files.uploadHint')} onClick={() => upload.current?.click()}>
      <Upload aria-hidden="true" /> {t('files.upload')}
    </button>
    {uploadInput}
    <button type="button" className="secondary btn-sm" title={t('files.downloadFolderHint')} onClick={() => void zip(folder)}>
      <FileArchive aria-hidden="true" /> {t('files.downloadFolder')}
    </button>
    <button type="button" className="ibtn" aria-label={t('files.reload')} title={t('files.reload')} onClick={() => void load()}>
      <RefreshCw aria-hidden="true" />
    </button>
  </>
  );

  const columns: Column<FileEntry>[] = [
    {
      id: 'name',
      header: t('files.col.name'),
      sort: (e) => (results ? e.path : `${e.kind === 'dir' ? 0 : 1}${e.name.toLowerCase()}`),
      cell: (e) =>
        renaming?.path === e.path ? (
          <form
            className="fl-inline"
            onSubmit={(ev) => {
              ev.preventDefault();
              void rename(renaming.name);
            }}
          >
            <input
              autoFocus
              value={renaming.name}
              maxLength={255}
              aria-label={t('files.renameLabel', { name: e.name })}
              onChange={(ev) => setRenaming({ path: e.path, name: ev.target.value })}
            />
            <button type="submit" className="btn-sm">
              {t('files.save')}
            </button>
            <button type="button" className="secondary btn-sm" onClick={() => setRenaming(null)}>
              {t('files.cancel')}
            </button>
          </form>
        ) : (
          <div className="fl-cell">
            <button
              type="button"
              className="fl-name"
              onClick={() => (e.kind === 'dir' ? go({ path: e.path, file: null }) : void openFile(e.path))}
            >
              {e.kind === 'dir' ? <Folder aria-hidden="true" className="fl-kind dir" /> : <FileIcon aria-hidden="true" className="fl-kind" />}
              <span>{results ? e.path : e.name}</span>
            </button>
            {e.match && (
              <small className="muted fl-match">
                {e.match === 'name' ? t('files.matchName') : t('files.matchLine', { line: e.line ?? 0 })}
                {e.snippet && `: ${e.snippet}`}
              </small>
            )}
          </div>
        ),
    },
    {
      id: 'size',
      header: t('files.col.size'),
      align: 'end',
      width: '110px',
      secondary: true,
      sort: (e) => (e.kind === 'file' ? e.size : null),
      cell: (e) => (e.kind === 'file' ? formatSize(e.size, i18n.language) : '–'),
    },
    {
      id: 'modified',
      header: t('files.col.modified'),
      width: '170px',
      secondary: true,
      sort: (e) => e.modified_at ?? null,
      cell: (e) => (e.modified_at ? formatDateTime(e.modified_at) : '–'),
    },
    {
      id: 'actions',
      header: t('files.col.actions'),
      align: 'end',
      width: filePath ? '150px' : '260px',
      cell: (e) => (
        <span className="ibtn-row" role="group" aria-label={t('files.actions', { name: e.name })}>
          {results && (
            <button type="button" className="secondary btn-sm" title={t('files.whereHint')} onClick={() => go({ path: parentOf(e.path), file: null })}>
              {t('files.where')}
            </button>
          )}
          {e.kind === 'file' && openKind(e.name) === 'note' && (
            <button type="button" className="secondary btn-sm" title={t('files.noteHint')} onClick={() => navigate(`/brain?note=${encodeURIComponent(e.path)}`)}>
              {t('files.note')}
            </button>
          )}
          {e.kind === 'file' ? (
            <a className="ibtn" href={rawUrl(e.path, true)} aria-label={`${t('files.download')} ${e.name}`} title={t('files.download')}>
              <Download aria-hidden="true" />
            </a>
          ) : (
            <button type="button" className="ibtn" aria-label={`${t('files.zip')} ${e.name}`} title={t('files.zipHint')} onClick={() => void zip(e.path)}>
              <FileArchive aria-hidden="true" />
            </button>
          )}
          <button
            type="button"
            className="ibtn"
            aria-label={`${t('files.rename')} ${e.name}`}
            title={t('files.rename')}
            onClick={() => setRenaming({ path: e.path, name: e.name })}
          >
            <Pencil aria-hidden="true" />
          </button>
          <button type="button" className="ibtn danger" aria-label={`${t('files.delete')} ${e.name}`} title={t('files.delete')} onClick={() => void remove(e)}>
            <Trash2 aria-hidden="true" />
          </button>
        </span>
      ),
    },
  ];

  async function closeFile() {
    if (openRef.current?.state === 'unsaved') await save();
    go({ file: null });
  }

  const messages = (
    <>
      {notice && (
        <Said>
          <p className={notice.error ? 'error' : 'fl-notice'} role={notice.error ? 'alert' : 'status'}>
            {notice.text}{' '}
            {notice.undo && (
              <button type="button" className="fl-link" onClick={() => void undo(notice.undo ?? '')}>
                {t('files.undo')}
              </button>
            )}
          </p>
        </Said>
      )}
      {failed && (
        <p className="error" role="alert">
          {failed}
        </p>
      )}
    </>
  );
  const viewer = filePath && (
    <>
      {open && !isGone && (
        <TextEditor
          open={open}
          onChange={(text) => setOpen({ ...open, text, state: open.state === 'conflict' ? 'conflict' : 'unsaved' })}
          onSave={() => void save()}
          onReload={() =>
            void readText(open.file.path).then((file) =>
              setOpen((now) => (now?.file.path === file.path ? { file, text: file.text, state: 'saved' } : now)),
            )
          }
        />
      )}
      {viewing === 'image' && <img className="fl-image" src={rawUrl(filePath)} alt={nameOf(filePath)} />}
      {viewing === 'pdf' && (
        // Eve's pages may never be framed (frame-ancestors 'none'), so a PDF opens in its own tab.
        <p className="muted">
          <a href={rawUrl(filePath)} target="_blank" rel="noopener noreferrer">
            {t('files.editor.openPdf')}
          </a>{' '}
          · <a href={rawUrl(filePath, true)}>{t('files.download')}</a>
        </p>
      )}
      {isGone && (
        <p className="muted" role="status">
          {t('files.editor.gone')}
        </p>
      )}
      {(viewing === 'other' || binary) && !isGone && (
        <p className="muted">
          {t('files.editor.binary')}{' '}
          <a href={rawUrl(filePath, true)}>{t('files.download')}</a>
        </p>
      )}
    </>
  );

  if (phone) {
    /** The folder of a file that the search found: the box closes, the list of the folder is on show. */
    const showIn = (path: string) => {
      setQuery('');
      setFinding(false);
      go({ path, file: null });
    };
    /** The rows of "⋯" for a file or a folder. */
    const actions = (e: Pick<FileEntry, 'path' | 'name' | 'kind'>, found: boolean): SheetEntry[] => [
      ...(found ? [{ icon: CornerLeftUp, label: t('files.phone.where'), onSelect: () => showIn(parentOf(e.path)) }] : []),
      ...(e.kind === 'file' && openKind(e.name) === 'note'
        ? [{ icon: NotebookText, label: t('files.phone.brain'), to: `/brain?note=${encodeURIComponent(e.path)}` }]
        : []),
      e.kind === 'file'
        ? { icon: Download, label: t('files.phone.download'), onSelect: () => window.location.assign(rawUrl(e.path, true)) }
        : { icon: FileArchive, label: t('files.phone.zip'), onSelect: () => void zip(e.path) },
      { icon: Pencil, label: t('files.rename'), onSelect: () => setRenaming({ path: e.path, name: e.name }) },
      '-',
      {
        icon: Trash2,
        label: t('files.delete'),
        danger: true,
        onSelect: () => void remove({ size: 0, modified_at: null, ...e } as FileEntry),
      },
    ];
    // Turned on its side, the person went on to another folder: the name box is not wanted any more.
    if (renaming && renaming.path !== filePath && !rows.some((e) => e.path === renaming.path)) setRenaming(null);
    const sheets = (
      <>
        {uploadInput}
        {adding && (
          <ActionSheet
            title={t('files.phone.add', { name: folder ? nameOf(folder) : t('files.home') })}
            onClose={() => setAdding(false)}
            items={[
              { icon: Upload, label: t('files.phone.upload'), onSelect: () => upload.current?.click() },
              { icon: FilePlus2, label: t('files.phone.newFile'), onSelect: () => setCreating('file') },
              { icon: FolderPlus, label: t('files.phone.newFolder'), onSelect: () => setCreating('dir') },
            ]}
          />
        )}
        {creating && (
          <NameSheet
            title={t(creating === 'dir' ? 'files.phone.newFolder' : 'files.phone.newFile')}
            label={t(`files.namePlaceholder.${creating}`)}
            placeholder={t(`files.namePlaceholder.${creating}`)}
            start=""
            max={255}
            action={t('files.create')}
            text={newName}
            onText={setNewName}
            onClose={() => {
              setCreating(null);
              setNewName('');
            }}
            onSave={create}
          />
        )}
        {renaming && (
          <NameSheet
            title={t('files.rename')}
            label={t('files.renameLabel', { name: nameOf(renaming.path) })}
            start={nameOf(renaming.path)}
            text={renaming.name}
            onText={(name) => setRenaming({ ...renaming, name })}
            max={255}
            action={t('files.save')}
            onClose={() => setRenaming(null)}
            onSave={(name) => (name === nameOf(renaming.path) ? setRenaming(null) : rename(name))}
          />
        )}
      </>
    );
    if (filePath) {
      const name = nameOf(filePath);
      return (
        <section className="page fl-page fl-ph-file" aria-label={name} ref={viewRef} tabIndex={-1}>
          <PhoneHead
            title={name}
            sub={parentOf(filePath) || t('files.home')}
            back={{ label: t('files.editor.close'), onClick: () => void closeFile() }}
            bell={false}
            noHelp
            menu={
              isGone
                ? []
                : [
                    { icon: ExternalLink, label: t('files.phone.openTab'), onSelect: () => window.open(rawUrl(filePath), '_blank', 'noopener') },
                    ...(back ? [{ icon: ArrowLeft, label: t('files.editor.back', { name: nameOf(back) }), onSelect: () => step(-1) }] : []),
                    ...(forward
                      ? [{ icon: ArrowRight, label: t('files.editor.forward', { name: nameOf(forward) }), onSelect: () => step(1) }]
                      : []),
                    ...actions({ path: filePath, name, kind: 'file' }, false),
                  ]
            }
          />
          {messages}
          {viewer}
          {sheets}
        </section>
      );
    }
    const asking = finding || query !== '';
    return (
      <section className="page fl-page">
        <PhoneHead
          title={folder ? nameOf(folder) : undefined}
          sub={folder ? [t('files.home'), ...crumbs.slice(0, -1).map((c) => c.name)].join(' / ') : undefined}
          back={folder ? { label: t('files.upHint'), onClick: () => go({ path: parentOf(folder) }) } : undefined}
          search={{ value: query, onChange: setQuery, label: t('files.search'), open: finding, onOpen: setFinding }}
          menu={[
            { icon: FileArchive, label: t('files.phone.zip'), onSelect: () => void zip(folder) },
            { icon: RefreshCw, label: t('files.reload'), onSelect: () => void load() },
          ]}
        >
          <BarButton icon={Plus} main label={t('files.phone.addLabel')} aria-haspopup="dialog" onClick={() => setAdding(true)} />
        </PhoneHead>
        <PageNote>{t('files.phone.note')}</PageNote>
        {asking && (
          <PhoneChips<Scope>
            label={t('files.scopeLabel')}
            value={scope}
            onChange={setScope}
            chips={[
              { id: 'name', label: t('files.phone.byName') },
              { id: 'content', label: t('files.phone.byContent') },
            ]}
          />
        )}
        {messages}
        <p className="visually-hidden" role="status">
          {searching ? t('files.meta.searching') : results ? t('files.meta.results', { count: results.length, scope: t(`files.scopeName.${scope}`) }) : ''}
        </p>
        {rows.length > 0 ? (
          <ul className="ph-list" aria-label={t('files.tableLabel')}>
            {rows.map((e) => (
              <PhoneItem
                key={`${e.path}-${e.line ?? ''}`}
                mark={
                  e.kind === 'dir' ? (
                    <Folder aria-hidden="true" />
                  ) : openKind(e.name) === 'note' ? (
                    <FileText aria-hidden="true" className="quiet" />
                  ) : (
                    <FileIcon aria-hidden="true" className="quiet" />
                  )
                }
                title={e.name}
                sub={
                  results
                    ? [parentOf(e.path) || t('files.home'), e.match === 'content' ? (e.snippet ?? t('files.matchLine', { line: e.line ?? 0 })) : '']
                        .filter(Boolean)
                        .join(' · ')
                    : undefined
                }
                right={e.kind === 'file' ? <span className="ph-val fl-ph-size">{formatSize(e.size, i18n.language)}</span> : undefined}
                onOpen={() => (e.kind === 'dir' ? go({ path: e.path, file: null }) : void openFile(e.path))}
                menu={actions(e, results !== null)}
                menuName={e.name}
              />
            ))}
          </ul>
        ) : (
          <p className="ph-empty" aria-busy={!listing}>
            {results
              ? t('files.noResults', { query: query.trim() })
              : scope === 'content' && query.trim().length === 1
                ? t('files.minContent')
                : listing || failed
                  ? !failed && t('files.empty')
                  : t('files.loading')}
          </p>
        )}
        {sheets}
      </section>
    );
  }

  return (
    <section className="page fl-page">
      <div className="fl-search">
        <Search aria-hidden="true" />
        <input
          type="search"
          value={query}
          placeholder={t('files.search')}
          aria-label={t('files.search')}
          onChange={(e) => setQuery(e.target.value)}
        />
        {query && (
          <button type="button" className="ibtn" aria-label={t('files.clearSearch')} onClick={() => setQuery('')}>
            <X aria-hidden="true" />
          </button>
        )}
        <div className="pill-seg fl-scope" role="group" aria-label={t('files.scopeLabel')}>
          {(['name', 'content'] as Scope[]).map((s) => (
            <button key={s} type="button" aria-pressed={scope === s} title={t(`files.scopeHint.${s}`)} onClick={() => setScope(s)}>
              {t(`files.scope.${s}`)}
            </button>
          ))}
        </div>
      </div>
      <p className="muted fl-meta" role="status">
        {searching
          ? t('files.meta.searching')
          : results
            ? t('files.meta.results', { count: results.length, scope: t(`files.scopeName.${scope}`) })
            : scope === 'content' && query.trim().length === 1
              ? t('files.minContent')
              : t(scope === 'content' ? 'files.meta.idleContent' : 'files.meta.idle')}
      </p>

      <div className="fl-bar">
        <nav aria-label={t('files.breadcrumb')} className="fl-crumbs">
          <button type="button" className="secondary btn-sm" title={t('files.homeHint')} onClick={() => go({ path: '' })}>
            <Home aria-hidden="true" /> {t('files.home')}
          </button>
          {crumbs.map((c) => (
            <span key={c.path}>
              {' / '}
              <button type="button" className="fl-link" onClick={() => go({ path: c.path })}>
                {c.name}
              </button>
            </span>
          ))}
        </nav>
      </div>

      {creating && (
        <form
          className="fl-inline fl-new"
          onSubmit={(e) => {
            e.preventDefault();
            void create(newName);
          }}
        >
          <input
            autoFocus
            value={newName}
            maxLength={255}
            placeholder={t(`files.namePlaceholder.${creating}`)}
            aria-label={t(`files.namePlaceholder.${creating}`)}
            onChange={(e) => setNewName(e.target.value)}
          />
          <button type="submit" className="btn-sm" disabled={!newName.trim()}>
            {t('files.create')}
          </button>
          <button type="button" className="secondary btn-sm" onClick={() => setCreating(null)}>
            {t('files.cancel')}
          </button>
        </form>
      )}

      {messages}

      <div className={filePath ? 'fl-split' : undefined}>
        <div className="fl-listwrap" aria-busy={!listing}>
          <DataTable<FileEntry>
            id="files"
            label={t('files.tableLabel')}
            columns={columns}
            rows={rows}
            rowKey={(e) => `${e.path}-${e.line ?? ''}`}
            rowClass={(e) => (e.path === filePath ? 'dt-current' : '')}
            state={failed ? 'error' : listing ? 'ready' : 'loading'}
            onRetry={() => void load()}
            pageSize={100}
            toolbar={tools}
            empty={{ title: results ? t('files.noResults', { query: query.trim() }) : t('files.empty') }}
          />
        </div>

        {filePath && (
          <article className="fl-view" aria-label={nameOf(filePath)} ref={viewRef} tabIndex={-1}>
            <header className="fl-viewhead">
              <button type="button" className="ibtn" disabled={!back} aria-label={back ? t('files.editor.back', { name: nameOf(back) }) : t('files.editor.backNone')} onClick={() => step(-1)}>
                <ArrowLeft aria-hidden="true" />
              </button>
              <button type="button" className="ibtn" disabled={!forward} aria-label={forward ? t('files.editor.forward', { name: nameOf(forward) }) : t('files.editor.forwardNone')} onClick={() => step(1)}>
                <ArrowRight aria-hidden="true" />
              </button>
              <b className="fl-title">{nameOf(filePath)}</b>
              {!isGone && (
                <a className="secondary btn-sm" href={rawUrl(filePath)} target="_blank" rel="noopener noreferrer">
                  {t('files.editor.openTab')}
                </a>
              )}
              <button
                type="button"
                className="ibtn"
                aria-label={t('files.editor.close')}
                title={t('files.editor.close')}
                onClick={() => void closeFile()}
              >
                <X aria-hidden="true" />
              </button>
            </header>
            {viewer}
          </article>
        )}
      </div>
    </section>
  );
}
