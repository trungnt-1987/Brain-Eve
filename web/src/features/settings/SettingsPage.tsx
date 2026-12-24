// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Settings frame (M9 PR9, round 12 S1): a column of sections on the left, the chosen one on
// the right, each at its own address (/settings/notify ...) so other screens can link straight
// to it. On a phone, /settings is the list and a section opens on its own with a way back.
// The old Account page is the "Tài khoản và bảo mật" section now (S2); /account sends here.
// M9.2 UI review (owner, 30/11, G3/G5): the admin screens are sections too, under "Hệ thống":
// Brains, Models, Backup, Tools and Updates open inside this frame (their old addresses send here), and a
// section that is not built yet is greyed with "Sắp có" and one line on what it will do.
// v0.1.16 (owner 18/12): "Giới thiệu" is back as the first section (it was dropped in M12).
// "Tài khoản và bảo mật" is the last row.
import {
  Archive,
  Bell,
  Brain,
  ChartColumn,
  ChevronLeft,
  CircleArrowUp,
  Cpu,
  ImageIcon,
  Globe,
  Info,
  Keyboard,
  type LucideIcon,
  Mic,
  Monitor,
  Palette,
  LogOut,
  ShieldCheck,
  Toolbox,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, Navigate, NavLink, useParams } from 'react-router';

import type { SessionInfo } from '../../api';
import { inDesktop } from '../../desktop/bridge';
import { WindowsSection } from '../../desktop/WindowsSection';
import { BrainsPage } from '../../brains/BrainsPage';
import { BackupPage } from '../backup/BackupPage';
import { ModelsPage } from '../models/ModelsPage';
import { RemoteAccessPage } from '../remote/RemoteAccessPage';
import { ToolsPage } from '../tools/ToolsPage';
import { UpdatePage } from '../update/UpdatePage';
import { UsagePage } from '../usage/UsagePage';
import { PageNote, PhoneHead } from '../../shell/phone/PhoneBar';
import { PhoneTile } from '../../ui/phoneKit';
import { usePhone } from '../../ui/usePhone';
import { NotifySettings } from '../notify/NotifySettings';
import { ImagesSection } from '../images/ImagesSection';
import { VoiceSection } from '../voice/VoiceSection';
import { AboutSection } from './AboutSection';
import { AccountSection } from './AccountSection';
import { DisplaySection } from './DisplaySection';
import { SettingsHead } from './SettingsHead';
import { ShortcutsSection } from './shortcuts';
import './i18n';
import './settings.css';

export type SectionId = 'about' | 'display' | 'notify' | 'voice' | 'images' | 'account' | 'shortcuts' | SystemId;
export type SystemId = 'windows' | 'brains' | 'models' | 'usage' | 'backup' | 'tools' | 'remote' | 'update';

interface Section {
  id: SectionId;
  icon: LucideIcon;
  /** Not built yet: greyed in the list with "Sắp có" (G5). */
  planned?: boolean;
  /** Only the owner sees it (Cập nhật, round 13). */
  ownerOnly?: boolean;
  /** Only in Eve for Windows, or never there (its releases come through Windows). */
  desktop?: 'only' | 'never';
}

export const SECTIONS: readonly Section[] = [
  // "Giới thiệu" is back at the top of the list, above Models AI (v0.1.16, owner 18/12).
  { id: 'about', icon: Info },
  // "Models AI" heads the list (owner, M12 03/12); it is still an admin screen (SystemSection).
  { id: 'models', icon: Cpu },
  { id: 'display', icon: Palette },
  { id: 'notify', icon: Bell },
  // Cài đặt > Giọng nói (v0.0.3 Đợt 5, 5E): microphone and reading aloud.
  { id: 'voice', icon: Mic },
  // Cài đặt > Tạo ảnh (5D): the daily limit and the usual quality of drawn pictures.
  { id: 'images', icon: ImageIcon },
  { id: 'shortcuts', icon: Keyboard },
];

/** "Tài khoản và bảo mật" is the last row of the whole list, below "Hệ thống" (owner, M12 03/12). */
export const LAST: readonly Section[] = [{ id: 'account', icon: ShieldCheck }];

