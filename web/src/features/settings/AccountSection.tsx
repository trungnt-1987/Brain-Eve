// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Cài đặt > Tài khoản và bảo mật (M9 PR9, round 12 S2: the old Account page moved here):
// who is signed in, the password (S3), auto-lock time and the quick-unlock PIN (M9 PR2),
// the signed-in devices (S4) and the security log (S5). The lock time and the PIN live on
// the server, so every device follows them (decision round 2: one PIN for all devices).
// M12 (owner, 02/12): "Đổi mật khẩu" moved into the account card in place of "Khoá ngay" (lock
// stays in the sidebar foot and the top bar) and opens a dialog; auto-lock is a row of choices
// with an on/off switch at the end (off = never lock; owner 03/12: no code, no warning, on
// again starts from 15 minutes); every card takes the full width. M12 D2-31 (owner 03/12):
// picture and display name (ProfileEditor.tsx), "Sửa thông tin" before "Đổi mật khẩu".
import { FileKey, KeyRound, Lock, LogOut, MonitorSmartphone, ScrollText, ShieldCheck, UserPen } from 'lucide-react';
import { type FormEvent, useEffect, useId, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError, getSession, removePin, saveLockMinutes, type SessionInfo, setPin } from '../../api';
import { isOpenAccount } from '../../desktop/bridge';
import { OpenAccountCard } from '../../desktop/WindowsSection';
import { PageNote } from '../../shell/phone/PhoneBar';
import { shownName, UserAvatar } from '../../shell/UserAvatar';
import { Said, useUnsaved } from '../../ui/Sheet';
import { PhoneChoice, PhoneFold, PhoneItem } from '../../ui/phoneKit';
import { useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { Segmented } from './parts';
import { DeviceList } from './DeviceList';
import { PasswordForm } from './PasswordForm';
import { ProfileButton, ProfileDialog, ProfileWho, type ProfileStatus } from './ProfileEditor';
import { SecurityLog } from './SecurityLog';
import { PageIntro } from '../../ui/PageIntro';
import { RecoveryKeyActions } from '../backup/CloudBackup';
import { StepUpField, stepUpReady } from '../../components/StepUpField';
import { TwoFactorSection } from './TwoFactorSection';
import { getAbout, saveAbout } from './settingsApi';
import './i18n';

const LOCK_CHOICES = [5, 10, 15, 30, 60];
/** Switching auto-lock on again starts from this time (the server's default). */
const LOCK_ON_MINUTES = 15;

interface Props {
  session: SessionInfo;
  onSignOut: () => void;
  onSessionChange: (session: SessionInfo) => void;
}

function errorKey(err: unknown): string {
  if (!(err instanceof ApiError)) return 'generic';
  return ['weak_pin', 'wrong_code', 'wrong_secret', 'account_locked', 'rate_limited'].includes(err.code)
    ? err.code
    : 'generic';
}

export function AccountSection({ session, onSignOut, onSessionChange }: Props) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  const [status, setStatus] = useState<ProfileStatus>(null);
  const phone = usePhone();
  // Eve for Windows before its first PIN: password, PIN, two-factor and auto-lock all start with
  // that one step, so only it is offered.
  const open = isOpenAccount(session);
  const signOut = !session.desktop;
  const editor = editing && (
    <ProfileDialog
      session={session}
      onClose={() => setEditing(false)}
      onSaved={(next, text) => {
        setEditing(false);
        onSessionChange(next);
        setStatus({ ok: true, text });
      }}
    />
  );
  const said = status && (
    <Said>
      <p role={status.ok ? 'status' : 'alert'} className={`acct-card-status ${status.ok ? 'acct-ok' : 'error'}`}>
        {status.text}
      </p>
    </Said>
  );
  if (phone) {
    // Phone (v0.1.29): one row per matter, each opens its form or list from the bottom edge.
    const on = session.two_factor ?? true;
    return (
      <div className="acct-phone">
        <PageNote text={t('settings.sectionLead.account')}>{null}</PageNote>
        <ul className="ph-list">
          <PhoneItem
            mark={<UserAvatar session={session} className="acct-avatar" />}
            title={shownName(session)}
            sub={t('settings.profile.menu')}
            className="tall"
            go
            onOpen={() => {
              setStatus(null);
              setEditing(true);
            }}
          />
          <PhoneFold icon={UserPen} title={t('account.aboutTitle')}>
            <AboutSection />
          </PhoneFold>
          {!open && <PasswordForm username={session.username} />}
        </ul>
        {said}
        {editor}
        <h3 className="ph-h">{t('settings.phone.security')}</h3>
        <ul className="ph-list">
          {open ? (
            <PhoneFold icon={KeyRound} title={t('desktop.protect.open')}>
              <OpenAccountCard session={session} onSessionChange={onSessionChange} />
            </PhoneFold>
          ) : (
            <>
          <LockTime session={session} onSessionChange={onSessionChange} />
          <PhoneFold
            icon={ShieldCheck}
            title={t('settings.twoFactor.title')}
            value={<span className={on ? 'ok' : undefined}>{t(on ? 'settings.phone.on' : 'settings.phone.off')}</span>}
          >
            <TwoFactorSection session={session} onSessionChange={onSessionChange} />
          </PhoneFold>
          <PhoneFold icon={KeyRound} title={t('account.pinTitle')} value={t(session.pin_set ? 'settings.phone.on' : 'settings.phone.pinNone')}>
            <PinSettings session={session} onSessionChange={onSessionChange} />
          </PhoneFold>
            </>
          )}
          {session.role === 'owner' && (
            <PhoneFold icon={FileKey} title={t('cloud.accountTitle')}>
              <RecoveryKeySection />
            </PhoneFold>
          )}
        </ul>
        <h3 className="ph-h">{t('settings.phone.watch')}</h3>
        <ul className="ph-list">
          <PhoneFold icon={MonitorSmartphone} title={t('settings.devices.title')} tall>
            <DeviceList />
          </PhoneFold>
          <PhoneFold icon={ScrollText} title={t('settings.log.title')} tall>
            <SecurityLog />
          </PhoneFold>
          {signOut && <PhoneItem icon={LogOut} title={t('home.logout')} className="danger" onOpen={onSignOut} />}
        </ul>
      </div>
    );
  }
  return (
    <>
      {/* Seen like every other section's title (UI-019, v0.1.9): name, then one line. */}
      <div className="set-embed-head">
        <h2 className="page-title">{t('settings.sections.account')}</h2>
        <p className="muted">{t('settings.sectionLead.account')}</p>
      </div>
      <section className="panel" aria-labelledby="acct-who">
        <div className="acct-card">
          {/* M12 D2-31: picture and name open the profile menu; the role line is gone. */}
          <ProfileWho session={session} onSessionChange={onSessionChange} onStatus={setStatus} onEdit={() => setEditing(true)} />
          <div className="acct-card-actions">
            <ProfileButton
              onEdit={() => {
                setStatus(null);
                setEditing(true);
              }}
            />
            {!open && <PasswordForm username={session.username} />}
            {signOut && (
              <button type="button" className="secondary" onClick={onSignOut}>
                <LogOut aria-hidden="true" />
                {t('home.logout')}
              </button>
            )}
          </div>
          {said}
        </div>
      </section>
      {editor}
      <AboutSection />
      {open ? (
        <OpenAccountCard session={session} onSessionChange={onSessionChange} />
      ) : (
        <>
          <LockTime session={session} onSessionChange={onSessionChange} />
          <TwoFactorSection session={session} onSessionChange={onSessionChange} />
        </>
      )}
      {/* PIN and the backup recovery key side by side, half the width each (owner, 15/12 v0.1.9);
          one under the other on a tablet or phone, and PIN alone takes the row when there is no key. */}
      <div className="acct-pair">
        {!open && <PinSettings session={session} onSessionChange={onSessionChange} />}
        {session.role === 'owner' && <RecoveryKeySection />}
      </div>
      <DeviceList />
      <SecurityLog />
    </>
  );
}

