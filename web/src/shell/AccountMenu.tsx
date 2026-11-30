// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The account button at the foot of the sidebar (M9.2 UI review G1/G4, owner 30/11, as round 3
// decided): who is signed in, and a small menu with what used to crowd the top bar and the
// sidebar foot: Settings, light/dark, hide the content, language, lock and sign out. Lock stays
// in the top bar too, so leaving the computer is still one press.
import { ChevronUp, EyeOff, Languages, Lock, LogOut, Moon, Settings, Sun } from 'lucide-react';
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
  onTheme: () => void;
  onHide: () => void;
  onLock: () => void;
  onSignOut: () => void;
}

export function AccountMenu({ session, dark, inSettings, onTheme, onHide, onLock, onSignOut }: Props) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const panelId = useId();
  const role = t(session.role === 'owner' ? 'shell.role.owner' : 'shell.role.other');
  const initial = session.username.slice(0, 1).toLocaleUpperCase() || '?';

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
        title={session.username}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="am-avatar" aria-hidden="true">
          {initial}
        </span>
        {/* The name is the text on screen, then what the button does (WCAG 2.5.3). */}
        <span className="am-who">
          <span className="am-name">{session.username}</span> <small>{role}</small>
        </span>
        <span className="visually-hidden">, {t('shell.account')}</span>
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
            <span>{t('nav.settings')}</span>
          </Link>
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
          <hr className="am-sep" />
          <button type="button" className="am-item" onClick={pick(onLock)}>
            <Lock aria-hidden="true" />
            <span>{t('shell.lock')}</span>
          </button>
          <button type="button" className="am-item" onClick={pick(onSignOut)}>
            <LogOut aria-hidden="true" />
            <span>{t('home.logout')}</span>
          </button>
        </div>
      )}
    </div>
  );
}
