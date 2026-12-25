// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The first start of Eve for Windows: two short steps, name and time zone, then how Eve
// runs here. Models are connected inside Eve, in Models AI (the owner's decision of 2026-12-25).
// All of it can be changed later in Cài đặt hệ thống.
import { type Dispatch, type FormEvent, type ReactNode, type SetStateAction, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { finishWelcome, getDisplay, getSession, saveDisplay, type SessionInfo } from '../api';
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
  // What was chosen stays chosen when one goes back and forth.
  const [who, setWho] = useState<Who>({ name: session.display_name ?? '', saved: session.display_name ?? '', zone: null });
  const [how, setHow] = useState<How>({ autostart: null, tray: null });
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
        {step === 0 && <Welcome session={session} who={who} setWho={setWho} heading={heading} onNext={() => setStep(1)} />}
        {step === 1 && <HowItRuns how={how} setHow={setHow} heading={heading} onBack={() => setStep(0)} onDone={finish} />}
      </div>
    </main>
  );
}

type Heading = (text: string) => ReactNode;
/** ``saved``: the name Eve has already. ``zone`` null: nothing chosen yet. */
type Who = { name: string; saved: string; zone: string | null };
/** null: the switch was not touched. */
type How = { autostart: boolean | null; tray: boolean | null };

/** Offered to everybody, whatever Windows is set to: many computers here still have the zone they
 * came with. */
const ZONE = 'Asia/Ho_Chi_Minh';

interface WelcomeProps {
  session: SessionInfo;
  who: Who;
  setWho: Dispatch<SetStateAction<Who>>;
  heading: Heading;
  onNext: () => void;
}

function Welcome({ session, who, setWho, heading, onNext }: WelcomeProps) {
  const { t } = useTranslation();
  const { name } = who;
  const zone = who.zone ?? ZONE;
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const zones = knownZones();

  // Eve was closed half way before: the zone saved then.
  useEffect(() => {
    getDisplay().then(
      (prefs) => setWho((now) => ({ ...now, zone: now.zone ?? prefs.timezone })),
      () => undefined,
    );
  }, [setWho]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setFailed(false);
    try {
      if (name.trim() !== who.saved) await saveProfile(name.trim());
      setWho((now) => ({ ...now, saved: name.trim(), zone: now.zone ?? zone }));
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
        <input autoFocus maxLength={60} value={name} placeholder={session.username} onChange={(e) => setWho((now) => ({ ...now, name: e.target.value }))} />
      </label>
      <label>
        {t('desktop.first.zone')}
        <select value={zone} onChange={(e) => setWho((now) => ({ ...now, zone: e.target.value }))}>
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

interface HowProps {
  how: How;
  setHow: Dispatch<SetStateAction<How>>;
  heading: Heading;
  onBack: () => void;
  onDone: () => Promise<void>;
}

function HowItRuns({ how, setHow, heading, onBack, onDone }: HowProps) {
  const { t } = useTranslation();
  const [state, setState] = useState<DesktopState | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    getDesktop().then(setState, () => undefined);
  }, []);

  const blocked = state?.autostart === 'blocked'; // Windows' own switch, only the user turns it
  const autostart = !blocked && (how.autostart ?? true);
  const tray = how.tray ?? state?.close !== 'quit';

  async function finish() {
    setBusy(true);
    setFailed(false);
    try {
      await changeDesktop({ close: tray ? 'tray' : 'quit', ...(blocked ? {} : { autostart }) });
      await onDone();
    } catch {
      setFailed(true);
      setBusy(false);
    }
  }

  return (
    <div className="dk-form">
      {heading(t('desktop.first.run'))}
      <div className="set-rows">
        <SwitchRow
          label={t('desktop.set.autostart')}
          hint={t(blocked ? 'desktop.set.autostartBlocked' : 'desktop.set.autostartHelp')}
          on={autostart}
          disabled={blocked}
          onChange={(on) => setHow((now) => ({ ...now, autostart: on }))}
        />
        <SwitchRow label={t('desktop.set.closeSwitch')} hint={t('desktop.set.closeSwitchHelp')} on={tray} onChange={(on) => setHow((now) => ({ ...now, tray: on }))} />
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
