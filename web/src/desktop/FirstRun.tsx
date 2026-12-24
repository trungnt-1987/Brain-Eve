// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The first start of Eve for Windows: three short steps (name and time zone, a Model, how Eve
// runs here). Every step can be passed; all of it can be changed later in Cài đặt hệ thống.
import { Cpu, KeyRound, RefreshCw, SquareTerminal } from 'lucide-react';
import { type FormEvent, type ReactNode, useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError, finishWelcome, getSession, saveDisplay, type SessionInfo } from '../api';
import { addAccount, getModelsPage, type ModelsCard, setEndpoint } from '../features/models/api';
import { saveProfile } from '../features/settings/settingsApi';
import '../features/settings/settings.css';
import { EveSymbol } from '../shell/Logo';
import { knownZones } from '../ui/datetime';
import {
  changeDesktop,
  claudeState,
  type DesktopState,
  findOllama,
  finishFirstRun,
  getDesktop,
  startClaude,
  stopClaude,
} from './bridge';
import './desktop.css';
import './i18n';

const CLAUDE_POLL_MS = 2000;
/** The providers of "Dùng API key", the usual ones first; the others wait in Models AI. */
const KEY_CARDS = ['anthropic', 'openai', 'gemini', 'openrouter', 'groq'];

interface Props {
  session: SessionInfo;
  onDone: (session: SessionInfo) => void;
}

export function FirstRun({ session, onDone }: Props) {
  const { t } = useTranslation();
  const [step, setStep] = useState(0);
  const title = useRef<HTMLHeadingElement>(null);
  const moved = useRef(false);

  // The new step is read out and Tab starts at its top.
  useEffect(() => {
    if (moved.current) title.current?.focus();
    moved.current = true;
  }, [step]);

  async function finish() {
    await finishFirstRun();
    await finishWelcome();
    const fresh = await getSession();
    if (fresh) onDone(fresh);
  }

  const heading = (text: string) => (
    <h1 ref={title} tabIndex={-1}>
      {text}
    </h1>
  );
  return (
    <main className="dk-first">
      <div className="dk-first-box">
        <EveSymbol size={48} />
        <div className="dk-steps" role="img" aria-label={t('desktop.first.step', { n: step + 1 })}>
          {[0, 1, 2].map((n) => (
            <i key={n} className={n <= step ? 'on' : undefined} />
          ))}
        </div>
        {step === 0 && <Welcome session={session} heading={heading} onNext={() => setStep(1)} />}
        {step === 1 && <PickModel heading={heading} onBack={() => setStep(0)} onNext={() => setStep(2)} />}
        {step === 2 && <HowItRuns heading={heading} onBack={() => setStep(1)} onDone={finish} />}
      </div>
    </main>
  );
}

type Heading = (text: string) => ReactNode;

function browserZone(): string {
  try {
    const zone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
    return zone === 'Asia/Saigon' ? 'Asia/Ho_Chi_Minh' : zone; // the name people know
  } catch {
    return 'UTC';
  }
}

function Welcome({ session, heading, onNext }: { session: SessionInfo; heading: Heading; onNext: () => void }) {
  const { t } = useTranslation();
  const [name, setName] = useState(session.display_name ?? '');
  const [zone, setZone] = useState(browserZone);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const zones = knownZones();

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setFailed(false);
    try {
      if (name.trim() !== (session.display_name ?? '')) await saveProfile(name.trim());
      await saveDisplay({ timezone: zone });
      onNext();
    } catch {
      setFailed(true);
      setBusy(false);
    }
  }

  return (
    <form className="dk-form" onSubmit={(e) => void submit(e)} noValidate>
      {heading(t('desktop.first.welcome'))}
      <p className="muted">{t('desktop.first.welcomeLead')}</p>
      <label>
        {t('desktop.first.name')}
        <input autoFocus maxLength={60} value={name} placeholder={session.username} onChange={(e) => setName(e.target.value)} />
      </label>
      <label>
        {t('desktop.first.zone')}
        <select value={zone} onChange={(e) => setZone(e.target.value)}>
          {(zones.includes(zone) ? zones : [zone, ...zones]).map((z) => (
            <option key={z}>{z}</option>
          ))}
        </select>
      </label>
      {failed && (
        <p role="alert" className="error">
          {t('desktop.error')}
        </p>
      )}
      <div className="dk-actions">
        <button type="submit" disabled={busy}>
          {t('desktop.first.next')}
        </button>
      </div>
    </form>
  );
}

type Way = 'key' | 'claude' | 'ollama';

