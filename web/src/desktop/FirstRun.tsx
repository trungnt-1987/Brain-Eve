// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The first start of Eve for Windows: two short steps, name and time zone, then how Eve
// runs here. Models are connected inside Eve, in Models AI (the owner's decision of 2026-12-25).
// All of it can be changed later in Cài đặt hệ thống.
import { type FormEvent, type ReactNode, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { finishWelcome, getSession, saveDisplay, type SessionInfo } from '../api';
import { saveProfile } from '../features/settings/settingsApi';
import '../features/settings/settings.css';
import { EveSymbol } from '../shell/Logo';
import { knownZones } from '../ui/datetime';
import { changeDesktop, type DesktopState, finishFirstRun, getDesktop, say } from './bridge';
import './desktop.css';
import './i18n';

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
    say('taskbar'); // Windows 11 asks once whether Eve may stay there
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
          {[0, 1].map((n) => (
            <i key={n} className={n <= step ? 'on' : undefined} />
          ))}
        </div>
        {step === 0 && <Welcome session={session} heading={heading} onNext={() => setStep(1)} />}
        {step === 1 && <HowItRuns heading={heading} onBack={() => setStep(0)} onDone={finish} />}
      </div>
    </main>
  );
}

type Heading = (text: string) => ReactNode;

/** Offered to everybody, whatever Windows is set to: many computers here still have the zone they
 * came with. */
const ZONE = 'Asia/Ho_Chi_Minh';

function Welcome({ session, heading, onNext }: { session: SessionInfo; heading: Heading; onNext: () => void }) {
  const { t } = useTranslation();
  const [name, setName] = useState(session.display_name ?? '');
  const [zone, setZone] = useState(ZONE);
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

function HowItRuns({ heading, onBack, onDone }: { heading: Heading; onBack: () => void; onDone: () => Promise<void> }) {
  const { t } = useTranslation();
  const [state, setState] = useState<DesktopState | null>(null);
  const [autostart, setAutostart] = useState(true);
  const [tray, setTray] = useState(true);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    getDesktop().then(
      (now) => {
        setState(now);
        if (now.autostart === 'blocked') setAutostart(false); // Windows' own switch, only the user turns it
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
