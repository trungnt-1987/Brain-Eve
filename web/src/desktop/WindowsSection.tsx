// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Cài đặt > Eve trên Windows: everything about how Eve runs on this computer, in one place.
import { FileText, FolderOpen, KeyRound } from 'lucide-react';
import { type ReactNode, useCallback, useEffect, useId, useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { SessionInfo } from '../api';
import { Segmented } from '../features/settings/parts';
import { usePhone } from '../ui/usePhone';
import { changeDesktop, type DesktopChange, type DesktopState, getDesktop, isOpenAccount, type Level, showInWindows } from './bridge';
import './desktop.css';
import { SwitchRow } from './FirstRun';
import './i18n';
import { ProtectDialog } from './ProtectDialog';

const REFRESH_MS = 5000;
const LEVELS: readonly Level[] = ['save', 'balanced', 'strong'];

function sizeText(mb: number, language: string): string {
  const big = mb >= 1024;
  const number = new Intl.NumberFormat(language, { maximumFractionDigits: big ? 1 : 0 }).format(big ? mb / 1024 : mb);
  return `${number} ${big ? 'GB' : 'MB'}`;
}

/** One line: what it is, what it means and its control on the right. */
function Line({ label, labelId, hint, children }: { label: ReactNode; labelId?: string; hint?: string; children?: ReactNode }) {
  return (
    <div className="set-row">
      <div className="set-label">
        <span className="set-name" id={labelId}>
          {label}
        </span>
        {hint && <span className="set-hint">{hint}</span>}
      </div>
      {children && <div className="set-control">{children}</div>}
    </div>
  );
}

export function WindowsSection({ session, onSessionChange }: { session: SessionInfo; onSessionChange: (session: SessionInfo) => void }) {
  const { t, i18n } = useTranslation();
  const id = useId();
  const phone = usePhone();
  const [state, setState] = useState<DesktopState | null>(null);
  const [failed, setFailed] = useState<'load' | 'save' | null>(null);
  const [pin, setPin] = useState(false);

  const load = useCallback((background: boolean) => {
    getDesktop(background).then(
      (now) => {
        setState(now);
        setFailed((f) => (f === 'load' ? null : f));
      },
      () => setFailed((f) => f ?? 'load'),
    );
  }, []);
  // The numbers move while the page is looked at.
  useEffect(() => {
    load(false);
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') load(true);
    }, REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [load]);

  async function change(values: DesktopChange) {
    setFailed(null);
    try {
      setState(await changeDesktop(values));
    } catch {
      setFailed('save');
    }
  }

  const head = !phone && (
    <div className="set-embed-head">
      <h2 className="page-title">{t('settings.sections.windows')}</h2>
      <p className="muted">{t('desktop.set.lead')}</p>
    </div>
  );
  if (!state) {
    return (
      <>
        {head}
        {failed ? (
          <p role="alert" className="error">
            {t('desktop.set.loadError')}{' '}
            <button type="button" className="btn-link" onClick={() => load(false)}>
              {t('desktop.set.retry')}
            </button>
          </p>
        ) : (
          <p role="status" className="muted">
            {t('common.loading')}
          </p>
        )}
      </>
    );
  }

  const blocked = state.autostart === 'blocked';
  const share = Math.min(100, Math.round((state.memory_mb / state.limit_mb) * 100));
  const cpu = state.cpu_percent < 1 ? t('desktop.set.cpuLow') : t('desktop.set.cpu', { cpu: Math.round(state.cpu_percent) });
  const using = t('desktop.set.using', { used: state.memory_mb, limit: state.limit_mb / 1024 });
  const show = (what: 'data' | 'log') => void showInWindows(what).catch(() => setFailed('save'));

  return (
    <div className="dk-set">
      {head}
      {failed && (
        <p role="alert" className="error">
          {t(failed === 'load' ? 'desktop.set.loadError' : 'desktop.error')}
        </p>
      )}
      <div className="set-rows">
        <SwitchRow
          label={t('desktop.set.autostart')}
          hint={t(blocked ? 'desktop.set.autostartBlocked' : 'desktop.set.autostartHelp')}
          on={state.autostart === 'on'}
          disabled={blocked || state.autostart === 'unknown'}
          onChange={(on) => void change({ autostart: on })}
        />
        <Line label={t('desktop.set.close')} labelId={`${id}-c`}>
          <Segmented
            name={`${id}-close`}
            labelId={`${id}-c`}
            value={state.close ?? 'tray'}
            options={[
              { value: 'tray', label: t('desktop.set.closeTray') },
              { value: 'quit', label: t('desktop.set.closeQuit') },
            ]}
            onChange={(close) => void change({ close })}
          />
        </Line>
        {session.pin_set ? (
          <SwitchRow label={t('desktop.set.lock')} on={state.lock_with_windows} onChange={(on) => void change({ lock_with_windows: on })} />
        ) : (
          <Line label={t('desktop.set.lock')} hint={t('desktop.set.lockHelp')}>
            {isOpenAccount(session) && (
              <button type="button" className="secondary" onClick={() => setPin(true)}>
                <KeyRound aria-hidden="true" />
                {t('desktop.protect.open')}
              </button>
            )}
          </Line>
        )}
      </div>
      <div className="set-rows">
        <Line label={t('desktop.set.level')} labelId={`${id}-l`} hint={t(`desktop.set.levelHelp.${state.level}`)}>
          <Segmented
            name={`${id}-level`}
            labelId={`${id}-l`}
            value={state.level}
            options={LEVELS.map((value) => ({ value, label: t(`desktop.set.levels.${value}`) }))}
            onChange={(level) => void change({ level })}
          />
        </Line>
        <div className="set-row">
          <div className="dk-meter-row">
            <span>{using}</span>
            <span className="muted">{cpu}</span>
            <span className="dk-meter" role="meter" aria-label={using} aria-valuemin={0} aria-valuemax={state.limit_mb} aria-valuenow={state.memory_mb}>
              <i className={share >= 85 ? 'high' : undefined} style={{ width: `${share}%` }} />
            </span>
          </div>
        </div>
      </div>
      <div className="set-rows">
        <Line label={t('desktop.set.folder')} hint={t('desktop.set.folderSize', { path: state.home, size: sizeText(state.size_mb, i18n.language) })}>
          <button type="button" className="secondary" onClick={() => show('data')}>
            <FolderOpen aria-hidden="true" />
            {t('desktop.set.openFolder')}
          </button>
        </Line>
        <Line label={t('desktop.set.version', { version: state.version })} hint={t('desktop.set.versionHelp')} />
        <Line label={t('desktop.set.log')} hint={t('desktop.set.logHelp')}>
          <button type="button" className="secondary" onClick={() => show('log')}>
            <FileText aria-hidden="true" />
            {t('desktop.set.openLog')}
          </button>
        </Line>
      </div>
      {pin && (
        <ProtectDialog
          username={session.username}
          onClose={() => setPin(false)}
          onDone={(next) => {
            setPin(false);
            onSessionChange(next);
            void change({ lock_with_windows: true }); // what the PIN was set for
          }}
        />
      )}
    </div>
  );
}

/** Cài đặt > Tài khoản, while only Windows' own sign-in guards Eve: password and PIN start here. */
export function OpenAccountCard({ session, onSessionChange }: { session: SessionInfo; onSessionChange: (session: SessionInfo) => void }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <section className="panel acct-sec" aria-labelledby="dk-protect">
      <h3 id="dk-protect">{t('desktop.protect.title')}</h3>
      <p className="acct-state">
        <KeyRound aria-hidden="true" />
        {t('desktop.protect.state')}
      </p>
      <p className="muted">{t('desktop.protect.lead')}</p>
      <div className="acct-actions">
        <button type="button" onClick={() => setOpen(true)}>
          {t('desktop.protect.open')}
        </button>
      </div>
      {open && (
        <ProtectDialog
          username={session.username}
          onClose={() => setOpen(false)}
          onDone={(next) => {
            setOpen(false);
            onSessionChange(next);
          }}
        />
      )}
    </section>
  );
}
