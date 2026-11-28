// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Settings frame (M9 PR9, round 12 S1): a column of sections on the left, the chosen one on
// the right, each at its own address (/settings/notify ...) so other screens can link straight
// to it. On a phone, /settings is the list and a section opens on its own with a way back.
// The old Account page is the "Tài khoản và bảo mật" section now (S2); /account sends here.
import { Archive, ArrowUpRight, Bell, ChevronLeft, Cpu, Info, Keyboard, type LucideIcon, Palette, ShieldCheck } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, Navigate, NavLink, useParams } from 'react-router';

import type { SessionInfo } from '../../api';
import { NotifySettings } from '../notify/NotifySettings';
import { AboutSection } from './AboutSection';
import { AccountSection } from './AccountSection';
import { DisplaySection } from './DisplaySection';
import { ShortcutsSection } from './shortcuts';
import './i18n';
import './settings.css';

export type SectionId = 'display' | 'notify' | 'account' | 'shortcuts' | 'about';

export const SECTIONS: readonly { id: SectionId; icon: LucideIcon }[] = [
  { id: 'display', icon: Palette },
  { id: 'notify', icon: Bell },
  { id: 'account', icon: ShieldCheck },
  { id: 'shortcuts', icon: Keyboard },
  { id: 'about', icon: Info },
];

/** Screens of their own that Settings points to (built by other threads). */
const ELSEWHERE: readonly { id: 'engine' | 'backup'; path: string; icon: LucideIcon }[] = [
  { id: 'engine', path: '/engine', icon: Cpu },
  { id: 'backup', path: '/backup', icon: Archive },
];

const WIDE = '(min-width: 760px)';

function useWide(): boolean {
  const query = () => typeof window.matchMedia === 'function' && window.matchMedia(WIDE).matches;
  const [wide, setWide] = useState(query);
  useEffect(() => {
    if (typeof window.matchMedia !== 'function') return;
    const list = window.matchMedia(WIDE);
    const change = () => setWide(list.matches);
    list.addEventListener('change', change);
    return () => list.removeEventListener('change', change);
  }, []);
  return wide;
}

interface Props {
  session: SessionInfo;
  onSignOut: () => void;
  onLock: () => void;
  onSessionChange: (session: SessionInfo) => void;
}

function SectionNav({ current }: { current: SectionId | null }) {
  const { t } = useTranslation();
  return (
    <nav className="set-nav" aria-label={t('settings.sections.label')}>
      <ul>
        {SECTIONS.map(({ id, icon: Icon }) => (
          <li key={id}>
            <NavLink to={`/settings/${id}`} aria-current={current === id ? 'page' : undefined}>
              <Icon aria-hidden="true" />
              <span>{t(`settings.sections.${id}`)}</span>
            </NavLink>
          </li>
        ))}
      </ul>
      <p className="set-nav-head">{t('settings.sections.other')}</p>
      <ul>
        {ELSEWHERE.map(({ id, path, icon: Icon }) => (
          <li key={id}>
            <Link to={path}>
              <Icon aria-hidden="true" />
              <span>{t(`settings.sections.${id}`)}</span>
              <ArrowUpRight className="set-nav-out" aria-hidden="true" />
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}

export function SettingsPage(props: Props) {
  const { t } = useTranslation();
  const wide = useWide();
  const { section } = useParams();
  const known = SECTIONS.find((s) => s.id === section)?.id ?? null;

  if (section !== undefined && known === null) return <Navigate to="/settings" replace />;
  // A computer opens the first section; a phone shows the list first.
  if (known === null && wide) return <Navigate to="/settings/display" replace />;

  return (
    <div className={known ? 'page set-frame open' : 'page set-frame'}>
      <SectionNav current={known} />
      {known && (
        <div className="set-body">
          {!wide && (
            <Link to="/settings" className="set-back">
              <ChevronLeft aria-hidden="true" />
              {t('settings.sections.back')}
            </Link>
          )}
          {known === 'display' && <DisplaySection />}
          {known === 'notify' && <NotifySettings />}
          {known === 'account' && <AccountSection {...props} />}
          {known === 'shortcuts' && <ShortcutsSection />}
          {known === 'about' && <AboutSection />}
        </div>
      )}
    </div>
  );
}
