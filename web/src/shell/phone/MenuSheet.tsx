// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Thêm" of the phone bottom bar (v0.1.29): every screen that has no place of its own in the bar, four
// in a row, then who is signed in with light/dark, language, lock and Settings. It replaces the drawer
// of M9: the same screens in half the height, next to the thumb.
import { Lock, Moon, Settings, Sun } from 'lucide-react';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, NavLink } from 'react-router';

import type { SessionInfo } from '../../api';
import { LANGUAGES, type Language } from '../../i18n';
import { changeDisplay } from '../../ui/display';
import { Sheet } from '../../ui/Sheet';
import { useIsDark, useTheme } from '../../ui/theme';
import { NAV_GROUPS, type Screen, screenById } from '../nav';
import { shownName, UserAvatar } from '../UserAvatar';

/** Without a heading: the meetings, the notes, the files, what repeats and what waits for a yes. */
const FIRST: readonly Screen[] = [screenById('meetings'), screenById('brain'), screenById('files'), screenById('recurring'), screenById('approvals')];
/** The other groups of the sidebar as they are ("Công việc" is in the bar or in the first rows). */
const GROUPS = NAV_GROUPS.filter((group) => group.id !== 'work');

interface Props {
  session: SessionInfo;
  /** "v0.1.29", under the name. */
  version: string;
  updateDot: boolean;
  /** "Cài Eve lên màn hình chính", while the browser offers it. */
  install: ReactNode;
  onLock: () => void;
  /** ``followed``: a link was pressed, the new screen takes the focus. */
  onClose: (followed: boolean) => void;
}

export function MenuSheet({ session, version, updateDot, install, onLock, onClose }: Props) {
  const { t, i18n } = useTranslation();
  const [, changeTheme] = useTheme();
  const dark = useIsDark();
  const current: Language = (LANGUAGES as readonly string[]).includes(i18n.language) ? (i18n.language as Language) : 'vi';
  const next: Language = LANGUAGES.find((lang) => lang !== current) ?? current;
  const langLabel = t('shell.langSwitch', { current: t(`shell.languages.${current}`), next: t(`shell.languages.${next}`) });

  const grid = (items: readonly Screen[]) => (
    <div className="mn-grid">
      {items.map(({ id, path, icon: Icon }) => (
        <NavLink key={id} to={path} className="mn-item" onClick={() => onClose(true)}>
          <Icon aria-hidden="true" />
          <span>{t(`nav.${id}`)}</span>
        </NavLink>
      ))}
    </div>
  );

  return (
    <Sheet title={t('phone.menu')} quiet className="mn" closeLabel={t('shell.closeMenu')} onClose={() => onClose(false)}>
      <nav aria-label={t('shell.mainNav')}>
        {grid(FIRST)}
        {GROUPS.map((group) => (
          <div key={group.id} role="group" aria-label={t(`nav.group.${group.id}`)}>
            <h3 className="sheet-sub" aria-hidden="true">
              {t(`nav.group.${group.id}`)}
            </h3>
            {grid(group.items)}
          </div>
        ))}
      </nav>
      {install}
      <div className="mn-me">
        <UserAvatar session={session} className="am-avatar" />
        <span className="mn-who">
          <b>{shownName(session)}</b>
          <small className="side-ver">{version}</small>
        </span>
        <button
          type="button"
          className="pb-ib quiet"
          aria-label={t('shell.toggleTheme', { mode: t(`shell.themes.${dark ? 'light' : 'dark'}`) })}
          onClick={() => changeTheme(dark ? 'light' : 'dark')}
        >
          {dark ? <Sun aria-hidden="true" /> : <Moon aria-hidden="true" />}
        </button>
        <button
          type="button"
          className="pb-ib quiet mn-lang"
          onClick={() => void changeDisplay({ language: next }).catch(() => undefined)}
        >
          <span aria-hidden="true">{current.toUpperCase()}</span>
          <span className="visually-hidden">{langLabel}</span>
        </button>
        <button type="button" className="pb-ib quiet" aria-label={t('shell.lock')} onClick={onLock}>
          <Lock aria-hidden="true" />
        </button>
        <Link to="/settings" className="pb-ib quiet" onClick={() => onClose(true)}>
          <Settings aria-hidden="true" />
          <span className="visually-hidden">
            {t('shell.systemSettings')}
            {updateDot && ` (${t('update.dot')})`}
          </span>
          {updateDot && <span className="nav-dot mn-dot" aria-hidden="true" />}
        </Link>
      </div>
    </Sheet>
  );
}
