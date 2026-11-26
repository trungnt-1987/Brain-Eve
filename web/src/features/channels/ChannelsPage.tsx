// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Kênh nhắn tin" screen (EVE-105, round 6: D1-D3). One card per channel with its state, switch,
// owner pairing, webhook and tokens. Tokens are write-only through /api/secrets: the screen shows
// "set" and the last four characters of long values, never a value, and saving or removing one
// needs a fresh TOTP code (D1). Zalo personal is switched on only after "I understand the risk",
// without a TOTP code (D3).
import { Check, Copy, KeyRound, MessageCircle, RefreshCw, Send, ShieldCheck } from 'lucide-react';
import { type FormEvent, useCallback, useEffect, useState } from 'react';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { TotpPrompt } from '../../components/TotpPrompt';
import { deleteSecret, listSecrets, type SecretInfo, setSecret } from '../credentials/api';
import {
  type ChannelInfo,
  checkChannel,
  listChannels,
  type PairingCode,
  registerWebhook,
  rotatePath,
  setChannelEnabled,
  startPairing,
  unpairChannel,
} from './api';
import { ZaloSession } from './ZaloSession';
import '../mcp/connections.css';
import './channels.css';
import './i18n';

/** Keys the owner chooses (not copied from the platform), so Eve can offer a random one. */
const GENERATED = new Set(['verify_token']);

function errorText(err: unknown, t: TFunction): string {
  if (!(err instanceof ApiError)) return t('channels.failed');
  if (err.code === 'wrong_code') return t('totp.wrong');
  if (err.code === 'account_locked') return t('totp.locked');
  if (err.code === 'rate_limited') return t('channels.err.rate');
  if (err.code === 'risk_not_accepted') return t('channels.err.risk');
  if (err.code === 'invalid_secret') return t('channels.err.empty');
  if (/EVE_PUBLIC_URL/.test(err.message)) return t('channels.err.publicUrl');
  if (/refused|not accepted/.test(err.message)) return t('channels.err.refused');
  if (/cannot reach/.test(err.message)) return t('channels.err.unreachable');
  return err.message;
}

function randomToken(): string {
  const bytes = new Uint8Array(24);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
}

function when(value: string, language: string): string {
  return new Date(value).toLocaleString(language === 'en' ? 'en-GB' : 'vi-VN');
}

export function ChannelsPage() {
  const { t } = useTranslation();
  const [channels, setChannels] = useState<ChannelInfo[] | null>(null);
  const [secrets, setSecrets] = useState<Record<string, SecretInfo>>({});
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [rows, values] = await Promise.all([listChannels(), listSecrets()]);
    setChannels(rows);
    setSecrets(Object.fromEntries(values.map((s) => [s.name, s])));
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([listChannels(), listSecrets()])
      .then(([rows, values]) => {
        if (!active) return;
        setChannels(rows);
        setSecrets(Object.fromEntries(values.map((s) => [s.name, s])));
      })
      .catch(() => {
        if (active) setError(t('channels.loadFailed'));
      });
    return () => {
      active = false;
    };
  }, [t]);

  const noPublicUrl = (channels ?? []).some(
    (c) => c.available && c.id !== 'zalo_personal' && c.webhook_url === null,
  );

  return (
    <section className="page connections-page channels-page">
      <div className="conn-head">
        <p className="muted">{t('channels.help')}</p>
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {noPublicUrl && <p className="conn-warn">{t('channels.noPublicUrl')}</p>}
      <ul className="conn-grid ch-grid">
        {(channels ?? []).map((channel) => (
          <ChannelCard key={channel.id} channel={channel} secrets={secrets} onChanged={load} />
        ))}
      </ul>
    </section>
  );
}

type Confirm = 'unpair' | 'rotate' | 'risk' | 'pair' | null;

function statusOf(ch: ChannelInfo): string {
  if (!ch.available) return 'unavailable';
  if (ch.missing_secrets.length > 0) return 'setup';
  if (!ch.enabled) return 'off';
  if (!ch.owner_bound) return 'pair';
  return 'ok';
}

const STATUS_CLASS: Record<string, string> = {
  unavailable: 'off',
  setup: 'idle',
  off: 'off',
  pair: 'signin',
  ok: 'ok',
};

