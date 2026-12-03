// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The "Cài đặt hệ thống" button at the foot of the sidebar (M9.2 UI review G1/G4, owner 30/11,
// as round 3 decided): a small menu with general Settings and who is signed in.
// M12 (owner, 02/12): "Ẩn nội dung" is gone; light/dark, language and lock are icon buttons in
// one row under this button, and "Đăng xuất" sits on the version line (see FootTools).
import { ChevronUp, CircleArrowUp, Lock, LogOut, Moon, Settings, Sun } from 'lucide-react';
import { useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import type { SessionInfo } from '../api';
import { LANGUAGES, type Language } from '../i18n';
import { changeDisplay } from '../ui/display';

interface Props {
  session: SessionInfo;
  /** Settings is the screen on show. */
  inSettings: boolean;
  /** A newer release is out (round 13 U8): a red dot on the button and a "Cập nhật" choice. */
  updateDot?: boolean;
}

/** Avatar letter, name and role of the signed-in account: information inside the menu, under
 * the language (Trung 30/11 07:45Z), not a choice. */
export function SignedInAs({ session }: { session: SessionInfo }) {
  const { t } = useTranslation();
  const role = t(session.role === 'owner' ? 'shell.role.owner' : 'shell.role.other');
  const initial = session.username.slice(0, 1).toLocaleUpperCase() || '?';
  return (
    <div className="am-me" title={`${session.username} · ${role}`}>
      <span className="am-avatar" aria-hidden="true">
        {initial}
      </span>
      <span className="am-who">
        <span className="am-name">{session.username}</span> <small>{role}</small>
      </span>
    </div>
  );
}

export function AccountMenu({ session, inSettings, updateDot = false }: Props) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const panelId = useId();

  // Opening moves the focus to the first choice. A click outside, the focus leaving the menu or
  // Escape (while the focus is in it) closes it; Escape gives the focus back to the button.
  useEffect(() => {
    if (!open) return;
    box.current?.querySelector<HTMLElement>('.am-panel a, .am-panel button')?.focus();
    const onDown = (event: PointerEvent) => {
      if (box.current && !box.current.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || !box.current?.contains(document.activeElement)) return;
      setOpen(false);
      button.current?.focus();
    };
    document.addEventListener('pointerdown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('pointerdown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  return (
    <div
      className="am"
      ref={box}
      onBlur={(event) => {
        if (open && !box.current?.contains(event.relatedTarget as Node | null)) setOpen(false);
      }}
    >
      <button
        type="button"
        ref={button}
        className="am-btn"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        title={t('shell.systemSettings')}
        onClick={() => setOpen((value) => !value)}
      >
        <Settings className="am-icon" aria-hidden="true" />
        {/* The text on screen, then what the button does (WCAG 2.5.3). */}
        <span className="am-who">
          <span className="am-name">{t('shell.systemSettings')}</span>
        </span>
        {/* One hidden span for what is not on screen, so every browser reads the name the same
            way: "Cài đặt hệ thống (có bản mới), mở menu tài khoản". */}
        {updateDot && ' '}
        <span className="visually-hidden">
          {updateDot && `(${t('update.dot')})`}, {t('shell.account')}
        </span>
        {updateDot && <span className="nav-dot am-dot" aria-hidden="true" />}
        <ChevronUp className="am-chev" aria-hidden="true" />
      </button>
      {open && (
        <div className="am-panel" id={panelId} role="group" aria-label={t('shell.accountMenu')}>
          <Link
            to="/settings"
            className="am-item"
            aria-current={inSettings ? 'page' : undefined}
            onClick={() => setOpen(false)}
          >
            <Settings aria-hidden="true" />
            <span>{t('shell.generalSettings')}</span>
          </Link>
          {/* Only while a newer release is out: the red dot of "Cập nhật" moved here from the old
              System group when the menu was regrouped (M9.2, merged after M9 PR11). */}
          {updateDot && (
            <Link to="/settings/update" className="am-item" onClick={() => setOpen(false)}>
              <CircleArrowUp aria-hidden="true" />
              <span>
                {t('settings.sections.update')} <span className="visually-hidden">({t('update.dot')})</span>
              </span>
              <span className="nav-dot" aria-hidden="true" />
            </Link>
          )}
          <SignedInAs session={session} />
        </div>
      )}
    </div>
  );
}

interface FootProps {
  dark: boolean;
  onTheme: () => void;
  onLock: () => void;
}

/** One row of icon buttons under "Cài đặt hệ thống" (M12, owner 02/12): lock, language (VI/EN),
 * light/dark. Each has a spoken name and a tooltip, since the icon is all that shows. */
export function FootTools({ dark, onTheme, onLock }: FootProps) {
  const { t, i18n } = useTranslation();
  const current: Language = (LANGUAGES as readonly string[]).includes(i18n.language) ? (i18n.language as Language) : 'vi';
  const next: Language = LANGUAGES.find((lang) => lang !== current) ?? current;
  const langLabel = t('shell.langSwitch', {
    current: t(`shell.languages.${current}`),
    next: t(`shell.languages.${next}`),
  });
  const themeLabel = t('shell.toggleTheme', { mode: t(`shell.themes.${dark ? 'light' : 'dark'}`) });
  return (
    <div className="foot-tools" role="group" aria-label={t('shell.quickTools')}>
      <button type="button" className="icon-btn foot-tool" aria-label={t('shell.lock')} title={t('shell.lock')} onClick={onLock}>
        <Lock aria-hidden="true" />
      </button>
      <button
        type="button"
        className="icon-btn foot-tool foot-lang"
        title={langLabel}
        // Shown at once and saved for every device; put back if the server refuses (M9.2).
        onClick={() => void changeDisplay({ language: next }).catch(() => undefined)}
      >
        {/* The name comes from hidden text, not aria-label, so "VI" never contradicts it
            (axe label-content-name-mismatch, WCAG 2.5.3). */}
        <span aria-hidden="true">{current.toUpperCase()}</span>
        <span className="visually-hidden">{langLabel}</span>
      </button>
      <button type="button" className="icon-btn foot-tool" aria-label={themeLabel} title={themeLabel} onClick={onTheme}>
        {dark ? <Sun aria-hidden="true" /> : <Moon aria-hidden="true" />}
      </button>
    </div>
  );
}

/** "Đăng xuất" at the end of the version line (M12). */
export function SignOutButton({ onSignOut, compact }: { onSignOut: () => void; compact: boolean }) {
  const { t } = useTranslation();
  const label = t('home.logout');
  return (
    <button type="button" className="foot-signout" title={label} aria-label={compact ? label : undefined} onClick={onSignOut}>
      <LogOut aria-hidden="true" />
      {!compact && <span>{label}</span>}
    </button>
  );
}
