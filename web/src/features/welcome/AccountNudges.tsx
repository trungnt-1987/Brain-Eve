// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// After the first sign-in (v0.0.3 Đợt 5, 5B, like ma_nguon-mau's welcome steps): a welcome
// box for the display name, the main Model and the time zone, all skippable. Later, two quiet
// bands: a password made by the installer should be changed, and two-factor sign-in is off.
import { Sparkles, X } from 'lucide-react';
import { type FormEvent, useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { finishWelcome, remindTwoFactorLater, saveDisplay, type SessionInfo } from '../../api';
import { useDialogKeys } from '../learning/dialog';
import { getModelsPage, type ModelsCard, setOrder } from '../models/api';
import { saveProfile } from '../settings/settingsApi';
import { knownZones } from '../../ui/datetime';
import './i18n';
import './welcome.css';

interface Props {
  session: SessionInfo;
  onSessionChange: (session: SessionInfo) => void;
}

const PASSWORD_LATER_KEY = 'eve.generatedPasswordLater';

export function AccountNudges({ session, onSessionChange }: Props) {
  const { t } = useTranslation();
  const [passwordLater, setPasswordLater] = useState(() => sessionStorage.getItem(PASSWORD_LATER_KEY) === '1');
  if (session.role !== 'owner') return null;
  if (session.welcome) return <WelcomeDialog session={session} onSessionChange={onSessionChange} />;
  if (session.generated_password && !passwordLater) {
    return (
      <div className="nudge-band" role="status">
        <p>{t('welcome.generated')}</p>
        <div className="nudge-actions">
          <Link to="/settings/account" className="btn-soft">
            {t('welcome.changePassword')}
          </Link>
          <button
            type="button"
            className="btn-link"
            onClick={() => {
              sessionStorage.setItem(PASSWORD_LATER_KEY, '1');
              setPasswordLater(true);
            }}
          >
            {t('welcome.later')}
          </button>
        </div>
      </div>
    );
  }
  if (session.two_factor_reminder) {
    return (
      <div className="nudge-band" role="status">
        <p>{t('welcome.twoFactor')}</p>
        <div className="nudge-actions">
          <Link to="/settings/account" className="btn-soft">
            {t('welcome.turnOn')}
          </Link>
          <button
            type="button"
            className="btn-link"
            onClick={() => {
              remindTwoFactorLater().then(onSessionChange, () => undefined);
            }}
          >
            {t('welcome.later')}
          </button>
        </div>
      </div>
    );
  }
  return null;
}

function browserZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
  } catch {
    return 'UTC';
  }
}

function WelcomeDialog({ session, onSessionChange }: Props) {
  const { t } = useTranslation();
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  const first = useRef<HTMLInputElement>(null);
  const [name, setName] = useState(session.display_name ?? '');
  const [zone, setZone] = useState(browserZone);
  const [cards, setCards] = useState<ModelsCard[] | null>(null);
  const [main, setMain] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const zones = knownZones();

  useEffect(() => {
    getModelsPage().then(
      (page) => {
        setCards(page.cards.filter((c) => c.connected));
        setMain(page.main ?? '');
      },
      () => setCards([]),
    );
  }, []);

  async function done(skip: boolean) {
    setBusy(true);
    setError(null);
    try {
      if (!skip) {
        if (name.trim() !== (session.display_name ?? '')) await saveProfile(name.trim());
        await saveDisplay({ timezone: zone });
        if (cards && main && cards.some((c) => c.id === main)) {
          const page = await getModelsPage();
          if (page.main !== main) await setOrder([main, ...page.order.filter((x) => x !== main)]);
        }
      }
      onSessionChange(await finishWelcome());
    } catch {
      setError(t('welcome.error'));
      setBusy(false);
    }
  }

  useDialogKeys(box, first, () => {
    if (!busy) void done(true);
  });

  function submit(event: FormEvent) {
    event.preventDefault();
    void done(false);
  }

  return createPortal(
    <div className="key-scrim pw-scrim">
      <div className="key-dialog pw-dialog" role="dialog" aria-modal="true" aria-labelledby={`${id}-t`} ref={box} tabIndex={-1}>
        <div className="key-dialog-head">
          <h2 id={`${id}-t`}>
            <Sparkles aria-hidden="true" />
            {t('welcome.title')}
          </h2>
          <button type="button" className="icon-btn" onClick={() => void done(true)} disabled={busy} aria-label={t('welcome.skip')}>
            <X aria-hidden="true" />
          </button>
        </div>
        <div className="key-dialog-body pw-body">
          <form className="acct-form pw-form" onSubmit={submit} noValidate>
            <p className="muted">{t('welcome.lead')}</p>
            <label>
              {t('welcome.name')}
              <input ref={first} maxLength={60} value={name} placeholder={session.username} onChange={(e) => setName(e.target.value)} />
            </label>
            <label>
              {t('welcome.model')}
              {cards === null ? (
                <span className="muted">{t('welcome.loading')}</span>
              ) : cards.length === 0 ? (
                <span className="muted">
                  {t('welcome.noModel')} <Link to="/settings/models">{t('welcome.toModels')}</Link>
                </span>
              ) : (
                <select value={main} onChange={(e) => setMain(e.target.value)}>
                  {cards.map((card) => (
                    <option key={card.id} value={card.id}>
                      {card.label}
                    </option>
                  ))}
                </select>
              )}
            </label>
            <label>
              {t('welcome.zone')}
              <select value={zone} onChange={(e) => setZone(e.target.value)}>
                {(zones.includes(zone) ? zones : [zone, ...zones]).map((z) => (
                  <option key={z} value={z}>
                    {z}
                  </option>
                ))}
              </select>
            </label>
            {error && (
              <p role="alert" className="error">
                {error}
              </p>
            )}
            <div className="acct-actions">
              <button type="submit" disabled={busy}>
                {t('welcome.save')}
              </button>
              <button type="button" className="btn-soft" disabled={busy} onClick={() => void done(true)}>
                {t('welcome.skip')}
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>,
    document.body,
  );
}
