// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Choose a brain" in the top bar (owner feedback 25/11). Eve keeps one brain today; several
// fully separate brains come after the owner settles how far they are kept apart, so the
// create and upload buttons stay off and say why.
import { Brain, Check, ChevronDown, Plus, Upload } from 'lucide-react';
import { type KeyboardEvent, useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

export function BrainPicker() {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const rootRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const name = t('brain.picker.default');

  useEffect(() => {
    if (!open) return;
    panelRef.current?.querySelector<HTMLElement>('button:not([disabled])')?.focus();
    const onPointer = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('pointerdown', onPointer);
    return () => document.removeEventListener('pointerdown', onPointer);
  }, [open]);

  function onKey(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape') {
      event.preventDefault();
      setOpen(false);
      buttonRef.current?.focus();
    }
  }

  return (
    <div className="brain-pick" ref={rootRef} onKeyDown={onKey}>
      <button
        ref={buttonRef}
        type="button"
        className="brain-btn"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        aria-label={t('brain.picker.current', { name })}
        onClick={() => setOpen((v) => !v)}
      >
        <Brain aria-hidden="true" />
        <span className="brain-name">{name}</span>
        <ChevronDown className="brain-chev" aria-hidden="true" />
      </button>
      {open && (
        <div className="brain-pop" id={panelId} role="dialog" aria-label={t('brain.picker.title')} ref={panelRef}>
          <div className="brain-pop-head">{t('brain.picker.title')}</div>
          <ul className="brain-list">
            <li>
              <button type="button" className="brain-row" aria-current="true" onClick={() => setOpen(false)}>
                <Brain aria-hidden="true" />
                <span className="brain-row-name">
                  <b>{name}</b>
                  <small>{t('brain.picker.inUse')}</small>
                </span>
                <Check className="brain-row-check" aria-hidden="true" />
              </button>
            </li>
          </ul>
          <p className="brain-note">{t('brain.picker.soon')}</p>
          <div className="brain-pop-foot">
            <button type="button" className="btn-soft" disabled>
              <Plus aria-hidden="true" />
              {t('brain.picker.create')}
            </button>
            <button type="button" className="btn-soft" disabled>
              <Upload aria-hidden="true" />
              {t('brain.picker.upload')}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
