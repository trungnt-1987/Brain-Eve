// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The bottom sheet of the phone layout (v0.1.29): menus, choices and short explanations slide up
// from the bottom edge, where the thumb is. A real dialog: the focus goes in and comes back to the
// button that opened it, Tab stays inside, Esc, the scrim and the grip close it.
import { Check, type LucideIcon } from 'lucide-react';
import {
  createContext,
  isValidElement,
  type ReactNode,
  type RefObject,
  useCallback,
  useContext,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
} from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { sentNow, wasSaved } from '../sending';
import { confirm } from './confirm';
import { addLayer, hasSlot, isOnTop, topSlot, watchLayers } from './layers';
import './sheet.css';
import { typedBefore } from './useKept';
import { comesBack, isTurning, justTurned, usePhone } from './usePhone';

const FOCUSABLE =
  'button:not(:disabled), a[href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), summary, [tabindex="0"]';

/** How far the grip is pulled down to close the sheet. */
const PULL_PX = 56;

const ERRORS = '[role="alert"], .error, .set-status.bad, .imp-note-bad, .lrn-note-bad, .sk-note-bad';

/** The forms in the sheet that hold text not saved yet. */
const Unsaved = createContext<Set<string> | null>(null);
/** A form drawn IN a sheet says that it holds text not saved yet: closing the sheet by accident (the scrim,
 * the grip, Esc, Back) asks first. Outside a sheet it does nothing: a form that draws its sheet itself
 * hands ``unsaved`` to it. */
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

/** A field that saves itself when it is left does so before its form closes, also by Esc or Back. */
function leaveField(box: HTMLElement | null): void {
  const now = document.activeElement;
  if (now instanceof HTMLElement && (!box || box.contains(now))) now.blur();
}

/** Sheets whose text was not saved when the phone was turned, by title: what each field held before the
 * person typed in it. The fields are new after it, so they are known by their name. */
const turnedDirty = new Map<string, Map<string, string>>();

function typedFields(box: HTMLElement | null): Map<string, Field> {
  const fields = new Map<string, Field>();
  box?.querySelectorAll('input, textarea').forEach((el) => {
    if (!isTyped(el)) return;
    const name = el.getAttribute('aria-label') ?? el.labels?.[0]?.textContent ?? el.placeholder;
    let key = name;
    for (let n = 2; fields.has(key); n += 1) key = `${name} ${n}`;
    fields.set(key, el);
  });
  return fields;
}

/** An error below the edge of a long form is brought into view: the person pressed a button and waits. */
export function useErrorsInView(box: RefObject<HTMLElement | null>, on = true): void {
  useEffect(() => {
    if (!on || !box.current) return undefined;
    const errors = new Set<Element>();
    const look = () => {
      const now = box.current?.querySelectorAll(ERRORS) ?? [];
      const fresh = [...now].find((el) => !errors.has(el));
      errors.clear();
      now.forEach((el) => errors.add(el));
      return fresh;
    };
    look();
    const watch = new MutationObserver(() => look()?.scrollIntoView?.({ block: 'center' }));
    watch.observe(box.current, { childList: true, subtree: true });
    return () => watch.disconnect();
  }, [box, on]);
}

/** The question before text that is not saved is dropped. */
export function useAsk(): () => Promise<boolean> {
  const { t } = useTranslation();
  const asking = useRef(false);
  return async () => {
    if (asking.current) return false;
    asking.current = true;
    const sure = await confirm({ body: t('phone.dropAsk'), confirmLabel: t('phone.drop'), tone: 'danger' });
    asking.current = false;
    return sure;
  };
}

/** For a form in a box of its own (not a sheet): on a phone, closing it by accident asks first too.
 * Elsewhere it is ``onClose`` as it is. */
export function useLeave(dirty: boolean, onClose: () => void): () => void {
  const phone = usePhone();
  const ask = useAsk();
  const leave = async () => {
    if (!phone || !dirty || (await ask())) onClose();
  };
  return () => void leave();
}

