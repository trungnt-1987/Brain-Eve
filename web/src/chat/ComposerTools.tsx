// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The row under the chat box, bottom right, laid out like ma_nguon-mau's composer (feedback
// 26/11): the model button (green dot, model name, a pin when this chat has its own model)
// opens a searchable list grouped by engine; the Effort button opens a Faster-Smarter slider;
// the ring shows how full the chat's context is. Written for Eve, no code copied.
import { Check, ChevronDown, ChevronRight, Pin } from 'lucide-react';
import { type CSSProperties, type KeyboardEvent, useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { ChatMessage, EngineInfo } from '../api';

/** Thinking levels of the Effort slider, fastest first (same names as the server). */
export const EFFORT_LEVELS = ['off', 'low', 'medium', 'high', 'xhigh', 'ultra'] as const;
export type Effort = (typeof EFFORT_LEVELS)[number];
/** The level the slider marks as Recommended and starts at. */
export const DEFAULT_EFFORT: Effort = 'medium';

export function isEffort(value: unknown): value is Effort {
  return typeof value === 'string' && (EFFORT_LEVELS as readonly string[]).includes(value);
}

/** Models an engine offers; the default model when the server sends no list. */
export function modelsOf(engine: EngineInfo | undefined): string[] {
  if (!engine) return [];
  return engine.models && engine.models.length > 0 ? engine.models : [engine.default_model];
}

/** A model id as a short name for the button: "claude-opus-5-5" -> "Opus 5.5". */
export function prettyModel(id: string): string {
  let name = id.split('/').pop() ?? id;
  name = name.replace(/[-@]\d{8}$/, '').replace(/^claude-/, '');
  const family = /^(opus|sonnet|haiku|fable|mythos)((?:-\d{1,2})*)(.*)$/i.exec(name);
  if (family) {
    const [, word = '', digits = '', rest = ''] = family;
    const version = digits ? ` ${digits.slice(1).split('-').join('.')}` : '';
    return `${word[0]?.toUpperCase() ?? ''}${word.slice(1).toLowerCase()}${version}${rest.replace(/-/g, ' ')}`.trim();
  }
  if (/^gpt-/i.test(name)) {
    const [head = '', ...tail] = name.slice(4).split('-');
    return [`GPT-${head}`, ...tail].join(' ');
  }
  const words = name.replace(/[-:_]/g, ' ').trim();
  return words ? `${words[0]?.toUpperCase() ?? ''}${words.slice(1)}` : id;
}

/** A model id as a row of the list: the family prefix goes, the engine heads the group. */
export function rowName(id: string): string {
  return (id.split('/').pop() ?? id).replace(/^(claude-|gpt-)/, '');
}

/** Tokens the chat holds now: what the newest answer read plus what it wrote. */
export function contextTokens(messages: readonly ChatMessage[]): number {
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const m = messages[i];
    if (m?.role === 'assistant' && (m.input_tokens || m.output_tokens)) {
      return m.input_tokens + m.output_tokens;
    }
  }
  return 0;
}

/** Phones bring up the on-screen keyboard on focus: there the list opens without it. */
function hasKeyboard(): boolean {
  try {
    return !window.matchMedia('(pointer: coarse)').matches;
  } catch {
    return true;
  }
}

/** Arrow keys move between the search box, the engine headings and the models. */
function moveFocus(event: KeyboardEvent<HTMLElement>) {
  if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
  const items = Array.from(event.currentTarget.querySelectorAll<HTMLElement>('input, button'));
  const at = items.indexOf(document.activeElement as HTMLElement);
  const next = items[event.key === 'ArrowDown' ? Math.min(items.length - 1, at + 1) : Math.max(0, at - 1)];
  if (next) {
    event.preventDefault();
    next.focus();
  }
}

interface Props {
  engines: EngineInfo[];
  /** Engine for new chats (marked with a tick in the list). */
  defaultEngine: string;
  engine: string;
  /** The chosen model; empty means the engine's default model. */
  model: string;
  onPick: (engine: string, model: string) => void;
  effort: Effort;
  onEffort: (level: Effort) => void;
  used: number;
  disabled: boolean;
  locale: string;
}

