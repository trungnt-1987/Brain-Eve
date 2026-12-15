// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "New note" (round 9, N5): a name, a folder (notes/ unless the owner picks another one) and
// "Today's journal" (notes/nhat-ky/yyyy-mm-dd.md in the owner's time zone, opened if it exists).
// From a [[link]] that has no note yet (G3) the name is the link text and so is the file name,
// so the link works as soon as the note is saved.
import { CalendarDays, FilePlus2 } from 'lucide-react';
import { type FormEvent, useEffect, useId, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { currentOptions, formatDate } from '../ui/datetime';
import { cleanFolder, freePath, linkStem, slugOf } from './paths';
import { ApiError } from '../api';

export interface NewNote {
  path: string;
  title: string;
}

interface Props {
  /** The [[link]] text when the note is made from a missing link. */
  fromLink?: string;
  folders: readonly string[];
  taken: ReadonlySet<string>;
  onCreate: (note: NewNote) => Promise<void>;
  /** Open today's journal, creating it when missing. */
  onDaily: (note: NewNote) => Promise<void>;
  onClose: () => void;
}

/** Today's journal in the owner's time zone: path and title. */
export function dailyNote(now: Date = new Date()): NewNote {
  const options = currentOptions();
  const day = formatDate(now, { ...options, dateFormat: 'ymd' });
  return { path: `notes/nhat-ky/${day}.md`, title: formatDate(now, options) };
}

export function NewNoteDialog({ fromLink, folders, taken, onCreate, onDaily, onClose }: Props) {
  const { t } = useTranslation();
  const id = useId();
  const [name, setName] = useState(fromLink ?? '');
  const [folder, setFolder] = useState('notes');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const box = useRef<HTMLFormElement>(null);

  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => {
      window.removeEventListener('keydown', onKey);
      opener?.focus?.();
    };
  }, [onClose]);

  const cleaned = cleanFolder(folder);
  const title = name.trim();
  const path = useMemo(() => {
    if (!title || !cleaned) return null;
    return freePath(cleaned, fromLink ? linkStem(title) : slugOf(title), taken);
  }, [title, cleaned, fromLink, taken]);

  async function run(job: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await job();
    } catch (err) {
      setError(err instanceof ApiError && err.status === 409 ? t('sb.create.taken') : t('sb.create.failed'));
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!path) {
      setError(cleaned ? t('sb.create.needName') : t('sb.create.badFolder'));
      return;
    }
    void run(() => onCreate({ path, title }));
  }

  // Keep Tab inside the dialog (WCAG 2.4.3).
  function trap(event: React.KeyboardEvent<HTMLFormElement>) {
    if (event.key !== 'Tab' || !box.current) return;
    const items = [...box.current.querySelectorAll<HTMLElement>('input, button:not([disabled])')];
    const first = items[0];
    const last = items[items.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last?.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first?.focus();
    }
  }

  return (
    <div className="sb-modal-wrap">
      <div className="sb-modal-scrim" aria-hidden="true" onClick={onClose} />
      <form
        ref={box}
        className="sb-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby={`${id}-title`}
        onSubmit={submit}
        onKeyDown={trap}
      >
        <h2 id={`${id}-title`}>
          <FilePlus2 aria-hidden="true" />
          {fromLink ? t('sb.create.fromLink') : t('sb.create.title')}
        </h2>
        <label className="sb-field">
          <span>{t('sb.create.name')}</span>
          <input autoFocus required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="sb-field">
          <span>{t('sb.create.folder')}</span>
          <input list={`${id}-folders`} maxLength={240} value={folder} onChange={(e) => setFolder(e.target.value)} />
          <datalist id={`${id}-folders`}>
            {folders.map((f) => (
              <option key={f} value={f} />
            ))}
          </datalist>
        </label>
        <p className="sb-meta">{path ? t('sb.create.file', { path }) : ' '}</p>
        {error && (
          <p className="sb-problem" role="alert">
            {error}
          </p>
        )}
        <div className="sb-modal-actions">
          {!fromLink && (
            <button type="button" className="secondary sb-daily" disabled={busy} onClick={() => void run(() => onDaily(dailyNote()))}>
              <CalendarDays aria-hidden="true" />
              {t('sb.create.daily')}
            </button>
          )}
          <span className="sb-grow" />
          <button type="button" className="secondary" onClick={onClose}>
            {t('common.cancel')}
          </button>
          <button type="submit" disabled={busy || !title}>
            {t('sb.create.submit')}
          </button>
        </div>
      </form>
    </div>
  );
}
