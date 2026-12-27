// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Landing screen after sign-in (rounds 2 and 3 of the UI questions): a greeting, a quick
// question box, then cards the owner can reorder, resize and hide. The layout is saved on the
// server so every device shows the same; phones show one column. On a computer screen the
// cards share the height left under the greeting, so the whole page fits one screen and a long
// card scrolls inside itself (M9.2, 28/11).
import {
  ArrowDown,
  ArrowUp,
  Bell,
  BotMessageSquare,
  Check,
  ChevronDown,
  ChevronsDownUp,
  CircleAlert,
  CircleCheck,
  Clock,
  Cpu,
  Eye,
  EyeOff,
  FileText,
  Flag,
  LayoutGrid,
  type LucideIcon,
  MoveDiagonal2,
  RefreshCw,
  RotateCcw,
  Send,
  SlidersHorizontal,
  Sparkles,
  SquareKanban,
  Unlink,
} from 'lucide-react';
import {
  type CSSProperties,
  type DragEvent,
  type FormEvent,
  type PointerEvent,
  type ReactNode,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate } from 'react-router';

import { getLayout, saveLayout, type SessionInfo } from '../api';
import {
  type CardId,
  type CardLayout,
  COLUMNS,
  DEFAULT_LAYOUT,
  DEFAULT_PARTS,
  move,
  normalize,
  normalizeParts,
  type OverviewParts,
  place,
  pinHeights,
  hasHeights,
  resize,
  sameLayout,
  sameParts,
  update,
} from '../overview/layout';
import {
  channelHealth,
  LOADERS,
  nextBackgroundRun,
  type OverviewData,
  recentNotes,
  sinceText,
  type Source,
  todayEntries,
  type TodoItem,
  todoItems,
} from '../overview/data';
import { namedChannels } from '../features/channels/api';
import { KpiRow } from '../overview/KpiRow';
import { PhoneHead } from '../shell/phone/PhoneBar';
import { ActionSheet, type SheetEntry } from '../ui/Sheet';
import { usePhone } from '../ui/usePhone';
import { usePoll } from '../ui/usePoll';
import '../overview/overview.css';
import { formatDateTime, formatLongDate, formatTime, hourOf, sameDay } from '../ui/datetime';

/** How often the cards refresh by themselves (background requests). */
const REFRESH_MS = 60_000;
const SAVE_DELAY_MS = 600;
/** Screens where the cards are fitted to the window; smaller ones scroll as usual. */
const FIT_QUERY = '(min-width: 901px) and (min-height: 560px)';
/** Customising the layout is for computers; smaller screens stack the cards in one column. */
const DESKTOP_QUERY = '(min-width: 901px)';

function isDesktop(): boolean {
  return window.matchMedia?.(DESKTOP_QUERY).matches ?? true;
}
/** Room kept under the cards (the page's bottom padding). */
const FIT_GAP_PX = 20;
/** The cards never get less height than this; below it the page scrolls. */
const FIT_MIN_PX = 360;

const CARD_ICON: Record<CardId, LucideIcon> = {
  todo: Flag,
  reminders: Clock,
  bots: BotMessageSquare,
  system: Cpu,
  notes: FileText,
};

const CARD_LINK: Partial<Record<CardId, string>> = {
  reminders: '/tasks?tab=eve',
  bots: '/channels',
  system: '/settings',
  notes: '/brain',
};

const TODO_ICON: Record<TodoItem['kind'], LucideIcon> = {
  channel: Unlink,
  inbox: Bell,
  learning: Sparkles,
  overdue: SquareKanban,
  jobError: CircleAlert,
};

type SaveState = 'idle' | 'saving' | 'error';

function locale(language: string): string {
  return language === 'vi' ? 'vi-VN' : 'en-GB';
}

function greetingKey(hour: number): 'morning' | 'afternoon' | 'evening' {
  if (hour < 12) return 'morning';
  if (hour < 18) return 'afternoon';
  return 'evening';
}

/** The name the greeting uses: the display name ("Tên hiển thị") when one is set, as the
 * sidebar shows it; else the sign-in name with a capital. */
function greetingName(session: SessionInfo): string {
  const shown = session.display_name?.trim();
  if (shown) return shown;
  const username = session.username;
  return username ? username.charAt(0).toUpperCase() + username.slice(1) : username;
}

