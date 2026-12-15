// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// One drop-down for the app (Cổng 3, v0.1.8, item 1.5): a rounded card whose rows can carry an icon,
// with an optional last row such as "+ Dự án mới…". It follows the ARIA combobox pattern with a
// listbox (focus stays on the button, the pointed row is named by aria-activedescendant), opens with
// Enter, Space or the arrow keys, closes with Esc, a click outside or Tab, and works by touch.
// Use it where rows need icons or a "create" row; a plain list of words stays a native <select>.
import { Check, ChevronDown } from 'lucide-react';
import { type KeyboardEvent, type ReactNode, useEffect, useId, useRef, useState } from 'react';

import './dropdown.css';

export interface DropdownOption {
  value: string;
  label: string;
  icon?: ReactNode;
  /** A small heading shown above the first row of each group. */
  group?: string;
}

export interface DropdownAction {
  label: string;
  icon?: ReactNode;
  onSelect: () => void;
}

interface Props {
  value: string;
  options: readonly DropdownOption[];
  onChange: (value: string) => void;
  /** The spoken name of the button. */
  ariaLabel: string;
  disabled?: boolean;
  /** A last row set apart by a line, for "create a new one". */
  action?: DropdownAction;
  className?: string;
}

export function Dropdown({ value, options, onChange, ariaLabel, disabled, action, className }: Props) {
  const base = useId();
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const root = useRef<HTMLDivElement>(null);
  const rows = options.length + (action ? 1 : 0);
  const chosenIndex = Math.max(0, options.findIndex((o) => o.value === value));
  const chosen = options[chosenIndex];
  const rowId = (i: number) => `${base}-${i}`;

  useEffect(() => {
    if (!open) return;
    function away(event: PointerEvent) {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener('pointerdown', away);
    return () => document.removeEventListener('pointerdown', away);
  }, [open]);

  useEffect(() => {
    if (open) document.getElementById(rowId(active))?.scrollIntoView?.({ block: 'nearest' });
    // rowId is derived from base only.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, active]);

  function show() {
    setActive(chosenIndex);
    setOpen(true);
  }

  function pick(index: number) {
    setOpen(false);
    if (index < options.length) {
      const option = options[index];
      if (option && option.value !== value) onChange(option.value);
    } else action?.onSelect();
  }

  function onKeyDown(event: KeyboardEvent<HTMLButtonElement>) {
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
        setActive((a) => (a + 1) % rows);
        break;
      case 'ArrowUp':
        event.preventDefault();
        setActive((a) => (a - 1 + rows) % rows);
        break;
      case 'Home':
        event.preventDefault();
        setActive(0);
        break;
      case 'End':
        event.preventDefault();
        setActive(rows - 1);
        break;
      case 'Enter':
      case ' ':
        event.preventDefault();
        pick(active);
        break;
      case 'Escape':
        event.preventDefault();
        event.stopPropagation();
        setOpen(false);
        break;
      case 'Tab':
        setOpen(false);
        break;
      default:
    }
  }

  return (
    <div className={`dd${className ? ` ${className}` : ''}`} ref={root}>
      <button
        type="button"
        className="dd-face"
        role="combobox"
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={`${base}-list`}
        aria-activedescendant={open ? rowId(active) : undefined}
        disabled={disabled}
        onClick={() => (open ? setOpen(false) : show())}
        onKeyDown={onKeyDown}
        onBlur={() => setOpen(false)}
      >
        {chosen?.icon}
        <span className="dd-text">{chosen?.label ?? ''}</span>
        <ChevronDown className="dd-chev" aria-hidden="true" />
      </button>
      {open && (
        // Pressing a row must not take the focus off the button, or the blur above would close the list first.
        <ul id={`${base}-list`} className="dd-list" role="listbox" aria-label={ariaLabel} onMouseDown={(e) => e.preventDefault()}>
          {options.map((option, i) => (
            <li key={option.value} role="presentation">
              {option.group && option.group !== options[i - 1]?.group && (
                <span className="dd-group" aria-hidden="true">
                  {option.group}
                </span>
              )}
              <span
                id={rowId(i)}
                role="option"
                aria-selected={option.value === value}
                className={`dd-row${i === active ? ' pointed' : ''}${option.value === value ? ' chosen' : ''}`}
                onClick={() => pick(i)}
                onMouseMove={() => setActive(i)}
              >
                {option.icon}
                <span className="dd-text">{option.label}</span>
                {option.value === value && <Check className="dd-tick" aria-hidden="true" />}
              </span>
            </li>
          ))}
          {action && (
            <li role="presentation" className="dd-action-wrap">
              <span
                id={rowId(options.length)}
                role="option"
                aria-selected={false}
                className={`dd-row dd-action${options.length === active ? ' pointed' : ''}`}
                onClick={() => pick(options.length)}
                onMouseMove={() => setActive(options.length)}
              >
                {action.icon}
                <span className="dd-text">{action.label}</span>
              </span>
            </li>
          )}
        </ul>
      )}
    </div>
  );
}
