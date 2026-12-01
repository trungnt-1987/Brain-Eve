// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Model chip of a card (round 14 C2): opens a searchable list read live from the provider
// (kept five minutes on the server), with "mặc định (X)" as the first row. Written for Eve.
import { Check, ChevronDown, RefreshCw } from 'lucide-react';
import { type KeyboardEvent, useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { listCardModels, type ModelList } from './api';

interface Props {
  cardId: string;
  cardLabel: string;
  /** The model picked; null: the card's default. */
  value: string | null;
  defaultModel: string;
  onPick: (model: string | null) => void;
  disabled?: boolean;
  /** Names to offer without asking the server (an Ollama host's list, a gateway's names). */
  names?: string[];
}

export function ModelChip({ cardId, cardLabel, value, defaultModel, onPick, disabled, names }: Props) {
  const { t } = useTranslation();
  const popId = useId();
  const wrap = useRef<HTMLDivElement | null>(null);
  const search = useRef<HTMLInputElement | null>(null);
  const [open, setOpen] = useState(false);
  const [filter, setFilter] = useState('');
  const [list, setList] = useState<ModelList | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);

  async function load(refresh: boolean) {
    if (names) {
      setList({ models: names.map((id) => ({ id, description: '' })), live: false, error: null });
      return;
    }
    setLoading(true);
    setError(false);
    try {
      setList(await listCardModels(cardId, refresh));
    } catch {
      setError(true);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (!open) return;
    search.current?.focus();
    const away = (event: PointerEvent) => {
      if (wrap.current && !wrap.current.contains(event.target as Node)) setOpen(false);
    };
    const escape = (event: globalThis.KeyboardEvent) => {
      if (event.key !== 'Escape') return;
      setOpen(false);
      wrap.current?.querySelector<HTMLButtonElement>('button')?.focus();
    };
    document.addEventListener('pointerdown', away);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('pointerdown', away);
      document.removeEventListener('keydown', escape);
    };
  }, [open]);

  const query = filter.trim().toLowerCase();
  const rows = (list?.models ?? []).filter((m) => m.id !== defaultModel && (!query || m.id.toLowerCase().includes(query)));
  // The visible text, also at the end of the name (WCAG 2.5.3, axe label-content-name-mismatch).
  const shown = value ?? t('models.model.default', { model: defaultModel });

  function pick(model: string | null) {
    setOpen(false);
    if (model !== value) onPick(model);
  }

  function keys(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key !== 'ArrowDown' && event.key !== 'ArrowUp') return;
    const items = Array.from(event.currentTarget.querySelectorAll<HTMLElement>('input, button'));
    const at = items.indexOf(document.activeElement as HTMLElement);
    const next = items[event.key === 'ArrowDown' ? Math.min(items.length - 1, at + 1) : Math.max(0, at - 1)];
    if (next) {
      event.preventDefault();
      next.focus();
    }
  }

  return (
    <div className="md-chip-wrap" ref={wrap}>
      <button
        type="button"
        className="md-chip"
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? popId : undefined}
        aria-label={`${t('models.model.of', { name: cardLabel })}: ${shown}`}
        disabled={disabled}
        onClick={() => {
          if (!open) {
            setFilter('');
            if (!list) void load(false);
          }
          setOpen(!open);
        }}
      >
        <span className="md-chip-text">{shown}</span>
        <ChevronDown aria-hidden="true" />
      </button>
      {open && (
        <div id={popId} className="md-pop" role="dialog" aria-label={t('models.model.of', { name: cardLabel })} onKeyDown={keys}>
          <input
            ref={search}
            type="search"
            placeholder={t('models.model.search')}
            aria-label={t('models.model.search')}
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
          <div className="md-pop-list">
            {(!query || defaultModel.toLowerCase().includes(query)) && (
              <button type="button" className={`md-row${value === null ? ' is-current' : ''}`} aria-current={value === null || undefined} onClick={() => pick(null)}>
                <span className="md-tick" aria-hidden="true">{value === null && <Check />}</span>
                <span>{t('models.model.default', { model: defaultModel })}</span>
              </button>
            )}
            {rows.map((m) => (
              <button
                key={m.id}
                type="button"
                className={`md-row${value === m.id ? ' is-current' : ''}`}
                aria-current={value === m.id || undefined}
                title={m.description || m.id}
                onClick={() => pick(m.id)}
              >
                <span className="md-tick" aria-hidden="true">{value === m.id && <Check />}</span>
                <span>{m.id}</span>
              </button>
            ))}
            {loading && <p className="md-pop-note">{t('models.model.loading')}</p>}
            {!loading && list && rows.length === 0 && query && <p className="md-pop-note">{t('models.model.noMatch')}</p>}
            {error && <p className="md-pop-note error">{t('models.error.failed')}</p>}
          </div>
          {!names && (
            <div className="md-pop-foot">
              <span className="muted">{list?.live ? t('models.model.live', { name: cardLabel }) : t('models.model.builtin')}</span>
              <button type="button" className="md-icon" aria-label={t('models.model.reload')} title={t('models.model.reload')} disabled={loading} onClick={() => void load(true)}>
                <RefreshCw aria-hidden="true" />
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

interface EffortProps {
  cardLabel: string;
  value: string | null;
  onPick: (effort: string | null) => void;
  disabled?: boolean;
  /** Background work may not use the provider default; the chip then starts at Off. */
  allowDefault?: boolean;
}

/** Effort of a card (round 14 C3): its own level, or the provider's default. */
export function EffortSelect({ cardLabel, value, onPick, disabled, allowDefault = true }: EffortProps) {
  const { t } = useTranslation();
  return (
    <label className="md-effort">
      <span>{t('models.effort.label')}</span>
      <select
        aria-label={t('models.effort.of', { name: cardLabel })}
        value={value ?? ''}
        disabled={disabled}
        onChange={(e) => onPick(e.target.value || null)}
      >
        {allowDefault && <option value="">{t('models.effort.default')}</option>}
        {(['off', 'low', 'medium', 'high', 'xhigh', 'ultra'] as const).map((level) => (
          <option key={level} value={level}>
            {t(`models.effort.levels.${level}`)}
          </option>
        ))}
      </select>
    </label>
  );
}
