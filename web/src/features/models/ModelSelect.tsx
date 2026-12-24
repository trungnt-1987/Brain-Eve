// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// A Model menu: "follow the order of use" or one connected provider, its default model or one of
// its models. Used by Trợ lý (each assistant, Eve Core) and the security-audit panel (2F).
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { listProviders, type ProviderInfo } from '../../api';
import '../partners/i18n';

const SEP = '\u0001';

/** Providers for the Model menus, read once per panel. */
export function useProviders(): ProviderInfo[] {
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  useEffect(() => {
    let live = true;
    listProviders()
      .then((list) => live && setProviders(list.providers.filter((p) => p.configured)))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);
  return providers;
}

export function ModelSelect({
  id,
  providers,
  provider,
  model,
  onChange,
  emptyLabel,
  labelledBy,
}: {
  id: string;
  providers: ProviderInfo[];
  provider: string;
  model: string;
  onChange: (provider: string, model: string) => void;
  emptyLabel: string;
  /** The id of a heading that names the choice, where no label of its own stands beside it. */
  labelledBy?: string;
}) {
  const { t } = useTranslation();
  const value = provider ? `${provider}${SEP}${model}` : '';
  const known = providers.some((p) => p.id === provider && (!model || (p.models ?? [p.default_model]).includes(model)));
  return (
    <select
      id={id}
      aria-labelledby={labelledBy}
      value={value}
      onChange={(e) => {
        const [p = '', m = ''] = e.target.value.split(SEP);
        onChange(p, m);
      }}
    >
      <option value="">{emptyLabel}</option>
      {provider && !known && <option value={value}>{model ? `${provider} · ${model}` : provider}</option>}
      {providers.map((p) => (
        <optgroup key={p.id} label={p.label}>
          <option value={`${p.id}${SEP}`}>{t('partners.agent.modelDefaultOf', { label: p.label })}</option>
          {(p.models ?? []).map((m) => (
            <option key={m} value={`${p.id}${SEP}${m}`}>
              {m}
            </option>
          ))}
        </optgroup>
      ))}
    </select>
  );
}

