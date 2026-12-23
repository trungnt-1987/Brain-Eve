// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The bottom sheet of the phone layout (v0.1.29): menus, choices and short explanations slide up
// from the bottom edge, where the thumb is. A real dialog: the focus goes in and comes back to the
// button that opened it, Tab stays inside, Esc, the scrim and the grip close it.
import { Check, type LucideIcon } from 'lucide-react';
import { createContext, type ReactNode, useContext, useEffect, useId, useRef } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import './sheet.css';

const FOCUSABLE =
  'button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), summary, [tabindex="0"]';

const Inside = createContext(false);
/** Whether the caller is drawn in a sheet: a text that a page hands to "⋯" stays in place there. */
export const useInSheet = () => useContext(Inside);

/** Sheets that are open now, the last one on top: only that one answers Esc and Tab. */
const open: symbol[] = [];

interface SheetProps {
  /** The name of the dialog; shown as its heading unless ``quiet``. */
  title: string;
  /** Read the title out only (the content has a heading of its own). */
  quiet?: boolean;
  onClose: () => void;
  /** Fill most of the screen even when the content is short (lists that load). */
  tall?: boolean;
  className?: string;
  closeLabel?: string;
  /** Buttons on the right of the title. */
  actions?: ReactNode;
  children: ReactNode;
}

export function Sheet({ title, quiet = false, onClose, tall = false, className, closeLabel, actions, children }: SheetProps) {
  const { t } = useTranslation();
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  useEffect(() => {
    close.current = onClose;
  }, [onClose]);

  useEffect(() => {
    const me = Symbol('sheet');
    open.push(me);
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    // A field that asked for the focus itself (autoFocus) keeps it.
    if (!box.current?.contains(document.activeElement)) box.current?.focus({ preventScroll: true });
    const onKey = (event: KeyboardEvent) => {
      if (open[open.length - 1] !== me || event.defaultPrevented) return;
      if (event.key === 'Escape') {
        event.preventDefault();
        close.current();
      } else if (event.key === 'Tab' && box.current) {
        const items = Array.from(box.current.querySelectorAll<HTMLElement>(FOCUSABLE)).filter(
          (el) => !el.closest('[inert], [hidden]'),
        );
        const first = items[0];
        const last = items[items.length - 1];
        const now = document.activeElement;
        if (!first || !last) {
          event.preventDefault();
          box.current.focus();
        } else if (event.shiftKey && (now === first || now === box.current)) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && now === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener('keydown', onKey);
    const sheet = box.current;
    return () => {
      document.removeEventListener('keydown', onKey);
      open.splice(open.indexOf(me), 1);
      const now = document.activeElement;
      // Whoever took the focus on purpose (a new screen, a dialog) keeps it.
      if (opener?.isConnected && (!now || now === document.body || sheet?.contains(now))) opener.focus({ preventScroll: true });
    };
  }, []);

  return createPortal(
    <div className="sheet-wrap">
      <div className="sheet-scrim" aria-hidden="true" onClick={onClose} />
      <div
        ref={box}
        className={`sheet${tall ? ' tall' : ''}${className ? ` ${className}` : ''}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={id}
        tabIndex={-1}
      >
        <button type="button" className="sheet-grip" aria-label={closeLabel ?? t('phone.close')} onClick={onClose} />
        {quiet && !actions ? (
          <h2 id={id} className="visually-hidden">
            {title}
          </h2>
        ) : (
          <div className="sheet-head">
            <h2 id={id}>{title}</h2>
            {actions}
          </div>
        )}
        <div className="sheet-body">
          <Inside.Provider value={true}>{children}</Inside.Provider>
        </div>
      </div>
    </div>,
    document.body,
  );
}

export interface SheetItem {
  id?: string;
  icon?: LucideIcon;
  /** Anything drawn in place of the icon (an avatar, a colour dot). */
  mark?: ReactNode;
  label: ReactNode;
  sub?: ReactNode;
  /** Go to a screen of Eve. */
  to?: string;
  onSelect?: () => void;
  /** Set for a choice or an on/off row: read out as pressed or not. */
  checked?: boolean;
  /** An action that removes or blocks: red, kept last. */
  danger?: boolean;
  disabled?: boolean;
  /** Keep the sheet open after the press (several on/off rows). */
  stay?: boolean;
}

/** One row, a line between groups ('-'), a small heading, or a quiet note. */
export type SheetEntry = SheetItem | '-' | { heading: string } | { note: ReactNode };

export function SheetRows({ items, onClose }: { items: readonly SheetEntry[]; onClose: () => void }) {
  return (
    <>
      {items.map((item, index) => {
        if (item === '-') return <hr key={index} />;
        if ('heading' in item) {
          return (
            <h3 key={index} className="sheet-sub">
              {item.heading}
            </h3>
          );
        }
        if ('note' in item) {
          return (
            <p key={index} className="sheet-note">
              {item.note}
            </p>
          );
        }
        const Icon = item.icon;
        const className = `sheet-row${item.sub ? ' two' : ''}${item.danger ? ' danger' : ''}${item.checked ? ' on' : ''}`;
        const inner = (
          <>
            {item.mark ?? (Icon && <Icon className="sheet-icon" aria-hidden="true" />)}
            <span className="sheet-row-text">
              <span>{item.label}</span>
              {item.sub && <small>{item.sub}</small>}
            </span>
            {item.checked && <Check className="sheet-tick" aria-hidden="true" />}
          </>
        );
        if (item.to && !item.disabled) {
          return (
            <Link key={item.id ?? index} to={item.to} className={className} onClick={onClose}>
              {inner}
            </Link>
          );
        }
        // Nothing to press: a value that only tells something.
        if (!item.onSelect && !item.to) {
          return (
            <div key={item.id ?? index} className={className}>
              {inner}
            </div>
          );
        }
        return (
          <button
            key={item.id ?? index}
            type="button"
            className={className}
            disabled={item.disabled}
            aria-pressed={item.checked}
            onClick={() => {
              // Closed first, so that a dialog the action opens takes the focus after the sheet let go of it.
              if (!item.stay) onClose();
              item.onSelect?.();
            }}
          >
            {inner}
          </button>
        );
      })}
    </>
  );
}

/** A sheet that is nothing but rows: the "⋯" of a row, "+" of a screen, a choice of one in many. */
export function ActionSheet({ title, items, onClose }: { title: string; items: readonly SheetEntry[]; onClose: () => void }) {
  return (
    <Sheet title={title} onClose={onClose}>
      <SheetRows items={items} onClose={onClose} />
    </Sheet>
  );
}