function PickModel({ heading, onBack, onNext }: { heading: Heading; onBack: () => void; onNext: () => void }) {
  const { t } = useTranslation();
  const [way, setWay] = useState<Way>('key');
  const [cards, setCards] = useState<ModelsCard[]>([]);
  const [provider, setProvider] = useState(KEY_CARDS[0] ?? '');
  const [key, setKey] = useState('');
  const [local, setLocal] = useState<{ url: string | null; models: string[] } | null>(null);
  const [claude, setClaude] = useState<{ run: string; ended?: boolean } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  /** The name of what was connected here. */
  const [done, setDone] = useState<string | null>(null);

  const look = useCallback(() => {
    findOllama().then(setLocal, () => setLocal({ url: null, models: [] }));
  }, []);
  useEffect(() => {
    look();
    getModelsPage().then(
      (page) => {
        setCards(page.cards);
        // Back from the next step, or Claude Code was signed in on this computer before.
        const used = page.cards.find((c) => c.connected);
        if (used) setDone(used.label);
      },
      () => undefined,
    );
  }, [look]);

  const waiting = claude !== null && !claude.ended;
  const run = claude?.run;
  useEffect(() => {
    if (!waiting || !run) return undefined;
    const timer = window.setInterval(() => {
      claudeState(run).then(
        (now) => {
          if (now.state === 'done') {
            setClaude(null);
            setDone(t('desktop.first.claude'));
          } else if (now.state !== 'waiting') setClaude({ run, ended: true });
        },
        () => undefined,
      );
    }, CLAUDE_POLL_MS);
    return () => window.clearInterval(timer);
  }, [waiting, run, t]);

  const keyCards = KEY_CARDS.map((id) => cards.find((c) => c.id === id)).filter((c): c is ModelsCard => c !== undefined);

  async function connect(what: () => Promise<string>) {
    setBusy(true);
    setError(null);
    try {
      setDone(await what());
      setKey('');
    } catch (err) {
      const refused = err instanceof ApiError && err.status < 500 && err.status !== 429;
      setError(t(refused && way === 'key' ? 'desktop.first.keyWrong' : 'desktop.first.connectFailed'));
    } finally {
      setBusy(false);
    }
  }

  const connectKey = () => {
    if (!key.trim()) return setError(t('desktop.first.keyMissing'));
    void connect(async () => {
      await addAccount(provider, { value: key.trim() });
      return keyCards.find((c) => c.id === provider)?.label ?? provider;
    });
  };
  const connectOllama = () =>
    void connect(async () => {
      await setEndpoint('ollama', { url: local?.url ?? '', models: [] });
      return 'Ollama';
    });
  const openClaude = async () => {
    setError(null);
    try {
      setClaude({ run: (await startClaude()).run });
    } catch {
      setError(t('desktop.first.connectFailed'));
    }
  };

  function choose(next: Way) {
    setWay(next);
    setError(null);
  }

  const ways: { id: Way; icon: ReactNode; tag?: string }[] = [
    { id: 'key', icon: <KeyRound aria-hidden="true" /> },
    { id: 'claude', icon: <SquareTerminal aria-hidden="true" /> },
    { id: 'ollama', icon: <Cpu aria-hidden="true" />, tag: local?.url ? t('desktop.first.found') : undefined },
  ];

  return (
    <div className="dk-form">
      {heading(t('desktop.first.model'))}
      <p className="muted">{t('desktop.first.modelLead')}</p>
      <div className="dk-ways" role="radiogroup" aria-label={t('desktop.first.model')}>
        {ways.map(({ id, icon, tag }) => (
          <label key={id} className={way === id ? 'dk-way on' : 'dk-way'}>
            <input type="radio" name="dk-way" checked={way === id} disabled={waiting || busy} onChange={() => choose(id)} />
            {icon}
            <span>
              <b>{t(`desktop.first.${id}`)}</b>
              <small>{t(`desktop.first.${id}Help`)}</small>
            </span>
            {tag && <span className="dk-tag">{tag}</span>}
          </label>
        ))}
      </div>
      {way === 'key' && (
        <form
          className="dk-way-form"
          noValidate
          onSubmit={(event) => {
            event.preventDefault();
            connectKey();
          }}
        >
          <label>
            {t('desktop.first.provider')}
            <select value={provider} onChange={(e) => setProvider(e.target.value)}>
              {keyCards.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.label}
                </option>
              ))}
            </select>
          </label>
          <label className="grow">
            {t('desktop.first.apiKey')}
            <input type="password" autoComplete="new-password" spellCheck={false} maxLength={4096} value={key} onChange={(e) => setKey(e.target.value)} />
          </label>
          <button type="submit" className="secondary" disabled={busy}>
            {t(busy ? 'desktop.first.checking' : 'desktop.first.connect')}
          </button>
        </form>
      )}
      {way === 'claude' && (
        <div className="dk-way-form">
          <p className="grow">{waiting ? t('desktop.first.claudeWait') : claude?.ended ? t('desktop.first.claudeEnded') : ''}</p>
          {waiting ? (
            <button
              type="button"
              className="secondary"
              onClick={() => {
                void stopClaude(claude.run).catch(() => undefined);
                setClaude(null);
              }}
            >
              {t('desktop.first.claudeStop')}
            </button>
          ) : (
            <button type="button" className="secondary" onClick={() => void openClaude()}>
              {t('desktop.first.claudeOpen')}
            </button>
          )}
        </div>
      )}
      {way === 'ollama' && local && (
        <div className="dk-way-form">
          <p className="grow">
            {local.models.length > 0 ? local.models.slice(0, 3).join(', ') : t(local.url ? 'desktop.first.ollamaEmpty' : 'desktop.first.ollamaNone')}
          </p>
          {local.models.length > 0 ? (
            <button type="button" className="secondary" disabled={busy} onClick={connectOllama}>
              {t(busy ? 'desktop.first.checking' : 'desktop.first.connect')}
            </button>
          ) : (
            <button
              type="button"
              className="secondary"
              onClick={() => {
                setLocal(null);
                look();
              }}
            >
              <RefreshCw aria-hidden="true" />
              {t('desktop.first.ollamaAgain')}
            </button>
          )}
        </div>
      )}
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
      <p role="status" className="dk-ok">
        {done && t('desktop.first.connected', { name: done })}
      </p>
      <div className="dk-actions split">
        <button type="button" className="secondary" onClick={onBack} disabled={waiting}>
          {t('desktop.first.back')}
        </button>
        <span />
        {!done && (
          <button type="button" className="secondary" onClick={onNext} disabled={waiting}>
            {t('desktop.first.later')}
          </button>
        )}
        <button type="button" onClick={onNext} disabled={!done}>
          {t('desktop.first.next')}
        </button>
      </div>
    </div>
  );
}

