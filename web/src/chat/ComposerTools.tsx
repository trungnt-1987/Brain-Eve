// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The row under the chat box, bottom right, laid out like ma_nguon-mau's composer (feedback
// 26/11): the model button (green dot, model name, a pin when this chat has its own model)
// opens a searchable list grouped by provider; the Effort button opens a Faster-Smarter slider;
// the ring shows how full the chat's context is. Written for Eve, no code copied.
//
// EVE-100 (round 14 C3, D2): the first row "Theo thứ tự Models" makes the chat follow the order
// of the Models page (MAIN answers, the fallbacks take over); picking a model pins it to this
// chat only. The Effort chip starts at the card's own level and a change holds for this chat.
import { Check, ChevronDown, ChevronRight, Pin } from 'lucide-react';
import { type CSSProperties, type KeyboardEvent, useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { ChatMessage, ProviderInfo } from '../api';

/** Thinking levels of the Effort slider, fastest first (same names as the server). */
export const EFFORT_LEVELS = ['off', 'low', 'medium', 'high', 'xhigh', 'ultra'] as const;
export type Effort = (typeof EFFORT_LEVELS)[number];
/** The level the slider marks as Recommended and starts at. */
export const DEFAULT_EFFORT: Effort = 'medium';

export function isEffort(value: unknown): value is Effort {
  return typeof value === 'string' && (EFFORT_LEVELS as readonly string[]).includes(value);
}

/** Models an provider offers; the default model when the server sends no list. */
export function modelsOf(provider: ProviderInfo | undefined): string[] {
  if (!provider) return [];
  return provider.models && provider.models.length > 0 ? provider.models : [provider.default_model];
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

/** A model id as a row of the list: the family prefix goes, the provider heads the group. */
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

/** Arrow keys move between the search box, the provider headings and the models. */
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

/** The Effort of a card for the chip: its level on the Models page, if it has one. */
export function cardEffort(provider: ProviderInfo | undefined): Effort | null {
  return isEffort(provider?.card_effort) ? provider.card_effort : null;
}

/** The card that answers a chat now, and the assistant's own Model when that one does. */
export function answering({
  providers,
  defaultProvider,
  provider,
  own,
}: Pick<ComposerToolsProps, 'providers' | 'defaultProvider' | 'provider' | 'own'>) {
  // An assistant with a Model of its own, on a connected card, answers a chat that picked
  // none: the chip names that Model, not MAIN's (QA5-005).
  const assistant =
    !provider && own?.provider && providers.some((e) => e.id === own.provider && e.configured) ? own : undefined;
  // Following the order: MAIN answers first, so its model, Effort and context window show.
  const current = providers.find((e) => e.id === (provider || assistant?.provider || defaultProvider));
  return { assistant, current };
}

/** The model that answers now ('' while nothing is known) and the words for it on the button. */
export function shownModel(props: Pick<ComposerToolsProps, 'providers' | 'defaultProvider' | 'provider' | 'model' | 'own'>) {
  const { assistant, current } = answering(props);
  const chosen = props.provider
    ? props.model || current?.default_model || ''
    : assistant?.model || (current?.default_model ?? '');
  return { current, chosen, pinned: Boolean(current && props.provider) };
}

/** How full the chat's context is; null while there is no number yet. */
export function contextShare(used: number, total: number, locale: string) {
  if (total <= 0 || used <= 0) return null;
  const ratio = Math.min(1, used / total);
  const compact = new Intl.NumberFormat(locale, { notation: 'compact', maximumFractionDigits: 1 });
  return {
    ratio,
    used: compact.format(used),
    total: compact.format(total),
    percent: ratio < 0.01 ? '<1' : String(Math.round(ratio * 100)),
  };
}

export interface ComposerToolsProps {
  providers: ProviderInfo[];
  /** MAIN, the first card of the order of use (marked in the list). */
  defaultProvider: string;
  /** The chat's own card; '' when the chat follows the order of use. */
  provider: string;
  /** The chosen model; empty means the provider's default model. */
  model: string;
  /** An assistant's own Model: it answers while the chat has no card of its own (QA5-005). */
  own?: { provider: string; model: string };
  onPick: (provider: string, model: string) => void;
  /** The level picked for this chat; null: the card's own. */
  effort: Effort | null;
  /** The card's own level (a project's own Effort, else the Models page's). */
  baseEffort?: Effort | null;
  onEffort: (level: Effort | null) => void;
  used: number;
  disabled: boolean;
  locale: string;
}

export function ComposerTools({
  providers,
  defaultProvider,
  provider,
  model,
  own: ownModel,
  onPick,
  effort,
  baseEffort,
  onEffort,
  used,
  disabled,
  locale,
}: ComposerToolsProps) {
  const [open, setOpen] = useState<'model' | 'effort' | null>(null);
  const row = useRef<HTMLDivElement | null>(null);
  const { assistant, current } = answering({ providers, defaultProvider, provider, own: ownModel });
  const own = baseEffort !== undefined ? baseEffort : cardEffort(current);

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
        providers={providers}
        defaultProvider={defaultProvider}
        current={current}
        following={!provider}
        model={model}
        ownModel={assistant?.model}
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
        own={own}
        onLevel={onEffort}
        provider={current}
        open={open === 'effort' && !disabled}
        onOpen={(next) => setOpen(next ? 'effort' : null)}
        disabled={disabled}
      />
      <TokenRing used={used} total={current?.context_window ?? 0} locale={locale} />
    </div>
  );
}

interface PickerProps {
  providers: ProviderInfo[];
  defaultProvider: string;
  current: ProviderInfo | undefined;
  /** The chat follows the order of use (no card of its own). */
  following: boolean;
  model: string;
  /** The assistant's own model on ``current`` while the chat follows (undefined: none). */
  ownModel?: string;
  open: boolean;
  onOpen: (open: boolean) => void;
  onPick: (provider: string, model: string) => void;
  disabled: boolean;
}

function ModelPicker({ providers, defaultProvider, current, following, model, ownModel, open, onOpen, onPick, disabled }: PickerProps) {
  const { t } = useTranslation();
  const popId = useId();
  const chip = useRef<HTMLButtonElement | null>(null);
  const search = useRef<HTMLInputElement | null>(null);
  const [filter, setFilter] = useState('');
  // The provider whose models are shown; '' when the reader folded every group.
  const [expanded, setExpanded] = useState<string>('');

  const chosen = following ? ownModel || (current?.default_model ?? '') : model || current?.default_model || '';
  // A chat with a card of its own carries the pin; following the order it carries none.
  const pinned = Boolean(current && !following);
  // Only connected providers are listed (D2, as in ma_nguon-mau).
  const ready = providers.filter((e) => e.configured);
  // Nothing connected: no Model is named, as nothing can answer yet (QA2-015).
  // An empty list is a list still loading: "not connected" is said only once it is known (RA-N02).
  const name =
    providers.length === 0
      ? t('chat.model.label')
      : ready.length === 0
        ? t('chat.model.notConnected')
        : chosen
          ? prettyModel(chosen)
          : (current?.label ?? t('chat.model.label'));
  const main = providers.find((e) => e.id === defaultProvider && e.configured);
  const showOrder = !filter.trim() || t('chat.model.followOrder').toLowerCase().includes(filter.trim().toLowerCase());

  useEffect(() => {
    if (open && hasKeyboard()) search.current?.focus();
  }, [open]);

  const query = filter.trim().toLowerCase();
  const groups = ready
    .map((e) => {
      const all = modelsOf(e);
      if (!query) return { provider: e, models: expanded === e.id ? all : [], open: expanded === e.id };
      const named = e.label.toLowerCase().includes(query) || e.id.includes(query);
      return { provider: e, models: named ? all : all.filter((m) => m.toLowerCase().includes(query)), open: true };
    })
    .filter((g) => !query || g.models.length > 0);

  const title = current
    ? `${current.label} · ${chosen}\n${t(following ? 'chat.model.followOrderHint' : 'chat.model.pinnedHint')}`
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
            // each opening starts with an empty search and the current provider unfolded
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
          {main && showOrder && (
            <button
              type="button"
              className={`cx-mitem cx-morder${following ? ' is-current' : ''}`}
              aria-current={following ? 'true' : undefined}
              onClick={() => onPick('', '')}
            >
              <span className="cx-mtick" aria-hidden="true">
                {following && <Check />}
              </span>
              <span>
                {t('chat.model.followOrder')}
                <small>{t('chat.model.mainIs', { name: main.label, model: rowName(main.default_model) })}</small>
              </span>
            </button>
          )}
          {ready.length > 0 && groups.length === 0 && !showOrder && <p className="cx-mempty">{t('chat.model.noMatch')}</p>}
          {groups.map((g) => (
            <div key={g.provider.id} className="cx-mgroup">
              <button
                type="button"
                className="cx-mprov"
                aria-expanded={g.open}
                onClick={() => setExpanded((was) => (was === g.provider.id && !query ? '' : g.provider.id))}
              >
                <span>
                  {g.provider.label}
                  {g.provider.id === defaultProvider && (
                    <span className="cx-mmain" title={t('chat.model.defaultProvider')}>
                      MAIN
                    </span>
                  )}
                </span>
                {g.open ? <ChevronDown aria-hidden="true" /> : <ChevronRight aria-hidden="true" />}
              </button>
              {g.models.map((m) => {
                const selected = !following && g.provider.id === current?.id && m === chosen;
                return (
                  <button
                    key={m}
                    type="button"
                    className={`cx-mitem${selected ? ' is-current' : ''}`}
                    aria-current={selected ? 'true' : undefined}
                    title={m}
                    onClick={() => onPick(g.provider.id, m === g.provider.default_model ? '' : m)}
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
  /** Picked for this chat; null: the card's own level. */
  level: Effort | null;
  /** The card's own level; null: the provider's default. */
  own: Effort | null;
  onLevel: (level: Effort | null) => void;
  provider: ProviderInfo | undefined;
  open: boolean;
  onOpen: (open: boolean) => void;
  disabled: boolean;
}

function EffortMenu({ level: picked, own, onLevel, provider, open, onOpen, disabled }: EffortProps) {
  const { t } = useTranslation();
  const popId = useId();
  const chip = useRef<HTMLButtonElement | null>(null);
  const slider = useRef<HTMLInputElement | null>(null);
  const supported = Boolean(provider?.effort);
  const level = picked ?? own;
  // Neither this chat nor the card has a level: the provider runs its default.
  const index = EFFORT_LEVELS.indexOf(level ?? DEFAULT_EFFORT);
  const label = level ? t(`chat.effort.levels.${level}`) : t('chat.effort.providerDefault');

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
        title={supported ? undefined : t('chat.effort.locked', { provider: provider?.label ?? '' })}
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
          {supported && (
            <p className="cx-eown">
              {picked === null
                ? t('chat.effort.fromCard', { level: own ? t(`chat.effort.levels.${own}`) : t('chat.effort.providerDefault') })
                : t('chat.effort.thisChat')}
              {picked !== null && (
                <button type="button" className="cx-ereset" onClick={() => onLevel(null)}>
                  {t('chat.effort.useCard')}
                </button>
              )}
            </p>
          )}
          {supported ? (
            <>
              <div className="cx-eends" aria-hidden="true">
                <span>{t('chat.effort.faster')}</span>
                <span>{t('chat.effort.smarter')}</span>
              </div>
              <div className="cx-etrack" style={{ '--ef': index / (EFFORT_LEVELS.length - 1) } as CSSProperties}>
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
            <p className="cx-elocked">{t('chat.effort.locked', { provider: provider?.label ?? '' })}</p>
          )}
        </div>
      )}
    </div>
  );
}

function TokenRing({ used, total, locale }: { used: number; total: number; locale: string }) {
  const { t } = useTranslation();
  const share = contextShare(used, total, locale);
  const known = share !== null;
  const ratio = share?.ratio ?? 0;
  const label = share ? t('chat.tokenRing', { used: share.used, total: share.total, percent: share.percent }) : t('chat.tokenRingEmpty');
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
