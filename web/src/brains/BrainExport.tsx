// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Export box of one Brain (round 8 Z1, Z2). "Chỉ tri thức" is a plain .zip of notes, what Eve
// learned and projects; "Toàn bộ" also carries the database without secrets, always sealed with
// a password the owner types here, and needs a TOTP code. The server packs it in the background.
import { Download } from 'lucide-react';
import { type FormEvent, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { TotpPrompt } from '../components/TotpPrompt';
import { useKept, useKeptAnswer, useKeptNote } from '../ui/useKept';
import {
  type BrainInfo,
  type ExportJob,
  type ExportKind,
  exportFileUrl,
  exportStatus,
  polling,
  startExport,
} from './api';
import { brainError, jobError, PASSWORD_MIN } from './errors';
import { formatSize } from './format';

export interface BrainExportProps {
  brain: BrainInfo;
  maxBrains: number;
  onClose: () => void;
}

export function BrainExport({ brain, maxBrains, onClose }: BrainExportProps) {
  const { t } = useTranslation();
  const [kind, setKind] = useKept<ExportKind>(`brain.${brain.id}.export.kind`, 'knowledge');
  const [password, setPassword] = useKept(`brain.${brain.id}.export.password`, '');
  const [again, setAgain] = useKept(`brain.${brain.id}.export.again`, '');
  const [job, setJob] = useKeptAnswer<ExportJob | null>(`brain.${brain.id}.export.job`, null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>(`brain.${brain.id}.export.kind.error`, null);

  // Poll the server until the file is ready or failed.
  useEffect(() => {
    if (job?.state !== 'working') return;
    const timer = window.setTimeout(() => {
      exportStatus(job.id)
        .then(setJob)
        .catch((err: unknown) => {
          setError(brainError(t, err, maxBrains));
          setJob(null);
        });
    }, polling.ms);
    return () => window.clearTimeout(timer);
  }, [job, maxBrains, setJob, t, setError]);

  async function start(code = '') {
    setBusy(true);
    setError(null);
    try {
      setJob(await startExport(brain.id, kind, code, kind === 'full' ? password : ''));
      setPassword('');
      setAgain('');
    } catch (err) {
      setError(brainError(t, err, maxBrains));
    } finally {
      setBusy(false);
    }
  }

  function submitKnowledge(event: FormEvent) {
    event.preventDefault();
    void start();
  }

  if (job !== null) {
    return (
      <div className="brains-box" aria-live="polite">
        {job.state === 'working' && <p role="status">{t('brains.exp.working', { name: brain.label })}</p>}
        {job.state === 'failed' && (
          <p role="alert" className="error">
            {jobError(t, job.error)}
          </p>
        )}
        {job.state === 'ready' && (
          <>
            <p role="status" className="acct-ok">
              {t('brains.exp.ready')}
            </p>
            <a className="btn-primary brains-download" href={exportFileUrl(job.id)} download={job.name}>
              <Download aria-hidden="true" />
              {t('brains.exp.download', { name: job.name, size: formatSize(job.size) })}
            </a>
            <p className="muted">
              {job.kind === 'full' ? t('brains.exp.keepFull') : t('brains.exp.keepKnowledge')}
            </p>
            {!!job.left_out && (
              <details className="muted">
                <summary>{t('brains.exp.left', { count: job.left_out })}</summary>
                <ul>
                  {job.left_names?.map((name) => (
                    <li key={name}>{name}</li>
                  ))}
                  {job.left_out > (job.left_names?.length ?? 0) && <li>…</li>}
                </ul>
              </details>
            )}
          </>
        )}
        <div className="brains-box-actions">
          <button type="button" className="secondary" onClick={onClose}>
            {t('brains.close')}
          </button>
        </div>
      </div>
    );
  }

  const tooShort = password.length < PASSWORD_MIN;
  const differs = password !== again;
  return (
    <div className="brains-box">
      <fieldset className="brains-kinds">
        <legend>{t('brains.exp.title', { name: brain.label })}</legend>
        <label className="brains-kind">
          <input
            type="radio"
            name={`kind-${brain.id}`}
            checked={kind === 'knowledge'}
            onChange={() => setKind('knowledge')}
          />
          <span>
            <b>{t('brains.exp.knowledge')}</b>
            <span className="muted">{t('brains.exp.knowledgeHelp')}</span>
          </span>
        </label>
        <label className="brains-kind">
          <input type="radio" name={`kind-${brain.id}`} checked={kind === 'full'} onChange={() => setKind('full')} />
          <span>
            <b>{t('brains.exp.full')}</b>
            <span className="muted">{t('brains.exp.fullHelp')}</span>
          </span>
        </label>
      </fieldset>
      {kind === 'knowledge' ? (
        <form className="brains-box-actions" onSubmit={submitKnowledge}>
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <button type="button" className="secondary" onClick={onClose}>
            {t('brains.cancel')}
          </button>
          <button type="submit" disabled={busy}>
            {t('brains.exp.make')}
          </button>
        </form>
      ) : (
        <TotpPrompt
          title={t('brains.exp.fullTitle')}
          help={t('brains.exp.fullWarn')}
          confirmLabel={t('brains.exp.make')}
          busy={busy}
          error={error}
          ready={!tooShort && !differs}
          notReadyHint={tooShort ? t('brains.exp.short', { min: PASSWORD_MIN }) : t('brains.exp.differs')}
          onConfirm={(code) => void start(code)}
          onCancel={onClose}
        >
          <label className="brains-field">
            <span>{t('brains.exp.password')}</span>
            <input
              type="password"
              autoComplete="new-password"
              maxLength={1024}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          <label className="brains-field">
            <span>{t('brains.exp.again')}</span>
            <input
              type="password"
              autoComplete="new-password"
              maxLength={1024}
              value={again}
              onChange={(e) => setAgain(e.target.value)}
            />
          </label>
        </TotpPrompt>
      )}
    </div>
  );
}