function HowItRuns({ heading, onBack, onDone }: { heading: Heading; onBack: () => void; onDone: () => Promise<void> }) {
  const { t } = useTranslation();
  const [state, setState] = useState<DesktopState | null>(null);
  const [autostart, setAutostart] = useState(false);
  const [tray, setTray] = useState(true);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    getDesktop().then(
      (now) => {
        setState(now);
        setAutostart(now.autostart === 'on');
        setTray(now.close !== 'quit');
      },
      () => undefined,
    );
  }, []);

  async function finish() {
    setBusy(true);
    setFailed(false);
    try {
      const other = state === null || autostart !== (state.autostart === 'on');
      await changeDesktop({ close: tray ? 'tray' : 'quit', ...(other ? { autostart } : {}) });
      await onDone();
    } catch {
      setFailed(true);
      setBusy(false);
    }
  }

  const blocked = state?.autostart === 'blocked';
  return (
    <div className="dk-form">
      {heading(t('desktop.first.run'))}
      <div className="set-rows">
        <SwitchRow
          label={t('desktop.set.autostart')}
          hint={t(blocked ? 'desktop.set.autostartBlocked' : 'desktop.set.autostartHelp')}
          on={autostart}
          disabled={blocked}
          onChange={setAutostart}
        />
        <SwitchRow label={t('desktop.set.closeSwitch')} hint={t('desktop.set.closeSwitchHelp')} on={tray} onChange={setTray} />
      </div>
      {failed && (
        <p role="alert" className="error">
          {t('desktop.error')}
        </p>
      )}
      <div className="dk-actions split">
        <button type="button" className="secondary" onClick={onBack} disabled={busy}>
          {t('desktop.first.back')}
        </button>
        <span />
        <button type="button" onClick={() => void finish()} disabled={busy}>
          {t('desktop.first.start')}
        </button>
      </div>
    </div>
  );
}

/** One line with a switch, on the first start and in Cài đặt > Eve trên Windows. */
export function SwitchRow({
  label,
  hint,
  on,
  disabled = false,
  onChange,
}: {
  label: string;
  hint?: string;
  on: boolean;
  disabled?: boolean;
  onChange: (on: boolean) => void;
}) {
  return (
    <label className="set-row dk-switch-row">
      <span className="set-label">
        <span className="set-name">{label}</span>
        {hint && <span className="set-hint">{hint}</span>}
      </span>
      <span className="switch">
        <input type="checkbox" role="switch" aria-label={label} checked={on} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
        <span aria-hidden="true" />
      </span>
    </label>
  );
}
