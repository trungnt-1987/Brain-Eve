// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Model việc nền" (round 14 C4): Automatic (MAIN's provider, a light and a mid model picked
// and moved up or down by how the runs went) or a fixed card and model, with its own Effort.
// When it runs out, MAIN takes over, then the fallbacks. Written for Eve.
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import type { ModelsCard, ModelsPageData } from './api';
import { setBackground } from './api';
import type { CardActions } from './CardPanel';
import { EffortSelect, ModelChip } from './ModelChip';

interface Props {
  page: ModelsPageData;
  connected: ModelsCard[];
  run: CardActions['run'];
  setPage: CardActions['setPage'];
  busy: boolean;
}

/** How long "Đã lưu." stays in the corner of the block. */
const SAVED_MS = 4000;

export function BackgroundBlock({ page, connected, run, setPage, busy }: Props) {
  const { t } = useTranslation();
  // "Đã lưu." belongs to this block, in its top-right corner, not to the top of the page.
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    if (!saved) return undefined;
    const timer = window.setTimeout(() => setSaved(false), SAVED_MS);
    return () => window.clearTimeout(timer);
  }, [saved]);
  const bg = page.background;
  const fixedCard = connected.find((c) => c.id === bg.provider) ?? null;
  const label = (id: string | null) => connected.find((c) => c.id === id)?.label ?? id ?? '';

  function save(next: { auto: boolean; provider: string | null; model: string | null; effort: string | null }) {
    setSaved(false);
    void run(async () => setPage(await setBackground(next))).then(setSaved);
  }

  return (
    <section className="md-section" aria-labelledby="md-bg-title">
      <div className="md-sec-head">
        <h3 id="md-bg-title">{t('models.background.title')}</h3>
        <span className="md-saved ok-text" role="status" aria-live="polite">
          {saved ? t('models.saved') : ''}
        </span>
      </div>
      <p className="muted">{t('models.background.help')}</p>
      {connected.length === 0 ? (
        <p className="muted">{t('models.background.needOne')}</p>
      ) : (
        <div className="md-bg">
          <fieldset className="md-radios">
            <legend className="visually-hidden">{t('models.background.title')}</legend>
            <label className="md-check">
              <input
                type="radio"
                name="md-bg-mode"
                checked={bg.auto}
                disabled={busy}
                onChange={() => save({ auto: true, provider: null, model: null, effort: bg.effort })}
              />
              <span>{t('models.background.auto')}</span>
            </label>
            <label className="md-check">
              <input
                type="radio"
                name="md-bg-mode"
                checked={!bg.auto}
                disabled={busy}
                onChange={() =>
                  save({ auto: false, provider: bg.provider ?? page.main ?? connected[0]?.id ?? null, model: null, effort: bg.effort })
                }
              />
              <span>{t('models.background.fixed')}</span>
            </label>
          </fieldset>
          {bg.auto ? (
            <>
              <p className="muted small">{t('models.background.autoHelp')}</p>
              <p className="small">
                {bg.picks && (bg.picks.light || bg.picks.mid)
                  ? t('models.background.picks', {
                      light: bg.picks.light || t('models.background.pickNone'),
                      mid: bg.picks.mid || t('models.background.pickNone'),
                    })
                  : t('models.background.picksNone')}
              </p>
            </>
          ) : (
            <div className="md-chips">
              <label className="md-effort">
                <span>{t('models.background.card')}</span>
                <select
                  aria-label={t('models.background.pickCard')}
                  value={bg.provider ?? ''}
                  disabled={busy}
                  onChange={(e) => save({ auto: false, provider: e.target.value || null, model: null, effort: bg.effort })}
                >
                  {!fixedCard && <option value="">{t('models.background.pickCard')}</option>}
                  {connected.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.label}
                    </option>
                  ))}
                </select>
              </label>
              {fixedCard && (
                <ModelChip
                  cardId={fixedCard.id}
                  cardLabel={fixedCard.label}
                  value={bg.model}
                  defaultModel={fixedCard.model ?? fixedCard.default_model}
                  names={fixedCard.kind === 'gateway' ? fixedCard.custom_models : undefined}
                  disabled={busy}
                  onPick={(model) => save({ auto: false, provider: fixedCard.id, model, effort: bg.effort })}
                />
              )}
            </div>
          )}
          <div className="md-chips">
            <EffortSelect
              cardLabel={t('models.background.title')}
              value={bg.effort}
              disabled={busy}
              onPick={(effort) => save({ auto: bg.auto, provider: bg.auto ? null : bg.provider, model: bg.auto ? null : bg.model, effort })}
            />
          </div>
          {bg.running_provider && (
            <p className="md-running small">
              {bg.running_model
                ? t('models.background.running', { name: label(bg.running_provider), model: bg.running_model })
                : t('models.background.runningCard', { name: label(bg.running_provider) })}
            </p>
          )}
        </div>
      )}
    </section>
  );
}