/** The admin screens, under "Hệ thống" (G3). Models is the page of thread M10 (EVE-100). */
export const SYSTEM: readonly Section[] = [
  // Eve trên Windows (ADR 0027): how Eve runs on this computer.
  { id: 'windows', icon: Monitor, desktop: 'only' },
  { id: 'brains', icon: Brain },
  // Mức dùng (v0.1.0, F12): tokens by period, Model, assistant and chat.
  { id: 'usage', icon: ChartColumn },
  { id: 'backup', icon: Archive },
  { id: 'tools', icon: Toolbox },
  // Truy cập từ xa (v0.1.0, as ma_nguon-mau): the Cloudflare Tunnel, turned on here.
  { id: 'remote', icon: Globe, ownerOnly: true },
  // "Cập nhật" comes last, as in the System group before (owner, 28/11; M9 PR11a).
  { id: 'update', icon: CircleArrowUp, ownerOnly: true, desktop: 'never' },
];

const WIDE = '(min-width: 769px)';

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
  /** A newer release is out: a red dot on "Cập nhật" (round 13 U8). */
  updateDot?: boolean;
}

function SectionLink({
  section,
  current,
  dot = false,
}: {
  section: Section;
  current: SectionId | null;
  dot?: boolean;
}) {
  const { t } = useTranslation();
  const { id, icon: Icon, planned } = section;
  const name = t(`settings.sections.${id}`);
  return (
    <li>
      <NavLink
        to={`/settings/${id}`}
        className={planned ? 'set-soon' : undefined}
        aria-current={current === id ? 'page' : undefined}
      >
        <Icon aria-hidden="true" />
        <span className="set-nav-name">
          <span>{name}</span>
          {/* The name on screen, then what the dot says (WCAG 2.5.3). */}
          {dot && (
            <>
              {' '}
              <span className="visually-hidden">({t('update.dot')})</span>
            </>
          )}
          {planned && (
            <>
              {' '}
              <small>{t(`settings.soonLine.${id}`)}</small>
            </>
          )}
        </span>
        {planned && (
          <>
            {' '}
            <span className="nav-soon">{t('shell.soon')}</span>
          </>
        )}
        {dot && <span className="nav-dot" aria-hidden="true" />}
      </NavLink>
    </li>
  );
}

/** Where a newer version is installed: on Windows that is part of "Eve trên Windows". */
const isUpdateHome = (id: SectionId) => id === (inDesktop() ? 'windows' : 'update');

