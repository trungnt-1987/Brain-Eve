// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Which Brain this page shows and the list of Brains (EVE-092, ADR 0012). The Brain comes from
// the page URL (/b/<id>/...), so two tabs can show two Brains. A URL without an id, or with an
// id that is gone, opens the default Brain. Every API call then carries the id (api.ts).
import { createContext, type ReactNode, useCallback, useContext, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { setBrain } from '../api';
import { type BrainInfo, brainInPath, type BrainList, listBrains, withoutBrain } from './api';

export interface BrainsValue {
  current: BrainInfo;
  brains: BrainInfo[];
  maxBrains: number;
  /** Ask the server again (after a change on the Brains screen). */
  reload: () => Promise<void>;
}

const BrainsContext = createContext<BrainsValue | null>(null);

export function useBrains(): BrainsValue {
  const value = useContext(BrainsContext);
  if (value === null) throw new Error('useBrains outside BrainsProvider');
  return value;
}

/** The context, or null outside the provider (screens that also render in tests alone). */
export function useBrainsOptional(): BrainsValue | null {
  return useContext(BrainsContext);
}

/** The context without loading it from the server (tests, and screens that render one Brain). */
export function BrainsValueProvider({ value, children }: { value: BrainsValue; children: ReactNode }) {
  return <BrainsContext.Provider value={value}>{children}</BrainsContext.Provider>;
}

type Load = { kind: 'loading' } | { kind: 'failed' } | { kind: 'ready'; list: BrainList; current: string };

function choose(list: BrainList): string | null {
  const wanted = brainInPath(window.location.pathname);
  const found = list.brains.find((b) => b.id === wanted);
  const chosen = found ?? list.brains.find((b) => b.is_default) ?? list.brains[0];
  if (chosen === undefined) return null;
  if (chosen.id !== wanted) {
    // Put the Brain in the address bar, keeping the screen the owner asked for.
    const rest = withoutBrain(window.location.pathname);
    const url = `/b/${chosen.id}${rest === '/' ? '' : rest}${window.location.search}${window.location.hash}`;
    window.history.replaceState(window.history.state, '', url);
  }
  return chosen.id;
}

export function BrainsProvider({ children }: { children: (brainId: string) => ReactNode }) {
  const { t } = useTranslation();
  const [load, setLoad] = useState<Load>({ kind: 'loading' });

  useEffect(() => {
    let active = true;
    listBrains()
      .then((list) => {
        if (!active) return;
        const current = choose(list);
        if (current === null) {
          setLoad({ kind: 'failed' });
          return;
        }
        setBrain(current); // before any screen asks the API for data
        setLoad({ kind: 'ready', list, current });
      })
      .catch(() => {
        if (active) setLoad({ kind: 'failed' });
      });
    return () => {
      active = false;
    };
  }, []);

  const reload = useCallback(async () => {
    const list = await listBrains();
    setLoad((old) => (old.kind === 'ready' ? { ...old, list } : old));
  }, []);

  if (load.kind === 'loading') {
    return (
      <p className="auth-loading" role="status">
        {t('common.loading')}
      </p>
    );
  }
  if (load.kind === 'failed') {
    return (
      <div className="auth-loading" role="alert">
        <p>{t('brains.loadFailed')}</p>
        <button type="button" className="secondary" onClick={() => window.location.reload()}>
          {t('brains.retry')}
        </button>
      </div>
    );
  }
  const current = load.list.brains.find((b) => b.id === load.current);
  if (current === undefined) {
    // The Brain open in this tab is gone (another tab): start again on the default one.
    window.location.assign('/');
    return null;
  }
  const value: BrainsValue = { current, brains: load.list.brains, maxBrains: load.list.max_brains, reload };
  return <BrainsContext.Provider value={value}>{children(load.current)}</BrainsContext.Provider>;
}
