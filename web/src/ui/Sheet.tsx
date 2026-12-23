// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The bottom sheet of the phone layout (v0.1.29): menus, choices and short explanations slide up
// from the bottom edge, where the thumb is. A real dialog: the focus goes in and comes back to the
// button that opened it, Tab stays inside, Esc, the scrim and the grip close it.
import { Check, type LucideIcon } from 'lucide-react';
import { createContext, type ReactNode, useContext, useEffect, useId, useRef, useState, useSyncExternalStore } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { confirm } from './confirm';
import './sheet.css';

const FOCUSABLE =
  'button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), summary, [tabindex="0"]';

/** The forms in the sheet that hold text not saved yet. */
const Unsaved = createContext<Set<string> | null>(null);
/** A form says that it holds text not saved yet: closing its sheet by accident (the scrim, the grip, Esc)
 * asks first. Outside a sheet it does nothing. */
export function useUnsaved(dirty: boolean): void {
  const id = useId();
  const forms = useContext(Unsaved);
  useEffect(() => {
    if (!dirty || !forms) return undefined;
    forms.add(id);
    return () => void forms.delete(id);
  }, [dirty, forms, id]);
}

type Field = HTMLInputElement | HTMLTextAreaElement;
/** A field whose text waits for the main button of its form; a search box or a tick is not one. */
function isTyped(el: EventTarget | null): el is Field {
  if (!(el instanceof HTMLTextAreaElement) && !(el instanceof HTMLInputElement)) return false;
  if (el instanceof HTMLInputElement && /^(search|checkbox|radio|file|range|color|hidden)$/.test(el.type)) return false;
  return Boolean(el.form?.querySelector('[type="submit"], button:not([type])'));
}

const Inside = createContext(false);
/** Whether the caller is drawn in a sheet: a text that a page hands to "⋯" stays in place there. */
export const useInSheet = () => useContext(Inside);

/** Sheets that are open now, the last one on top: only that one answers Esc and Tab. */
const open: symbol[] = [];

/** Where each open sheet shows what the screen under it has to say, the last one on top. */
const slots: HTMLElement[] = [];
const watchers = new Set<() => void>();
const tellWatchers = () => watchers.forEach((watcher) => watcher());
const watchSlots = (watcher: () => void) => {
  watchers.add(watcher);
  return () => void watchers.delete(watcher);
};
const topSlot = () => slots[slots.length - 1] ?? null;

/** A message of a screen ("not saved: …"). When a sheet covers the screen at the time it comes, it stands
 * at the top of that sheet, where the person is looking, until the sheet closes; otherwise in its place. */
export function Said({ children }: { children: ReactNode }) {
  const inside = useInSheet();
  const [slot] = useState(topSlot);
  const covered = useSyncExternalStore(watchSlots, () => slot !== null && slots.includes(slot));
  return slot && covered && !inside ? createPortal(children, slot) : children;
}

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
  /** Opened from a bar, not from the screen under it: the browser's Back closes it too. */
  overScreens?: boolean;
  children: ReactNode;
}

export function Sheet({ title, quiet = false, onClose, tall = false, className, closeLabel, actions, overScreens = false, children }: SheetProps) {
  const { t } = useTranslation();
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  const said = useRef<HTMLDivElement>(null);
  const asking = useRef(false);
  const [forms] = useState(() => new Set<string>());
  /** What each field held before the person typed in it: any form in a sheet is covered this way,
   * ``useUnsaved`` is for what is not typed (a choice, a picture, a list). */
  const typed = useRef(new Map<Field, { before: string; touched: boolean; sent?: string }>());
  const remember = (el: EventTarget | null) => {
    if (isTyped(el) && !typed.current.get(el)?.touched) typed.current.set(el, { before: el.value, touched: false });
  };
  const holdsText = () => {
    // Sent with the main button is saved, unless the sheet shows an error.
    const refused = Boolean(box.current?.querySelector('[role="alert"], .error'));
    return [...typed.current].some(
      ([el, { before, touched, sent }]) => touched && el.isConnected && el.value !== before && (refused || el.value !== sent),
    );
  };
  /** Esc, the scrim and the grip: with unsaved text they ask first. */
  async function leave() {
    if (forms.size > 0 || holdsText()) {
      if (asking.current) return;
      asking.current = true;
      const sure = await confirm({ body: t('phone.dropAsk'), confirmLabel: t('phone.drop'), tone: 'danger' });
      asking.current = false;
      if (!sure) return;
    }
    onClose();
  }
  const close = useRef(leave);
  useEffect(() => {
    close.current = leave;
  });

  useEffect(() => {
    const me = Symbol('sheet');
    open.push(me);
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    // A field that asked for the focus itself (autoFocus) keeps it.
    if (!box.current?.contains(document.activeElement)) box.current?.focus({ preventScroll: true });
    else if (isTyped(document.activeElement)) typed.current.set(document.activeElement, { before: document.activeElement.value, touched: false });
    const onKey = (event: KeyboardEvent) => {
      if (open[open.length - 1] !== me || event.defaultPrevented) return;
      if (event.key === 'Escape') {
        event.preventDefault();
        void close.current();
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
    const slot = said.current;
    if (slot) slots.push(slot);
    tellWatchers();
    return () => {
      document.removeEventListener('keydown', onKey);
      open.splice(open.indexOf(me), 1);
      if (slot) slots.splice(slots.indexOf(slot), 1);
      tellWatchers();
      const now = document.activeElement;
      // Whoever took the focus on purpose (a new screen, a dialog) keeps it.
      if (opener?.isConnected && (!now || now === document.body || sheet?.contains(now))) opener.focus({ preventScroll: true });
    };
  }, []);

  const back = useRef(onClose);
  useEffect(() => {
    back.current = onClose;
  }, [onClose]);
  useEffect(() => {
    if (!overScreens) return undefined;
    const onBack = () => back.current();
    window.addEventListener('popstate', onBack);
    return () => window.removeEventListener('popstate', onBack);
  }, [overScreens]);

  return createPortal(
    <div className="sheet-wrap">
      <div className="sheet-scrim" aria-hidden="true" onClick={() => void leave()} />
      <div
        ref={box}
        className={`sheet${tall ? ' tall' : ''}${className ? ` ${className}` : ''}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={id}
        tabIndex={-1}
        onFocusCapture={(e) => remember(e.target)}
        onInputCapture={(e) => {
          const field = typed.current.get(e.target as Field);
          if (field) field.touched = true;
        }}
        onSubmitCapture={() => typed.current.forEach((field, el) => (field.sent = el.value))}
      >
        <button type="button" className="sheet-grip" aria-label={closeLabel ?? t('phone.close')} onClick={() => void leave()} />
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
        <div ref={said} className="sheet-said" />
        <div className="sheet-body">
          <Inside.Provider value={true}>
            <Unsaved.Provider value={forms}>{children}</Unsaved.Provider>
          </Inside.Provider>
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
