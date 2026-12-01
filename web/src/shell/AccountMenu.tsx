// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The "Cài đặt hệ thống" button at the foot of the sidebar (M9.2 UI review G1/G4, owner 30/11,
// as round 3 decided): a small menu with what used to crowd the top bar and the sidebar foot:
// general Settings, light/dark, hide the content, language, who is signed in, and sign out.
// Lock has its own button under this one in the sidebar foot and stays in the top bar (Trung
// 30/11 07:45Z), so leaving the computer is one press.
import { ChevronUp, CircleArrowUp, EyeOff, Languages, LogOut, Moon, Settings, Sun } from 'lucide-react';
import { useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import type { SessionInfo } from '../api';
import { LanguageSwitch } from '../components/LanguageSwitch';

interface Props {
  session: SessionInfo;
  dark: boolean;
  /** Settings is the screen on show. */
  inSettings: boolean;
  /** A newer release is out (round 13 U8): a red dot on the button and a "Cập nhật" choice. */
  updateDot?: boolean;
  onTheme: () => void;
  onHide: () => void;
  onSignOut: () => void;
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

export function AccountMenu({ session, dark, inSettings, updateDot = false, onTheme, onHide, onSignOut }: Props) {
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

  /** Run a choice and close the menu. */
  const pick = (action: () => void) => () => {
    setOpen(false);
    action();
  };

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
          <button type="button" className="am-item" onClick={pick(onTheme)}>
            {dark ? <Sun aria-hidden="true" /> : <Moon aria-hidden="true" />}
            <span>{t('shell.toggleTheme', { mode: t(`shell.themes.${dark ? 'light' : 'dark'}`) })}</span>
          </button>
          <button type="button" className="am-item" aria-keyshortcuts="Control+Shift+H" onClick={pick(onHide)}>
            <EyeOff aria-hidden="true" />
            <span>{t('shell.hide')}</span>
            <kbd className="am-kbd" aria-hidden="true">
              Ctrl+Shift+H
            </kbd>
          </button>
          <div className="am-item am-lang">
            <Languages aria-hidden="true" />
            <LanguageSwitch account />
          </div>
          <SignedInAs session={session} />
          <hr className="am-sep" />
          <button type="button" className="am-item" onClick={pick(onSignOut)}>
            <LogOut aria-hidden="true" />
            <span>{t('home.logout')}</span>
          </button>
        </div>
      )}
    </div>
  );
}
