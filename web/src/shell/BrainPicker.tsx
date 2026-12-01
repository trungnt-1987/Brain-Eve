// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Chọn bộ não" in the top bar (EVE-092): the Brains in the owner's order, the one open in
// this tab ticked. Choosing another opens it on the same screen with a full page load, so no
// data of the old Brain stays on the page. Upload of a .zip arrives with PR 2b-2.
import { Brain, Check, ChevronDown, Plus, Settings2, Upload } from 'lucide-react';
import { type FormEvent, type KeyboardEvent, useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useLocation } from 'react-router';

import { createBrain, openBrain } from '../brains/api';
import { brainError, LABEL_MAX } from '../brains/errors';
import { useBrains } from '../brains/BrainsContext';
import '../brains/brains.css';
import { HOME_PATH, screenForPath } from './nav';

export function BrainPicker() {
  const { t } = useTranslation();
  const { current, brains, maxBrains } = useBrains();
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const [label, setLabel] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const panelId = useId();
  const rootRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const full = brains.length >= maxBrains;
  // Another Brain opens on the same screen, but not on a record of this one (a project...).
  // Settings and Kết nối keep their section or tab (M9.2 UI review G2/G3): those addresses
  // name no record of this Brain.
  const screen = screenForPath(location.pathname);
  const screenPath =
    screen?.id === 'settings' || screen?.id === 'connections' ? location.pathname : (screen?.path ?? HOME_PATH);

  useEffect(() => {
    if (!open) return;
    panelRef.current?.querySelector<HTMLElement>('button:not([disabled])')?.focus();
    const onPointer = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('pointerdown', onPointer);
    return () => document.removeEventListener('pointerdown', onPointer);
  }, [open]);

  function close() {
    setOpen(false);
    setCreating(false);
    setLabel('');
    setError(null);
  }

  function onKey(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape') {
      event.preventDefault();
      close();
      buttonRef.current?.focus();
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const made = await createBrain(label);
      openBrain(made.id, HOME_PATH);
    } catch (err) {
      setError(brainError(t, err, maxBrains));
      setBusy(false);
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
        aria-label={t('brain.picker.current', { name: current.label })}
        onClick={() => (open ? close() : setOpen(true))}
      >
        <Brain aria-hidden="true" />
        <span className="brain-name">{current.label}</span>
        <ChevronDown className="brain-chev" aria-hidden="true" />
      </button>
      {open && (
        <div className="brain-pop" id={panelId} role="dialog" aria-label={t('brain.picker.title')} ref={panelRef}>
          <div className="brain-pop-head">
            {t('brain.picker.title')}
            <small className="brain-count">{t('brain.picker.count', { count: brains.length, max: maxBrains })}</small>
          </div>
          <ul className="brain-list">
            {brains.map((b) => {
              const here = b.id === current.id;
              const notes = [
                here ? t('brain.picker.inUse') : null,
                b.is_default ? t('brain.picker.isDefault') : null,
                b.paused ? t('brain.picker.paused') : null,
              ].filter(Boolean);
              return (
                <li key={b.id}>
                  <button
                    type="button"
                    className="brain-row"
                    aria-current={here ? 'true' : undefined}
                    onClick={() => (here ? close() : openBrain(b.id, screenPath))}
                  >
                    <Brain aria-hidden="true" />
                    <span className="brain-row-name">
                      <b>{b.label}</b>
                      {notes.length > 0 && <small>{notes.join(' · ')}</small>}
                    </span>
                    {here && <Check className="brain-row-check" aria-hidden="true" />}
                  </button>
                </li>
              );
            })}
          </ul>
          {creating ? (
            <form className="brain-new" onSubmit={submit} noValidate>
              <label>
                {t('brain.picker.name')}
                <input
                  value={label}
                  maxLength={LABEL_MAX}
                  autoComplete="off"
                  onChange={(e) => setLabel(e.target.value)}
                  autoFocus
                />
              </label>
              {error && (
                <p role="alert" className="error">
                  {error}
                </p>
              )}
              <div className="acct-actions">
                <button type="submit" disabled={busy || label.trim() === ''}>
                  {t('brain.picker.createSubmit')}
                </button>
                <button type="button" className="btn-soft" onClick={() => setCreating(false)}>
                  {t('brain.picker.cancel')}
                </button>
              </div>
            </form>
          ) : (
            full && <p className="brain-note">{t('brain.picker.limit', { max: maxBrains })}</p>
          )}
          <div className="brain-pop-foot">
            {!creating && (
              <button type="button" className="btn-soft" disabled={full} onClick={() => setCreating(true)}>
                <Plus aria-hidden="true" />
                {t('brain.picker.create')}
              </button>
            )}
            <Link to="/settings/brains" className="btn-soft" onClick={close}>
              <Settings2 aria-hidden="true" />
              {t('brain.picker.manage')}
            </Link>
            <button type="button" className="btn-soft" disabled title={t('brain.picker.later')}>
              <Upload aria-hidden="true" />
              {t('brain.picker.upload')}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
