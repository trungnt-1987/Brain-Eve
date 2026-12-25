// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// A newer Eve for this computer: one line above the screen and the version row of Cài đặt > Eve
// trên Windows. Nothing is downloaded before the user presses "Tối nay" or "Cập nhật ngay"; the
// line can be hidden and does not come back for that version.
import { X } from 'lucide-react';
import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';

import { useDialogKeys } from '../features/learning/dialog';
import { announceUpdate, getUpdateBrief } from '../features/update/api';
import { Changes } from '../features/update/Changes';
import { formatDateTime } from '../ui/datetime';
import { checkWindowsUpdate, chooseWindowsUpdate, getWindowsUpdate, type WindowsUpdate } from './bridge';
import './desktop.css';
import './i18n';

const EVERY_MS = 10 * 60 * 1000;
const BUSY_MS = 1000;
const HIDDEN_KEY = 'eve.update.hidden';
/** The line and the row in Settings show the same thing at the same time. */
const CHANGED = 'eve-windows-update';

const isBusy = (u: WindowsUpdate | null) => !!u && (u.when === 'now' || u.phase === 'downloading' || u.phase === 'installing');

function useWindowsUpdate() {
  const [state, setState] = useState<WindowsUpdate | null>(null);
  const busy = isBusy(state);
  const tell = useCallback((next: WindowsUpdate) => {
    window.dispatchEvent(new CustomEvent(CHANGED, { detail: next }));
  }, []);
  useEffect(() => {
    let live = true;
    const hear = (event: Event) => setState((event as CustomEvent<WindowsUpdate>).detail);
    const ask = () => {
      if (document.visibilityState !== 'visible') return;
      getWindowsUpdate().then(
        (next) => live && setState(next),
        () => undefined, // Eve is closing for the update, or asked again soon
      );
    };
    ask();
    const timer = window.setInterval(ask, busy ? BUSY_MS : EVERY_MS);
    document.addEventListener('visibilitychange', ask);
    window.addEventListener(CHANGED, hear);
    return () => {
      live = false;
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', ask);
      window.removeEventListener(CHANGED, hear);
    };
  }, [busy]);
  return { state, tell };
}

function hiddenVersion(): string | null {
  try {
    return window.localStorage.getItem(HIDDEN_KEY);
  } catch {
    return null;
  }
}

function useChoice(tell: (next: WindowsUpdate) => void) {
  const [failed, setFailed] = useState(false);
  const [sending, setSending] = useState(false);
  const choose = async (when: WindowsUpdate['when']) => {
    setSending(true);
    setFailed(false);
    try {
      tell(await chooseWindowsUpdate(when));
    } catch {
      setFailed(true);
    }
    setSending(false);
  };
  return { choose, failed, sending };
}

function Progress({ state }: { state: WindowsUpdate }) {
  const { t } = useTranslation();
  const { version, size_mb: size, done_mb: done } = state;
  const installing = state.phase === 'installing';
  const text = installing
    ? t('desktop.update.installing', { version })
    : t(state.waiting ? 'desktop.update.recording' : 'desktop.update.downloading', { version, done, size });
  const share = installing ? 100 : Math.min(100, Math.round((done / Math.max(1, size)) * 100));
  return (
    <>
      <p>{text}</p>
      <span className="dk-meter" role="progressbar" aria-label={text} aria-valuemin={0} aria-valuemax={100} aria-valuenow={share}>
        <i style={{ width: `${share}%` }} />
      </span>
    </>
  );
}

/** "Có gì mới", with the same three choices. */
function News({ state, onChoose, onClose }: { state: WindowsUpdate; onChoose: (when: 'now' | 'tonight') => void; onClose: () => void }) {
  const { t } = useTranslation();
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  const main = useRef<HTMLButtonElement>(null);
  useDialogKeys(box, main, onClose);
  const pick = (when: 'now' | 'tonight') => {
    onClose();
    onChoose(when);
  };
  return createPortal(
    <div className="key-scrim">
      <div className="key-dialog dk-news" role="dialog" aria-modal="true" aria-labelledby={`${id}-t`} ref={box} tabIndex={-1}>
        <div className="key-dialog-head">
          <h2 id={`${id}-t`}>{t('desktop.update.newsTitle', { version: state.version })}</h2>
          <button type="button" className="icon-btn" onClick={onClose} aria-label={t('desktop.update.closeNews')}>
            <X aria-hidden="true" />
          </button>
        </div>
        <div className="key-dialog-body">
          <p className="muted">{t('desktop.update.size', { size: state.size_mb })}</p>
          {state.newer.map((release) => (
            <section key={release.version}>
              {state.newer.length > 1 && <h3>Eve {release.version}</h3>}
              <Changes release={release} />
            </section>
          ))}
          <div className="dk-actions">
            <button type="button" className="secondary" onClick={() => pick('tonight')}>
              {t('desktop.update.tonight')}
            </button>
            <button type="button" ref={main} onClick={() => pick('now')}>
              {t('desktop.update.now')}
            </button>
          </div>
        </div>
      </div>
    </div>,
    document.body,
  );
}