/** View or download the cloud backup recovery key again (2E, design C1: password + TOTP). */
function RecoveryKeySection() {
  const { t } = useTranslation();
  const id = useId();
  return (
    <section className="panel acct-sec" aria-labelledby={`${id}-t`}>
      <h3 id={`${id}-t`}>{t('cloud.accountTitle')}</h3>
      <p className="muted">{t('cloud.accountLead')}</p>
      <RecoveryKeyActions again />
    </section>
  );
}

function LockTime({ session, onSessionChange }: Pick<Props, 'session' | 'onSessionChange'>) {
  const { t } = useTranslation();
  const id = useId();
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const phone = usePhone();
  const on = session.lock_minutes > 0;
  // While off, the row shows (greyed) the time that comes back when switched on.
  const shown = on ? session.lock_minutes : LOCK_ON_MINUTES;
  const choices = LOCK_CHOICES.includes(shown) ? LOCK_CHOICES : [...LOCK_CHOICES, shown].sort((a, b) => a - b);

  async function change(minutes: number) {
    setStatus(null);
    setBusy(true);
    try {
      onSessionChange(await saveLockMinutes(minutes));
      setStatus({ ok: true, text: t(minutes > 0 ? 'account.saved' : 'account.lockOffSaved') });
    } catch {
      setStatus({ ok: false, text: t('account.error.generic') });
    } finally {
      setBusy(false);
    }
  }

  if (phone) {
    return (
      <li className="ph-li set-line">
        <Lock aria-hidden="true" />
        <div className="ph-main">
          <b id={`${id}-t`}>{t('account.lockTitle')}</b>
          <span className={status && !status.ok ? 'set-status bad' : 'set-status'} role="status">
            {status?.text ?? ''}
          </span>
        </div>
        <PhoneChoice
          labelId={`${id}-t`}
          value={String(session.lock_minutes)}
          disabled={busy}
          options={[
            ...choices.map((m) => ({ value: String(m), label: t('account.minutes', { count: m }) })),
            { value: '0', label: t('settings.phone.off') },
          ]}
          onChange={(value) => void change(Number(value))}
          note={t('account.lockLead')}
        />
      </li>
    );
  }
  return (
    <section className="panel acct-sec" aria-labelledby={`${id}-t`}>
      <h3 id={`${id}-t`}>{t('account.lockTitle')}</h3>
      <p className="muted">{t('account.lockLead')}</p>
      <div className={on ? 'acct-lock-row' : 'acct-lock-row off'}>
        <span className="acct-lock-label" id={`${id}-l`}>
          {t('account.lockAfter')}
        </span>
        <Segmented
          name={`${id}-m`}
          labelId={`${id}-l`}
          value={String(shown)}
          disabled={!on || busy}
          options={choices.map((m) => ({ value: String(m), label: t('account.minutes', { count: m }) }))}
          onChange={(value) => void change(Number(value))}
        />
        <label className="acct-lock-switch">
          <span className="switch">
            <input
              type="checkbox"
              role="switch"
              aria-label={t('account.lockTitle')}
              checked={on}
              disabled={busy}
              onChange={(e) => void change(e.target.checked ? LOCK_ON_MINUTES : 0)}
            />
            <span aria-hidden="true" />
          </span>
          {t(on ? 'account.lockOn' : 'account.lockOff')}
        </label>
      </div>
      {status && (
        <p role={status.ok ? 'status' : 'alert'} className={status.ok ? 'acct-ok' : 'error'}>
          {status.text}
        </p>
      )}
    </section>
  );
}