/** A box of its own over the screen (not a sheet): on a phone, Back closes the box and the screen under it
 * stays. ``last``: a question, nothing comes over it. Tells whether the box is the one on top now. */
export function useLayer(onClose: () => void, last = false): () => boolean {
  const phone = usePhone();
  const id = useId();
  const over = useContext(Inside);
  const close = useRef(onClose);
  useEffect(() => {
    close.current = onClose;
  });
  useEffect(
    () => {
      if (!phone) return undefined;
      const back = () => {
        leaveField(null);
        close.current();
      };
      return addLayer({ id, over, last, close: back });
    },
    [phone, id, over, last],
  );
  return useCallback(() => !phone || isOnTop(id), [phone, id]);
}

/** The sheets the caller is drawn in, outermost first. */
const Inside = createContext<readonly string[]>([]);
/** Whether the caller is drawn in a sheet: a text that a page hands to "⋯" stays in place there. */
export const useInSheet = () => useContext(Inside).length > 0;

/** What a message says, to tell a new one from the one that is there already. */
function words(node: unknown): string {
  if (typeof node === 'string' || typeof node === 'number') return String(node);
  if (Array.isArray(node)) return node.map(words).join('|');
  if (isValidElement(node)) return Object.values(node.props as object).map(words).join('|');
  if (node && typeof node === 'object') return Object.values(node).filter((v) => typeof v !== 'object').join('|');
  return '';
}

/** A message of a screen ("not saved: …"). When a sheet covers the screen at the time it comes, it stands
 * at the top of that sheet, where the person is looking, until the sheet closes; otherwise in its place. */
export function Said({ children }: { children: ReactNode }) {
  const inside = useInSheet();
  const [late] = useState(comesBack);
  const text = words(children);
  const [place, setPlace] = useState(() => ({ text, slot: topSlot() }));
  if (place.text !== text) setPlace({ text, slot: topSlot() });
  // The phone was turned back: the sheet that covered the screen is drawn after it.
  const cover = useSyncExternalStore(watchLayers, topSlot);
  if (!place.slot && cover && late && comesBack()) setPlace({ text, slot: cover });
  const { slot } = place;
  const covered = useSyncExternalStore(watchLayers, () => slot !== null && hasSlot(slot));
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
  /** Whether the form that draws this sheet holds text not saved yet (see ``useUnsaved``). */
  unsaved?: boolean;
  children: ReactNode;
}

