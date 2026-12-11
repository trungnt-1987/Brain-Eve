// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Ghim thư mục làm việc" and "Hoàn tác thay đổi của Eve" (v0.4.0, "+" menu). The first picks
// a folder inside the folders the server allows; the second lists the files Eve changed in
// this chat and takes each back. Neither sees a real server path.
import { ChevronRight, Folder, FolderOpen, Undo2, X } from 'lucide-react';
import { useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../api';
import { useDialogKeys } from '../features/learning/dialog';
import {
  listWorkChanges,
  listWorkFolders,
  makeWorkFolder,
  undoWorkChange,
  type WorkChange,
  type WorkFolder,
  type WorkListing,
} from './workApi';

export function Shell({
  title,
  icon,
  onClose,
  children,
  start,
}: {
  title: string;
  icon: React.ReactNode;
  onClose: () => void;
  children: React.ReactNode;
  start?: React.RefObject<HTMLElement | null>;
}) {
  const { t } = useTranslation();
  const titleId = useId();
  const dialog = useRef<HTMLDivElement>(null);
  const fallback = useRef<HTMLButtonElement>(null);
  useDialogKeys(dialog, start ?? fallback, onClose);
  return createPortal(
    <div className="key-scrim pw-scrim" onPointerDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="key-dialog cx-note-dialog" role="dialog" aria-modal="true" aria-labelledby={titleId} ref={dialog} tabIndex={-1}>
        <div className="key-dialog-head">
          <h2 id={titleId}>
            {icon}
            {title}
          </h2>
          <button type="button" className="icon-btn" ref={fallback} onClick={onClose} aria-label={t('chat.plus.close')}>
            <X aria-hidden="true" />
          </button>
        </div>
        <div className="key-dialog-body cx-note-body">{children}</div>
      </div>
    </div>,
    document.body,
  );
}

/** Pick a folder inside the allowed folders; ``onPick`` receives the root and the path. */
export function WorkFolderDialog({
  current,
  onClose,
  onPick,
  onUnpin,
}: {
  current: WorkFolder | null;
  onClose: () => void;
  onPick: (root: number, path: string) => void;
  onUnpin: () => void;
}) {
  const { t } = useTranslation();
  const [at, setAt] = useState({ root: 0, path: '' });
  const [listing, setListing] = useState<WorkListing | null>(null);
  const [failed, setFailed] = useState(false);
  const [fresh, setFresh] = useState('');
  const [freshFailed, setFreshFailed] = useState(false);

  useEffect(() => {
    let live = true;
    listWorkFolders(at.root, at.path)
      .then((answer) => {
        if (!live) return;
        setFailed(false);
        setListing(answer);
      })
      .catch(() => {
        if (!live) return;
        setFailed(true);
        setListing(null);
      });
    return () => {
      live = false;
    };
  }, [at]);

  async function create(event: React.FormEvent) {
    event.preventDefault();
    const name = fresh.trim();
    if (!name) return;
    try {
      const made = await makeWorkFolder(at.root, at.path, name);
      setFresh('');
      setFreshFailed(false);
      setAt({ root: at.root, path: made.path });
    } catch {
      setFreshFailed(true);
    }
  }

  const parts = at.path ? at.path.split('/') : [];
  const rootName = listing?.roots[at.root] ?? '';
  return (
    <Shell title={t('chat.folder.title')} icon={<FolderOpen aria-hidden="true" />} onClose={onClose}>
      {current && (
        <p className="cx-work-current">
          <Folder aria-hidden="true" />
          <span>{t('chat.folder.current', { name: current.name })}</span>
          <button type="button" className="link" onClick={onUnpin}>
            {t('chat.folder.unpin')}
          </button>
        </p>
      )}
      {failed && (
        <p className="error" role="alert">
          {t('chat.folder.failed')}
        </p>
      )}
      {!failed && listing === null && (
        <p className="muted" role="status">
          {t('common.loading')}
        </p>
      )}
      {listing && !listing.enabled && <p className="muted">{t('chat.folder.off')}</p>}
      {listing?.enabled && !listing.writable && <p className="error">{t('chat.folder.notWritable')}</p>}
      {listing?.enabled && (
        <>
          {listing.roots.length > 1 && (
            <label className="cx-work-roots">
              <span>{t('chat.folder.root')}</span>
              <select value={at.root} onChange={(e) => setAt({ root: Number(e.target.value), path: '' })}>
                {listing.roots.map((name, i) => (
                  <option key={`${name}-${i}`} value={i}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
          )}
          <nav className="cx-work-path" aria-label={t('chat.folder.where')}>
            <button type="button" onClick={() => setAt({ root: at.root, path: '' })} disabled={!at.path}>
              {rootName || '/'}
            </button>
            {parts.map((part, i) => (
              <span key={parts.slice(0, i + 1).join('/')}>
                <ChevronRight aria-hidden="true" />
                <button
                  type="button"
                  onClick={() => setAt({ root: at.root, path: parts.slice(0, i + 1).join('/') })}
                  disabled={i === parts.length - 1}
                >
                  {part}
                </button>
              </span>
            ))}
          </nav>
          {listing.folders.length === 0 ? (
            <p className="muted">{t('chat.folder.empty')}</p>
          ) : (
            <ul className="cx-note-list">
              {listing.folders.map((name) => (
                <li key={name}>
                  <button type="button" onClick={() => setAt({ root: at.root, path: at.path ? `${at.path}/${name}` : name })}>
                    <Folder aria-hidden="true" />
                    <span>
                      <b>{name}</b>
                    </span>
                    <ChevronRight aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          )}
          {listing.writable && (
            <form className="cx-work-new" onSubmit={(e) => void create(e)}>
              <input
                value={fresh}
                maxLength={60}
                aria-label={t('chat.folder.newName')}
                placeholder={t('chat.folder.newName')}
                onChange={(e) => setFresh(e.target.value)}
              />
              <button type="submit" disabled={!fresh.trim()}>
                {t('chat.folder.create')}
              </button>
            </form>
          )}
          {freshFailed && (
            <p className="error" role="alert">
              {t('chat.folder.createFailed')}
            </p>
          )}
          <div className="cx-work-actions">
            <button type="button" className="cx-work-primary" disabled={!at.path} onClick={() => onPick(at.root, at.path)}>
              {at.path ? t('chat.folder.here', { name: parts[parts.length - 1] }) : t('chat.folder.pickInside')}
            </button>
          </div>
        </>
      )}
    </Shell>
  );
}

/** The files Eve changed in this chat, newest first, each with its own "Hoàn tác". */
export function ChangesDialog({ chatId, onClose }: { chatId: string; onClose: () => void }) {
  const { t } = useTranslation();
  const [rows, setRows] = useState<WorkChange[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState<number | null>(null);
  const [note, setNote] = useState<{ kind: 'ok' | 'kept' | 'failed'; path: string } | null>(null);
  const [round, setRound] = useState(0);

  useEffect(() => {
    let live = true;
    listWorkChanges(chatId)
      .then((answer) => {
        if (!live) return;
        setFailed(false);
        setRows(answer.changes);
      })
      .catch(() => live && setFailed(true));
    return () => {
      live = false;
    };
  }, [chatId, round]);

  async function undo(row: WorkChange) {
    setBusy(row.id);
    setNote(null);
    try {
      await undoWorkChange(chatId, row.id);
      setNote({ kind: 'ok', path: row.path });
    } catch (error) {
      // 409: the file changed after Eve's edit (or a later change comes first); it was left as is.
      setNote({ kind: error instanceof ApiError && error.status === 409 ? 'kept' : 'failed', path: row.path });
    } finally {
      setBusy(null);
      setRound((n) => n + 1);
    }
  }

  return (
    <Shell title={t('chat.changes.title')} icon={<Undo2 aria-hidden="true" />} onClose={onClose}>
      <p className="muted">{t('chat.changes.note')}</p>
      {failed && (
        <p className="error" role="alert">
          {t('chat.changes.failed')}
        </p>
      )}
      {note && (
        <p role="status" className={note.kind === 'ok' ? 'ok' : 'error'}>
          {t(`chat.changes.${note.kind}`, { path: note.path })}
        </p>
      )}
      {!failed && rows === null && (
        <p className="muted" role="status">
          {t('common.loading')}
        </p>
      )}
      {rows?.length === 0 && <p className="muted">{t('chat.changes.empty')}</p>}
      {rows && rows.length > 0 && (
        <ul className="cx-note-list cx-changes">
          {rows.map((row) => (
            <li key={row.id} className={row.undone ? 'undone' : undefined}>
              <span>
                <b>{row.path}</b>
                <small>
                  {t(`chat.changes.kind.${row.kind}`)} · {new Date(row.at).toLocaleString()}
                </small>
              </span>
              {row.undone ? (
                <em>{t('chat.changes.undone')}</em>
              ) : (
                <button type="button" className="secondary" disabled={busy !== null} onClick={() => void undo(row)}>
                  {t('chat.changes.undo')}
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
    </Shell>
  );
}