function PinSettings({ session, onSessionChange }: Pick<Props, 'session' | 'onSessionChange'>) {
  const { t } = useTranslation();
  const [mode, setMode] = useKept<'idle' | 'set'>('pin.mode', 'idle');
  const [pin, setPinValue] = useKept('pin.pin', '');
  const [again, setAgain] = useKept('pin.again', '');
  const [totp, setTotp] = useKept('pin.code', '');
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useKeptNote<{ ok: boolean; text: string } | null>('pin.mode.status', null);
  const digits = (value: string) => value.replace(/\D/g, '').slice(0, 6);

  function reset(next: typeof mode) {
    setMode(next);
    setPinValue('');
    setAgain('');
    setTotp('');
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (pin !== again) {
      setStatus({ ok: false, text: t('account.error.mismatch') });
      return;
    }
    setBusy(true);
    setStatus(null);
    try {
      await setPin(pin, totp);
      const fresh = await getSession();
      if (fresh) onSessionChange(fresh);
      setStatus({ ok: true, text: t('account.pinSaved') });
      reset('idle');
    } catch (err) {
      const minutes = Math.max(1, Math.ceil(((err instanceof ApiError && err.retryAfter) || 60) / 60));
      setStatus({ ok: false, text: t(`account.error.${errorKey(err)}`, { minutes }) });
      setTotp('');
    } finally {
      setBusy(false);
    }
  }

  const ready = pin.length === 6 && again.length === 6 && stepUpReady(totp, Boolean(session.two_factor ?? true));

  /** Switch the PIN off at once: no code since M12 (owner 03/12), it only removes a way in. */
  async function removeNow() {
    setBusy(true);
    setStatus(null);
    try {
      await removePin();
      const fresh = await getSession();
      if (fresh) onSessionChange(fresh);
      setStatus({ ok: true, text: t('account.pinRemoved') });
    } catch (err) {
      setStatus({ ok: false, text: t(`account.error.${errorKey(err)}`, { minutes: 1 }) });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel acct-sec" aria-labelledby="acct-pin">
      <h3 id="acct-pin">{t('account.pinTitle')}</h3>
      <p className="acct-state">
        <KeyRound aria-hidden="true" />
        {session.pin_set ? t('account.pinOn') : t('account.pinOff')}
      </p>
      <PageIntro text={t('account.pinLead')} more={t('account.pinLeadMore', { count: session.quick_unlock_days })} />
      {session.quick_unlock_days === 0 && <p className="muted">{t('account.pinServerOff')}</p>}
      {mode === 'idle' ? (
        <div className="acct-actions">
          <button type="button" className="secondary" onClick={() => reset('set')}>
            {session.pin_set ? t('account.changePin') : t('account.setPin')}
          </button>
          {session.pin_set && (
            <button type="button" className="secondary" disabled={busy} onClick={() => void removeNow()}>
              {t('account.removePin')}
            </button>
          )}
        </div>
      ) : (
        <form className="acct-form" onSubmit={submit} noValidate>
          {mode === 'set' && (
            <>
              <label>
                {t('account.newPin')}
                <input
                  type="password"
                  inputMode="numeric"
                  autoComplete="new-password"
                  maxLength={6}
                  value={pin}
                  onChange={(e) => setPinValue(digits(e.target.value))}
                />
              </label>
              <label>
                {t('account.confirmPin')}
                <input
                  type="password"
                  inputMode="numeric"
                  autoComplete="new-password"
                  maxLength={6}
                  value={again}
                  onChange={(e) => setAgain(digits(e.target.value))}
                />
              </label>
            </>
          )}
          <StepUpField codeLabel={t('account.totp')} value={totp} onChange={setTotp} />
          <div className="acct-actions">
            <button type="submit" disabled={busy || !ready}>
              {t('account.savePin')}
            </button>
            <button type="button" className="secondary" onClick={() => reset('idle')}>
              {t('account.cancel')}
            </button>
          </div>
        </form>
      )}
      {status && (
        <p role={status.ok ? 'status' : 'alert'} className={status.ok ? 'acct-ok' : 'error'}>
          {status.text}
        </p>
      )}
    </section>
  );
}

/** The line of the profile that says how Eve addresses the person (v0.1.13). Written and read here
 * so two small fields can set it; the rest of the profile is the person's own text. */
const ADDRESS_LINE = /^Xưng hô: Eve tự xưng "([^"]*)", gọi người dùng là "([^"]*)"\.?$/m;

export function readAddress(text: string): { self: string; owner: string } {
  const m = ADDRESS_LINE.exec(text);
  return { self: m?.[1] ?? '', owner: m?.[2] ?? '' };
}

export function withAddress(text: string, self: string, owner: string): string {
  const clean = (v: string) => v.replace(/["\n]/g, '').trim().slice(0, 30);
  const s = clean(self);
  const o = clean(owner);
  const rest = text.replace(ADDRESS_LINE, '').replace(/^\n+/, '');
  if (!s && !o) return rest;
  const line = `Xưng hô: Eve tự xưng "${s || 'mình'}", gọi người dùng là "${o || 'bạn'}".`;
  return rest ? `${line}\n${rest}` : line;
}

/** "Hồ sơ người dùng" (v0.0.3 Đợt 5, H16): what every Brain reads before its own memory. */
function AboutSection() {
  const { t } = useTranslation();
  const id = useId();
  const [text, setText] = useKept('about.text', '');
  const [saved, setSaved] = useKept('about.saved', '');
  const [max, setMax] = useKept('about.max', 4000);
  const [loaded, setLoaded] = useKept('about.loaded', false);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useKeptNote<{ ok: boolean; text: string } | null>('about.text.status', null);
  // The two address fields keep what is typed, even empty, while the profile line follows them.
  const [addr, setAddr] = useKept('about.addr', { self: '', owner: '' });
  useUnsaved(text !== saved);

  useEffect(() => {
    if (loaded) return undefined; // drawn again by a change of layout: what is typed stays
    let live = true;
    getAbout()
      .then((a) => {
        if (!live) return;
        setText(a.about);
        setSaved(a.about);
        setAddr(readAddress(a.about));
        setMax(a.max);
        setLoaded(true);
      })
      .catch(() => live && setStatus({ ok: false, text: t('account.error.generic') }));
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once; the setters never change
  }, [t]);

  async function save() {
    setBusy(true);
    setStatus(null);
    try {
      const next = await saveAbout(text);
      setText(next.about);
      setSaved(next.about);
      setAddr(readAddress(next.about));
      setStatus({ ok: true, text: t('account.saved') });
    } catch {
      setStatus({ ok: false, text: t('account.error.generic') });
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel acct-sec" aria-labelledby={`${id}-t`}>
      <h3 id={`${id}-t`}>{t('account.aboutTitle')}</h3>
      <p className="muted" id={`${id}-h`}>
        {t('account.aboutLead')}
      </p>
      <div className="acct-address">
        <label>
          {t('account.addressSelf')}
          <input
            value={addr.self}
            maxLength={30}
            placeholder={t('account.addressSelfHint')}
            disabled={!loaded || busy}
            onChange={(e) => {
              setAddr({ ...addr, self: e.target.value });
              setText(withAddress(text, e.target.value, addr.owner));
            }}
          />
        </label>
        <label>
          {t('account.addressOwner')}
          <input
            value={addr.owner}
            maxLength={30}
            placeholder={t('account.addressOwnerHint')}
            disabled={!loaded || busy}
            onChange={(e) => {
              setAddr({ ...addr, owner: e.target.value });
              setText(withAddress(text, addr.self, e.target.value));
            }}
          />
        </label>
      </div>
      <textarea
        className="acct-about"
        aria-labelledby={`${id}-t`}
        aria-describedby={`${id}-h`}
        rows={5}
        maxLength={max}
        disabled={!loaded || busy}
        placeholder={t('account.aboutPlaceholder')}
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <div className="acct-about-row">
        <small className="muted">{t('account.aboutCount', { count: text.length, max })}</small>
        <button type="button" className="secondary" disabled={!loaded || busy || text === saved} onClick={() => void save()}>
          {t('account.aboutSave')}
        </button>
      </div>
      {status && (
        <p role={status.ok ? 'status' : 'alert'} className={status.ok ? 'acct-ok' : 'error'}>
          {status.text}
        </p>
      )}
    </section>
  );
}