function ChannelCard({
  channel: ch,
  secrets,
  onChanged,
}: {
  channel: ChannelInfo;
  secrets: Record<string, SecretInfo>;
  onChanged: () => Promise<void>;
}) {
  const { t, i18n } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [pairing, setPairing] = useState<PairingCode | null>(null);
  const [confirm, setConfirm] = useState<Confirm>(null);
  const [risk, setRisk] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const status = statusOf(ch);
  const steps = t(`channels.guides.${ch.id}`, { returnObjects: true }) as unknown;
  const Icon = ch.id === 'telegram' ? Send : MessageCircle;

  async function run(action: () => Promise<unknown>, done?: string) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await action();
      setConfirm(null);
      if (done) setNotice(done);
      await onChanged();
    } catch (err) {
      setError(errorText(err, t));
    } finally {
      setBusy(false);
    }
  }

  function toggle(on: boolean) {
    if (on && ch.needs_risk_ack) {
      setRisk(false);
      setConfirm('risk');
      return;
    }
    void run(() => setChannelEnabled(ch.id, on));
  }

  // The sidecar posts on the private Docker network, so Zalo personal needs only the path.
  const internal = ch.id === 'zalo_personal';
  const where = internal ? ch.webhook_path : ch.webhook_url;

  async function copyUrl() {
    if (!where) return;
    try {
      await navigator.clipboard.writeText(where);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }

  const botToken = secrets[`channel.${ch.id}.bot_token`];

  return (
    <li className="conn-card ch-card" aria-label={ch.label}>
      <div className="conn-top">
        <Icon aria-hidden="true" className="conn-icon" />
        <strong>{ch.label}</strong>
        <span className={`conn-status conn-${STATUS_CLASS[status]}`}>{t(`channels.status.${status}`)}</span>
      </div>

      {ch.id === 'zalo_personal' && <p className="conn-warn">{t('channels.zalo.warn')}</p>}

      {!ch.available ? (
        <p className="muted conn-desc">{t('channels.unavailableHelp')}</p>
      ) : (
        <>
          <label className="ch-switch">
            <input
              type="checkbox"
              role="switch"
              aria-label={t('channels.switchOf', { label: ch.label })}
              checked={ch.enabled}
              disabled={busy || (!ch.enabled && ch.missing_secrets.length > 0)}
              onChange={(e) => toggle(e.target.checked)}
            />
            <span>{t('channels.on')}</span>
          </label>
          {!ch.enabled && ch.missing_secrets.length > 0 && (
            <p className="muted conn-sub">{t('channels.needSecrets')}</p>
          )}
          {confirm === 'risk' && (
            <div className="conn-confirm" role="group" aria-label={t('channels.riskTitle')}>
              <p>
                <strong>{t('channels.riskTitle')}</strong>
              </p>
              <label className="ch-check">
                <input type="checkbox" checked={risk} onChange={(e) => setRisk(e.target.checked)} />
                <span>{t('channels.riskAccept')}</span>
              </label>
              {!risk && <p className="muted conn-sub">{t('channels.riskNeeded')}</p>}
              <div className="conn-actions">
                <button type="button" className="btn-soft" onClick={() => setConfirm(null)}>
                  {t('channels.cancel')}
                </button>
                <button
                  type="button"
                  className="btn-primary"
                  disabled={busy || !risk}
                  onClick={() => void run(() => setChannelEnabled(ch.id, true, true))}
                >
                  {t('channels.on')}
                </button>
              </div>
            </div>
          )}

          <p className="conn-meta">
            <span>
              {t('channels.owner')}:{' '}
              {ch.owner_bound ? (ch.owner_label ?? '✓') : t('channels.notPaired')}
            </span>
            <span>{t('channels.stats', { received: ch.received_count, rejected: ch.rejected_count })}</span>
            <span>
              {ch.last_received_at
                ? t('channels.lastAt', { at: when(ch.last_received_at, i18n.language) })
                : t('channels.never')}
            </span>
          </p>

          {Array.isArray(steps) && (
            <details className="ch-guide">
              <summary>{t('channels.guide')}</summary>
              <ol className="conn-steps">
                {(steps as string[]).map((step) => (
                  <li key={step}>{step}</li>
                ))}
              </ol>
            </details>
          )}

          <div className="ch-block">
            <h3 className="ch-sub">
              <KeyRound aria-hidden="true" /> {t('channels.secretsTitle')}
            </h3>
            <ul className="ch-secrets">
              {ch.secrets.map((name) => {
                const info = secrets[name];
                const key = name.split('.').pop() ?? name;
                return (
                  <li key={name}>
                    <div className="ch-secret-row">
                      <span className="ch-secret-label">{info?.label ?? key}</span>
                      {info?.set ? (
                        <span className="conn-set">
                          {t('channels.secretSet')}
                          {info.hint && <code className="ch-hint"> ••••{info.hint}</code>}
                        </span>
                      ) : (
                        <span className="muted">{t('channels.secretNotSet')}</span>
                      )}
                      {editing !== name && (
                        <button
                          type="button"
                          className="btn-soft ch-small"
                          disabled={busy}
                          aria-label={t('channels.setOf', { label: info?.label ?? key })}
                          onClick={() => {
                            setEditing(name);
                            setNotice(null);
                          }}
                        >
                          {info?.set ? t('channels.changeSecret') : t('channels.setSecret')}
                        </button>
                      )}
                    </div>
                    {editing === name && (
                      <SecretEditor
                        channel={ch}
                        name={name}
                        info={info}
                        generated={GENERATED.has(key)}
                        onCancel={() => setEditing(null)}
                        onSaved={async (removed) => {
                          setEditing(null);
                          if (!removed && ch.auto_webhook && key === 'bot_token')
                            setNotice(t('channels.tokenChanged'));
                          await onChanged();
                        }}
                      />
                    )}
                  </li>
                );
              })}
            </ul>
            {ch.can_check && botToken?.set && (
              <div className="conn-actions">
                <button
                  type="button"
                  className="btn-soft"
                  disabled={busy}
                  onClick={() =>
                    void run(async () => {
                      const { account } = await checkChannel(ch.id);
                      setNotice(t('channels.checkOk', { account }));
                    })
                  }
                >
                  <ShieldCheck aria-hidden="true" /> {t('channels.check')}
                </button>
              </div>
            )}
          </div>

          <div className="ch-block">
            <h3 className="ch-sub">{internal ? t('channels.webhookPath') : t('channels.webhookUrl')}</h3>
            {where ? (
              <p className="conn-where">
                <code>{where}</code>
                <button
                  type="button"
                  className="btn-icon"
                  onClick={() => void copyUrl()}
                  aria-label={copied ? t('channels.copied') : t('channels.copy')}
                  title={copied ? t('channels.copied') : t('channels.copy')}
                >
                  {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
                </button>
              </p>
            ) : (
              <p className="muted conn-sub">{t('channels.err.publicUrl')}</p>
            )}
            {ch.auto_webhook ? (
              <p className="conn-meta">
                <span className={ch.webhook_set ? 'conn-set' : ''}>
                  {ch.webhook_set ? t('channels.webhookSet') : t('channels.webhookNotSet')}
                </span>
              </p>
            ) : (
              where && (
                <p className="muted conn-sub">
                  {internal ? t('channels.webhookSidecar') : t('channels.webhookManual')}
                </p>
              )
            )}
          </div>

          {ch.id === 'zalo_personal' && <ZaloSession channelId={ch.id} enabled={ch.enabled} />}

          {confirm === 'pair' && (
            <TotpPrompt
              title={t('channels.totpPair', { label: ch.label })}
              help={t('channels.totpPairHelp')}
              confirmLabel={t('channels.pair')}
              busy={busy}
              error={error}
              onConfirm={(code) =>
                void run(async () => {
                  setPairing(await startPairing(ch.id, code));
                })
              }
              onCancel={() => {
                setConfirm(null);
                setError(null);
              }}
            />
          )}

          {pairing && (
            <div className="ch-pair" role="status">
              <p>{t('channels.pairHint')}</p>
              <code className="ch-pair-code">/pair {pairing.code}</code>
              <p className="muted conn-sub">
                {t('channels.pairUntil', { at: when(pairing.expires_at, i18n.language) })}
              </p>
            </div>
          )}

          {(confirm === 'unpair' || confirm === 'rotate') && (
            <div
              className="conn-confirm"
              role="group"
              aria-label={confirm === 'unpair' ? t('channels.unpair') : t('channels.rotate')}
            >
              <p>
                {confirm === 'unpair'
                  ? t('channels.unpairAsk', { label: ch.label })
                  : t('channels.rotateAsk', { label: ch.label })}
              </p>
              <div className="conn-actions">
                <button type="button" className="btn-soft" onClick={() => setConfirm(null)}>
                  {t('channels.cancel')}
                </button>
                <button
                  type="button"
                  className="btn-danger"
                  disabled={busy}
                  onClick={() =>
                    void run(() => (confirm === 'unpair' ? unpairChannel(ch.id) : rotatePath(ch.id)))
                  }
                >
                  {t('channels.confirm')}
                </button>
              </div>
            </div>
          )}

          {notice && (
            <p className="ch-notice" role="status">
              {notice}
            </p>
          )}
          {error && confirm !== 'pair' && (
            <p className="error conn-error" role="alert">
              {error}
            </p>
          )}

          <div className="conn-actions">
            <button
              type="button"
              className="btn-primary"
              disabled={busy || confirm === 'pair' || !ch.enabled}
              title={ch.enabled ? undefined : t('channels.pairOff')}
              onClick={() => {
                setError(null);
                setConfirm('pair');
              }}
            >
              {t('channels.pair')}
            </button>
            {ch.owner_bound && (
              <button type="button" className="btn-soft" disabled={busy} onClick={() => setConfirm('unpair')}>
                {t('channels.unpair')}
              </button>
            )}
            {ch.auto_webhook && (
              <button
                type="button"
                className="btn-soft"
                disabled={busy || !ch.webhook_url || !botToken?.set}
                onClick={() =>
                  void run(() => registerWebhook(ch.id), t('channels.webhookDone', { label: ch.label }))
                }
              >
                {t('channels.webhook')}
              </button>
            )}
            <button type="button" className="btn-soft" disabled={busy} onClick={() => setConfirm('rotate')}>
              <RefreshCw aria-hidden="true" /> {t('channels.rotate')}
            </button>
          </div>
        </>
      )}
    </li>
  );
}

function SecretEditor({
  channel,
  name,
  info,
  generated,
  onCancel,
  onSaved,
}: {
  channel: ChannelInfo;
  name: string;
  info: SecretInfo | undefined;
  generated: boolean;
  onCancel: () => void;
  onSaved: (removed: boolean) => Promise<void>;
}) {
  const { t } = useTranslation();
  const [value, setValue] = useState('');
  const [shown, setShown] = useState(false);
  const [step, setStep] = useState<'value' | 'save' | 'remove'>('value');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const label = info?.label ?? name;

  async function send(code: string) {
    setBusy(true);
    setError(null);
    try {
      if (step === 'remove') await deleteSecret(name, code);
      else await setSecret(name, value, code);
      setValue('');
      await onSaved(step === 'remove');
    } catch (err) {
      setError(errorText(err, t));
    } finally {
      setBusy(false);
    }
  }

  function next(event: FormEvent) {
    event.preventDefault();
    if (value.trim()) setStep('save');
  }

  if (step !== 'value') {
    return (
      <TotpPrompt
        title={t(step === 'remove' ? 'channels.totpRemove' : 'channels.totpSet', {
          label,
          channel: channel.label,
        })}
        help={t('channels.totpHelp')}
        confirmLabel={step === 'remove' ? t('channels.removeSecret') : t('channels.save')}
        busy={busy}
        error={error}
        onConfirm={(code) => void send(code)}
        onCancel={() => {
          setStep('value');
          setError(null);
        }}
      />
    );
  }

  return (
    <form className="conn-form ch-editor" onSubmit={next} aria-label={t('channels.setOf', { label })}>
      <label>
        {t('channels.newValue')}
        <input
          type={shown ? 'text' : 'password'}
          autoComplete="off"
          spellCheck={false}
          maxLength={4096}
          value={value}
          onChange={(e) => {
            setValue(e.target.value);
            setShown(false);
          }}
        />
        <small className="muted">{shown ? t('channels.generated') : t('channels.newValueHint')}</small>
      </label>
      <div className="conn-actions">
        {generated && (
          <button
            type="button"
            className="btn-soft"
            onClick={() => {
              setValue(randomToken());
              setShown(true);
            }}
          >
            {t('channels.generate')}
          </button>
        )}
        <button type="button" className="btn-soft" onClick={onCancel}>
          {t('channels.cancel')}
        </button>
        {info?.set && (
          <button type="button" className="btn-soft" onClick={() => setStep('remove')}>
            {t('channels.removeSecret')}
          </button>
        )}
        <button type="submit" className="btn-primary" disabled={!value.trim()}>
          {t('channels.next')}
        </button>
      </div>
    </form>
  );
}
