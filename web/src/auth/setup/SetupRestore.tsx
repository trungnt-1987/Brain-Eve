// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Khôi phục từ bản sao lưu" on the first-setup screen (v0.0.3 Đợt 2, 2E, design C2): a fresh
// install brings back an earlier Eve before any account exists. 1) setup code, recovery file
// and where the backup is; 2) for a cloud, sign in with a link + short code, pick the folder;
// 3) pick an archive and restore. The server restarts with the old data; then sign in with the
// old account.
import { RotateCcw } from 'lucide-react';
import { type FormEvent, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { TFunction } from 'i18next';

import { ApiError } from '../../api';
import { fileToBase64, waitForRestart } from '../../features/backup/api';
import { formatDateTime } from '../../ui/datetime';
import { AuthLayout } from '../AuthLayout';
import {
  beginSetupRestore,
  getSetupRestore,
  listSetupRestore,
  type SetupRestoreArchive,
  type SetupRestoreSource,
  type SetupRestoreView,
  startSetupRestore,
} from './setupApi';
import './i18n';
import './setup.css';

const POLL_MS = 2000;
const KNOWN = ['wrong_setup_code', 'conflict', 'rate_limited'];
const SOURCES: SetupRestoreSource[] = ['google', 'microsoft', 'local'];

/** The choices shown: the clouds the server has an app for (`clouds` from the setup status), then
 * this server's folder. An older server sends no list: all of them, as before. */
function restoreSources(clouds?: SetupRestoreSource[]): SetupRestoreSource[] {
  return clouds ? SOURCES.filter((item) => item === 'local' || clouds.includes(item)) : SOURCES;
}

function errorText(err: unknown, t: TFunction): string {
  if (!(err instanceof ApiError)) return t('setup.error.generic');
  if (KNOWN.includes(err.code)) {
    const minutes = Math.max(1, Math.ceil((err.retryAfter ?? 60) / 60));
    return t(`setup.error.${err.code}`, { minutes });
  }
  return err.message || t('setup.error.generic');
}

export function SetupRestore({
  clouds,
  onBack,
  onDone,
}: {
  clouds?: SetupRestoreSource[];
  onBack: () => void;
  onDone: () => void;
}) {
  const { t } = useTranslation();
  const sources = restoreSources(clouds);
  const [code, setCode] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [source, setSource] = useState<SetupRestoreSource>(sources[0] ?? 'local');
  const [view, setView] = useState<SetupRestoreView | null>(null);
  const [location, setLocation] = useState('');
  const [archives, setArchives] = useState<SetupRestoreArchive[] | null>(null);
  const [chosen, setChosen] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [restarting, setRestarting] = useState<'wait' | 'slow' | null>(null);
  const signin = view?.signin;

  // While the cloud sign-in is open, ask every two seconds how it is going.
  useEffect(() => {
    if (!view || !signin || signin.status !== 'pending') return undefined;
    const timer = window.setInterval(() => {
      getSetupRestore(view.session).then(
        (next) => {
          setView(next);
          const places = next.signin?.locations ?? [];
          setLocation((old) => old || (places[0]?.id ?? ''));
          if (next.signin && !['pending', 'done'].includes(next.signin.status)) setError(next.signin.message);
        },
        (err: unknown) => setError(errorText(err, t)),
      );
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [view, signin, t]);

  async function begin(event: FormEvent) {
    event.preventDefault();
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      const next = await beginSetupRestore(code.trim(), source, await fileToBase64(file));
      setView(next);
      if (next.archives) setArchives(next.archives);
    } catch (err) {
      setError(errorText(err, t));
    } finally {
      setBusy(false);
    }
  }

  async function show() {
    if (!view) return;
    setBusy(true);
    setError(null);
    try {
      setArchives((await listSetupRestore(view.session, location)).archives);
      setChosen('');
    } catch (err) {
      setError(errorText(err, t));
    } finally {
      setBusy(false);
    }
  }

  async function go() {
    if (!view || !chosen) return;
    setBusy(true);
    setError(null);
    try {
      await startSetupRestore(view.session, {
        code: code.trim(),
        name: chosen,
        location: view.source === 'local' ? '' : location,
      });
      setRestarting('wait');
      if (await waitForRestart()) onDone();
      else setRestarting('slow');
    } catch (err) {
      setError(errorText(err, t));
      setBusy(false);
    }
  }

  if (restarting) {
    return (
      <AuthLayout greeting={t('setup.greeting')}>
        <h1>{t('setup.restore.title')}</h1>
        <p className="auth-lead" role="status">
          <RotateCcw aria-hidden="true" className="setup-spin" /> {t('setup.restore.restarting')}
        </p>
        {restarting === 'slow' && (
          <p role="alert" className="error">
            {t('setup.restore.slow')}
          </p>
        )}
      </AuthLayout>
    );
  }

  return (
    <AuthLayout greeting={t('setup.greeting')}>
      <h1>{t('setup.restore.title')}</h1>
      {!view ? (
        <>
          <p className="auth-lead">{t('setup.restore.lead')}</p>
          <form onSubmit={begin} noValidate>
            <label>
              {t('setup.code')}
              <input
                name="setup-code"
                autoComplete="off"
                autoCapitalize="characters"
                spellCheck={false}
                value={code}
                onChange={(e) => setCode(e.target.value.toUpperCase())}
                required
              />
              <span className="setup-hint">{t('setup.codeHint')}</span>
            </label>
            <label>
              {t('setup.restore.file')}
              <input
                name="recovery-file"
                type="file"
                accept=".json,application/json"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                required
              />
              <span className="setup-hint">{t('setup.restore.fileHint')}</span>
            </label>
            <fieldset className="setup-sources">
              <legend>{t('setup.restore.source')}</legend>
              {sources.map((item) => (
                <label key={item} className="setup-radio">
                  <input
                    type="radio"
                    name="restore-source"
                    value={item}
                    checked={source === item}
                    onChange={() => setSource(item)}
                  />
                  <span>{t(`setup.restore.${item}`)}</span>
                </label>
              ))}
            </fieldset>
            {error && (
              <p role="alert" className="error">
                {error}
              </p>
            )}
            <button type="submit" disabled={busy || code.trim().length < 20 || !file}>
              {busy ? t('setup.checking') : t('setup.restore.next')}
            </button>
          </form>
        </>
      ) : (
        <div className="setup-restore">
          {signin && signin.status === 'pending' && (
            <section className="setup-qr" aria-live="polite">
              <p className="setup-hint">{t('setup.restore.signin')}</p>
              <img src={signin.qr} alt="" width={200} height={200} />
              <a href={signin.verification_url} target="_blank" rel="noopener noreferrer">
                {signin.verification_url}
              </a>
              <div className="setup-secret">
                <code className="setup-usercode">{signin.user_code}</code>
              </div>
              <span className="setup-hint">{t('setup.restore.wait')}</span>
            </section>
          )}
          {signin && signin.status === 'done' && (
            <>
              <p className="auth-lead">{t('setup.restore.signedIn', { account: signin.account || '—' })}</p>
              {signin.locations.length === 0 ? (
                <p className="error">{t('setup.restore.noLocation')}</p>
              ) : (
                <>
                  <label>
                    {t('setup.restore.location')}
                    <select value={location} onChange={(e) => setLocation(e.target.value)}>
                      {signin.locations.map((loc) => (
                        <option key={loc.id} value={loc.id}>
                          {loc.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <button type="button" className="btn-soft" disabled={busy || !location} onClick={() => void show()}>
                    {t('setup.restore.show')}
                  </button>
                </>
              )}
            </>
          )}
          {archives &&
            (archives.length === 0 ? (
              <p className="muted">{t('setup.restore.empty')}</p>
            ) : (
              <fieldset className="setup-sources">
                <legend>{t('setup.restore.archives')}</legend>
                {archives.map((item) => (
                  <label key={item.name} className="setup-radio">
                    <input
                      type="radio"
                      name="restore-archive"
                      value={item.name}
                      checked={chosen === item.name}
                      onChange={() => setChosen(item.name)}
                    />
                    <span>{item.created ? formatDateTime(item.created) : item.name}</span>
                  </label>
                ))}
              </fieldset>
            ))}
          {chosen && <p className="setup-hint">{t('setup.restore.warn')}</p>}
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          {archives && archives.length > 0 && (
            <button type="button" disabled={busy || !chosen} onClick={() => void go()}>
              {t('setup.restore.go')}
            </button>
          )}
        </div>
      )}
      <div className="auth-actions">
        <button type="button" className="btn-link" onClick={onBack}>
          {t('setup.restore.back')}
        </button>
      </div>
    </AuthLayout>
  );
}