export function ComposerTools({
  engines,
  defaultEngine,
  engine,
  model,
  onPick,
  effort,
  onEffort,
  used,
  disabled,
  locale,
}: Props) {
  const [open, setOpen] = useState<'model' | 'effort' | null>(null);
  const row = useRef<HTMLDivElement | null>(null);
  const current = engines.find((e) => e.id === engine);

  // A click anywhere else closes the open list; Escape closes it and goes back to its button.
  useEffect(() => {
    if (!open) return;
    const away = (event: PointerEvent) => {
      if (row.current && !row.current.contains(event.target as Node)) setOpen(null);
    };
    const escape = (event: globalThis.KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      row.current?.querySelector<HTMLButtonElement>('[aria-expanded="true"]')?.focus();
      setOpen(null);
    };
    document.addEventListener('pointerdown', away);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('pointerdown', away);
      document.removeEventListener('keydown', escape);
    };
  }, [open]);

  return (
    <div className="cx-tools-row" ref={row}>
      <ModelPicker
        engines={engines}
        defaultEngine={defaultEngine}
        current={current}
        model={model}
        open={open === 'model' && !disabled}
        onOpen={(next) => setOpen(next ? 'model' : null)}
        onPick={(id, chosen) => {
          onPick(id, chosen);
          setOpen(null);
        }}
        disabled={disabled}
      />
      <EffortMenu
        level={effort}
        onLevel={onEffort}
        engine={current}
        open={open === 'effort' && !disabled}
        onOpen={(next) => setOpen(next ? 'effort' : null)}
        disabled={disabled}
      />
      <TokenRing used={used} total={current?.context_window ?? 0} locale={locale} />
    </div>
  );
}

interface PickerProps {
  engines: EngineInfo[];
  defaultEngine: string;
  current: EngineInfo | undefined;
  model: string;
  open: boolean;
  onOpen: (open: boolean) => void;
  onPick: (engine: string, model: string) => void;
  disabled: boolean;
}

