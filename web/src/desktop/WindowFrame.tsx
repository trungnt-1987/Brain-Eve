// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The parts of a Windows window that Eve draws itself: the strip that moves it, the three
// buttons at the top right and the one question about closing. Above every screen, the lock
// screen included; nothing at all in a browser.
import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';

import type { SessionInfo } from '../api';
import { useDialogKeys } from '../features/learning/dialog';
import { changeDesktop, isOpenAccount, onDesktop, openScreen, press, say } from './bridge';
import './desktop.css';
import './i18n';
import { ProtectDialog } from './ProtectDialog';

const fillsScreen = () => window.outerWidth >= window.screen.availWidth && window.outerHeight >= window.screen.availHeight;

function Buttons() {
  const { t } = useTranslation();
  const [full, setFull] = useState(fillsScreen);
  useEffect(() => {
    const look = () => setFull(fillsScreen());
    window.addEventListener('resize', look);
    return () => window.removeEventListener('resize', look);
  }, []);
  const maximize = t(full ? 'desktop.restore' : 'desktop.maximize');
  // As in Windows' own title bars the buttons are for the mouse: the keyboard has Alt+Space and
  // Alt+F4, and Tab starts with Eve's screen.
  return (
    <div className="dk-buttons">
      <button type="button" tabIndex={-1} aria-label={t('desktop.minimize')} title={t('desktop.minimize')} onClick={() => press('minimize')}>
        <svg viewBox="0 0 11 11" aria-hidden="true">
          <path d="M0 5.5h11" />
        </svg>
      </button>
      <button type="button" tabIndex={-1} aria-label={maximize} title={maximize} onClick={() => press('maximize')}>
        <svg viewBox="0 0 11 11" aria-hidden="true">
          {full ? (
            <path d="M2.5 2.5v-1a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v6a1 1 0 0 1-1 1h-1M1.5 2.5h6a1 1 0 0 1 1 1v6a1 1 0 0 1-1 1h-6a1 1 0 0 1-1-1v-6a1 1 0 0 1 1-1Z" />
          ) : (
            <rect x=".5" y=".5" width="10" height="10" rx="1.5" />
          )}
        </svg>
      </button>
      <button type="button" tabIndex={-1} className="x" aria-label={t('desktop.close')} title={t('desktop.close')} onClick={() => press('close')}>
        <svg viewBox="0 0 11 11" aria-hidden="true">
          <path d="m.5.5 10 10m0-10-10 10" />
        </svg>
      </button>
    </div>
  );
}

/** "Eve vẫn chạy sau khi đóng cửa sổ?": asked once, at the first press of the X. */
function CloseQuestion({ onDone }: { onDone: () => void }) {
  const { t } = useTranslation();
  const box = useRef<HTMLDivElement>(null);
  const main = useRef<HTMLButtonElement>(null);
  const [busy, setBusy] = useState(false);
  const stay = () => {
    press('stay');
    onDone();
  };
  useDialogKeys(box, main, stay, true);

  async function choose(close: 'tray' | 'quit') {
    setBusy(true);
    try {
      await changeDesktop({ close });
    } catch {
      // not saved (Eve is locked or just ended): asked again next time
    }
    onDone();
    press(close);
  }

  return createPortal(
    <div className="key-scrim">
      <div className="dk-card" role="alertdialog" aria-modal="true" aria-labelledby="dk-ask-t" aria-describedby="dk-ask-b" ref={box} tabIndex={-1}>
        <h2 id="dk-ask-t">{t('desktop.ask.title')}</h2>
        <p id="dk-ask-b">{t('desktop.ask.body')}</p>
        <div className="dk-actions">
          <button type="button" className="secondary" disabled={busy} onClick={() => void choose('quit')}>
            {t('desktop.ask.quit')}
          </button>
          <button type="button" ref={main} disabled={busy} onClick={() => void choose('tray')}>
            {t('desktop.ask.tray')}
          </button>
        </div>
        <p className="muted dk-note">{t('desktop.ask.note')}</p>
      </div>
    </div>,
    document.body,
  );
}

interface Props {
  session: SessionInfo | null;
  onLocked: () => void;
  onSessionChange: (session: SessionInfo) => void;
}

export function WindowFrame({ session, onLocked, onSessionChange }: Props) {
  const { i18n } = useTranslation();
  const [asking, setAsking] = useState(false);
  const [pin, setPin] = useState(false);
  const usable = session !== null && !session.locked;
  const now = useRef({ session, onLocked });
  useEffect(() => {
    now.current = { session, onLocked };
  });

  useEffect(() => {
    document.documentElement.classList.add('desktop-ui');
    const stop = onDesktop((news) => {
      const open = now.current.session;
      if (news.kind === 'locked') now.current.onLocked();
      else if (news.kind === 'close') setAsking(true);
      else if (news.kind === 'settings') openScreen('/settings/windows');
      else if (news.kind === 'open' && news.url) openScreen(news.url);
      else if (news.kind === 'pin' && open) {
        // A password is there but no PIN: the account screen sets one, with that password.
        if (isOpenAccount(open)) setPin(true);
        else openScreen('/settings/account');
      }
    });
    // Eve's own menus only: "Reload" or "Save as" make no sense in a program.
    const menu = (event: MouseEvent) => {
      const at = event.target as HTMLElement;
      const text = at.closest('input, textarea, [contenteditable="true"], a[href], img');
      if (!text && !window.getSelection()?.toString()) event.preventDefault();
    };
    document.addEventListener('contextmenu', menu);
    say('ready');
    return () => {
      stop();
      document.removeEventListener('contextmenu', menu);
      document.documentElement.classList.remove('desktop-ui');
    };
  }, []);

  // Files open in windows of their own: the lock covers those too.
  const locked = session?.locked === true;
  useEffect(() => {
    if (locked) say('locked');
  }, [locked]);

  // The tray menu and the notices speak the language of Eve.
  const language = i18n.resolvedLanguage ?? i18n.language;
  useEffect(() => {
    say(language.startsWith('en') ? 'language-en' : 'language-vi');
  }, [language]);

  return (
    <>
      <div className="dk-strip" aria-hidden="true" />
      {createPortal(<Buttons />, document.body)}
      {asking && <CloseQuestion onDone={() => setAsking(false)} />}
      {pin && usable && session && (
        <ProtectDialog
          username={session.username}
          onClose={() => setPin(false)}
          onDone={(next) => {
            setPin(false);
            onSessionChange(next);
          }}
        />
      )}
    </>
  );
}