/** The line above every screen, only while there is something to say. */
export function UpdateLine() {
  const { t } = useTranslation();
  const { state, tell } = useWindowsUpdate();
  const { choose, failed, sending } = useChoice(tell);
  const [hidden, setHidden] = useState(hiddenVersion);
  const [news, setNews] = useState(false);
  const [planned, setPlanned] = useState(false); // chosen just now: said once, not at every start
  if (!state?.version) return null;
  const { version } = state;
  const busy = isBusy(state);
  const plan = state.when === 'tonight';
  const problem = state.phase === 'failed' && state.problem;
  // Hidden before it was tried: that it failed is still said once.
  const tried = `${version} failed`;
  if (!busy && (hidden === tried || (hidden === version && !problem) || (plan && !planned))) return null;

  const hide = () => {
    const what = problem ? tried : version;
    try {
      window.localStorage.setItem(HIDDEN_KEY, what);
    } catch {
      // private storage is off: hidden until the next start
    }
    setHidden(what);
  };
  const pick = (when: WindowsUpdate['when']) => {
    setPlanned(when === 'tonight');
    void choose(when);
  };
  const x = (onClick: () => void) => (
    <button type="button" className="icon-btn" onClick={onClick} aria-label={t('desktop.update.hide')} title={t('desktop.update.hide')}>
      <X aria-hidden="true" />
    </button>
  );
  if (busy) {
    return (
      <div className="nudge-band dk-update">
        <Progress state={state} />
      </div>
    );
  }
  if (plan) {
    return (
      <div className="nudge-band dk-update" role="status">
        <p>{t('desktop.update.planned', { version })}</p>
        <div className="nudge-actions">
          <button type="button" className="btn-link" disabled={sending} onClick={() => pick(null)}>
            {t('desktop.update.unplan')}
          </button>
          {x(() => setPlanned(false))}
        </div>
      </div>
    );
  }
  return (
    <div className="nudge-band dk-update" role={problem ? 'alert' : 'status'}>
      <p>
        {problem ? (
          <>
            {t('desktop.update.failed', { version })} {t(`desktop.update.problem.${problem}`)}
          </>
        ) : (
          <>
            <b>{t('desktop.update.ready', { version })}</b> {t('desktop.update.takes')}
          </>
        )}
        {failed && <span className="error"> {t('desktop.error')}</span>}
      </p>
      <div className="nudge-actions">
        <button type="button" className="btn-link" onClick={() => setNews(true)}>
          {t('desktop.update.news')}
        </button>
        <button type="button" className="secondary" disabled={sending} onClick={() => pick('tonight')}>
          {t('desktop.update.tonight')}
        </button>
        <button type="button" disabled={sending} onClick={() => pick('now')}>
          {t(problem && problem !== 'terms' ? 'desktop.update.again' : 'desktop.update.now')}
        </button>
        {x(hide)}
      </div>
      {news && <News state={state} onChoose={pick} onClose={() => setNews(false)} />}
    </div>
  );
}

/** Cài đặt > Eve trên Windows: the version, whether there is a newer one and what happens to it. */
export function UpdateRow({ version: running }: { version: string }) {
  const { t } = useTranslation();
  const { state, tell } = useWindowsUpdate();
  const { choose, failed, sending } = useChoice(tell);
  const [checking, setChecking] = useState(false);
  const [news, setNews] = useState(false);
  const busy = isBusy(state);
  const version = state?.version;

  async function check() {
    setChecking(true);
    try {
      tell(await checkWindowsUpdate());
      announceUpdate(await getUpdateBrief()); // the red dot follows
    } catch {
      if (state) tell({ ...state, check_ok: false });
    }
    setChecking(false);
  }

  function hint(): string {
    if (!state) return t('desktop.set.versionHelp');
    if (version) {
      if (state.when === 'tonight') return t('desktop.update.planned', { version });
      if (state.phase === 'failed' && state.problem) {
        return `${t('desktop.update.failed', { version })} ${t(`desktop.update.problem.${state.problem}`)}`;
      }
      return `${t('desktop.update.ready', { version })} ${t('desktop.update.takes')}`;
    }
    if (state.check_ok === false) return t('desktop.update.noAnswer');
    if (state.checked_at) return t('desktop.update.newest', { time: formatDateTime(state.checked_at) });
    return t('desktop.update.notChecked');
  }

  if (state && busy) {
    return (
      <div className="set-row">
        <div className="dk-meter-row">
          <Progress state={state} />
        </div>
      </div>
    );
  }
  return (
    <div className="set-row">
      <div className="set-label">
        <span className="set-name">{t('desktop.set.version', { version: running })}</span>
        <span className="set-hint" role="status">
          {hint()}
        </span>
        {failed && (
          <span className="error" role="alert">
            {t('desktop.error')}
          </span>
        )}
      </div>
      <div className="set-control">
        {state && version ? (
          <div className="dk-row-actions">
            <button type="button" className="btn-link" onClick={() => setNews(true)}>
              {t('desktop.update.news')}
            </button>
            <button type="button" className="secondary" disabled={sending} onClick={() => void choose(state.when === 'tonight' ? null : 'tonight')}>
              {t(state.when === 'tonight' ? 'desktop.update.unplan' : 'desktop.update.tonight')}
            </button>
            <button type="button" disabled={sending} onClick={() => void choose('now')}>
              {t('desktop.update.now')}
            </button>
          </div>
        ) : (
          <button type="button" className="secondary" disabled={checking || !state} onClick={() => void check()}>
            {t(checking ? 'desktop.update.checking' : 'desktop.update.check')}
          </button>
        )}
      </div>
      {news && state?.version && <News state={state} onChoose={(when) => void choose(when)} onClose={() => setNews(false)} />}
    </div>
  );
}
