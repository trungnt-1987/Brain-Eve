// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Account menu at the bottom of the sidebar (decision round 3, modelled on Claude web): it
// opens upwards inside the sidebar and holds Settings, colour mode, language and sign-out.
import { ChevronsUpDown, Languages, LogOut, Monitor, Moon, Settings, Sun } from 'lucide-react';
import { type KeyboardEvent, useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import type { SessionInfo } from '../api';
import { LANGUAGES, type Language, rememberLanguage } from '../i18n';
import { type Theme, useTheme } from '../ui/theme';

const THEME_ICONS: Record<Theme, typeof Sun> = { light: Sun, dark: Moon, system: Monitor };

interface Props {
  session: SessionInfo;
  onSignOut: () => void;
}

export function AccountMenu({ session, onSignOut }: Props) {
  const { t, i18n } = useTranslation();
  const [open, setOpen] = useState(false);
  const [theme, changeTheme] = useTheme();
  const menuId = useId();
  const rootRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  // Close on a click outside; focus the first item when the menu opens.
  useEffect(() => {
    if (!open) return;
    menuRef.current?.querySelector<HTMLElement>('[role^="menuitem"]')?.focus();
    const onPointer = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('pointerdown', onPointer);
    return () => document.removeEventListener('pointerdown', onPointer);
  }, [open]);

  function close(returnFocus: boolean) {
    setOpen(false);
    if (returnFocus) buttonRef.current?.focus();
  }

  // Arrow keys move between items (WAI-ARIA menu pattern); Escape closes; Tab leaves.
  function onMenuKey(event: KeyboardEvent<HTMLDivElement>) {
    const items = Array.from(menuRef.current?.querySelectorAll<HTMLElement>('[role^="menuitem"]') ?? []);
    const index = items.indexOf(document.activeElement as HTMLElement);
    const move = (to: number) => {
      event.preventDefault();
      items[(to + items.length) % items.length]?.focus();
    };
    if (event.key === 'ArrowDown') move(index + 1);
    else if (event.key === 'ArrowUp') move(index - 1);
    else if (event.key === 'Home') move(0);
    else if (event.key === 'End') move(items.length - 1);
    else if (event.key === 'Escape') {
      event.preventDefault();
      close(true);
    } else if (event.key === 'Tab') setOpen(false);
  }

  function changeLanguage(lang: Language) {
    rememberLanguage(lang);
    void i18n.changeLanguage(lang);
  }

  const initial = session.username.slice(0, 1).toUpperCase();
  const role = t(`shell.role.${session.role === 'owner' ? 'owner' : 'other'}`);

  return (
    <div className="acct" ref={rootRef}>
      {open && (
        <div className="acct-menu" id={menuId} role="menu" aria-label={t('shell.account')} ref={menuRef} onKeyDown={onMenuKey}>
          <div className="acct-who">
            <b>{session.username}</b>
            <span>{role}</span>
          </div>
          <Link to="/settings" role="menuitem" className="acct-item" onClick={() => close(false)}>
            <Settings aria-hidden="true" />
            {t('nav.settings')}
          </Link>
          <div className="acct-row" role="group" aria-label={t('shell.theme')}>
            <Sun aria-hidden="true" />
            <span>{t('shell.theme')}</span>
            <span className="mini-seg">
              {(['light', 'dark', 'system'] as const).map((key) => {
                const Icon = THEME_ICONS[key];
                return (
                  <button
                    key={key}
                    type="button"
                    role="menuitemradio"
                    aria-checked={theme === key}
                    aria-label={t(`shell.themes.${key}`)}
                    title={t(`shell.themes.${key}`)}
                    onClick={() => changeTheme(key)}
                  >
                    <Icon aria-hidden="true" />
                  </button>
                );
              })}
            </span>
          </div>
          <div className="acct-row" role="group" aria-label={t('common.language')}>
            <Languages aria-hidden="true" />
            <span>{t('common.language')}</span>
            <span className="mini-seg">
              {LANGUAGES.map((lang) => (
                <button
                  key={lang}
                  type="button"
                  role="menuitemradio"
                  aria-checked={i18n.language === lang}
                  title={t(`shell.languages.${lang}`)}
                  aria-label={t(`shell.languages.${lang}`)}
                  onClick={() => changeLanguage(lang)}
                  lang={lang}
                >
                  {lang.toUpperCase()}
                </button>
              ))}
            </span>
          </div>
          <div className="acct-sep" role="separator" />
          <button
            type="button"
            role="menuitem"
            className="acct-item"
            onClick={() => {
              setOpen(false);
              onSignOut();
            }}
          >
            <LogOut aria-hidden="true" />
            {t('home.logout')}
          </button>
        </div>
      )}
      <button
        ref={buttonRef}
        type="button"
        className="acct-btn"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        aria-label={t('shell.openAccount', { username: session.username })}
        onClick={() => setOpen((v) => !v)}
      >
        <span className="acct-avatar" aria-hidden="true">
          {initial}
        </span>
        <span className="acct-name">
          <b>{session.username}</b>
          <small>{role}</small>
        </span>
        <ChevronsUpDown className="acct-chev" aria-hidden="true" />
      </button>
    </div>
  );
}
