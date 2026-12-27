// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Bands at the top of every screen, the sign-in page included: "Mất kết nối" while the server
// does not answer (round 12 P2) and "Eve có bản cập nhật mới · Tải lại" after the server was updated
// (P3), that the Brain of this page is gone (QA1-14) and that a language could not be loaded
// (RQA1-02). The install button and the iPhone hint (P1) live in the signed-in frame.
import { Brain, Download, RefreshCw, Share, WifiOff, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { onBrainGone } from '../api';
import { LANGUAGE_NOT_LOADED } from '../i18n';
import { checkNow, useReachable } from './connection';
import { installNow, useInstallState } from './install';
import { useNotLoaded } from './notLoaded';
import { useNewVersion } from './version';
import './i18n';
import './pwa.css';

/** The words of the language just chosen did not come (RQA1-02). */
function LanguageNotLoaded({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  const why = useNotLoaded();
  if (why === 'asking') return null;
  return (
    <div className="pwa-band update" role="alert">
      <RefreshCw aria-hidden="true" />
      <span>{t(why === 'updated' ? 'common.screenError.updated' : 'pwa.language')}</span>
      <button type="button" className="pwa-btn" onClick={() => window.location.reload()}>
        {t('pwa.reload')}
      </button>
      {why === 'offline' && (
        <button type="button" className="pwa-x" aria-label={t('pwa.later')} title={t('pwa.later')} onClick={onClose}>
          <X aria-hidden="true" />
        </button>
      )}
    </div>
  );
}

export function PwaBands() {
  const { t } = useTranslation();
  const reachable = useReachable();
  const newer = useNewVersion();
  const [later, setLater] = useState(false);
  const [checking, setChecking] = useState(false);
  const [brainGone, setBrainGone] = useState(false);
  const [noLanguage, setNoLanguage] = useState(false);
  useEffect(() => {
    const say = () => setNoLanguage(true);
    window.addEventListener(LANGUAGE_NOT_LOADED, say);
    return () => window.removeEventListener(LANGUAGE_NOT_LOADED, say);
  }, []);
  useEffect(() => onBrainGone(() => setBrainGone(true)), []);

  async function retry() {
    setChecking(true);
    try {
      await checkNow();
    } finally {
      setChecking(false);
    }
  }

  return (
    <div className="pwa-bands">
      {!reachable && (
        <div className="pwa-band offline" role="status">
          <WifiOff aria-hidden="true" />
          <span>{t('pwa.offline')}</span>
          <button type="button" className="pwa-btn" onClick={() => void retry()} disabled={checking}>
            {t('pwa.retry')}
          </button>
        </div>
      )}
      {brainGone && (
        <div className="pwa-band offline" role="alert">
          <Brain aria-hidden="true" />
          <span>{t('brains.gone.text')}</span>
          <button type="button" className="pwa-btn" onClick={() => window.location.assign('/')}>
            {t('brains.gone.open')}
          </button>
        </div>
      )}
      {noLanguage && <LanguageNotLoaded onClose={() => setNoLanguage(false)} />}
      {newer && !later && !noLanguage && (
        <div className="pwa-band update" role="status">
          <RefreshCw aria-hidden="true" />
          <span>{t('pwa.update')}</span>
          <button type="button" className="pwa-btn" onClick={() => window.location.reload()}>
            {t('pwa.reload')}
          </button>
          <button type="button" className="pwa-x" aria-label={t('pwa.later')} title={t('pwa.later')} onClick={() => setLater(true)}>
            <X aria-hidden="true" />
          </button>
        </div>
      )}
    </div>
  );
}

/** "Cài Eve lên máy" at the foot of the sidebar: only when the browser can install Eve now,
 * or on an iPhone/iPad where it opens the steps. */
export function InstallButton({ onIos, compact }: { onIos: () => void; compact: boolean }) {
  const { t } = useTranslation();
  const state = useInstallState();
  if (state !== 'ready' && state !== 'ios') return null;
  return (
    <button
      type="button"
      className="pwa-install"
      title={compact ? t('pwa.install') : t('pwa.installHelp')}
      aria-label={compact ? t('pwa.install') : undefined}
      onClick={() => (state === 'ios' ? onIos() : void installNow())}
    >
      <Download aria-hidden="true" />
      <span className="nav-label">{t('pwa.install')}</span>
    </button>
  );
}

const HINT_KEY = 'eve.pwa.iosHint';
export const HINT_EVERY_MS = 7 * 24 * 3_600_000;

function hintDue(now: number): boolean {
  try {
    const saved = window.localStorage.getItem(HINT_KEY);
    if (saved === 'never') return false;
    return !saved || now >= Number(saved);
  } catch {
    return false; // no storage: do not nag on every visit
  }
}

function remember(value: string): void {
  try {
    window.localStorage.setItem(HINT_KEY, value);
  } catch {
    // ignore: the hint just may come back
  }
}

/** iPhone and iPad: how to add Eve to the home screen, at most once a week (round 12 P1), or
 * when the owner presses "Cài Eve lên máy". */
export function IosInstallHint({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t } = useTranslation();
  const state = useInstallState();
  const [due] = useState(() => hintDue(Date.now()));
  const shown = state === 'ios' && (open || due);
  const title = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    if (!shown) return;
    // Counted as soon as it shows: a reload in the same week does not bring it back.
    remember(String(Date.now() + HINT_EVERY_MS));
    if (open) title.current?.focus();
  }, [shown, open]);

  const [closed, setClosed] = useState(false);
  if (!shown || (closed && !open)) return null;

  function close(never: boolean) {
    if (never) remember('never');
    setClosed(true);
    onClose();
  }

  return (
    <section className="pwa-ios" aria-labelledby="pwa-ios-t">
      <Share aria-hidden="true" className="pwa-ios-icon" />
      <div>
        <h2 id="pwa-ios-t" tabIndex={-1} ref={title}>
          {t('pwa.ios.title')}
        </h2>
        <p>{t('pwa.ios.steps')}</p>
        <p className="muted">{t('pwa.ios.why')}</p>
        <div className="pwa-ios-actions">
          <button type="button" className="secondary" onClick={() => close(false)}>
            {t('pwa.ios.later')}
          </button>
          <button type="button" className="secondary" onClick={() => close(true)}>
            {t('pwa.ios.never')}
          </button>
        </div>
      </div>
    </section>
  );
}
