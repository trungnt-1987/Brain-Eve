// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Building blocks of the Settings sections (M9.2 rows, shared by every section since PR9).
import { Check, ChevronDown } from 'lucide-react';
import { type KeyboardEvent, type ReactNode, useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

export type Status = { ok: boolean; text: string } | null;

/** "Saved" for a moment after a change, or the error until the next change. */
export function useRowStatus(): [Status, (status: Status) => void] {
  const [status, setStatus] = useState<Status>(null);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const show = (next: Status) => {
    window.clearTimeout(timer.current);
    setStatus(next);
    if (next?.ok) timer.current = window.setTimeout(() => setStatus(null), 2000);
  };
  return [status, show];
}

export function Row({
  label,
  hint,
  where,
  status,
  children,
  labelId,
  extra,
}: {
  label: string;
  hint?: ReactNode;
  where: 'browser' | 'server';
  status: Status;
  children: ReactNode;
  labelId: string;
  extra?: ReactNode;
}) {
  const { t } = useTranslation();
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