function ModelPicker({ engines, defaultEngine, current, model, open, onOpen, onPick, disabled }: PickerProps) {
  const { t } = useTranslation();
  const popId = useId();
  const chip = useRef<HTMLButtonElement | null>(null);
  const search = useRef<HTMLInputElement | null>(null);
  const [filter, setFilter] = useState('');
  // The engine whose models are shown; '' when the reader folded every group.
  const [expanded, setExpanded] = useState<string>('');

  const chosen = model || current?.default_model || '';
  const pinned = Boolean(current && model && model !== current.default_model);
  const name = chosen ? prettyModel(chosen) : (current?.label ?? t('chat.model.label'));
  const ready = engines.filter((e) => e.configured);

  useEffect(() => {
    if (open && hasKeyboard()) search.current?.focus();
  }, [open]);

  const query = filter.trim().toLowerCase();
  const groups = ready
    .map((e) => {
      const all = modelsOf(e);
      if (!query) return { engine: e, models: expanded === e.id ? all : [], open: expanded === e.id };
      const named = e.label.toLowerCase().includes(query) || e.id.includes(query);
      return { engine: e, models: named ? all : all.filter((m) => m.toLowerCase().includes(query)), open: true };
    })
    .filter((g) => !query || g.models.length > 0);

  const title = current
    ? `${current.label} · ${chosen}\n${t(pinned ? 'chat.model.pinnedHint' : 'chat.model.defaultHint')}`
    : undefined;

  return (
    <div className="cx-chip-wrap">
      <button
        ref={chip}
        type="button"
        className={`cx-chip cx-mchip${pinned ? ' is-pinned' : ''}`}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? popId : undefined}
        aria-label={`${t('chat.model.label')}: ${name}${pinned ? `, ${t('chat.model.pinned')}` : ''}`}
        title={title}
        onClick={() => {
          if (!open) {
            // each opening starts with an empty search and the current engine unfolded
            setFilter('');
            setExpanded(current?.id ?? '');
          }
          onOpen(!open);
        }}
        disabled={disabled}
      >
        <span className={`cx-dot${current?.configured ? ' ready' : ''}`} aria-hidden="true" />
        <span className="cx-chip-text">{name}</span>
        {pinned && <Pin className="cx-mpin" aria-hidden="true" />}
        <ChevronDown className="cx-caret" aria-hidden="true" />
      </button>
      {open && (
        <div
          id={popId}
          className="cx-pop cx-mpop"
          role="dialog"
          aria-label={t('chat.model.dialog')}
          onKeyDown={moveFocus}
        >
          <input
            ref={search}
            type="search"
            className="cx-msearch"
            placeholder={t('chat.model.search')}
            aria-label={t('chat.model.search')}
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
          {ready.length === 0 && <p className="cx-mempty">{t('chat.model.none')}</p>}
          {ready.length > 0 && groups.length === 0 && <p className="cx-mempty">{t('chat.model.noMatch')}</p>}
          {groups.map((g) => (
            <div key={g.engine.id} className="cx-mgroup">
              <button
                type="button"
                className="cx-mprov"
                aria-expanded={g.open}
                onClick={() => setExpanded((was) => (was === g.engine.id && !query ? '' : g.engine.id))}
              >
                <span>
                  {g.engine.label}
                  {g.engine.id === defaultEngine && (
                    <Check className="cx-mdefault" aria-label={t('chat.model.defaultEngine')} />
                  )}
                </span>
                {g.open ? <ChevronDown aria-hidden="true" /> : <ChevronRight aria-hidden="true" />}
              </button>
              {g.models.map((m) => {
                const selected = g.engine.id === current?.id && m === chosen;
                return (
                  <button
                    key={m}
                    type="button"
                    className={`cx-mitem${selected ? ' is-current' : ''}`}
                    aria-current={selected ? 'true' : undefined}
                    title={m}
                    onClick={() => onPick(g.engine.id, m === g.engine.default_model ? '' : m)}
                  >
                    <span className="cx-mtick" aria-hidden="true">
                      {selected && <Check />}
                    </span>
                    <span>{rowName(m)}</span>
                  </button>
                );
              })}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

interface EffortProps {
  level: Effort;
  onLevel: (level: Effort) => void;
  engine: EngineInfo | undefined;
  open: boolean;
  onOpen: (open: boolean) => void;
  disabled: boolean;
}

function EffortMenu({ level, onLevel, engine, open, onOpen, disabled }: EffortProps) {
  const { t } = useTranslation();
  const popId = useId();
  const chip = useRef<HTMLButtonElement | null>(null);
  const slider = useRef<HTMLInputElement | null>(null);
  const supported = Boolean(engine?.effort);
  const index = EFFORT_LEVELS.indexOf(level);
  const label = t(`chat.effort.levels.${level}`);

  useEffect(() => {
    if (open && hasKeyboard()) slider.current?.focus();
  }, [open]);

  return (
    <div className="cx-chip-wrap">
      <button
        ref={chip}
        type="button"
        className={`cx-chip cx-echip${supported ? '' : ' is-off'}`}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? popId : undefined}
        aria-label={`${t('chat.effort.label')}: ${label}`}
        title={supported ? undefined : t('chat.effort.locked', { engine: engine?.label ?? '' })}
        onClick={() => onOpen(!open)}
        disabled={disabled}
      >
        <span className="cx-chip-text">{label}</span>
        <ChevronDown className="cx-caret" aria-hidden="true" />
      </button>
      {open && (
        <div
          id={popId}
          className="cx-pop cx-epop"
          role="dialog"
          aria-label={t('chat.effort.label')}
        >
          <div className="cx-ehead">
            <span className="cx-elabel">{t('chat.effort.head')}</span>
            {supported && <span className="cx-evalue">{label}</span>}
            {supported && level === DEFAULT_EFFORT && <span className="cx-erec">{t('chat.effort.recommended')}</span>}
          </div>
          {supported ? (
            <>
              <div className="cx-eends" aria-hidden="true">
                <span>{t('chat.effort.faster')}</span>
                <span>{t('chat.effort.smarter')}</span>
              </div>
              <div className="cx-etrack" style={{ '--r': index / (EFFORT_LEVELS.length - 1) } as CSSProperties}>
                <span className="cx-efill" aria-hidden="true" />
                <span className="cx-eticks" aria-hidden="true">
                  {EFFORT_LEVELS.map((l) => (
                    <i key={l} />
                  ))}
                </span>
                <input
                  ref={slider}
                  type="range"
                  min={0}
                  max={EFFORT_LEVELS.length - 1}
                  step={1}
                  value={index}
                  aria-label={t('chat.effort.label')}
                  aria-valuetext={label}
                  title={level === 'ultra' ? t('chat.effort.ultraHint') : undefined}
                  onChange={(e) => {
                    const next = EFFORT_LEVELS[Number(e.target.value)];
                    if (next) onLevel(next);
                  }}
                />
              </div>
            </>
          ) : (
            <p className="cx-elocked">{t('chat.effort.locked', { engine: engine?.label ?? '' })}</p>
          )}
        </div>
      )}
    </div>
  );
}

function TokenRing({ used, total, locale }: { used: number; total: number; locale: string }) {
  const { t } = useTranslation();
  const known = total > 0 && used > 0;
  const ratio = known ? Math.min(1, used / total) : 0;
  const compact = new Intl.NumberFormat(locale, { notation: 'compact', maximumFractionDigits: 1 });
  const label = known
    ? t('chat.tokenRing', {
        used: compact.format(used),
        total: compact.format(total),
        percent: ratio < 0.01 ? '<1' : String(Math.round(ratio * 100)),
      })
    : t('chat.tokenRingEmpty');
  const radius = 9;
  const length = 2 * Math.PI * radius;
  const level = ratio >= 0.9 ? 'high' : ratio >= 0.7 ? 'mid' : 'low';
  return (
    <span className={`cx-ring cx-ring-${level}`} role="img" aria-label={label} title={label}>
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <circle className="cx-ring-track" cx="12" cy="12" r={radius} />
        <circle
          className="cx-ring-fill"
          cx="12"
          cy="12"
          r={radius}
          strokeDasharray={`${(known ? Math.max(ratio, 0.02) : 0) * length} ${length}`}
        />
      </svg>
    </span>
  );
}
