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
  CircleAlert,
  CircleCheck,
  Clock,
  Cpu,
  EyeOff,
  FileText,
  Flag,
  LayoutGrid,
  type LucideIcon,
  Maximize2,
  Plus,
  RotateCcw,
  Send,
  Sparkles,
  SquareKanban,
  Unlink,
} from 'lucide-react';
import {
  type DragEvent,
  type FormEvent,
  type ReactNode,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate } from 'react-router';

import { getLayout, saveLayout, type SessionInfo } from '../api';
import {
  type CardId,
  type CardLayout,
  DEFAULT_LAYOUT,
  move,
  nextSpan,
  normalize,
  place,
  sameLayout,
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
import '../overview/overview.css';
import { formatLongDate, formatTime, hourOf } from '../ui/datetime';

/** How often the cards refresh by themselves (background requests). */
const REFRESH_MS = 60_000;
const SAVE_DELAY_MS = 600;
/** Screens where the cards are fitted to the window; smaller ones scroll as usual. */
const FIT_QUERY = '(min-width: 961px) and (min-height: 560px)';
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
  if (hour < 11) return 'morning';
  if (hour < 18) return 'afternoon';
  return 'evening';
}

function displayName(username: string): string {
  return username ? username.charAt(0).toUpperCase() + username.slice(1) : username;
}

