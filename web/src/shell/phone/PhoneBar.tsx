// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The top bar of the phone layout (v0.1.29): one 48 px row with the screen's name, the open Brain
// under it (tap to switch), then a few icons: what the screen offers, "Phê duyệt", the bell and "⋯".
// A screen fills it with <PhoneHead>; one that says nothing gets its name, those two and "⋯" with the
// explanation of the page. Of several heads on screen the one shown last wins (a chat opened from a
// list). Explanations that computers show as text on the page wait in "⋯ > Giải thích trang này".
import { ChevronDown, ChevronLeft, Ellipsis, Info, type LucideIcon, Search, X } from 'lucide-react';
import {
  type ButtonHTMLAttributes,
  createContext,
  forwardRef,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';

import { Sheet, type SheetEntry, SheetRows, useInSheet } from '../../ui/Sheet';
import { usePhone } from '../../ui/usePhone';
import { BrainPicker } from '../BrainPicker';

interface Note {
  id: string;
  text: ReactNode;
}

interface BarContext {
  /** The name of the screen (the h1 of the page). */
  title: string;
  before: HTMLElement | null;
  after: HTMLElement | null;
  /** The head on show. */
  top: string | null;
  add: (id: string) => () => void;
  notes: readonly Note[];
  addNote: (id: string, text: ReactNode) => () => void;
  setFull: (id: string, full: boolean) => void;
  setBell: (id: string, shown: boolean) => void;
}

const Context = createContext<BarContext | null>(null);

/** Holds what the screens hand to the bar. ``help`` is the line under the title on a computer. */
export function PhoneBarProvider({ title, help, children }: { title: string; help?: string; children: (bar: ReactNode, full: boolean) => ReactNode }) {
  const phone = usePhone();
  const [before, setBefore] = useState<HTMLElement | null>(null);
  const [after, setAfter] = useState<HTMLElement | null>(null);
  const [heads, setHeads] = useState<readonly string[]>([]);
  const [notes, setNotes] = useState<readonly Note[]>([]);
  const [full, setFullIds] = useState<ReadonlySet<string>>(() => new Set());
  const [noBell, setNoBell] = useState<ReadonlySet<string>>(() => new Set());

  const add = useCallback((id: string) => {
    setHeads((all) => [...all, id]);
    return () => setHeads((all) => all.filter((x) => x !== id));
  }, []);
  const addNote = useCallback((id: string, text: ReactNode) => {
    setNotes((all) => [...all.filter((n) => n.id !== id), { id, text }]);
    return () => setNotes((all) => all.filter((n) => n.id !== id));
  }, []);
  const mark = (id: string, on: boolean) => (old: ReadonlySet<string>) => {
    if (old.has(id) === on) return old;
    const next = new Set(old);
    if (on) next.add(id);
    else next.delete(id);
    return next;
  };
  const setFull = useCallback((id: string, on: boolean) => setFullIds(mark(id, on)), []);
  const setBell = useCallback((id: string, shown: boolean) => setNoBell(mark(id, !shown)), []);

  const top = heads[heads.length - 1] ?? null;
  const value = useMemo<BarContext>(
    () => ({
      title,
      before,
      after,
      top,
      add,
      notes: help ? [{ id: 'sub', text: help }, ...notes] : notes,
      addNote,
      setFull,
      setBell,
    }),
    [title, help, before, after, top, add, notes, addNote, setFull, setBell],
  );

  const bar = phone ? (
    <PhoneBarParts bell={!(top && noBell.has(top))} setBefore={setBefore} setAfter={setAfter} empty={top === null} />
  ) : null;
  return <Context.Provider value={value}>{children(bar, phone && top !== null && full.has(top))}</Context.Provider>;
}

const BellPlace = createContext<ReactNode>(null);
/** "Phê duyệt" and the bell keep their state while screens change, so the shell hands them in here. */
export const PhoneBell = BellPlace.Provider;

function PhoneBarParts({
  bell,
  empty,
  setBefore,
  setAfter,
}: {
  bell: boolean;
  empty: boolean;
  setBefore: (el: HTMLElement | null) => void;
  setAfter: (el: HTMLElement | null) => void;
}) {
  const bellNode = useContext(BellPlace);
  return (
    <>
      <div className="pb-part pb-before" ref={setBefore} />
      <div className="pb-bell" hidden={!bell}>
        {bellNode}
      </div>
      <div className="pb-part" ref={setAfter} />
      {empty && <HeadParts />}
    </>
  );
}

export interface PhoneSearch {
  value: string;
  onChange: (value: string) => void;
  label: string;
  /** Runs on Enter (a search that asks the server). */
  onSubmit?: () => void;
  /** Told when the box opens or closes, e.g. to show the choices that go with it. */
  onOpen?: (open: boolean) => void;
  /** Set by a screen that closes the box itself; without it the bar keeps count. */
  open?: boolean;
}

export interface PhoneHeadProps {
  /** Shown in place of the screen's name (a chat, a note, a section of Settings). */
  title?: string;
  /** The second line; without it the open Brain, which can be switched there. */
  sub?: ReactNode;
  /** The second line opens something: the whole title is its button. */
  onSub?: () => void;
  subLabel?: string;
  back?: { label: string; onClick: () => void };
  /** Icons between the title and the bell, see ``BarButton``. */
  children?: ReactNode;
  search?: PhoneSearch;
  /** Rows of "⋯". The explanation of the page is added under them. */
  menu?: readonly SheetEntry[];
  menuTitle?: string;
  /** Leave "Phê duyệt" and the bell out: a chat or a note that needs the room. */
  bell?: boolean;
  /** The whole screen: no bottom bar (a chat with a customer). */
  full?: boolean;
  /** Leave the line under the screen's name out of "Giải thích trang này": it is about the whole
   * screen, not about the part on show (a section of Settings). */
  partOnly?: boolean;
  /** No "Giải thích trang này" at all. */
  noHelp?: boolean;
}

/** What a screen shows in the top bar. Draws nothing on a tablet or a computer. */
export function PhoneHead(props: PhoneHeadProps) {
  const phone = usePhone();
  const bar = useContext(Context);
  return phone && bar ? <LiveHead {...props} /> : null;
}

function LiveHead(props: PhoneHeadProps) {
  const id = useId();
  const bar = useContext(Context);
  const { add, setFull, setBell } = bar ?? {};
  const full = props.full ?? false;
  const bell = props.bell ?? true;
  useLayoutEffect(() => add?.(id), [add, id]);
  useLayoutEffect(() => {
    setFull?.(id, full);
    return () => setFull?.(id, false);
  }, [setFull, id, full]);
  useLayoutEffect(() => {
    setBell?.(id, bell);
    return () => setBell?.(id, true);
  }, [setBell, id, bell]);
  return bar?.top === id ? <HeadParts {...props} /> : null;
}

function HeadParts({ title, sub, onSub, subLabel, back, children, search, menu, menuTitle, partOnly, noHelp }: PhoneHeadProps) {
  const { t } = useTranslation();
  const bar = useContext(Context);
  const [searching, setSearching] = useState(Boolean(search?.value));
  const [sheet, setSheet] = useState<'menu' | 'help' | null>(null);
  const field = useRef<HTMLInputElement>(null);
  const searchButton = useRef<HTMLButtonElement>(null);
  if (!bar?.before || !bar.after) return null;
  const notes = noHelp ? [] : partOnly ? bar.notes.filter((n) => n.id !== 'sub') : bar.notes;
  const rows: SheetEntry[] = [...(menu ?? [])];
  const help: SheetEntry | null =
    notes.length > 0 ? { id: 'help', icon: Info, label: t('phone.explain'), onSelect: () => setSheet('help') } : null;
  if (help) {
    // Before the red rows, which stay last behind their line.
    const danger = rows.findIndex((r) => typeof r === 'object' && 'danger' in r && r.danger);
    if (danger < 0) rows.push(help);
    else rows.splice(danger > 0 && rows[danger - 1] === '-' ? danger - 1 : danger, 0, help);
  }
  const shownTitle = title ?? bar.title;

  function openSearch(on: boolean) {
    setSearching(on);
    search?.onOpen?.(on);
    if (!on) {
      search?.onChange('');
      window.setTimeout(() => searchButton.current?.focus(), 0);
    }
  }

  const finding = search && (search.open ?? searching);
  return (
    <>
      {createPortal(
        finding ? (
          <>
            <h1 className="visually-hidden">{bar.title}</h1>
            <BarButton icon={ChevronLeft} label={t('phone.closeSearch')} onClick={() => openSearch(false)} />
            <form
              className="pb-find"
              role="search"
              onSubmit={(event) => {
                event.preventDefault();
                search.onSubmit?.();
                field.current?.blur();
              }}
            >
              <Search aria-hidden="true" />
              <input
                ref={field}
                type="search"
                enterKeyHint="search"
                autoComplete="off"
                autoFocus
                value={search.value}
                aria-label={search.label}
                placeholder={search.label}
                onChange={(event) => search.onChange(event.target.value)}
              />
              {search.value !== '' && (
                <button
                  type="button"
                  className="pb-find-x"
                  aria-label={t('phone.clearSearch')}
                  onClick={() => {
                    search.onChange('');
                    field.current?.focus();
                  }}
                >
                  <X aria-hidden="true" />
                </button>
              )}
            </form>
          </>
        ) : (
          <>
            {back && <BarButton icon={ChevronLeft} label={back.label} className="pb-back" onClick={back.onClick} />}
            <div className="pb-title">
              {title === undefined ? (
                <h1 className="pb-name">{shownTitle}</h1>
              ) : (
                <>
                  <h1 className="visually-hidden">{bar.title}</h1>
                  <h2 className="pb-name">{shownTitle}</h2>
                </>
              )}
              {sub === undefined ? (
                <BrainPicker />
              ) : onSub ? (
                <button type="button" className="pb-sub pb-sub-btn" aria-label={subLabel} onClick={onSub}>
                  <span className="pb-sub-text">{sub}</span>
                  <ChevronDown aria-hidden="true" />
                </button>
              ) : (
                sub && <span className="pb-sub">{typeof sub === 'string' ? <span className="pb-sub-text">{sub}</span> : sub}</span>
              )}
            </div>
            {search && <BarButton ref={searchButton} icon={Search} label={search.label} onClick={() => openSearch(true)} />}
            {children}
          </>
        ),
        bar.before,
      )}
      {!finding &&
        rows.length > 0 &&
        createPortal(
          <BarButton icon={Ellipsis} label={t('phone.more')} aria-haspopup="dialog" onClick={() => setSheet('menu')} />,
          bar.after,
        )}
      {sheet === 'menu' && (
        <Sheet title={menuTitle ?? shownTitle} onClose={() => setSheet(null)}>
          <SheetRows items={rows} onClose={() => setSheet(null)} />
        </Sheet>
      )}
      {sheet === 'help' && (
        <Sheet title={t('phone.explainTitle', { name: partOnly ? shownTitle : bar.title })} onClose={() => setSheet(null)}>
          {notes.map((note) => (
            <div key={note.id} className="sheet-text">
              {note.text}
            </div>
          ))}
        </Sheet>
      )}
    </>
  );
}

interface BarButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  icon: LucideIcon;
  label: string;
  /** The main thing to do on the screen: in the brand colour. */
  main?: boolean;
}

