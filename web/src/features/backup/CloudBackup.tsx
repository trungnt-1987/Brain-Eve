// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Sao lưu lên đám mây" on the Backup screen (v0.0.3 Đợt 2, 2E; design A1-D2, owner 03/12):
// - the recovery file first (password + TOTP), then its code typed back (C1);
// - encryption on by default; off needs TOTP and a ticked risk box (C1);
// - Google Drive (primary, a folder Eve makes) and OneDrive (standby, the app folder), each
//   connected with a link + short code + QR (A1, B1, B2), TOTP to connect or disconnect (D2);
// - the daily time Eve backs up by itself, with an on/off switch (D1);
// - the copies in each cloud, each one restorable (C2), and the restore banners with "go back".
import {
  CalendarClock,
  Cloud,
  CloudOff,
  Download,
  ExternalLink,
  HardDrive,
  KeyRound,
  LockKeyhole,
  RotateCcw,
  Undo2,
} from 'lucide-react';
import { type ReactNode, useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { useNoSecret, useTwoFactorOn } from '../../auth/twoFactor';
import { TotpPrompt } from '../../components/TotpPrompt';
import { PageNote } from '../../shell/phone/PhoneBar';
import { Said } from '../../ui/Sheet';
import { formatDateTime } from '../../ui/datetime';
import { PhoneFold, PhoneItem } from '../../ui/phoneKit';
import { useFileBox, useKept, useKeptAnswer, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { DeviceCode } from '../../components/DeviceCode';
import { GoogleApp } from './GoogleApp';
import {
  type CloudArchive,
  type CloudProvider,
  type CloudStatus,
  type CloudTarget,
  cancelSignIn,
  confirmRecoveryCode,
  connectCloud,
  disconnectCloud,
  fileToBase64,
  getCloud,
  getRecoveryFile,
  getSignIn,
  listCloudArchives,
  type RestoreSource,
  saveBase64,
  saveCloudSchedule,
  setCloudEncrypt,
  showRecoveryCode,
  type SignIn,
  startRestore,
  undoRestore,
  waitForRestart,
} from './api';
import '../../components/totp.css';
import './backup.css';
import './cloudI18n';

const SIGNIN_POLL_MS = 2000;
/** The "restored" banner shows this long after a restore. */
const DONE_BANNER_DAYS = 7;

type Msg = { ok: boolean; text: string } | null;

export function cloudError(err: unknown, t: (k: string) => string): string {
  if (err instanceof ApiError) {
    if (err.code === 'wrong_code') return t('totp.wrong');
    if (err.code === 'wrong_secret') return t('totp.wrongSecret');
    if (err.code === 'account_locked') return t('totp.locked');
    if (err.code === 'totp_required') return t('totp.title');
    return err.message;
  }
  return t('cloud.failed');
}

function size(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  if (bytes < 1024 ** 3) return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  return `${(bytes / 1024 ** 3).toFixed(2)} GB`;
}

/** TOTP prompt with a password (or PIN) field in front: for the recovery key. With two-factor
 * sign-in off the prompt itself asks for the password, which then answers both (QA1-10). */
export function SecretTotpPrompt(props: {
  title: string;
  help: string;
  confirmLabel: string;
  busy: boolean;
  error: string | null;
  onConfirm: (secret: string, totp: string) => void;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  const [secret, setSecret] = useKept(`secret:${props.title}`, '');
  const noSecret = useNoSecret();
  const field = useTwoFactorOn() && !noSecret;
  return (
    <TotpPrompt
      title={props.title}
      help={props.help}
      confirmLabel={props.confirmLabel}
      busy={props.busy}
      error={props.error}
      ready={!field || secret.length > 0}
      onConfirm={(code) => props.onConfirm(field ? secret : code, code)}
      onCancel={props.onCancel}
    >
      {field && (
        <label className="totp-field">
          <span>{t('cloud.password')}</span>
          <input
            type="password"
            autoComplete="current-password"
            maxLength={256}
            value={secret}
            onChange={(e) => setSecret(e.target.value)}
          />
        </label>
      )}
    </TotpPrompt>
  );
}

/** "Xem mã khôi phục" and "Tải Tệp khoá khôi phục": on the Backup screen and in Account. */
export function RecoveryKeyActions({
  again,
  onDownloaded,
}: {
  again: boolean;
  onDownloaded?: (code: string) => void;
}) {
  const { t } = useTranslation();
  const [asking, setAsking] = useKept<'file' | 'code' | null>('recovery.asking', null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>('recovery.asking.error', null);
  const [shown, setShown] = useKept<string | null>('recovery.shown', null);

  async function confirm(secret: string, totp: string) {
    setBusy(true);
    setError(null);
    try {
      if (asking === 'file') {
        const file = await getRecoveryFile(secret, totp);
        saveBase64(file.name, file.content);
        const text = new TextDecoder().decode(Uint8Array.from(atob(file.content), (c) => c.charCodeAt(0)));
        const code = String((JSON.parse(text) as { code?: string }).code ?? '');
        onDownloaded?.(code);
      } else {
        setShown((await showRecoveryCode(secret, totp)).code);
      }
      setAsking(null);
    } catch (err) {
      setError(cloudError(err, t));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="cl-keyactions">
      <div className="cl-row">
        <button type="button" className={again ? 'secondary' : undefined} onClick={() => setAsking('file')}>
          <Download aria-hidden="true" /> {t(again ? 'cloud.downloadAgain' : 'cloud.download')}
        </button>
        <button type="button" className="secondary" onClick={() => setAsking('code')}>
          <KeyRound aria-hidden="true" /> {t('cloud.showCode')}
        </button>
      </div>
      {shown && (
        <p className="cl-code" role="status">
          <span>{t('cloud.codeIs', { code: '' })}</span>
          <code>{shown}</code>
          <button type="button" className="btn-link" onClick={() => setShown(null)}>
            {t('cloud.hide')}
          </button>
        </p>
      )}
      {asking && (
        <SecretTotpPrompt
          title={t(asking === 'file' ? 'cloud.downloadAsk' : 'cloud.showAsk')}
          help={t(asking === 'file' ? 'cloud.downloadHelp' : 'cloud.showHelp')}
          confirmLabel={t(asking === 'file' ? 'cloud.download' : 'cloud.showCode')}
          busy={busy}
          error={error}
          onConfirm={(secret, totp) => void confirm(secret, totp)}
          onCancel={() => {
            setAsking(null);
            setError(null);
          }}
        />
      )}
    </div>
  );
}

/** Restore one archive (TOTP, and the recovery file when it comes from another machine). */
export function RestorePrompt({
  source,
  name,
  time,
  onStarted,
  onCancel,
}: {
  source: RestoreSource;
  name: string;
  time: string;
  onStarted: () => void;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  const [file, setFile] = useKept<File | null>(`restore.${source}.${name}.file`, null);
  const box = useRef<HTMLInputElement>(null);
  useFileBox(box, file);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>(`restore.${source}.${name}.file.error`, null);

  async function go(totp: string) {
    setBusy(true);
    setError(null);
    try {
      const recovery = file ? await fileToBase64(file) : undefined;
      await startRestore({ source, name, totp, recovery });
      onStarted();
    } catch (err) {
      setError(cloudError(err, t));
      setBusy(false);
    }
  }

  return (
    <TotpPrompt
      title={t('cloud.restoreAsk', { time })}
      help={t('cloud.restoreHelp')}
      confirmLabel={t('cloud.restoreGo')}
      busy={busy}
      error={error}
      onConfirm={(code) => void go(code)}
      onCancel={onCancel}
    >
      <label className="totp-field">
        <span>{t('cloud.restoreFile')}</span>
        <input ref={box} type="file" accept=".json,application/json" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      </label>
    </TotpPrompt>
  );
}

/** The whole page waits while the server restarts, then reloads. */
export function useRestarting(): [boolean, string | null, () => void] {
  const [on, setOn] = useState(false);
  const [slow, setSlow] = useState<string | null>(null);
  const { t } = useTranslation();
  const start = useCallback(() => {
    setOn(true);
    void waitForRestart().then((ok) => {
      if (ok) window.location.reload();
      else setSlow(t('cloud.restartSlow'));
    });
  }, [t]);
  return [on, slow, start];
}

function KeyBox({ data, onChange }: { data: CloudStatus; onChange: (next: CloudStatus) => void }) {
  const { t } = useTranslation();
  const [code, setCode] = useKept('recovery.code', '');
  const [fileCode, setFileCode] = useKept<string | null>('recovery.fileCode', null);
  const [msg, setMsg] = useKeptNote<Msg>('recovery.code.msg', null);
  const [busy, setBusy] = useState(false);
  const key = data.key;

  async function confirm() {
    setBusy(true);
    setMsg(null);
    try {
      onChange(await confirmRecoveryCode(code));
      setCode('');
      setFileCode(null);
      setMsg({ ok: true, text: t('cloud.confirmed') });
    } catch (err) {
      setMsg({ ok: false, text: cloudError(err, t) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={`cl-box${key.confirmed ? '' : ' cl-box-todo'}`}>
      <h4>
        <KeyRound aria-hidden="true" /> {t('cloud.keyTitle')}
      </h4>
      <p className="muted">{t('cloud.keyLead')}</p>
      {key.confirmed ? (
        <p className="note-ok">{t('cloud.keyDone')}</p>
      ) : (
        <ol className="cl-steps">
          <li>{t('cloud.keyStep1')}</li>
          <li>{t('cloud.keyStep2')}</li>
        </ol>
      )}
      {key.stale_brains > 0 && <p className="note-warn">{t('cloud.keyStale', { count: key.stale_brains })}</p>}
      <RecoveryKeyActions
        again={Boolean(key.downloaded_at)}
        onDownloaded={(value) => {
          setFileCode(value);
          void getCloud(true).then(onChange, () => undefined);
        }}
      />
      {fileCode && !key.confirmed && <p className="cl-code">{t('cloud.downloaded', { code: fileCode })}</p>}
      {!key.confirmed && key.downloaded_at && (
        <form
          className="cl-row"
          onSubmit={(e) => {
            e.preventDefault();
            void confirm();
          }}
        >
          <label className="cl-field">
            <span>{t('cloud.confirmCode')}</span>
            <input
              autoComplete="off"
              autoCapitalize="characters"
              spellCheck={false}
              maxLength={80}
              value={code}
              onChange={(e) => setCode(e.target.value.toUpperCase())}
            />
            <small className="muted">{t('cloud.confirmCodeHint')}</small>
          </label>
          <button type="submit" className="secondary" disabled={busy || code.replace(/[^A-Z0-9]/g, '').length < 30}>
            {t('cloud.confirm')}
          </button>
        </form>
      )}
      {msg && (
        <Said>
          <p className={msg.ok ? 'bk-notice' : 'error'} role={msg.ok ? 'status' : 'alert'}>
            {msg.text}
          </p>
        </Said>
      )}
    </div>
  );
}

function EncryptRow({ data, onChange }: { data: CloudStatus; onChange: (next: CloudStatus) => void }) {
  const { t } = useTranslation();
  const [asking, setAsking] = useKept('cloud.encrypt.asking', false);
  const [risk, setRisk] = useKept('cloud.encrypt.risk', false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>('cloud.encrypt.asking.error', null);

  async function set(on: boolean, totp?: string) {
    setBusy(true);
    setError(null);
    try {
      onChange(await setCloudEncrypt(on, totp, risk));
      setAsking(false);
      setRisk(false);
    } catch (err) {
      setError(cloudError(err, t));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="cl-box">
      <h4>{t('cloud.encryptTitle')}</h4>
      <p className={data.encrypt ? 'note-ok' : 'note-warn'}>{t(data.encrypt ? 'cloud.encryptOn' : 'cloud.encryptOff')}</p>
      <div className="cl-row">
        {data.encrypt ? (
          <button type="button" className="secondary" onClick={() => setAsking(true)}>
            {t('cloud.encryptOffBtn')}
          </button>
        ) : (
          <button type="button" className="secondary" disabled={busy} onClick={() => void set(true)}>
            {t('cloud.encryptOnBtn')}
          </button>
        )}
      </div>
      {!asking && error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {asking && (
        <TotpPrompt
          title={t('cloud.encryptOffAsk')}
          help={t('cloud.encryptOffHelp')}
          confirmLabel={t('cloud.encryptOffBtn')}
          busy={busy}
          error={error}
          ready={risk}
          onConfirm={(code) => void set(false, code)}
          onCancel={() => {
            setAsking(false);
            setRisk(false);
            setError(null);
          }}
        >
          <label className="cl-check">
            <input type="checkbox" checked={risk} onChange={(e) => setRisk(e.target.checked)} />
            <span>{t('cloud.encryptRisk')}</span>
          </label>
        </TotpPrompt>
      )}
    </div>
  );
}

function SignInBox({ flow, label, onCancel }: { flow: SignIn; label: string; onCancel: () => void }) {
  const { t } = useTranslation();
  return (
    <div className="cl-signin" aria-live="polite">
      <strong>{t('cloud.signinTitle', { label })}</strong>
      <p className="muted">{t('cloud.signinLead')}</p>
      <div className="cl-signin-body">
        <img src={flow.qr} alt="" width={150} height={150} />
        <div className="cl-signin-text">
          <a href={flow.verification_url} target="_blank" rel="noopener noreferrer">
            {flow.verification_url} <ExternalLink aria-hidden="true" />
          </a>
          <span className="muted">{t('cloud.signinCode')}</span>
          <DeviceCode code={flow.user_code} />
          <span className="bk-running" role="status">
            <RotateCcw aria-hidden="true" className="bk-spin" /> {t('cloud.signinWait')}
          </span>
        </div>
      </div>
      <button type="button" className="secondary" onClick={onCancel}>
        {t('cloud.signinCancel')}
      </button>
    </div>
  );
}

function TargetRow({
  target,
  data,
  onChange,
  onRestarting,
}: {
  target: CloudTarget;
  data: CloudStatus;
  onChange: (next: CloudStatus) => void;
  onRestarting: () => void;
}) {
  const { t } = useTranslation();
  const [folder, setFolder] = useKept(`cloud.${target.provider}.folder`, 'Eve Brain Backup');
  const [asking, setAsking] = useKept<'connect' | 'disconnect' | null>(`cloud.${target.provider}.asking`, null);
  const [flow, setFlow] = useKeptAnswer<SignIn | null>(
    `cloud.${target.provider}.flow`,
    () => data.flows.find((f) => f.provider === target.provider && f.purpose === 'connect') ?? null,
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>(`cloud.${target.provider}.folder.error`, null);
  const [msg, setMsg] = useKeptNote<Msg>(`cloud.${target.provider}.folder.msg`, null);
  const [archives, setArchives] = useState<CloudArchive[] | null>(null);
  const [restoring, setRestoring] = useKept<CloudArchive | null>(`cloud.${target.provider}.restoring`, null);
  const label = target.label;
  const needKey = data.encrypt && !data.key.confirmed;

  // While a sign-in is open, ask the server every two seconds how it is going.
  useEffect(() => {
    if (!flow || flow.status !== 'pending') return undefined;
    const timer = window.setInterval(() => {
      getSignIn(flow.id).then(
        (next) => {
          setFlow(next);
          if (next.status === 'done') {
            setMsg({ ok: true, text: t('cloud.signinDone', { label }) });
            void getCloud(true).then(onChange, () => undefined);
          } else if (next.status !== 'pending') {
            setMsg({ ok: false, text: next.message });
          }
        },
        () => setFlow(null),
      );
    }, SIGNIN_POLL_MS);
    return () => window.clearInterval(timer);
  }, [flow, label, onChange, setFlow, t, setMsg]);

  async function confirm(totp: string) {
    setBusy(true);
    setError(null);
    setMsg(null);
    try {
      if (asking === 'connect') {
        setFlow(await connectCloud(target.provider, totp, target.provider === 'google' ? folder : ''));
      } else {
        onChange(await disconnectCloud(target.provider, totp));
        setArchives(null);
      }
      setAsking(null);
    } catch (err) {
      setError(cloudError(err, t));
    } finally {
      setBusy(false);
    }
  }

  async function browse() {
    if (archives) {
      setArchives(null);
      return;
    }
    setBusy(true);
    setMsg(null);
    try {
      setArchives((await listCloudArchives(target.provider)).archives);
    } catch (err) {
      setMsg({ ok: false, text: err instanceof ApiError ? err.message : t('cloud.browseFailed') });
    } finally {
      setBusy(false);
    }
  }

  const pending = flow?.status === 'pending';
  let body: ReactNode;
  if (!target.available) {
    body =
      target.provider === 'google' ? (
        <GoogleApp target={target} onChange={onChange} />
      ) : (
        <small className="muted">{t('cloud.noApp', { label })}</small>
      );
  } else if (target.connected) {
    body = (
      <>
        <small>{t('cloud.connectedAs', { account: target.account || '—' })}</small>
        <small className="muted">
          {t('cloud.folder', { folder: target.folder })}
          {target.link && (
            <>
              {' · '}
              <a href={target.link} target="_blank" rel="noopener noreferrer">
                {t('cloud.openFolder')} <ExternalLink aria-hidden="true" className="cl-ext" />
              </a>
            </>
          )}
        </small>
        {target.needs_login && <small className="error">{t('cloud.needsLogin')}</small>}
        {target.client_bad && (
          <small className="error" role="alert">
            {t('cloud.clientBad', { label })}
          </small>
        )}
        {target.provider === 'google' && <GoogleApp target={target} onChange={onChange} />}
      </>
    );
  } else {
    body = (
      <>
        <small className="muted">{t('cloud.notConnected')}</small>
        {target.provider === 'google' ? (
          <label className="cl-field">
            <span>{t('cloud.folderName')}</span>
            <input maxLength={100} value={folder} onChange={(e) => setFolder(e.target.value)} />
            <small className="muted">{t('cloud.folderHint')}</small>
          </label>
        ) : (
          <small className="muted">{t('cloud.appFolder')}</small>
        )}
        {target.provider === 'google' && <GoogleApp target={target} onChange={onChange} />}
      </>
    );
  }

  return (
    <li className="bk-target cl-target">
      {target.connected ? <Cloud aria-hidden="true" /> : <CloudOff aria-hidden="true" className="cl-off" />}
      <div className="bk-target-main">
        <div className="bk-target-name">
          <span className={`sbadge ${target.role === 'primary' ? 'brand' : 'plain'}`}>{t(`cloud.role.${target.role}`)}</span>
          <strong>{label}</strong>
        </div>
        {body}
        {target.available && !pending && (
          <div className="cl-row">
            {(!target.connected || target.needs_login) && (
              <button
                type="button"
                className="secondary"
                disabled={busy || needKey}
                title={needKey ? t('cloud.needKey') : undefined}
                onClick={() => setAsking('connect')}
              >
                {t(target.connected ? 'cloud.reconnect' : 'cloud.connect')}
              </button>
            )}
            {target.connected && (
              <>
                <button type="button" className="secondary" disabled={busy} onClick={() => void browse()}>
                  {t(archives ? 'cloud.browseHide' : 'cloud.browse')}
                </button>
                <button type="button" className="secondary" disabled={busy} onClick={() => setAsking('disconnect')}>
                  {t('cloud.disconnect')}
                </button>
              </>
            )}
          </div>
        )}
        {needKey && !target.connected && target.available && <small className="muted">{t('cloud.needKey')}</small>}
        {flow && pending && (
          <SignInBox
            flow={flow}
            label={label}
            onCancel={() => {
              void cancelSignIn(flow.id).catch(() => undefined);
              setFlow(null);
            }}
          />
        )}
        {asking && (
          <TotpPrompt
            title={t(asking === 'connect' ? 'cloud.connectAsk' : 'cloud.disconnectAsk', { label })}
            help={t(asking === 'connect' ? 'cloud.connectHelp' : 'cloud.disconnectHelp', { label })}
            confirmLabel={t(asking === 'connect' ? 'cloud.connect' : 'cloud.disconnect')}
            busy={busy}
            error={error}
            onConfirm={(code) => void confirm(code)}
            onCancel={() => {
              setAsking(null);
              setError(null);
            }}
          />
        )}
        {msg && (
          <small className={msg.ok ? 'bk-notice' : 'error'} role={msg.ok ? 'status' : 'alert'}>
            {msg.text}
          </small>
        )}
        {archives &&
          (archives.length === 0 ? (
            <small className="muted">{t('cloud.browseEmpty')}</small>
          ) : (
            <ul className="cl-archives">
              {archives.map((item) => {
                const time = formatDateTime(item.created);
                return (
                  <li key={item.name}>
                    <span>{time}</span>
                    <span className="muted">{size(item.size)}</span>
                    <button
                      type="button"
                      className="secondary btn-sm"
                      aria-label={t('cloud.restoreOf', { time })}
                      onClick={() => setRestoring(item)}
                    >
                      <RotateCcw aria-hidden="true" /> {t('cloud.restore')}
                    </button>
                  </li>
                );
              })}
            </ul>
          ))}
        {restoring && (
          <RestorePrompt
            source={target.provider as CloudProvider}
            name={restoring.name}
            time={formatDateTime(restoring.created)}
            onStarted={onRestarting}
            onCancel={() => setRestoring(null)}
          />
        )}
      </div>
    </li>
  );
}

function ScheduleRow({ data, onChange }: { data: CloudStatus; onChange: (next: CloudStatus) => void }) {
  const { t } = useTranslation();
  const [time, setTime] = useKept('cloud.schedule.time', data.schedule.time);
  const [msg, setMsg] = useKeptNote<Msg>('cloud.schedule.time.msg', null);
  const [busy, setBusy] = useState(false);

  async function save(enabled: boolean, at: string) {
    setBusy(true);
    setMsg(null);
    try {
      onChange(await saveCloudSchedule(enabled, at));
      setMsg({ ok: true, text: t('cloud.scheduleSaved') });
    } catch (err) {
      setMsg({ ok: false, text: cloudError(err, t) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="cl-box">
      <h4>{t('cloud.scheduleTitle')}</h4>
      <p className="muted">{t('cloud.scheduleLead')}</p>
      <div className="cl-row cl-mid">
        <label className="gh-switch">
          <span className="switch">
            <input
              type="checkbox"
              role="switch"
              aria-label={t('cloud.scheduleTitle')}
              checked={data.schedule.enabled}
              disabled={busy}
              onChange={(e) => void save(e.target.checked, time)}
            />
            <span aria-hidden="true" />
          </span>
          {t(data.schedule.enabled ? 'cloud.scheduleOn' : 'cloud.scheduleOff')}
        </label>
        <label className="cl-inline">
          <span>{t('cloud.scheduleTime')}</span>
          <input
            type="time"
            value={time}
            disabled={busy}
            onChange={(e) => setTime(e.target.value)}
            onBlur={() => {
              if (time && time !== data.schedule.time) void save(data.schedule.enabled, time);
            }}
          />
        </label>
      </div>
      {data.next_run && <small className="muted">{t('cloud.scheduleNext', { at: formatDateTime(data.next_run) })}</small>}
      {msg && (
        <small className={msg.ok ? 'bk-notice' : 'error'} role={msg.ok ? 'status' : 'alert'}>
          {msg.text}
        </small>
      )}
    </div>
  );
}

/** "Đã khôi phục…" with "go back", or "waiting for a restart". */
export function RestoreBanner({ data, onRestarting }: { data: CloudStatus; onRestarting: () => void }) {
  const { t } = useTranslation();
  const [asking, setAsking] = useKept('cloud.undo.asking', false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>('cloud.undo.asking.error', null);
  const [now] = useState(() => Date.now());
  const done = data.restore_done;
  const recent = done && now - Date.parse(done.at) < DONE_BANNER_DAYS * 86_400_000;

  if (data.restore_pending) {
    return <p className="note-warn">{t('cloud.pending', { archive: data.restore_pending.archive })}</p>;
  }
  if (!done || !recent) return null;
  return (
    <div className="cl-banner" role="status">
      <span>{t('cloud.doneBanner', { archive: done.archive, at: formatDateTime(done.at) })}</span>
      <button type="button" className="secondary" onClick={() => setAsking(true)}>
        <Undo2 aria-hidden="true" /> {t('cloud.undo')}
      </button>
      {asking && (
        <TotpPrompt
          title={t('cloud.undoAsk')}
          help={t('cloud.undoHelp')}
          confirmLabel={t('cloud.undo')}
          busy={busy}
          error={error}
          onConfirm={(code) => {
            setBusy(true);
            setError(null);
            undoRestore(code).then(onRestarting, (err: unknown) => {
              setError(cloudError(err, t));
              setBusy(false);
            });
          }}
          onCancel={() => setAsking(false)}
        />
      )}
    </div>
  );
}

export function CloudBackup({
  data,
  onChange,
  onRestarting,
}: {
  data: CloudStatus;
  onChange: (next: CloudStatus) => void;
  onRestarting: () => void;
}) {
  const { t } = useTranslation();
  // A cloud whose app is not set up on this server is hidden (and shows up by itself once the
  // server has its app). One that is connected stays visible so it can be disconnected. If none
  // is usable, keep the first row so the owner sees why there is nothing to connect.
  const usable = data.targets.filter((target) => target.available || target.connected);
  const shown = usable.length > 0 ? usable : data.targets.slice(0, 1);
  const phone = usePhone();
  if (phone) {
    // Phone (v0.1.29): one row per matter with its state; the settings open in a sheet.
    return (
      <>
        <PageNote text={t(shown.length > 1 ? 'cloud.help' : 'cloud.helpOne')}>{null}</PageNote>
        <h3 className="ph-h">{t('cloud.title')}</h3>
        <ul className="ph-list">
          <PhoneFold
            icon={CalendarClock}
            title={t('cloud.scheduleTitle')}
            value={data.schedule.enabled ? data.schedule.time : t('cloud.phone.off')}
          >
            <ScheduleRow data={data} onChange={onChange} />
          </PhoneFold>
          <PhoneFold icon={KeyRound} title={t('cloud.keyTitle')} value={t(data.key.confirmed ? 'cloud.phone.keyDone' : 'cloud.phone.keyTodo')}>
            <KeyBox data={data} onChange={onChange} />
          </PhoneFold>
          {shown.map((target) => (
            <PhoneFold
              key={target.provider}
              icon={target.connected ? Cloud : CloudOff}
              title={target.label}
              value={t(target.connected ? 'cloud.phone.connected' : 'cloud.phone.notConnected')}
            >
              <ul className="bk-list">
                <TargetRow target={target} data={data} onChange={onChange} onRestarting={onRestarting} />
              </ul>
            </PhoneFold>
          ))}
          <PhoneFold icon={LockKeyhole} title={t('cloud.encryptTitle')} value={t(data.encrypt ? 'cloud.phone.on' : 'cloud.phone.off')}>
            <EncryptRow data={data} onChange={onChange} />
          </PhoneFold>
          <PhoneItem icon={HardDrive} title={t('backup.synology')} right={<span className="ph-val">{t('backup.inDev')}</span>} />
        </ul>
      </>
    );
  }
  return (
    <section className="panel cl-panel" aria-labelledby="cl-title">
      <h3 id="cl-title">
        <Cloud aria-hidden="true" className="gh-icon" /> {t('cloud.title')}
      </h3>
      <p className="muted gh-help">{t(shown.length > 1 ? 'cloud.help' : 'cloud.helpOne')}</p>
      <KeyBox data={data} onChange={onChange} />
      <ul className="bk-list">
        {shown.map((target) => (
          <TargetRow key={target.provider} target={target} data={data} onChange={onChange} onRestarting={onRestarting} />
        ))}
        <li className="bk-target bk-target-dev">
          <HardDrive aria-hidden="true" />
          <div className="bk-target-main">
            <div className="bk-target-name">
              <strong>{t('backup.synology')}</strong>
              <span className="sbadge warn plain">{t('backup.inDev')}</span>
            </div>
            <small className="muted">{t('backup.synologyHelp')}</small>
          </div>
        </li>
      </ul>
      <EncryptRow data={data} onChange={onChange} />
      <ScheduleRow data={data} onChange={onChange} />
    </section>
  );
}

/** Loads the cloud status for the Backup screen; ``null`` until it is there. */
export function useCloudStatus(): [CloudStatus | null, (next: CloudStatus) => void, boolean] {
  const [data, setData] = useState<CloudStatus | null>(null);
  const [failed, setFailed] = useState(false);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    getCloud().then(
      (next) => alive.current && setData(next),
      () => alive.current && setFailed(true),
    );
    return () => {
      alive.current = false;
    };
  }, []);
  return [data, setData, failed];
}
