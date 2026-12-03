// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The foot of the sidebar (M9.2 UI review G1/G4, M12).
// M12 (owner, 02/12): "Ẩn nội dung" is gone; light/dark, language and lock are icon buttons, and
// "Đăng xuất" sits on the version line. M12 (owner, 03/12): "Cài đặt hệ thống" opens Settings
// straight away (no menu), and who is signed in (avatar + name) shares a row with the icon
// buttons, right above the version line. M12 D2-31: the uploaded picture and display name.
import { Lock, LogOut, Moon, Settings, Sun } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import type { SessionInfo } from '../api';
import { LANGUAGES, type Language } from '../i18n';
import { changeDisplay } from '../ui/display';
import { shownName, UserAvatar } from './UserAvatar';

interface Props {
  /** Settings is the screen on show. */
  inSettings: boolean;
  /** A newer release is out (round 13 U8): a red dot on the link; Settings shows it on Cập nhật. */
  updateDot?: boolean;
}

/** Avatar letter and name of the signed-in account: information, not a choice. The role is in
 * the tooltip and in the spoken text. */
export function SignedInAs({ session }: { session: SessionInfo }) {
  const { t } = useTranslation();
  const role = t(session.role === 'owner' ? 'shell.role.owner' : 'shell.role.other');
  const name = shownName(session);
  return (
    <div className="am-me" title={`${name} · ${role}`}>
      <UserAvatar session={session} className="am-avatar" />
      <span className="am-who">
        <span className="am-name">{name}</span>
        <span className="visually-hidden"> · {role}</span>
      </span>
    </div>
  );
}

/** "Cài đặt hệ thống": a plain link to Settings (owner, M12 03/12). While a newer release is out
 * it carries the red dot, as does "Cập nhật" in the Settings sections. */
export function SystemSettingsLink({ inSettings, updateDot = false }: Props) {
  const { t } = useTranslation();
  return (
    <Link
      to="/settings"
      className="am-btn"
      aria-current={inSettings ? 'page' : undefined}
      title={t('shell.systemSettings')}
    >
      <Settings className="am-icon" aria-hidden="true" />
      <span className="am-who">
        <span className="am-name">{t('shell.systemSettings')}</span>
      </span>
      {/* The space sits outside the hidden span so every browser reads "… hệ thống (có bản mới)". */}
      {updateDot && ' '}
      {updateDot && <span className="visually-hidden">({t('update.dot')})</span>}
      {updateDot && <span className="nav-dot am-dot" aria-hidden="true" />}
    </Link>
  );
}

interface FootProps {
  dark: boolean;
  onTheme: () => void;
  onLock: () => void;
}

/** Icon buttons on the right of the avatar row (M12, owner 02/12 and 03/12): lock, language
 * (VI/EN), light/dark. Each has a spoken name and a tooltip, since the icon is all that shows. */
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