/** One icon of the top bar: 44 by 44 px. */
export const BarButton = forwardRef<HTMLButtonElement, BarButtonProps>(function BarButton(
  { icon: Icon, label, main = false, className, ...rest },
  ref,
) {
  return (
    <button ref={ref} type="button" {...rest} className={`pb-ib${main ? ' main' : ''}${className ? ` ${className}` : ''}`} aria-label={label}>
      <Icon aria-hidden="true" />
    </button>
  );
});

/** Hand a text to "⋯ > Giải thích trang này" while the caller is on screen (phone only). */
export function usePhoneNote(text: ReactNode): void {
  const id = useId();
  const phone = usePhone();
  const addNote = useContext(Context)?.addNote;
  const { i18n } = useTranslation();
  const inSheet = useInSheet();
  const shown = phone && !inSheet && Boolean(text);
  const key = typeof text === 'string' ? text : i18n.language;
  const latest = useRef(text);
  useEffect(() => {
    latest.current = text;
  });
  useEffect(() => {
    if (!shown || !addNote) return undefined;
    return addNote(id, latest.current);
    // key: a text that changed (another language, another tab) is handed over again.
  }, [shown, addNote, id, key]);
}

/** An explanation of the page: as it is on a computer and in a sheet, behind "⋯" on a phone. */
export function PageNote({ children, text }: { children: ReactNode; text?: ReactNode }) {
  const phone = usePhone();
  const inSheet = useInSheet();
  usePhoneNote(text ?? children);
  return phone && !inSheet ? null : <>{children}</>;
}
