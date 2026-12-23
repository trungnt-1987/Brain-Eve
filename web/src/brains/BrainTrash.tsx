// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Thùng rác" of Brains (round 8 X3-X5): restore (no code, comes back paused) or delete for good
// now (TOTP). The server deletes each one by itself when its 30 days are over.
import { RotateCcw, Trash2 } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { TotpPrompt } from '../components/TotpPrompt';
import { formatDate } from '../ui/datetime';
import { EmptyState } from '../ui/EmptyState';
import { useKept, useKeptNote } from '../ui/useKept';
import { listTrash, purgeBrain, restoreBrain, type TrashList } from './api';
import { brainError } from './errors';

export interface BrainTrashProps {
  full: boolean;
  maxBrains: number;
  /** Changes when a Brain was moved to the trash, so the list loads again. */
  version: number;
  /** A Brain came back: reload the list of Brains. */
  onRestored: () => Promise<void>;
}

type Status = { ok: boolean; text: string } | null;

export function BrainTrash({ full, maxBrains, version, onRestored }: BrainTrashProps) {
  const { t } = useTranslation();
  const [trash, setTrash] = useState<TrashList | null>(null);
  const [purging, setPurging] = useKept<string | null>('brain.purging', null);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useKeptNote<Status>('brain.purging.status', null);
  const [promptError, setPromptError] = useKeptNote<string | null>('brain.purging.promptError', null);
  const [loadError, setLoadError] = useState<string | null>(null);

  const load = useCallback(() => {
    listTrash()
      .then((list) => {
        setTrash(list);
        setLoadError(null);
      })
      .catch((err: unknown) => {
        // Never "the trash is empty" when the list did not load: the owner would think the
        // deleted Brains are gone.
        setTrash((old) => old ?? { brains: [], days: 30 });
        setLoadError(brainError(t, err, maxBrains));
      });
  }, [t, maxBrains]);

  useEffect(() => load(), [load, version]);

  async function restore(id: string, name: string) {
    setBusy(true);
    setStatus(null);
    try {
      await restoreBrain(id);
      await onRestored();
      load();
      setStatus({ ok: true, text: t('brains.trash.restored', { name }) });
    } catch (err) {
      setStatus({ ok: false, text: brainError(t, err, maxBrains) });
    } finally {
      setBusy(false);
    }
  }

  async function purge(id: string, name: string) {
    setBusy(true);
    setPromptError(null);
    try {
      await purgeBrain(id);
      setPurging(null);
      load();
      setStatus({ ok: true, text: t('brains.trash.purged', { name }) });
    } catch (err) {
      setPromptError(brainError(t, err, maxBrains));
    } finally {
      setBusy(false);
    }
  }

  if (trash === null) return null;
  return (
    <section className="panel acct-sec brains-sec" aria-labelledby="brains-trash">
      <h3 id="brains-trash">
        <Trash2 aria-hidden="true" className="brains-h-icon" />
        {t('brains.trash.title')}
      </h3>
      <p className="muted">{t('brains.trash.lead', { days: trash.days })}</p>
      {loadError ? (
        <p role="alert" className="error">
          {t('brains.trash.loadFailed', { error: loadError })}{' '}
          <button type="button" className="secondary" onClick={load}>
            {t('overview.retry')}
          </button>
        </p>
      ) : trash.brains.length === 0 ? (
        <EmptyState icon={Trash2} title={t('brains.trash.empty')} />
      ) : (
        <ul className="brains-rows">
          {trash.brains.map((b) => (
            <li key={b.id} className="brains-row is-trashed">
              <Trash2 className="brains-icon" aria-hidden="true" />
              <div className="brains-name">
                <b>{b.label}</b>
                <span className="muted">
                  {t('brains.trash.when', {
                    deleted: formatDate(b.trashed_at),
                    purge: formatDate(b.purge_at),
                  })}
                  {b.external_folder && ` ${t('brains.trash.folderKept')}`}
                </span>
              </div>
              <div className="brains-actions">
                <button
                  type="button"
                  className="secondary"
                  disabled={busy || full}
                  title={full ? t('brains.error.brain_limit', { max: maxBrains }) : undefined}
                  onClick={() => void restore(b.id, b.label)}
                >
                  <RotateCcw aria-hidden="true" />
                  {t('brains.trash.restore')}
                </button>
                <button
                  type="button"
                  className="secondary brains-danger"
                  disabled={busy}
                  onClick={() => {
                    setPurging(b.id);
                    setPromptError(null);
                  }}
                >
                  {t('brains.trash.purge')}
                </button>
              </div>
              {purging === b.id && (
                <div className="brains-row-box">
                  <TotpPrompt
                    mode="none"
                    title={t('brains.trash.purgeTitle', { name: b.label })}
                    help={b.external_folder ? t('brains.trash.purgeHelpFolder') : t('brains.trash.purgeHelp')}
                    confirmLabel={t('brains.trash.purgeConfirm')}
                    busy={busy}
                    error={promptError}
                    onConfirm={() => void purge(b.id, b.label)}
                    onCancel={() => setPurging(null)}
                  />
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {full && trash.brains.length > 0 && <p className="muted">{t('brains.trash.full', { max: maxBrains })}</p>}
      {status && (
        <p role={status.ok ? 'status' : 'alert'} className={status.ok ? 'acct-ok' : 'error'}>
          {status.text}
        </p>
      )}
    </section>
  );
}
