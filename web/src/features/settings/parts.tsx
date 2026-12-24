// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Building blocks of the Settings sections (M9.2 rows, shared by every section since PR9).
import { Check, ChevronDown } from 'lucide-react';
import { createContext, type KeyboardEvent, type ReactNode, useContext, useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { usePhoneNote } from '../../shell/phone/PhoneBar';
import { PhoneChoice, PhoneFold, type PhoneOption } from '../../ui/phoneKit';
import { useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';

/** What the row says about itself; on a phone it stands under the choices of the row's sheet. */
const RowHint = createContext<ReactNode>(undefined);

export type Status = { ok: boolean; text: string } | null;

/** "Saved" for a moment after a change, or the error until the next change. ``name``: a row with a text
 * to save, whose status goes with the text when the phone is turned (see ``useKeptNote``). */
export function useRowStatus(name?: string): [Status, (status: Status) => void] {
  const id = useId();
  const [status, setStatus] = useKeptNote<Status>(name ?? `row${id}`, null);
  useEffect(() => {
    if (!status?.ok) return undefined;
    const timer = window.setTimeout(() => setStatus(null), 2000);
    return () => window.clearTimeout(timer);
  }, [status, setStatus]);
  return [status, setStatus];
}

export function Row({
  label,
  hint,
  where,
  status,
  children,
  labelId,
  extra,
  fold,
  unsaved,
  onLeave,
}: {
  label: string;
  hint?: ReactNode;
  where: 'browser' | 'server';
  status: Status;
  children: ReactNode;
  labelId: string;
  extra?: ReactNode;
  /** Phone only: the control is too big for one line, so the row shows this and opens it in a sheet. */
  fold?: ReactNode;
  /** With ``fold``: a text the row holds is not saved yet, and what drops it (see ``PhoneFold``). */
  unsaved?: boolean;
  onLeave?: () => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const about = (
    <>
      {hint}
      {hint && ' '}
      {t(`settings.where.${where}Long`)}
    </>
  );
  usePhoneNote(
    hint ? (
      <>
        <b>{label}:</b> {hint}
      </>
    ) : null,
  );
  if (phone && fold !== undefined) {
    return (
      <PhoneFold title={label} value={fold} unsaved={unsaved} onLeave={onLeave}>
        <span id={labelId} className="visually-hidden">
          {label}
        </span>
        <div className="set-fold">
          {children}
          <span className={status && !status.ok ? 'set-status bad' : 'set-status'} role="status">
            {status?.text ?? ''}
          </span>
          <p className="sheet-note">{about}</p>
        </div>
        {extra}
      </PhoneFold>
    );
  }
  if (phone) {
    return (
      <li className="ph-li plain set-line">
        <div className="ph-main">
          <b id={labelId}>{label}</b>
          <span className={status && !status.ok ? 'set-status bad' : 'set-status'} role="status">
            {status?.text ?? ''}
          </span>
        </div>
        <RowHint.Provider value={about}>{children}</RowHint.Provider>
        {extra}
      </li>
    );
  }
  return (
    <div className="set-row">
      <div className="set-label">
        <span className="set-name">
          <span id={labelId}>{label}</span>
          <span className={`set-where set-where-${where}`}>{t(`settings.where.${where}`)}</span>
        </span>
        {hint && <span className="set-hint">{hint}</span>}
      </div>
      <div className="set-control">
        {children}
        <span className={status && !status.ok ? 'set-status bad' : 'set-status'} role="status">
          {status?.text ?? ''}
        </span>
      </div>
      {extra}
    </div>
  );
}

/** The rows of one group: a box of rows, a list edge to edge on a phone. */
export function Rows({ children }: { children: ReactNode }) {
  const phone = usePhone();
  return phone ? <ul className="ph-list set-list">{children}</ul> : <div className="set-rows">{children}</div>;
}

/** One row of ``Rows`` that is laid out by hand (.set-label, then .set-control). */
export function RowBox({ children }: { children: ReactNode }) {
  const phone = usePhone();
  return phone ? <li className="ph-li plain set-line">{children}</li> : <div className="set-row">{children}</div>;
}

/** Native radios drawn as one joined button bar: arrow keys and screen readers just work. */
export function Segmented<T extends string>({
  name,
  labelId,
  value,
  options,
  onChange,
  disabled = false,
}: {
  name: string;
  labelId: string;
  value: T;
  options: { value: T; label: string; icon?: ReactNode }[];
  onChange: (value: T) => void;
  disabled?: boolean;
}) {
  const phone = usePhone();
  const note = useContext(RowHint);
  if (phone) {
    // On and off is a switch; anything else opens its choices from the bottom edge.
    if (options.length === 2 && options.every((o) => o.value === 'on' || o.value === 'off')) {
      return (
        <label className="switch">
          <input
            type="checkbox"
            role="switch"
            aria-labelledby={labelId}
            checked={value === 'on'}
            disabled={disabled}
            onChange={(event) => onChange((event.target.checked ? 'on' : 'off') as T)}
          />
          <span aria-hidden="true" />
        </label>
      );
    }
    const list: PhoneOption<T>[] = options.map((o) => ({ value: o.value, label: o.label, mark: o.icon }));
    return <PhoneChoice labelId={labelId} value={value} options={list} onChange={onChange} note={note} disabled={disabled} />;
  }
  return (
    <div className={disabled ? 'seg off' : 'seg'} role="radiogroup" aria-labelledby={labelId} aria-disabled={disabled || undefined}>
      {options.map((o) => (
        <label key={o.value} className={o.value === value ? 'seg-item on' : 'seg-item'}>
          <input
            type="radio"
            name={name}
            value={o.value}
            disabled={disabled}
            checked={o.value === value}
            onChange={() => onChange(o.value)}
          />
          {o.icon}
          <span>{o.label}</span>
        </label>
      ))}
    </div>
  );
}

export interface ListOption<T extends string> {
  value: T;
  /** First line, e.g. the date written that way. */
  label: string;
  /** Second, smaller line, e.g. "ngày/tháng/năm". */
  detail: string;
}

/**
 * A drop-down whose choices take two lines each (Trung 30/11: date formats were one long line
 * in a native select, which cannot show two). The select-only combobox of the WAI-ARIA APG:
 * the focus stays on the button, arrows move through the list, Enter or Space picks, Escape,
 * Tab or a click outside closes without a change.
 */
export function ListSelect<T extends string>({
  labelId,
  value,
  options,
  onChange,
}: {
  labelId: string;
  value: T;
  options: ListOption<T>[];
  onChange: (value: T) => void;
}) {
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const current = Math.max(
    0,
    options.findIndex((o) => o.value === value),
  );
  const chosen = options[current];
  const phone = usePhone();
  const note = useContext(RowHint);

  useEffect(() => {
    if (!open) return;
    const onDown = (event: PointerEvent) => {
      if (box.current && !box.current.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('pointerdown', onDown);
    return () => document.removeEventListener('pointerdown', onDown);
  }, [open]);

  useEffect(() => {
    if (open) document.getElementById(`${id}-${active}`)?.scrollIntoView?.({ block: 'nearest' });
  }, [open, active, id]);

  const show = () => {
    setActive(current);
    setOpen(true);
  };
  const pick = (index: number) => {
    setOpen(false);
    const option = options[index];
    if (option && option.value !== value) onChange(option.value);
  };
  const onKey = (event: KeyboardEvent<HTMLButtonElement>) => {
    const last = options.length - 1;
    if (!open) {
      if (['ArrowDown', 'ArrowUp', 'Enter', ' '].includes(event.key)) {
        event.preventDefault();
        show();
      }
      return;
    }
    switch (event.key) {
      case 'ArrowDown':
        event.preventDefault();
        setActive((index) => Math.min(last, index + 1));
        break;
      case 'ArrowUp':
        event.preventDefault();
        setActive((index) => Math.max(0, index - 1));
        break;
      case 'Home':
        event.preventDefault();
        setActive(0);
        break;
      case 'End':
        event.preventDefault();
        setActive(last);
        break;
      case 'Enter':
      case ' ':
        event.preventDefault();
        pick(active);
        break;
      case 'Escape':
        event.preventDefault();
        setOpen(false);
        break;
      case 'Tab':
        setOpen(false);
        break;
    }
  };

  if (phone) {
    return (
      <PhoneChoice
        labelId={labelId}
        value={value}
        options={options.map((o) => ({ value: o.value, label: o.label, sub: o.detail }))}
        onChange={onChange}
        note={note}
      />
    );
  }
  return (
    <div className="ls" ref={box}>
      <button
        type="button"
        role="combobox"
        className="ls-btn"
        aria-labelledby={labelId}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={`${id}-list`}
        aria-activedescendant={open ? `${id}-${active}` : undefined}
        onClick={() => (open ? setOpen(false) : show())}
        onKeyDown={onKey}
        onBlur={() => setOpen(false)}
      >
        <span className="ls-text">
          <span className="ls-label">{chosen?.label}</span> <small>{chosen?.detail}</small>
        </span>
        <ChevronDown className="ls-chev" aria-hidden="true" />
      </button>
      <ul className="ls-list" id={`${id}-list`} role="listbox" aria-labelledby={labelId} hidden={!open}>
        {options.map((o, index) => (
          <li
            key={o.value}
            id={`${id}-${index}`}
            role="option"
            aria-selected={index === current}
            className={index === active ? 'ls-opt active' : 'ls-opt'}
            // Keep the focus on the button so the list does not close on blur first.
            onPointerDown={(event) => event.preventDefault()}
            onPointerMove={() => setActive(index)}
            onClick={() => pick(index)}
          >
            <span className="ls-text">
              <span className="ls-label">{o.label}</span> <small>{o.detail}</small>
            </span>
            {index === current && <Check className="ls-check" aria-hidden="true" />}
          </li>
        ))}
      </ul>
    </div>
  );
}