function SectionNav({
  current,
  system,
  updateDot,
  onSignOut,
}: {
  current: SectionId | null;
  system: readonly Section[];
  updateDot: boolean;
  onSignOut: () => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  if (phone) {
    // Phone (v0.1.29): tiles, two in a row, so the whole list fits one screen.
    const tile = (section: Section) => (
      <PhoneTile
        key={section.id}
        icon={section.icon}
        label={t(`settings.phone.${section.id}`, { defaultValue: t(`settings.sections.${section.id}`) })}
        to={`/settings/${section.id}`}
        dot={isUpdateHome(section.id) && updateDot ? t('update.dot') : undefined}
      />
    );
    return (
      <nav className="set-tiles" aria-label={t('settings.sections.label')}>
        <div className="ph-tiles">{SECTIONS.filter((s) => s.id !== 'about').map(tile)}</div>
        <h2 className="ph-h">{t('settings.sections.system')}</h2>
        <div className="ph-tiles">{system.map(tile)}</div>
        <h2 className="ph-h">{t('settings.phone.more')}</h2>
        <div className="ph-tiles">
          {[...LAST, ...SECTIONS.filter((s) => s.id === 'about')].map(tile)}
          {!inDesktop() && <PhoneTile icon={LogOut} label={t('home.logout')} danger onOpen={onSignOut} />}
        </div>
      </nav>
    );
  }
  return (
    <nav className="set-nav" aria-label={t('settings.sections.label')}>
      <ul>
        {SECTIONS.map((section) => (
          <SectionLink key={section.id} section={section} current={current} />
        ))}
      </ul>
      <p className="set-nav-head" id="set-nav-system">
        {t('settings.sections.system')}
      </p>
      <ul aria-labelledby="set-nav-system">
        {system.map((section) => (
          <SectionLink
            key={section.id}
            section={section}
            current={current}
            dot={isUpdateHome(section.id) && updateDot}
          />
        ))}
      </ul>
      <ul className="set-nav-end">
        {LAST.map((section) => (
          <SectionLink key={section.id} section={section} current={current} />
        ))}
        {/* v0.1.13 (owner, 16/12): "Đăng xuất" is the last row of the list, no longer in the sidebar. */}
        {!inDesktop() && (
          <li>
            <button type="button" className="set-signout" onClick={onSignOut}>
              <LogOut aria-hidden="true" />
              <span className="set-nav-name">{t('home.logout')}</span>
            </button>
          </li>
        )}
      </ul>
    </nav>
  );
}

/** An admin screen inside the frame: its name as the section title, then the screen itself. */
function SystemSection({ id }: { id: SystemId }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const planned = [...SECTIONS, ...SYSTEM].find((s) => s.id === id)?.planned === true;
  return (
    <section className="set-section set-embed" aria-labelledby={phone ? undefined : `set-${id}`} aria-label={phone ? t(`settings.sections.${id}`) : undefined}>
      <PageNote text={t(`settings.sectionLead.${id}`)}>
        <div className="set-embed-head">
          <h2 className="page-title" id={`set-${id}`}>
            {t(`settings.sections.${id}`)}
          </h2>
          <p className="muted">{t(`settings.sectionLead.${id}`)}</p>
        </div>
      </PageNote>
      {id === 'brains' && <BrainsPage />}
      {id === 'models' && <ModelsPage />}
      {id === 'usage' && <UsagePage />}
      {id === 'backup' && <BackupPage />}
      {id === 'tools' && <ToolsPage />}
      {id === 'remote' && <RemoteAccessPage />}
      {id === 'update' && <UpdatePage />}
      {planned && (
        <div className="panel set-planned">
          <span className="nav-soon">{t('shell.soon')}</span>
          <p className="muted">{t(`planned.${id}`)}</p>
        </div>
      )}
    </section>
  );
}

export function SettingsPage(props: Props) {
  const { t } = useTranslation();
  const wide = useWide();
  const phone = usePhone();
  const { section } = useParams();
  const owner = props.session.role === 'owner';
  const desktop = inDesktop();
  const system = SYSTEM.filter((s) => (owner || !s.ownerOnly) && (desktop ? s.desktop !== 'never' : s.desktop !== 'only'));
  const known = [...SECTIONS, ...system, ...LAST].find((s) => s.id === section)?.id ?? null;

  // The notice of a new version: on Windows it is installed from another section.
  if (desktop && section === 'update') return <Navigate to="/settings/windows" replace />;
  if (section !== undefined && known === null) return <Navigate to="/settings" replace />;
  // A computer opens the first section; a phone shows the list first.
  if (known === null && wide) return <Navigate to="/settings/display" replace />;

  return (
    <div className={known ? 'page set-frame open' : 'page set-frame'}>
      {!(phone && known) && (
        <SectionNav
          current={known}
          system={system}
          updateDot={props.updateDot ?? false}
          onSignOut={props.onSignOut}
        />
      )}
      {!known && <PhoneHead bell noHelp />}
      {known && (
        <div className="set-body">
          <SettingsHead id={known} />
          {!wide && !phone && (
            <Link to="/settings" className="set-back">
              <ChevronLeft aria-hidden="true" />
              {t('settings.sections.back')}
            </Link>
          )}
          {known === 'about' && <AboutSection />}
          {known === 'display' && <DisplaySection />}
          {known === 'notify' && <NotifySettings />}
          {known === 'voice' && <VoiceSection />}
          {known === 'images' && <ImagesSection />}
          {known === 'account' && (
            <AccountSection
              session={props.session}
              onSignOut={props.onSignOut}
              onSessionChange={props.onSessionChange}
            />
          )}
          {known === 'shortcuts' && <ShortcutsSection />}
          {known === 'windows' && <WindowsSection session={props.session} onSessionChange={props.onSessionChange} />}
          {known !== 'windows' && (known === 'models' || system.some((s) => s.id === known)) && <SystemSection id={known as SystemId} />}
        </div>
      )}
    </div>
  );
}
