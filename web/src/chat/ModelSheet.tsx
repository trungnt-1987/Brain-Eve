// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Model of a chat on a phone (v0.1.29): the row under the chat box (ComposerTools) becomes the
// second line of the top bar (ModelName) and this sheet: the Model, the thinking level and how full
// the context is. Same choices, same rules.
import { Brain, ChevronDown, ChevronRight, Cpu, Gauge, ListOrdered, Search, Settings } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ActionSheet, Sheet, SheetRows } from '../ui/Sheet';
import {
  cardEffort,
  type ComposerToolsProps,
  contextShare,
  DEFAULT_EFFORT,
  EFFORT_LEVELS,
  modelsOf,
  prettyModel,
  rowName,
  shownModel,
} from './ComposerTools';

type Chosen = Pick<ComposerToolsProps, 'providers' | 'defaultProvider' | 'provider' | 'model' | 'own'>;

/** The words for the Model that answers now, as on the button of a computer. */
export function useModelName(props: Chosen): { name: string; ready: boolean; pinned: boolean } {
  const { t } = useTranslation();
  const { current, chosen, pinned } = shownModel(props);
  const connected = props.providers.some((e) => e.configured);
  const name =
    props.providers.length === 0
      ? t('chat.model.label')
      : !connected
        ? t('chat.model.notConnected')
        : chosen
          ? prettyModel(chosen)
          : (current?.label ?? t('chat.model.label'));
  return { name, ready: Boolean(current?.configured), pinned };
}

export function ModelName(props: Chosen) {
  const { t } = useTranslation();
  const { name, ready, pinned } = useModelName(props);
  return (
    <>
      <i className={`cx-ph-dot${ready ? ' ready' : ''}`} aria-hidden="true" />
      {name}
      {pinned && <span className="visually-hidden">, {t('chat.model.pinned')}</span>}
    </>
  );
}

/** Up to this many models are listed at once, without a search box. */
const FEW = 8;

export function ModelSheet({ onClose, ...props }: ComposerToolsProps & { onClose: () => void }) {
  const { t } = useTranslation();
  const { providers, defaultProvider, provider, onPick, effort, baseEffort, onEffort, used, disabled, locale } = props;
  const { current, chosen } = shownModel(props);
  const following = !provider;
  const ready = providers.filter((e) => e.configured);
  const many = ready.reduce((sum, e) => sum + modelsOf(e).length, 0) > FEW;
  const [filter, setFilter] = useState('');
  const [unfolded, setUnfolded] = useState(current?.id ?? '');
  const [levels, setLevels] = useState(false);

  const query = filter.trim().toLowerCase();
  const main = ready.find((e) => e.id === defaultProvider);
  const own = baseEffort !== undefined ? baseEffort : cardEffort(current);
  const level = effort ?? own;
  const levelName = level ? t(`chat.effort.levels.${level}`) : t('chat.effort.providerDefault');
  const share = contextShare(used, current?.context_window ?? 0, locale);
  const pick = (id: string, model: string) => {
    onPick(id, model);
    onClose();
  };

  const groups = ready
    .map((e) => {
      const all = modelsOf(e);
      if (!many) return { card: e, open: true, models: all };
      if (!query) return { card: e, open: unfolded === e.id, models: unfolded === e.id ? all : [] };
      const named = e.label.toLowerCase().includes(query) || e.id.includes(query);
      return { card: e, open: true, models: named ? all : all.filter((m) => m.toLowerCase().includes(query)) };
    })
    .filter((g) => !query || g.models.length > 0);

  return (
    <>
      <Sheet title={t('chat.phone.model')} tall={many} onClose={onClose}>
        {many && (
          <label className="ph-find">
            <Search aria-hidden="true" />
            <input
              type="search"
              value={filter}
              aria-label={t('chat.model.search')}
              placeholder={t('chat.model.search')}
              onChange={(event) => setFilter(event.target.value)}
            />
          </label>
        )}
        <SheetRows
          onClose={onClose}
          items={[
            ...(ready.length === 0 ? [{ note: t('chat.model.none') }] : []),
            ...(main && !query
              ? [
                  {
                    icon: ListOrdered,
                    label: t('chat.model.followOrder'),
                    sub: t('chat.model.mainIs', { name: main.label, model: rowName(main.default_model) }),
                    checked: following,
                    disabled,
                    onSelect: () => onPick('', ''),
                  },
                ]
              : []),
            ...(query && groups.length === 0 ? [{ note: t('chat.model.noMatch') }] : []),
          ]}
        />
        {groups.map((g) => (
          <div key={g.card.id} role="group" aria-label={g.card.label}>
            {many ? (
              <button
                type="button"
                className="sheet-sub ph-fold-head"
                aria-expanded={g.open}
                onClick={() => setUnfolded((was) => (was === g.card.id ? '' : g.card.id))}
              >
                {g.card.label}
                {g.card.id === defaultProvider && <em>MAIN</em>}
                {g.open ? <ChevronDown aria-hidden="true" /> : <ChevronRight aria-hidden="true" />}
              </button>
            ) : (
              <h3 className="sheet-sub">{g.card.label}</h3>
            )}
            <SheetRows
              onClose={onClose}
              items={g.models.map((m) => ({
                id: m,
                icon: Cpu,
                label: prettyModel(m),
                checked: !following && g.card.id === current?.id && m === chosen,
                disabled,
                onSelect: () => pick(g.card.id, m === g.card.default_model ? '' : m),
              }))}
            />
          </div>
        ))}
        <SheetRows
          onClose={onClose}
          items={[
            '-',
            {
              icon: Brain,
              label: t('chat.phone.effort', { level: levelName }),
              sub: current && !current.effort ? t('chat.effort.locked', { provider: current.label }) : undefined,
              disabled: disabled || !current?.effort,
              stay: true,
              onSelect: () => setLevels(true),
            },
            {
              icon: Gauge,
              label: share ? t('chat.phone.context', { percent: share.percent }) : t('chat.phone.contextNone'),
              sub: share ? t('chat.phone.contextOf', { used: share.used, total: share.total }) : undefined,
            },
            { icon: Settings, label: t('chat.phone.models'), to: '/settings/models' },
          ]}
        />
      </Sheet>
      {levels && (
        <ActionSheet
          title={t('chat.effort.head')}
          onClose={() => setLevels(false)}
          items={[
            {
              id: 'card',
              label: t('chat.effort.fromCard', {
                level: own ? t(`chat.effort.levels.${own}`) : t('chat.effort.providerDefault'),
              }),
              checked: effort === null,
              onSelect: () => onEffort(null),
            },
            ...EFFORT_LEVELS.map((l) => ({
              id: l,
              label: t(`chat.effort.levels.${l}`),
              sub: l === DEFAULT_EFFORT ? t('chat.effort.recommended') : undefined,
              checked: effort === l,
              onSelect: () => onEffort(l),
            })),
          ]}
        />
      )}
    </>
  );
}