export function OverviewPage({
  session,
  liveVersion = 0,
  unread = 0,
}: {
  session: SessionInfo;
  liveVersion?: number;
  /** Unread notices, as the bell shows them. */
  unread?: number;
}) {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const phone = usePhone();
  const [now, setNow] = useState(() => new Date());
  const [read, setData] = useState<OverviewData>({});
  const data = useMemo<OverviewData>(
    () => ({ ...read, channels: read.channels && namedChannels(read.channels, t), unread }),
    [read, t, unread],
  );
  const [failed, setFailed] = useState<ReadonlySet<Source>>(new Set());
  const [loaded, setLoaded] = useState<ReadonlySet<Source>>(new Set());
  const [layout, setLayout] = useState<CardLayout[]>(() => normalize(null));
  const [editing, setEditing] = useState(false);
  const [saveState, setSaveState] = useState<SaveState>('idle');
  const [announce, setAnnounce] = useState('');
  const [ask, setAsk] = useState('');
  const [askEmpty, setAskEmpty] = useState(false);
  const [dragId, setDragId] = useState<CardId | null>(null);
  const [drop, setDrop] = useState<{ id: CardId; after: boolean } | null>(null);
  const [parts, setParts] = useState<OverviewParts>(() => ({
    ...DEFAULT_PARTS,
  }));
  const savedLayout = useRef<CardLayout[] | null>(null);
  const savedParts = useRef<OverviewParts>({ ...DEFAULT_PARTS });
  const gridRef = useRef<HTMLDivElement>(null);
  const [fitHeight, setFitHeight] = useState<number | null>(null);
  /** Edit mode: where the window ends, in px from the top of the grid (a guide line). */
  const [screenLine, setScreenLine] = useState<number | null>(null);
  /** Edit mode: each card's size on screen, for its "8/24 × 6 · 346 × 260 px" label. */
  const [sizes, setSizes] = useState<Partial<Record<CardId, { w: number; h: number }>>>({});
  const [resizingId, setResizingId] = useState<CardId | null>(null);
  const resizeDrag = useRef<{ id: CardId; card: Element } | null>(null);
  const [desktop, setDesktop] = useState(isDesktop);
  /** The "Hiển thị" menu: which parts and cards the page shows (Trung, 28/11). */
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  /** Side of one square cell of the grid, in px (24 columns, cells as tall as wide). */
  const [cell, setCell] = useState(0);
  const loc = locale(i18n.language);

  const load = useCallback((background: boolean) => {
    const reads = (Object.keys(LOADERS) as Source[]).map((source) =>
      (LOADERS[source] as (bg: boolean) => Promise<unknown>)(background)
        .then((value) => {
          setNow(new Date());
          setData((d) => ({ ...d, [source]: value }));
          setFailed((f) => {
            if (!f.has(source)) return f;
            const next = new Set(f);
            next.delete(source);
            return next;
          });
        })
        .catch(() => setFailed((f) => new Set(f).add(source)))
        .finally(() => setLoaded((l) => (l.has(source) ? l : new Set(l).add(source)))),
    );
    return Promise.all(reads);
  }, []);

  usePoll(load, REFRESH_MS);

  // A new notification arrived (the shell's live stream): refresh in the background.
  useEffect(() => {
    if (liveVersion > 0) void load(true);
  }, [liveVersion, load]);

  // The saved layout. Until it has loaded, nothing is saved: a failed load must not turn the
  // next switch into a save of the default layout over the one on the server (M9.2 review).
  const [layoutTry, setLayoutTry] = useState(0);
  const [layoutFailed, setLayoutFailed] = useState(false);
  useEffect(() => {
    let active = true;
    getLayout()
      .then((saved) => {
        if (!active) return;
        setLayoutFailed(false);
        const cards = normalize(saved.overview as Partial<CardLayout>[] | null, saved.version);
        const shown = normalizeParts(saved.overview_parts);
        savedLayout.current = cards;
        savedParts.current = shown;
        setLayout(cards);
        setParts(shown);
      })
      .catch(() => {
        if (active && savedLayout.current === null) setLayoutFailed(true);
      });
    return () => {
      active = false;
    };
  }, [layoutTry]);

  // Save edits after a short pause, so a burst of clicks (or a drag) is one request.
  useEffect(() => {
    if (savedLayout.current === null) return;
    if (sameLayout(layout, savedLayout.current) && sameParts(parts, savedParts.current)) return;
    const timer = window.setTimeout(() => {
      setSaveState('saving');
      saveLayout(layout, parts)
        .then(() => {
          savedLayout.current = layout;
          savedParts.current = parts;
          setSaveState('idle');
        })
        .catch(() => setSaveState('error'));
    }, SAVE_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [layout, parts]);

  const title = (id: CardId) => t(`overview.card.${id}`);

  // The "Hiển thị" menu closes on a click outside it or on Escape (focus back on its button).
  useEffect(() => {
    // On a phone it is a bottom sheet, which closes by itself.
    if (!menuOpen || phone) return;
    const onDown = (event: MouseEvent) => {
      if (!menuRef.current?.contains(event.target as Node)) setMenuOpen(false);
    };
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      setMenuOpen(false);
      menuRef.current?.querySelector('button')?.focus();
    };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [menuOpen, phone]);

  // Customising is for computers: a phone or a narrow window leaves edit mode.
  useEffect(() => {
    const query = window.matchMedia?.(DESKTOP_QUERY);
    if (!query) return;
    const onChange = () => {
      setDesktop(query.matches);
      if (query.matches) return;
      setEditing(false);
      // A drag cut short by the window narrowing ends here, not on a pointerup that never comes.
      resizeDrag.current = null;
      setResizingId(null);
    };
    query.addEventListener?.('change', onChange);
    return () => query.removeEventListener?.('change', onChange);
  }, []);

  // Cards with their own heights sit on square cells; until then each is as tall as its
  // content and the cards share the height left under the greeting, so the page fits the
  // window. The top of the grid does not depend on its own height, so measuring again
  // settles at once. Edit mode draws where the window ends.
  const cells = desktop && hasHeights(layout);
  const autoFit = !editing && !cells;
  useLayoutEffect(() => {
    const grid = gridRef.current;
    if (!grid) return;
    const fit = () => {
      const computer = window.matchMedia?.(FIT_QUERY).matches ?? false;
      const top = grid.getBoundingClientRect().top + window.scrollY;
      const room = Math.floor(window.innerHeight - top - FIT_GAP_PX);
      setFitHeight(computer && autoFit ? Math.max(FIT_MIN_PX, room) : null);
      setScreenLine(computer && editing ? room : null);
      const { col } = gridMetrics();
      setCell(Math.max(0, Math.floor(col * 100) / 100));
    };
    fit();
    window.addEventListener('resize', fit);
    void document.fonts?.ready.then(fit);
    return () => window.removeEventListener('resize', fit);
  }, [editing, saveState, autoFit, parts]);

  // Edit mode: keep each card's size on screen for its label.
  useEffect(() => {
    const grid = gridRef.current;
    if (!editing || !grid || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver((entries) => {
      setSizes((old) => {
        const next = { ...old };
        for (const entry of entries) {
          const id = (entry.target as HTMLElement).dataset.card as CardId | undefined;
          const box = entry.target.getBoundingClientRect();
          if (id) next[id] = { w: Math.round(box.width), h: Math.round(box.height) };
        }
        return next;
      });
    });
    grid.querySelectorAll<HTMLElement>('[data-card]').forEach((el) => observer.observe(el));
    return () => observer.disconnect();
  }, [editing, layout]);

  function change(next: CardLayout[], message: string) {
    setLayout(next);
    setAnnounce(message);
  }

  function sizedMessage(id: CardId, span: number, rows: number): string {
    return t('overview.edit.sized', { card: title(id), span, rows });
  }

  /** The grid's column width (= the side of a cell) and gap. */
  function gridMetrics(): { col: number; gap: number } {
    const grid = gridRef.current;
    if (!grid) return { col: 0, gap: 12 };
    const gap = parseFloat(getComputedStyle(grid).columnGap) || 12;
    return { col: (grid.getBoundingClientRect().width - gap * (COLUMNS - 1)) / COLUMNS, gap };
  }

  function startResize(event: PointerEvent<HTMLElement>, id: CardId) {
    if (event.button !== 0) return;
    const card = event.currentTarget.closest('[data-card]');
    if (!card) return;
    event.preventDefault();
    // The first stretch gives every card the height it has now, in cells, so only the card
    // being stretched changes from here on.
    if (!hasHeights(layout)) {
      const { col, gap } = gridMetrics();
      const shown: Partial<Record<CardId, number>> = {};
      gridRef.current?.querySelectorAll<HTMLElement>('[data-card]').forEach((el) => {
        shown[el.dataset.card as CardId] = Math.round((el.getBoundingClientRect().height + gap) / (col + gap));
      });
      setLayout((l) => pinHeights(l, shown));
    }
    resizeDrag.current = { id, card };
    event.currentTarget.setPointerCapture?.(event.pointerId);
    setResizingId(id);
  }

  function moveResize(event: PointerEvent<HTMLElement>) {
    const drag = resizeDrag.current;
    if (!drag) return;
    // The card's right and bottom edges follow the pointer to the nearest cell.
    const { col, gap } = gridMetrics();
    const box = drag.card.getBoundingClientRect();
    const span = Math.round((event.clientX - box.left + gap) / (col + gap));
    const rows = Math.round((event.clientY - box.top + gap) / (col + gap));
    setLayout((l) => resize(l, drag.id, span, rows));
  }

  function endResize() {
    const drag = resizeDrag.current;
    if (!drag) return;
    resizeDrag.current = null;
    setResizingId(null);
    const card = layout.find((c) => c.id === drag.id);
    if (card?.rows !== undefined) setAnnounce(sizedMessage(card.id, card.span, card.rows));
  }

  /** K3 (kept by Trung, 28/11): make one card just tall enough, in whole cells, for its content. */
  function fitToContent(id: CardId) {
    const el = gridRef.current?.querySelector<HTMLElement>(`[data-card="${id}"]`);
    const card = layout.find((c) => c.id === id);
    if (!el || !card) return;
    const part = (selector: string, scroll = false) => {
      const node = el.querySelector<HTMLElement>(selector);
      return node ? (scroll ? node.scrollHeight : node.offsetHeight) : 0;
    };
    const needed = part('.ov-card-head') + part('.ov-body', true) + part('.ov-foot') + 2;
    const { col, gap } = gridMetrics();
    const rows = col > 0 ? Math.ceil((needed + gap) / (col + gap)) : (card.rows ?? 6);
    const resized = resize(layout, id, card.span, rows);
    const after = resized.find((c) => c.id === id);
    change(resized, after?.rows !== undefined ? sizedMessage(id, after.span, after.rows) : '');
  }

  function submitAsk(event: FormEvent) {
    event.preventDefault();
    const text = ask.trim();
    // The button is never greyed out beforehand (UI-022): an empty question says so next to the
    // field and puts the cursor back in the box.
    if (!text) {
      setAskEmpty(true);
      document.getElementById('ov-ask')?.focus();
      return;
    }
    void navigate('/chat', { state: { draft: text } });
  }

  function onDragOver(event: DragEvent<HTMLElement>, id: CardId) {
    if (!dragId || dragId === id) return;
    event.preventDefault();
    const box = event.currentTarget.getBoundingClientRect();
    setDrop({ id, after: event.clientX > box.left + box.width / 2 });
  }

  function onDrop(event: DragEvent<HTMLElement>, id: CardId) {
    event.preventDefault();
    if (dragId && drop)
      change(place(layout, dragId, id, drop.after), t('overview.edit.moved', { card: title(dragId) }));
    setDragId(null);
    setDrop(null);
  }

  const visible = layout.filter((c) => !c.hidden);
  const state = (source: Source) =>
    failed.has(source) ? 'failed' : loaded.has(source) ? 'ready' : ('loading' as const);

  const next = data.jobs ? nextBackgroundRun(data.jobs, now) : null;
  const backgroundCount = (data.jobs ?? []).filter((j) => j.enabled && j.action === 'prompt').length;
  const time = (date: Date) => formatTime(date);
  // A run on another day says which one: "lúc 05:00" alone reads as the next 05:00 (QA1-11).
  const nextTime = next ? (sameDay(next.at, now) ? time(next.at) : formatDateTime(next.at)) : '';

  const shownParts: SheetEntry[] = [
    ...(['greeting', 'ask'] as const).map((part) => ({
      id: part,
      label: t(`overview.part.${part}`),
      checked: parts[part],
      stay: true,
      onSelect: () => setParts((p) => ({ ...p, [part]: !p[part] })),
    })),
    ...layout.map((c) => ({
      id: c.id,
      icon: CARD_ICON[c.id],
      label: title(c.id),
      checked: !c.hidden,
      stay: true,
      onSelect: () => setLayout(update(layout, c.id, { hidden: !c.hidden })),
    })),
  ];

  return (
    <div className="page overview">
      <PhoneHead
        menu={[
          { icon: SlidersHorizontal, label: t('overview.phone.show'), onSelect: () => setMenuOpen(true) },
          { icon: RefreshCw, label: t('overview.phone.refresh'), onSelect: () => load(false) },
        ]}
      />
      {phone && menuOpen && (
        <ActionSheet title={t('overview.edit.show')} items={shownParts} onClose={() => setMenuOpen(false)} />
      )}
      <div className="ov-top">
        {parts.greeting && (
          <div className="ov-hello">
            <h2>
              {t(`overview.greet.${greetingKey(hourOf(now))}`, {
                name: greetingName(session),
              })}
            </h2>
            <p className="muted">{formatLongDate(now)}</p>
          </div>
        )}
        {parts.ask && (
          <form className="panel ov-ask" onSubmit={submitAsk}>
            <label className="visually-hidden" htmlFor="ov-ask">
              {t('overview.ask.label')}
            </label>
            <input
              id="ov-ask"
              value={ask}
              onChange={(e) => {
                setAsk(e.target.value);
                setAskEmpty(false);
              }}
              placeholder={t('overview.ask.placeholder')}
              aria-invalid={askEmpty || undefined}
              aria-describedby={askEmpty ? 'ov-ask-error' : undefined}
              maxLength={4000}
              autoComplete="off"
            />
            <button type="submit" className="ov-primary">
              <Send aria-hidden="true" />
              <span className="ov-ask-word">{t('overview.ask.send')}</span>
            </button>
            {askEmpty && (
              <p id="ov-ask-error" role="alert" className="ov-ask-error">
                {t('overview.ask.empty')}
              </p>
            )}
          </form>
        )}
        {!phone && (
          <div className="ov-tools">
            <div className="ov-menu" ref={menuRef}>
              <button
                type="button"
                className="secondary"
                aria-expanded={menuOpen}
                aria-controls="ov-show-menu"
                onClick={() => setMenuOpen((o) => !o)}
              >
                <Eye aria-hidden="true" />
                {t('overview.edit.showButton')}
                <ChevronDown aria-hidden="true" className="ov-chev" />
              </button>
              {menuOpen && (
                <div id="ov-show-menu" className="ov-menu-panel">
                  <fieldset className="ov-show">
                    <legend>{t('overview.edit.show')}</legend>
                    {(['greeting', 'ask'] as const).map((part) => (
                      <label key={part} className="ov-toggle">
                        <input
                          type="checkbox"
                          checked={parts[part]}
                          onChange={(e) => {
                            setParts((p) => ({ ...p, [part]: e.target.checked }));
                            setAnnounce(
                              t(e.target.checked ? 'overview.edit.shown' : 'overview.edit.hiddenOne', {
                                card: t(`overview.part.${part}`),
                              }),
                            );
                          }}
                        />
                        {t(`overview.part.${part}`)}
                      </label>
                    ))}
                    {layout.map((c) => (
                      <label key={c.id} className="ov-toggle">
                        <input
                          type="checkbox"
                          checked={!c.hidden}
                          onChange={(e) =>
                            change(
                              update(layout, c.id, { hidden: !e.target.checked }),
                              t(e.target.checked ? 'overview.edit.shown' : 'overview.edit.hiddenOne', {
                                card: title(c.id),
                              }),
                            )
                          }
                        />
                        {title(c.id)}
                      </label>
                    ))}
                  </fieldset>
                </div>
              )}
            </div>
            {desktop &&
              (editing ? (
                <>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => {
                      setParts({ ...DEFAULT_PARTS });
                      change(
                        DEFAULT_LAYOUT.map((c) => ({ ...c })),
                        t('overview.edit.reset'),
                      );
                    }}
                  >
                    <RotateCcw aria-hidden="true" />
                    {t('overview.edit.reset')}
                  </button>
                  <button type="button" className="ov-primary" onClick={() => setEditing(false)}>
                    <Check aria-hidden="true" />
                    {t('overview.edit.done')}
                  </button>
                </>
              ) : (
                <button type="button" className="secondary" onClick={() => setEditing(true)}>
                  <LayoutGrid aria-hidden="true" />
                  {t('overview.edit.start')}
                </button>
              ))}
          </div>
        )}
      </div>

      <KpiRow data={data} now={now} loaded={loaded} failed={failed} />

      {editing && (
        <div className="ov-editbar">
          <p className="muted">{t('overview.edit.help')}</p>
        </div>
      )}
      {layoutFailed && (
        <p className="ov-save-error" role="status">
          {t('overview.edit.loadError')}{' '}
          <button type="button" className="ov-linkbtn" onClick={() => setLayoutTry((n) => n + 1)}>
            {t('overview.retry')}
          </button>
        </p>
      )}
      {saveState === 'error' && (
        <p className="ov-save-error" role="alert">
          {t('overview.edit.saveError')}
        </p>
      )}

      <div
        ref={gridRef}
        className={`ov-grid${editing ? ' editing' : ''}${resizingId ? ' resizing' : ''}${fitHeight ? ' fit' : ''}${cells ? ' cells' : ''}`}
        style={
          {
            ...(fitHeight ? { height: fitHeight } : {}),
            ...(cells && cell > 0 ? { '--cell': `${cell}px` } : {}),
          } as CSSProperties
        }
      >
        {editing && screenLine !== null && screenLine > 0 && (
          <div className="ov-screen-line" style={{ top: screenLine }} aria-hidden="true">
            <span>{t('overview.edit.screenEnd')}</span>
          </div>
        )}
        {visible.map((card, index) => {
          const Icon = CARD_ICON[card.id];
          const body = renderCard(card.id);
          const more = CARD_LINK[card.id];
          const dropClass = drop?.id === card.id ? (drop.after ? ' drop-after' : ' drop-before') : '';
          return (
            <section
              key={card.id}
              className={`panel ov-card${body.alarm ? ' alarm' : ''}${dragId === card.id ? ' dragging' : ''}${resizingId === card.id ? ' resizing' : ''}${dropClass}`}
              style={{ '--span': card.span, ...(cells && card.rows ? { '--rows': card.rows } : {}) } as CSSProperties}
              data-card={card.id}
              aria-labelledby={`ov-${card.id}`}
              draggable={editing && resizingId === null}
              onDragStart={(e) => {
                setDragId(card.id);
                e.dataTransfer.effectAllowed = 'move';
                e.dataTransfer.setData('text/plain', card.id);
              }}
              onDragEnd={() => {
                setDragId(null);
                setDrop(null);
              }}
              onDragOver={(e) => onDragOver(e, card.id)}
              onDragLeave={() => setDrop((d) => (d?.id === card.id ? null : d))}
              onDrop={(e) => onDrop(e, card.id)}
            >
              <div className="ov-card-head">
                <Icon aria-hidden="true" />
                <h3 id={`ov-${card.id}`}>{title(card.id)}</h3>
                {body.pill}
                {editing ? (
                  <span className="ov-card-tools">
                    <button
                      type="button"
                      className="icon-btn"
                      disabled={index === 0}
                      aria-label={t('overview.edit.earlier', {
                        card: title(card.id),
                      })}
                      onClick={() =>
                        change(move(layout, card.id, -1), t('overview.edit.moved', { card: title(card.id) }))
                      }
                    >
                      <ArrowUp aria-hidden="true" />
                    </button>
                    <button
                      type="button"
                      className="icon-btn"
                      disabled={index === visible.length - 1}
                      aria-label={t('overview.edit.later', {
                        card: title(card.id),
                      })}
                      onClick={() =>
                        change(move(layout, card.id, 1), t('overview.edit.moved', { card: title(card.id) }))
                      }
                    >
                      <ArrowDown aria-hidden="true" />
                    </button>
                    {cells && (
                      <button
                        type="button"
                        className="icon-btn"
                        aria-label={t('overview.edit.autoHeight', { card: title(card.id) })}
                        title={t('overview.edit.autoHeight', { card: title(card.id) })}
                        onClick={() => fitToContent(card.id)}
                      >
                        <ChevronsDownUp aria-hidden="true" />
                      </button>
                    )}
                    <button
                      type="button"
                      className="icon-btn"
                      aria-label={t('overview.edit.hide', {
                        card: title(card.id),
                      })}
                      onClick={() =>
                        change(
                          update(layout, card.id, { hidden: true }),
                          t('overview.edit.hiddenOne', {
                            card: title(card.id),
                          }),
                        )
                      }
                    >
                      <EyeOff aria-hidden="true" />
                    </button>
                  </span>
                ) : (
                  more && (
                    <Link className="ov-more" to={more}>
                      {t(`overview.more.${card.id}`)}
                    </Link>
                  )
                )}
              </div>
              <div className="ov-body">{body.content}</div>
              {body.foot && <div className="ov-foot">{body.foot}</div>}
              {editing && (
                <>
                  <span className="ov-size" aria-hidden="true">
                    {t(cells && card.rows ? 'overview.edit.sizeFixed' : 'overview.edit.sizeAuto', {
                      span: card.span,
                      rows: card.rows,
                      w: sizes[card.id]?.w ?? '…',
                      h: sizes[card.id]?.h ?? '…',
                    })}
                  </span>
                  {/* Pointer only (Trung, 28/11: no keyboard resizing); the arrows and the
                      switches above stay usable from the keyboard. */}
                  <span
                    className="ov-resize"
                    aria-hidden="true"
                    title={t('overview.edit.resizeHint')}
                    onPointerDown={(e) => startResize(e, card.id)}
                    onPointerMove={moveResize}
                    onPointerUp={endResize}
                    onPointerCancel={endResize}
                  >
                    <MoveDiagonal2 />
                  </span>
                </>
              )}
            </section>
          );
        })}
      </div>
      <div className="visually-hidden" aria-live="polite">
        {announce}
      </div>
    </div>
  );

  function status(source: Source, content: () => ReactNode): ReactNode {
    const s = state(source);
    if (s === 'loading') return <p className="muted">{t('common.loading')}</p>;
    if (s === 'failed')
      return (
        <p className="muted">
          {t('overview.loadError')}{' '}
          <button type="button" className="ov-linkbtn" onClick={() => load(false)}>
            {t('overview.retry')}
          </button>
        </p>
      );
    return content();
  }

  function renderCard(id: CardId): {
    content: ReactNode;
    pill?: ReactNode;
    alarm?: boolean;
    foot?: ReactNode;
  } {
    switch (id) {
      case 'todo': {
        const items = todoItems(data, now);
        const ready = (['channels', 'proposals', 'board', 'jobs'] as Source[]).some((s) => loaded.has(s));
        return {
          pill: items.length > 0 ? <span className="pill pill-brand">{items.length}</span> : undefined,
          content: !ready ? (
            <p className="muted">{t('common.loading')}</p>
          ) : items.length === 0 ? (
            <p className="ov-empty">
              <CircleCheck aria-hidden="true" />
              {t('overview.todo.none')}
            </p>
          ) : (
            <ul className="ov-list">
              {items.map((item) => {
                const ItemIcon = TODO_ICON[item.kind];
                return (
                  <li key={`${item.kind}-${item.label ?? ''}`} className="ov-row">
                    <ItemIcon
                      aria-hidden="true"
                      className={item.kind === 'channel' || item.kind === 'jobError' ? 'bad' : ''}
                    />
                    <div className="ov-row-text">
                      <b>
                        {item.kind === 'channel'
                          ? t('overview.todo.channel', { name: item.label })
                          : t(`overview.todo.${item.kind}`, {
                              count: item.count,
                            })}
                      </b>
                      {item.kind === 'channel' && item.problem && (
                        <small>
                          {t(`overview.problem.${item.problem}`, {
                            count: item.failures ?? 0,
                          })}
                        </small>
                      )}
                    </div>
                    <Link className="secondary" to={item.to}>
                      {t('overview.open')}
                    </Link>
                  </li>
                );
              })}
            </ul>
          ),
        };
      }
      case 'reminders':
        return {
          foot:
            backgroundCount > 0 ? (
              <Link
                className="ov-strip"
                to="/tasks?tab=eve"
                title={
                  t('overview.strip.count', { count: backgroundCount }) +
                  (next ? ` · ${t('overview.strip.next', { name: next.job.name, time: nextTime })}` : '')
                }
              >
                <Sparkles aria-hidden="true" />
                <span>
                  {t('overview.strip.count', { count: backgroundCount })}
                  {next && (
                    <>
                      {' '}
                      ·{' '}
                      {t('overview.strip.next', {
                        name: next.job.name,
                        time: nextTime,
                      })}
                    </>
                  )}
                </span>
              </Link>
            ) : undefined,
          content: status('jobs', () => {
            const entries = todayEntries(data.jobs ?? [], now);
            if (entries.length === 0)
              return (
                <p className="muted">
                  {t('overview.reminders.none')} <Link to="/tasks?tab=eve">{t('overview.reminders.create')}</Link>
                </p>
              );
            return (
              <ol className="ov-timeline">
                {entries.map((e) => (
                  <li
                    key={`${e.job.id}-${e.past ? 'p' : 'n'}`}
                    className={`${e.past ? 'past' : ''}${e.failed ? ' failed' : ''}`}
                  >
                    <time dateTime={e.at.toISOString()}>{time(e.at)}</time>
                    <span className="dot" aria-hidden="true" />
                    <span className="ov-tl-name">
                      {e.job.name}
                      {e.failed && <small> · {t('overview.reminders.failed')}</small>}
                      {e.past && !e.failed && (
                        <span className="visually-hidden"> · {t('overview.reminders.done')}</span>
                      )}
                    </span>
                  </li>
                ))}
              </ol>
            );
          }),
        };
      case 'bots': {
        const channels = (data.channels ?? []).filter((c) => c.available);
        const attention = channels.filter((c) => channelHealth(c).state === 'attention').length;
        const on = channels.filter((c) => c.enabled).length;
        let pill: ReactNode;
        if (state('channels') === 'ready') {
          if (attention > 0)
            pill = (
              <span className="pill pill-err">
                <CircleAlert aria-hidden="true" />
                {t('overview.bots.attention', { count: attention })}
              </span>
            );
          else if (on > 0) pill = <span className="pill pill-ok">{t('overview.bots.allGood')}</span>;
          else pill = <span className="pill">{t('overview.bots.noneOn')}</span>;
        }
        // The summary sits at the top of the card's body, so the title, the summary and the
        // "Manage channels" link fit a third of the screen without wrapping (M9.2, 28/11).
        return {
          alarm: attention > 0,
          content: status('channels', () => {
            // Channels at work get a row each; switched-off ones share one line of chips, so
            // four unused channels no longer fill the card (M9.2, 28/11).
            const working = channels.filter((c) => channelHealth(c).state !== 'off');
            const off = channels.filter((c) => channelHealth(c).state === 'off');
            return (
              <>
                {pill && <p className="ov-sum">{pill}</p>}
                {working.length > 0 && (
                  <ul className="ov-list">
                    {working.map((c) => {
                      const health = channelHealth(c);
                      return (
                        <li key={c.id} className={`ov-row ov-bot ${health.state}`}>
                          <span className="ov-dot" aria-hidden="true" />
                          <div className="ov-row-text">
                            <b>
                              {c.label}
                              <span className="visually-hidden"> · {t(`overview.bots.state.${health.state}`)}</span>
                            </b>
                            <small>
                              {health.state === 'attention'
                                ? t(`overview.problem.${health.problem}`, {
                                    count: health.failures ?? 0,
                                  })
                                : c.last_received_at
                                  ? t('overview.bots.lastMessage', {
                                      when: sinceText(new Date(c.last_received_at), now, loc),
                                      how: t(c.polling ? 'overview.bots.polling' : 'overview.bots.webhook'),
                                    })
                                  : t('overview.bots.noMessage', {
                                      how: t(c.polling ? 'overview.bots.polling' : 'overview.bots.webhook'),
                                    })}
                            </small>
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                )}
                {off.length > 0 && (
                  <div className="ov-off">
                    {working.length > 0 && <span className="ov-off-label">{t('overview.bots.off')}</span>}
                    <ul className="ov-chips">
                      {off.map((c) => (
                        <li key={c.id} className="ov-chip">
                          <span className="ov-dot" aria-hidden="true" />
                          {c.label}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </>
            );
          }),
        };
      }
      case 'system': {
        const providers = data.providers;
        const provider = providers?.providers.find((e) => e.id === providers.default);
        return {
          content: (
            <dl className="ov-sys">
              <div className={provider && !provider.configured ? 'warn' : ''}>
                <dt>{t('overview.system.provider')}</dt>
                <dd>
                  {state('providers') === 'ready' && provider
                    ? `${provider.label} · ${provider.default_model}`
                    : state('providers') === 'failed'
                      ? t('overview.loadError')
                      : t('common.loading')}
                  {provider && !provider.configured && <small>{t('overview.system.providerMissing')}</small>}
                </dd>
              </div>
              <div className={data.meta && !data.meta.scheduler_running ? 'warn' : ''}>
                <dt>{t('overview.system.scheduler')}</dt>
                <dd>
                  {data.meta
                    ? t(data.meta.scheduler_running ? 'overview.system.running' : 'overview.system.stopped')
                    : t(state('meta') === 'failed' ? 'overview.loadError' : 'common.loading')}
                  {data.meta && (
                    <small>
                      {t('overview.system.timezone', {
                        tz: data.meta.timezone,
                      })}
                    </small>
                  )}
                </dd>
              </div>
              <div className="plain">
                <dt>{t('overview.system.version')}</dt>
                <dd>{data.version ? `Eve ${data.version}` : t('common.loading')}</dd>
              </div>
            </dl>
          ),
        };
      }
      case 'notes':
        return {
          content: status('notes', () => {
            const notes = recentNotes(data.notes ?? []);
            if (notes.length === 0) return <p className="muted">{t('overview.notes.none')}</p>;
            return (
              <ul className="ov-notes">
                {notes.map((n) => (
                  <li key={n.path}>
                    <Link to={`/brain?note=${encodeURIComponent(n.path)}`}>
                      <FileText aria-hidden="true" />
                      <span className="ov-note-text">
                        <b>{n.title || n.path}</b>
                        <small>
                          {n.folder ? `${n.folder} · ` : ''}
                          {n.modified_at ? sinceText(new Date(n.modified_at), now, loc) : ''}
                        </small>
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            );
          }),
        };
    }
  }
}
