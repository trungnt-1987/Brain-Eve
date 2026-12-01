// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// A chat on a Model on the owner's own machine (Ollama) never goes to the cloud by itself
// (Trung, table (a) B2, 29/11). When that Model does not answer, the chat asks whether to move
// this chat to the MAIN card or a fallback in the cloud: "Không" leaves it, "Có" shows the
// cloud Models and asks the question again on the one picked. Eve keeps trying the local Model
// and, once it answers again, the chat offers the way back. Written for Eve, no code copied.
import { CloudUpload, RotateCcw, TriangleAlert } from 'lucide-react';
import { type FormEvent, useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import type { ProviderInfo } from '../api';
import { modelsOf, rowName } from './ComposerTools';

/** Connected cloud cards in the order of use: MAIN first, then the fallbacks. */
export function cloudCards(providers: readonly ProviderInfo[], order: readonly string[]): ProviderInfo[] {
  const byId = new Map(providers.map((p) => [p.id, p]));
  const listed = order.length ? order : providers.map((p) => p.id);
  return listed
    .map((id) => byId.get(id))
    .filter((p): p is ProviderInfo => Boolean(p && p.configured && !p.offline && p.kind !== 'local'));
}

interface AskProps {
  /** The local card that did not answer. */
  card: ProviderInfo;
  providers: ProviderInfo[];
  /** Connected cards, MAIN first (the Models page's order of use). */
  order: string[];
  /** Ask the failed question again on ``provider``; '' model is the card's default. */
  onPick: (provider: string, model: string) => void;
  onDismiss: () => void;
  disabled: boolean;
}

export function LocalAsk({ card, providers, order, onPick, onDismiss, disabled }: AskProps) {
  const { t } = useTranslation();
  const titleId = useId();
  const cards = cloudCards(providers, order);
  const [choosing, setChoosing] = useState(false);
  const [picked, setPicked] = useState(cards[0]?.id ?? '');
  const [model, setModel] = useState('');
  const chosen = cards.find((c) => c.id === picked) ?? cards[0];
  const mainId = order[0];
  const box = useRef<HTMLDivElement | null>(null);
  // The list opens under the question: bring it into view.
  useEffect(() => {
    if (choosing) box.current?.scrollIntoView?.({ block: 'nearest' });
  }, [choosing]);

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!chosen) return;
    onPick(chosen.id, model && model !== chosen.default_model ? model : '');
  }

  return (
    <div ref={box} className="cx-confirm cx-local" role="alertdialog" aria-labelledby={titleId}>
      <h3 id={titleId}>
        <TriangleAlert aria-hidden="true" />
        {t('chat.local.ask', { name: card.label })}
      </h3>
      {!choosing ? (
        <>
          <p className="muted">{t('chat.local.askHint', { name: card.label })}</p>
          <div className="cx-confirm-actions">
            <button type="button" className="cx-primary" onClick={() => setChoosing(true)} disabled={disabled}>
              {t('chat.local.yes')}
            </button>
            <button type="button" className="cx-ghost" onClick={onDismiss}>
              {t('chat.local.no')}
            </button>
          </div>
        </>
      ) : cards.length === 0 ? (
        <>
          <p>{t('chat.local.noCloud')}</p>
          <div className="cx-confirm-actions">
            <Link className="cx-ghost" to="/settings/models">
              {t('chat.local.openModels')}
            </Link>
            <button type="button" className="cx-ghost" onClick={onDismiss}>
              {t('common.cancel')}
            </button>
          </div>
        </>
      ) : (
        <form className="cx-local-pick" onSubmit={submit}>
          <fieldset>
            <legend>{t('chat.local.pick')}</legend>
            {cards.map((c) => (
              <label key={c.id} className={`cx-local-card${c.id === chosen?.id ? ' is-current' : ''}`}>
                <input
                  type="radio"
                  name={`${titleId}-card`}
                  value={c.id}
                  checked={c.id === chosen?.id}
                  onChange={() => {
                    setPicked(c.id);
                    setModel('');
                  }}
                />
                <span>
                  {c.label}
                  <span className="cx-mmain">
                    {c.id === mainId ? 'MAIN' : t('chat.local.fallback', { n: Math.max(order.indexOf(c.id), 1) })}
                  </span>
                  <small>{rowName(c.default_model)}</small>
                </span>
              </label>
            ))}
          </fieldset>
          {chosen && modelsOf(chosen).length > 1 && (
            <label className="cx-local-model">
              <span>{t('chat.model.label')}</span>
              <select value={model || chosen.default_model} onChange={(e) => setModel(e.target.value)}>
                {modelsOf(chosen).map((m) => (
                  <option key={m} value={m}>
                    {rowName(m)}
                  </option>
                ))}
              </select>
            </label>
          )}
          <div className="cx-confirm-actions">
            <button type="submit" className="cx-primary" disabled={disabled || !chosen}>
              <CloudUpload aria-hidden="true" />
              {t('chat.local.switch')}
            </button>
            <button type="button" className="cx-ghost" onClick={onDismiss}>
              {t('common.cancel')}
            </button>
          </div>
        </form>
      )}
    </div>
  );
}

interface BackProps {
  card: ProviderInfo;
  onBack: () => void;
  onLater: () => void;
  disabled: boolean;
}

/** The local card this chat left answers again: offer to move the chat back to it. */
export function LocalBack({ card, onBack, onLater, disabled }: BackProps) {
  const { t } = useTranslation();
  return (
    <div className="cx-local-back" role="status">
      <RotateCcw aria-hidden="true" />
      <span>{t('chat.local.back', { name: card.label })}</span>
      <div className="cx-local-actions">
        <button type="button" className="cx-primary" onClick={onBack} disabled={disabled}>
          {t('chat.local.goBack', { name: card.label })}
        </button>
        <button type="button" className="cx-ghost" onClick={onLater}>
          {t('chat.local.later')}
        </button>
      </div>
    </div>
  );
}