export function Sheet({ title, quiet = false, onClose, tall = false, className, closeLabel, actions, unsaved, children }: SheetProps) {
  const { t } = useTranslation();
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  const said = useRef<HTMLDivElement>(null);
  const over = useContext(Inside);
  const inner = useMemo(() => [...over, id], [over, id]);
  const ask = useAsk();
  const [forms] = useState(() => new Set<string>());
  /** What each field held before the person typed in it: any form in a sheet is covered this way,
   * ``useUnsaved`` is for what is not typed (a choice, a picture, a list). */
  const typed = useRef(new Map<Field, { before: string; touched: boolean; sent?: { text: string; at: number } }>());
  const remember = (el: EventTarget | null) => {
    if (!isTyped(el) || typed.current.get(el)?.touched) return;
    const old = typedBefore(el.value);
    typed.current.set(el, old ? { ...old, touched: true } : { before: el.value, touched: false });
  };
  /** Not saved when the phone was turned, and the field is not drawn again yet. */
  const [turned] = useState(() => new Map(justTurned() ? turnedDirty.get(title) : undefined));
  const holdsText = () => {
    // The form knows best.
    if (unsaved !== undefined) return unsaved || forms.size > 0;
    if (turned.size > 0) {
      typedFields(box.current).forEach((el, key) => {
        const before = turned.get(key);
        if (before === undefined) return;
        typed.current.set(el, { ...typed.current.get(el), before, touched: true });
        turned.delete(key);
      });
    }
    // Typed while the phone was on its side.
    typedFields(box.current).forEach(remember);
    // Sent with the main button is saved, unless the server refused it or the sheet shows an error.
    const refused = Boolean(box.current?.querySelector(ERRORS));
    if (forms.size > 0 || turned.size > 0) return true;
    return [...typed.current].some(
      ([el, { before, touched, sent }]) => touched && el.isConnected && el.value !== before && (refused || el.value !== sent?.text || !wasSaved(sent.at)),
    );
  };
  /** Esc, the scrim, the grip and Back: with unsaved text they ask first. */
  async function leave() {
    if (holdsText()) {
      if (!(await ask())) return;
    } else leaveField(box.current);
    onClose();
  }
  const holds = useRef(holdsText);
  useLayoutEffect(() => {
    holds.current = holdsText;
  });
  useLayoutEffect(() => {
    const sheet = box.current;
    const fields = typed.current;
    return () => {
      // Before the fields go: turned to the other layout, or closed for good.
      turnedDirty.delete(title);
      if (!isTurning() || !holds.current()) return;
      const first = new Map(turned);
      typedFields(sheet).forEach((el, key) => {
        const field = fields.get(el);
        if (field?.touched) first.set(key, field.before);
      });
      turnedDirty.set(title, first);
    };
  }, [title, turned]);
  const close = useRef(leave);
  useEffect(() => {
    close.current = leave;
  });
  /** A finger pulls the grip: the sheet follows it, and closes when it was pulled far enough. */
  const pull = useRef<{ from: number; moved: boolean } | null>(null);
  function letGo() {
    box.current?.style.removeProperty('translate');
    const ended = pull.current;
    window.setTimeout(() => {
      if (pull.current === ended) pull.current = null;
    });
  }

  useEffect(() => {
    const remove = addLayer({ id, over, close: () => void close.current(), slot: said.current });
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    // A field that asked for the focus itself (autoFocus) keeps it.
    if (!box.current?.contains(document.activeElement)) box.current?.focus({ preventScroll: true });
    else remember(document.activeElement);
    const onKey = (event: KeyboardEvent) => {
      if (!isOnTop(id) || event.defaultPrevented) return;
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
    return () => {
      document.removeEventListener('keydown', onKey);
      remove();
      const now = document.activeElement;
      // Whoever took the focus on purpose (a new screen, a dialog) keeps it.
      if (opener?.isConnected && (!now || now === document.body || sheet?.contains(now))) opener.focus({ preventScroll: true });
    };
  }, [id, over]);

  useErrorsInView(box);

  return createPortal(
    // A sheet stands over the one it was opened from, also when both are drawn at once.
    <div className="sheet-wrap" style={over.length > 0 ? { zIndex: `calc(var(--z-sheet) + ${over.length})` } : undefined}>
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
        onSubmitCapture={(e) => {
          holdsText();
          // Only the form that was sent: another one in the same sheet still waits.
          typed.current.forEach((field, el) => {
            if (el.form === e.target) field.sent = { text: el.value, at: sentNow() };
          });
          turned.clear();
        }}
      >
        <button
          type="button"
          className="sheet-grip"
          aria-label={closeLabel ?? t('phone.close')}
          onPointerDown={(e) => {
            pull.current = { from: e.clientY, moved: false };
            e.currentTarget.setPointerCapture?.(e.pointerId);
          }}
          onPointerMove={(e) => {
            if (!pull.current) return;
            const down = Math.max(0, e.clientY - pull.current.from);
            if (down > 8) pull.current.moved = true;
            if (pull.current.moved) box.current?.style.setProperty('translate', `0px ${down}px`);
          }}
          onPointerUp={(e) => {
            const pulled = pull.current?.moved ? e.clientY - pull.current.from : 0;
            letGo();
            if (pulled > PULL_PX) void leave();
          }}
          onPointerCancel={letGo}
          onClick={() => {
            // The press that ends a pull is not a tap.
            if (!pull.current?.moved) void leave();
          }}
        />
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
          <Inside.Provider value={inner}>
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
