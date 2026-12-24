// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Keyboard shortcuts (round 12 S6): the list in Cài đặt > Phím tắt, and the same list in a
// dialog that "?" opens anywhere while the owner is not typing. The list names only keys the
// screens really handle today; changing keys is not offered in this version.
import { Keyboard, X } from 'lucide-react';
import { useEffect, useId, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { PageNote } from '../../shell/phone/PhoneBar';
import { useDialogKeys } from '../learning/dialog';
import './i18n';

type Group = 'all' | 'chat' | 'brain' | 'editor' | 'tasks';

interface Shortcut {
  id: string;
  /** Each inner list is one key combination; several lists are alternatives. */
  keys: string[][];
}

export const SHORTCUTS: readonly { group: Group; items: readonly Shortcut[] }[] = [
  {
    group: 'all',
    items: [
      { id: 'help', keys: [['?']] },
      { id: 'escape', keys: [['Esc']] },
      { id: 'tab', keys: [['Tab'], ['Shift', 'Tab']] },
    ],
  },
  {
    group: 'chat',
    items: [
      { id: 'newChat', keys: [['Alt', 'N']] },
      { id: 'send', keys: [['Enter']] },
      { id: 'newline', keys: [['Shift', 'Enter']] },
      { id: 'menu', keys: [['↑'], ['↓'], ['Home'], ['End']] },
      { id: 'resize', keys: [['←'], ['→']] },
    ],
  },
  {
    group: 'brain',
    items: [
      { id: 'search', keys: [['/']] },
      { id: 'pick', keys: [['↑'], ['↓'], ['Enter']] },
    ],
  },
  {
    group: 'editor',
    items: [
      { id: 'save', keys: [['Ctrl', 'S']] },
      { id: 'bold', keys: [['Ctrl', 'B']] },
      { id: 'italic', keys: [['Ctrl', 'I']] },
      { id: 'link', keys: [['Ctrl', 'K']] },
      { id: 'tag', keys: [['Enter'], [',']] },
    ],
  },
  {
    group: 'tasks',
    items: [
      { id: 'moveCard', keys: [['Alt', '←'], ['Alt', '→']] },
      { id: 'orderCard', keys: [['Alt', '↑'], ['Alt', '↓']] },
      { id: 'orderStep', keys: [['Alt', '↑'], ['Alt', '↓']] },
    ],
  },
];

function Keys({ keys }: { keys: string[][] }) {
  return (
    <span className="key-alts">
      {keys.map((combo, index) => (
        <span key={combo.join('+')} className="key-combo">
          {index > 0 && <span className="key-or">/</span>}
          {combo.map((key, at) => (
            <span key={key}>
              {at > 0 && <span className="key-plus">+</span>}
              <kbd>{key}</kbd>
            </span>
          ))}
        </span>
      ))}
    </span>
  );
}

/** The list itself, grouped by screen. ``headingLevel`` keeps the outline right in both places. */
export function ShortcutList({ headingLevel = 3 }: { headingLevel?: 3 | 4 }) {
  const { t } = useTranslation();
  const Heading = headingLevel === 3 ? 'h3' : 'h4';
  return (
    <div className="key-groups">
      {SHORTCUTS.map(({ group, items }) => (
        <section key={group} className="key-group" aria-label={t(`settings.keys.groups.${group}`)}>
          <Heading className="set-group">{t(`settings.keys.groups.${group}`)}</Heading>
          <dl className="key-list">
            {items.map((item) => (
              <div key={item.id} className="key-row">
                <dt>{t(`settings.keys.items.${item.id}`)}</dt>
                <dd>
                  <Keys keys={item.keys} />
                </dd>
              </div>
            ))}
          </dl>
        </section>
      ))}
    </div>
  );
}

export function ShortcutsSection() {
  const { t } = useTranslation();
  return (
    <section className="panel set-section" aria-labelledby="set-keys">
      <h2 className="page-title" id="set-keys">
        {t('settings.keys.title')}
      </h2>
      <PageNote text={t('settings.keys.lead')}>
        <p className="muted">{t('settings.keys.lead')}</p>
      </PageNote>
      <ShortcutList />
      <PageNote text={t('settings.keys.mac')}>
        <p className="muted set-note">{t('settings.keys.mac')}</p>
      </PageNote>
    </section>
  );
}

/** Where a "?" press is typing, not a shortcut. */
function typing(target: EventTarget | null): boolean {
  const element = target instanceof HTMLElement ? target : null;
  return Boolean(element?.closest('input, textarea, select, [contenteditable="true"], [contenteditable=""]'));
}

/** "?" anywhere opens the shortcut list, unless the owner is typing or a dialog is open. */
export function ShortcutsHotkey() {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== '?' || event.ctrlKey || event.metaKey || event.altKey || event.repeat) return;
      if (typing(event.target) || document.querySelector('[aria-modal="true"]')) return;
      event.preventDefault();
      setOpen(true);
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, []);
  return open ? <ShortcutsDialog onClose={() => setOpen(false)} /> : null;
}

function ShortcutsDialog({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  const titleId = useId();
  const box = useRef<HTMLDivElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  useDialogKeys(box, closeButton, onClose);
  return createPortal(
    <div className="key-scrim">
      <div className="key-dialog" role="dialog" aria-modal="true" aria-labelledby={titleId} ref={box} tabIndex={-1}>
        <div className="key-dialog-head">
          <h2 id={titleId}>
            <Keyboard aria-hidden="true" />
            {t('settings.keys.dialogTitle')}
          </h2>
          <button type="button" className="icon-btn" ref={closeButton} onClick={onClose} aria-label={t('settings.keys.close')}>
            <X aria-hidden="true" />
          </button>
        </div>
        <div className="key-dialog-body">
          <ShortcutList headingLevel={3} />
        </div>
        <div className="key-dialog-foot">
          <span className="muted">{t('settings.keys.mac')}</span>
          <Link to="/settings/shortcuts" onClick={onClose}>
            {t('settings.keys.openAll')}
          </Link>
        </div>
      </div>
    </div>,
    document.body,
  );
}
