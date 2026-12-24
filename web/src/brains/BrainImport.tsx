// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Nhập Brain" (round 7 B5, round 8 Z3, Z4): a Brain file of Eve (.zip or sealed .eve-brain) or
// any .zip of Markdown notes becomes a NEW Brain. The file goes up in pieces and can resume;
// the new Brain arrives with plugins, MCP, schedules, reminders, webhooks and channels switched
// off, and the result lists each with a link to the screen that turns it back on.
import { Upload } from 'lucide-react';
import { type FormEvent, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { HOME_PATH } from '../shell/nav';
import { useFileBox, useKept, useKeptNote } from '../ui/useKept';
import {
  finishImport,
  type ImportJob,
  importStatus,
  isSealedFile,
  openBrain,
  polling,
  sendFile,
  startUpload,
} from './api';
import { brainError, jobError, LABEL_MAX } from './errors';
import { formatSize } from './format';

export interface BrainImportProps {
  full: boolean;
  maxBrains: number;
  /** A new Brain exists: reload the list. */
  onCreated: () => void;
}

/** Links of the import result stay inside Eve: a screen of the new Brain, maybe with its tab
 * (the reminders are on /tasks?tab=eve since round 10). */
const SCREEN_PATH = /^\/b\/[a-z0-9]{8}(\/[a-z]+){1,2}(\?tab=[a-z]+)?$/;

type Step = 'pick' | 'sending' | 'password' | 'working' | 'done' | 'failed';

export function BrainImport({ full, maxBrains, onCreated }: BrainImportProps) {
  const { t } = useTranslation();
  const [file, setFile] = useKept<File | null>('brain.import.file', null);
  const [sealedFile, setSealedFile] = useKept('brain.import.sealedFile', false);
  const [label, setLabel] = useKept('brain.import.label', '');
  const [password, setPassword] = useKept('brain.import.password', '');
  const [job, setJob] = useKept<ImportJob | null>('brain.import.job', null);
  const [sent, setSent] = useKept('brain.import.sent', 0);
  const [step, setStep] = useKept<Step>('brain.import.step', 'pick');
  const [error, setError] = useKeptNote<string | null>('brain.import.file.error', null);
  /** The upload stopped part way (also by turning the phone): "Tải tiếp" sends the rest. */
  const [stalled, setStalled] = useState(step === 'sending');
  const input = useRef<HTMLInputElement>(null);
  const abort = useRef<AbortController | null>(null);

  useEffect(() => () => abort.current?.abort(), []);

  useFileBox(input, file);

  // Poll while the server checks the file and builds the Brain.
  useEffect(() => {
    if (step !== 'working' || job === null) return;
    const timer = window.setTimeout(() => {
      importStatus(job.id)
        .then((next) => {
          setJob(next);
          if (next.state === 'done') {
            setStep('done');
            onCreated();
          } else if (next.state === 'failed') {
            setStep('failed');
          } else if (next.state === 'uploading') {
            // A wrong password: the file stays on the server for another try.
            setError(jobError(t, next.error));
            setStep('password');
          }
        })
        .catch((err: unknown) => {
          setError(brainError(t, err, maxBrains));
          setStep('failed');
        });
    }, polling.ms);
    return () => window.clearTimeout(timer);
  }, [job, maxBrains, onCreated, setJob, setStep, step, t, setError]);

  async function pick(chosen: File | null) {
    setFile(chosen);
    setError(null);
    setSealedFile(chosen ? await isSealedFile(chosen) : false);
  }

  async function send(current: ImportJob, chosen: File) {
    setStep('sending');
    setStalled(false);
    setError(null);
    abort.current = new AbortController();
    try {
      const after = await sendFile(current, chosen, setSent, abort.current.signal);
      setJob(after);
      if (sealedFile && password === '') setStep('password');
      else await finish(after, password);
    } catch (err) {
      if (abort.current.signal.aborted) return;
      setError(brainError(t, err, maxBrains));
      setStalled(true);
    }
  }

  async function finish(current: ImportJob, secret: string) {
    setError(null);
    try {
      setJob(await finishImport(current.id, label, secret));
      setPassword('');
      setStep('working');
    } catch (err) {
      setError(brainError(t, err, maxBrains));
      setStep(sealedFile ? 'password' : 'failed');
    }
  }

  async function start(event: FormEvent) {
    event.preventDefault();
    if (file === null) return;
    setError(null);
    try {
      const opened = await startUpload(file.size, file.name);
      setJob(opened);
      setSent(0);
      await send(opened, file);
    } catch (err) {
      setError(brainError(t, err, maxBrains));
    }
  }

  function reset() {
    abort.current?.abort();
    setFile(null);
    setSealedFile(false);
    setLabel('');
    setPassword('');
    setJob(null);
    setSent(0);
    setStalled(false);
    setError(null);
    setStep('pick');
    if (input.current) input.current.value = '';
  }

  const errorLine = error && (
    <p className="error" role="alert">
      {error}
    </p>
  );

  if (step === 'done' && job?.brain_id) {
    const newId = job.brain_id;
    return (
      <div className="brains-box" aria-live="polite">
        <p role="status" className="acct-ok">
          {t('brains.imp.done', { name: job.label ?? '' })}
        </p>
        {job.skipped > 0 && <p className="muted">{t('brains.imp.skipped', { count: job.skipped })}</p>}
        {job.disabled.length > 0 && (
          <div className="brains-off">
            <p>
              <b>{t('brains.imp.offTitle')}</b> {t('brains.imp.offLead')}
            </p>
            <ul>
              {job.disabled.map((item) => (
                <li key={item.key}>
                  {t(`brains.imp.off.${item.key}`, { defaultValue: item.label })}: {item.count}
                  {SCREEN_PATH.test(item.path) && (
                    <>
                      {' — '}
                      <a href={item.path}>
                        {t('brains.imp.turnOn', {
                          screen: t(`brains.imp.offScreen.${item.key}`, { defaultValue: item.screen }),
                        })}
                      </a>
                    </>
                  )}
                </li>
              ))}
            </ul>
            <p className="muted">{t('brains.imp.offInbox')}</p>
          </div>
        )}
        <div className="brains-box-actions">
          <button type="button" className="secondary" onClick={reset}>
            {t('brains.imp.another')}
          </button>
          <button type="button" onClick={() => openBrain(newId, HOME_PATH)}>
            {t('brains.imp.open', { name: job.label ?? '' })}
          </button>
        </div>
      </div>
    );
  }

  if (step === 'failed') {
    return (
      <div className="brains-box">
        {errorLine ?? (
          <p className="error" role="alert">
            {jobError(t, job?.error ?? null)}
          </p>
        )}
        <div className="brains-box-actions">
          <button type="button" className="secondary" onClick={reset}>
            {t('brains.imp.retry')}
          </button>
        </div>
      </div>
    );
  }

  if (step === 'sending' || step === 'working') {
    const total = job?.size ?? file?.size ?? 1;
    return (
      <div className="brains-box" aria-live="polite">
        {step === 'sending' ? (
          <>
            <p role="status">{t('brains.imp.sending', { sent: formatSize(sent), total: formatSize(total) })}</p>
            <progress max={total} value={sent} aria-label={t('brains.imp.progress')} />
          </>
        ) : (
          <p role="status">{t('brains.imp.working')}</p>
        )}
        {errorLine}
        <div className="brains-box-actions">
          {step === 'sending' && (
            <button type="button" className="secondary" onClick={reset}>
              {t('brains.cancel')}
            </button>
          )}
          {stalled && job && file && (
            <button type="button" onClick={() => void send(job, file)}>
              {t('brains.imp.resume')}
            </button>
          )}
        </div>
      </div>
    );
  }

  if (step === 'password' && job) {
    return (
      <form
        className="brains-box"
        onSubmit={(e) => {
          e.preventDefault();
          void finish(job, password);
        }}
      >
        <p>
          <b>{t('brains.imp.passwordTitle')}</b>
        </p>
        <label className="brains-field">
          <span>{t('brains.imp.password')}</span>
          <input
            type="password"
            autoComplete="off"
            autoFocus
            maxLength={1024}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        {job.tries_left < 5 && <p className="muted">{t('brains.imp.triesLeft', { count: job.tries_left })}</p>}
        {errorLine}
        <div className="brains-box-actions">
          <button type="button" className="secondary" onClick={reset}>
            {t('brains.cancel')}
          </button>
          <button type="submit" disabled={password === ''}>
            {t('brains.imp.go')}
          </button>
        </div>
      </form>
    );
  }

  return (
    <form className="brains-import" onSubmit={(e) => void start(e)} noValidate>
      <label className="brains-field">
        <span>{t('brains.imp.file')}</span>
        <input
          ref={input}
          type="file"
          accept=".zip,.eve-brain,application/zip"
          disabled={full}
          onChange={(e) => void pick(e.target.files?.[0] ?? null)}
        />
      </label>
      {file && (
        <p className="muted">
          {sealedFile ? t('brains.imp.isSealed') : t('brains.imp.isZip')} ({formatSize(file.size)})
        </p>
      )}
      <label className="brains-field">
        <span>{t('brains.imp.label')}</span>
        <input
          value={label}
          maxLength={LABEL_MAX}
          autoComplete="off"
          disabled={full}
          placeholder={t('brains.imp.labelHint')}
          onChange={(e) => setLabel(e.target.value)}
        />
      </label>
      {sealedFile && (
        <label className="brains-field">
          <span>{t('brains.imp.password')}</span>
          <input
            type="password"
            autoComplete="off"
            maxLength={1024}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
      )}
      {errorLine}
      <div className="brains-box-actions">
        <button type="submit" disabled={full || file === null}>
          <Upload aria-hidden="true" />
          {t('brains.imp.go')}
        </button>
      </div>
    </form>
  );
}