export function OverviewPage({ session, liveVersion = 0 }: { session: SessionInfo; liveVersion?: number }) {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const [now, setNow] = useState(() => new Date());
  const [data, setData] = useState<OverviewData>({});
  const [failed, setFailed] = useState<ReadonlySet<Source>>(new Set());
  const [loaded, setLoaded] = useState<ReadonlySet<Source>>(new Set());
  const [layout, setLayout] = useState<CardLayout[]>(() => normalize(null));
  const [editing, setEditing] = useState(false);
  const [saveState, setSaveState] = useState<SaveState>('idle');
  const [announce, setAnnounce] = useState('');
  const [ask, setAsk] = useState('');
  const [dragId, setDragId] = useState<CardId | null>(null);
  const [drop, setDrop] = useState<{ id: CardId; after: boolean } | null>(null);
  const savedLayout = useRef<CardLayout[] | null>(null);
  const gridRef = useRef<HTMLDivElement>(null);
  const [fitHeight, setFitHeight] = useState<number | null>(null);
  const loc = locale(i18n.language);

  const load = useCallback((background: boolean) => {
    for (const source of Object.keys(LOADERS) as Source[]) {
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
        .finally(() => setLoaded((l) => (l.has(source) ? l : new Set(l).add(source))));
    }
  }, []);

  useEffect(() => {
    load(false);
    const timer = window.setInterval(() => load(true), REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [load]);

  // A new notification arrived (the shell's live stream): refresh in the background.
  useEffect(() => {
    if (liveVersion > 0) load(true);
  }, [liveVersion, load]);

  useEffect(() => {
    let active = true;
    getLayout()
      .then((saved) => {
        if (!active) return;
        const cards = normalize(saved.overview as Partial<CardLayout>[] | null);
        savedLayout.current = cards;
        setLayout(cards);
      })
      .catch(() => {
        savedLayout.current = normalize(null);
      });
    return () => {
      active = false;
    };
  }, []);

  // Save edits after a short pause, so a burst of clicks is one request.
  useEffect(() => {
    if (savedLayout.current === null || sameLayout(layout, savedLayout.current)) return;
    const timer = window.setTimeout(() => {
      setSaveState('saving');
      saveLayout(layout)
        .then(() => {
          savedLayout.current = layout;
          setSaveState('idle');
        })
        .catch(() => setSaveState('error'));
    }, SAVE_DELAY_MS);
    return () => window.clearTimeout(timer);
  }, [layout]);

  const title = (id: CardId) => t(`overview.card.${id}`);

  // Give the cards the height left under the greeting, so the page fits the window. The top of
  // the grid does not depend on its own height, so measuring again settles at once.
  useLayoutEffect(() => {
    const grid = gridRef.current;
    if (!grid) return;
    const fit = () => {
      if (!window.matchMedia?.(FIT_QUERY).matches) {
        setFitHeight(null);
        return;
      }
      const top = grid.getBoundingClientRect().top + window.scrollY;
      setFitHeight(Math.max(FIT_MIN_PX, Math.floor(window.innerHeight - top - FIT_GAP_PX)));
    };
    fit();
    window.addEventListener('resize', fit);
    void document.fonts?.ready.then(fit);
    return () => window.removeEventListener('resize', fit);
  }, [editing, saveState]);

  function change(next: CardLayout[], message: string) {
    setLayout(next);
    setAnnounce(message);
  }

  function submitAsk(event: FormEvent) {
    event.preventDefault();
    const text = ask.trim();
    if (!text) return;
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
    if (dragId && drop) change(place(layout, dragId, id, drop.after), t('overview.edit.moved', { card: title(dragId) }));
    setDragId(null);
    setDrop(null);
  }

  const visible = layout.filter((c) => !c.hidden);
  const hidden = layout.filter((c) => c.hidden);
  const state = (source: Source) =>
    failed.has(source) ? 'failed' : loaded.has(source) ? 'ready' : ('loading' as const);

  const next = data.jobs ? nextBackgroundRun(data.jobs, now) : null;
  const backgroundCount = (data.jobs ?? []).filter((j) => j.enabled && j.action === 'prompt').length;
  const time = (date: Date) => formatTime(date);

  return (
    <div className="page overview">
      <div className="ov-top">
        <div className="ov-hello">
          <h2>{t(`overview.greet.${greetingKey(hourOf(now))}`, { name: displayName(session.username) })}</h2>
          <p className="muted">
            {formatLongDate(now)}
          </p>
        </div>
        <form className="panel ov-ask" onSubmit={submitAsk}>
          <label className="visually-hidden" htmlFor="ov-ask">
            {t('overview.ask.label')}
          </label>
          <input
            id="ov-ask"
            value={ask}
            onChange={(e) => setAsk(e.target.value)}
            placeholder={t('overview.ask.placeholder')}
            maxLength={4000}
            autoComplete="off"
          />
          <button type="submit" className="ov-primary" disabled={!ask.trim()}>
            <Send aria-hidden="true" />
            {t('overview.ask.send')}
          </button>
        </form>
        <div className="ov-tools">
          {editing ? (
            <>
              <button
                type="button"
                className="btn-soft"
                onClick={() => change(DEFAULT_LAYOUT.map((c) => ({ ...c })), t('overview.edit.reset'))}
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
            <button type="button" className="btn-soft" onClick={() => setEditing(true)}>
              <LayoutGrid aria-hidden="true" />
              {t('overview.edit.start')}
            </button>
          )}
        </div>
      </div>


      {editing && (
        <div className="ov-editbar">
          <p className="muted">{t('overview.edit.help')}</p>
          <div className="ov-hidden">
            <span>{t('overview.edit.hidden')}</span>
            {hidden.length === 0 && <span className="muted">{t('overview.edit.noneHidden')}</span>}
            {hidden.map((c) => (
              <button
                key={c.id}
                type="button"
                className="btn-soft"
                onClick={() => change(update(layout, c.id, { hidden: false }), t('overview.edit.shown', { card: title(c.id) }))}
              >
                <Plus aria-hidden="true" />
                {title(c.id)}
              </button>
            ))}
          </div>
        </div>
      )}
      {saveState === 'error' && (
        <p className="ov-save-error" role="alert">
          {t('overview.edit.saveError')}
        </p>
      )}

      <div
        ref={gridRef}
        className={`ov-grid${editing ? ' editing' : ''}${fitHeight ? ' fit' : ''}`}
        style={fitHeight ? { height: fitHeight } : undefined}
      >
        {visible.map((card, index) => {
          const Icon = CARD_ICON[card.id];
          const body = renderCard(card.id);
          const more = CARD_LINK[card.id];
          const dropClass = drop?.id === card.id ? (drop.after ? ' drop-after' : ' drop-before') : '';
          return (
            <section
              key={card.id}
              className={`panel ov-card span-${card.span}${body.alarm ? ' alarm' : ''}${dragId === card.id ? ' dragging' : ''}${dropClass}`}
              aria-labelledby={`ov-${card.id}`}
              draggable={editing}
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
                      aria-label={t('overview.edit.earlier', { card: title(card.id) })}
                      onClick={() => change(move(layout, card.id, -1), t('overview.edit.moved', { card: title(card.id) }))}
                    >
                      <ArrowUp aria-hidden="true" />
                    </button>
                    <button
                      type="button"
                      className="icon-btn"
                      disabled={index === visible.length - 1}
                      aria-label={t('overview.edit.later', { card: title(card.id) })}
                      onClick={() => change(move(layout, card.id, 1), t('overview.edit.moved', { card: title(card.id) }))}
                    >
                      <ArrowDown aria-hidden="true" />
                    </button>
                    <button
                      type="button"
                      className="icon-btn"
                      aria-label={t('overview.edit.size', { card: title(card.id), span: card.span })}
                      onClick={() => {
                        const span = nextSpan(card.span);
                        change(update(layout, card.id, { span }), t('overview.edit.sized', { card: title(card.id), span }));
                      }}
                    >
                      <Maximize2 aria-hidden="true" />
                    </button>
                    <button
                      type="button"
                      className="icon-btn"
                      aria-label={t('overview.edit.hide', { card: title(card.id) })}
                      onClick={() => change(update(layout, card.id, { hidden: true }), t('overview.edit.hiddenOne', { card: title(card.id) }))}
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

  function renderCard(id: CardId): { content: ReactNode; pill?: ReactNode; alarm?: boolean; foot?: ReactNode } {
    switch (id) {
      case 'todo': {
        const items = todoItems(data, now);
        const ready = (['channels', 'unread', 'proposals', 'board', 'jobs'] as Source[]).some((s) => loaded.has(s));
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
                    <ItemIcon aria-hidden="true" className={item.kind === 'channel' || item.kind === 'jobError' ? 'bad' : ''} />
                    <div className="ov-row-text">
                      <b>
                        {item.kind === 'channel'
                          ? t('overview.todo.channel', { name: item.label })
                          : t(`overview.todo.${item.kind}`, { count: item.count })}
                      </b>
                      {item.kind === 'channel' && item.problem && (
                        <small>{t(`overview.problem.${item.problem}`, { count: item.failures ?? 0 })}</small>
                      )}
                    </div>
                    <Link className="btn-soft" to={item.to}>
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
                  (next ? ` · ${t('overview.strip.next', { name: next.job.name, time: time(next.at) })}` : '')
                }
              >
                <Sparkles aria-hidden="true" />
                <span>
                  {t('overview.strip.count', { count: backgroundCount })}
                  {next && <> · {t('overview.strip.next', { name: next.job.name, time: time(next.at) })}</>}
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
                      {e.past && !e.failed && <span className="visually-hidden"> · {t('overview.reminders.done')}</span>}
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
                                ? t(`overview.problem.${health.problem}`, { count: health.failures ?? 0 })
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
        const engines = data.engines;
        const engine = engines?.engines.find((e) => e.id === engines.default);
        return {
          content: (
            <dl className="ov-sys">
              <div className={engine && !engine.configured ? 'warn' : ''}>
                <dt>{t('overview.system.engine')}</dt>
                <dd>
                  {state('engines') === 'ready' && engine
                    ? `${engine.label} · ${engine.default_model}`
                    : state('engines') === 'failed'
                      ? t('overview.loadError')
                      : t('common.loading')}
                  {engine && !engine.configured && <small>{t('overview.system.engineMissing')}</small>}
                </dd>
              </div>
              <div className={data.meta && !data.meta.scheduler_running ? 'warn' : ''}>
                <dt>{t('overview.system.scheduler')}</dt>
                <dd>
                  {data.meta
                    ? t(data.meta.scheduler_running ? 'overview.system.running' : 'overview.system.stopped')
                    : t(state('meta') === 'failed' ? 'overview.loadError' : 'common.loading')}
                  {data.meta && <small>{t('overview.system.timezone', { tz: data.meta.timezone })}</small>}
                </dd>
              </div>
              <div className="plain">
                <dt>{t('overview.system.version')}</dt>
                <dd>{data.version ? `Eve One ${data.version}` : t('common.loading')}</dd>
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
