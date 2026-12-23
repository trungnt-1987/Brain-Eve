// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Mở thư mục" (round 8 M1-M3): a subfolder of EVE_BRAIN_OPEN_ROOTS becomes the notes of a new
// Brain, used in place. The browser only names a root by its position and a folder by its path
// under that root; the server decides what may be opened. Deleting the Brain keeps the folder.
import { ChevronRight, Folder, FolderOpen } from 'lucide-react';
import { type FormEvent, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { type FolderListing, browseFolders, openFolder } from './api';
import { brainError, LABEL_MAX } from './errors';
import { useKept, useKeptNote } from '../ui/useKept';

export interface OpenFolderProps {
  full: boolean;
  maxBrains: number;
  onCreated: (name: string) => Promise<void>;
}

export function OpenFolder({ full, maxBrains, onCreated }: OpenFolderProps) {
  const { t } = useTranslation();
  const [root, setRoot] = useKept('brain.folder.root', 0);
  const [path, setPath] = useKept('brain.folder.path', '');
  const [listing, setListing] = useState<FolderListing | null>(null);
  const [label, setLabel] = useKept('brain.folder.label', '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>('brain.folder.root.error', null);

  useEffect(() => {
    let live = true;
    browseFolders(root, path)
      .then((found) => {
        if (!live) return;
        setListing(found);
        setError(null);
      })
      .catch((err: unknown) => live && setError(brainError(t, err, maxBrains)));
    return () => {
      live = false;
    };
  }, [root, path, maxBrains, t, setError]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const made = await openFolder(root, path, label);
      setLabel('');
      setPath('');
      await onCreated(made.label);
    } catch (err) {
      setError(brainError(t, err, maxBrains));
    } finally {
      setBusy(false);
    }
  }

  if (listing === null) {
    return error ? (
      <p className="error" role="alert">
        {error}
      </p>
    ) : null;
  }
  if (!listing.enabled) return <p className="muted">{t('brains.fold.off')}</p>;

  const parts = path === '' ? [] : path.split('/');
  const rootName = listing.roots[root] ?? '';
  return (
    <form className="brains-folder" onSubmit={(e) => void submit(e)} noValidate>
      {listing.roots.length > 1 && (
        <label className="brains-field">
          <span>{t('brains.fold.root')}</span>
          <select
            value={root}
            onChange={(e) => {
              setRoot(Number(e.target.value));
              setPath('');
            }}
          >
            {listing.roots.map((name, index) => (
              <option key={`${index}-${name}`} value={index}>
                {name}
              </option>
            ))}
          </select>
        </label>
      )}
      <nav className="brains-crumbs" aria-label={t('brains.fold.where')}>
        <button type="button" className="btn-link" onClick={() => setPath('')}>
          {rootName}
        </button>
        {parts.map((part, index) => (
          <span key={parts.slice(0, index + 1).join('/')}>
            <ChevronRight aria-hidden="true" />
            <button type="button" className="btn-link" onClick={() => setPath(parts.slice(0, index + 1).join('/'))}>
              {part}
            </button>
          </span>
        ))}
      </nav>
      {listing.folders.length === 0 ? (
        <p className="muted">{t('brains.fold.none')}</p>
      ) : (
        <ul className="brains-dirs">
          {listing.folders.map((f) => (
            <li key={f.name}>
              <button type="button" className="brains-dir" onClick={() => setPath(path ? `${path}/${f.name}` : f.name)}>
                <Folder aria-hidden="true" />
                <span>{f.name}</span>
                <span className="muted">{t('brains.fold.notes', { count: f.notes, more: f.more ? '+' : '' })}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {path !== '' && (
        <>
          <p className="brains-chosen">
            <FolderOpen aria-hidden="true" />
            {t('brains.fold.chosen', {
              path: `${rootName}/${path}`,
              count: listing.notes,
              more: listing.more ? '+' : '',
            })}
          </p>
          <label className="brains-field">
            <span>{t('brains.name')}</span>
            <input
              value={label}
              maxLength={LABEL_MAX}
              autoComplete="off"
              disabled={full}
              onChange={(e) => setLabel(e.target.value)}
            />
          </label>
          <p className="muted">{t('brains.fold.inPlace')}</p>
          <p className="muted">{t('brains.fold.adds')}</p>
        </>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="brains-box-actions">
        <button type="submit" disabled={busy || full || path === '' || label.trim() === ''}>
          <FolderOpen aria-hidden="true" />
          {t('brains.fold.open')}
        </button>
      </div>
    </form>
  );
}
