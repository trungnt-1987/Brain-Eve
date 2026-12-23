// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Đang kết nối" as a row of sub-tabs, one tab per connection (v0.1.19, Trung 19/12): GitHub,
// Meta, Threads, Google Workspace and every MCP server added. The cards used to share one grid,
// which overflowed when Meta had many Pages. Now the tab bar names the connections and the card
// of the chosen one fills the width below it.
//
// How it fits the cards: a card decides by itself whether it exists (the Meta card shows nothing
// until a Page is connected). So each card wraps its own markup in <ConnTab>; the tab registers
// when the card renders and leaves when it does not. Outside a <ConnTabs> frame (the library
// view) <ConnTab> only passes its children through.
//
// On a phone (v0.1.29) every connection is one row of a list, and its card opens in a sheet.
import {
  createContext,
  type KeyboardEvent,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import { useTranslation } from 'react-i18next';

import { PhoneItem } from '../../ui/phoneKit';
import { Sheet } from '../../ui/Sheet';
import { useKept } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { ConnLogo } from './ConnLogo';

export type ConnState = 'ok' | 'off' | 'error';

interface TabInfo {
  id: string;
  order: number;
  label: string;
  logo: string;
  state: ConnState;
}

interface Registry {
  register: (info: TabInfo) => void;
  unregister: (id: string) => void;
  /** Show the card of this tab. */
  choose: (id: string) => void;
}

const RegistryContext = createContext<Registry | null>(null);
const ActiveContext = createContext<string | null>(null);

function sameTab(a: TabInfo, b: TabInfo): boolean {
  return a.order === b.order && a.label === b.label && a.logo === b.logo && a.state === b.state;
}

/** The frame: the tab bar on top, the cards (each inside its own <ConnTab>) below. */
export function ConnTabs({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const [tabs, setTabs] = useState<TabInfo[]>([]);
  const [chosen, setChosen] = useState<string | null>(null);
  const buttons = useRef<Record<string, HTMLButtonElement | null>>({});

  const register = useCallback((info: TabInfo) => {
    setTabs((now) => {
      const at = now.findIndex((x) => x.id === info.id);
      const old = at >= 0 ? now[at] : undefined;
      if (old && sameTab(old, info)) return now;
      const next = at >= 0 ? now.map((x) => (x.id === info.id ? info : x)) : [...now, info];
      return next.sort((a, b) => a.order - b.order || a.label.localeCompare(b.label));
    });
  }, []);
  const unregister = useCallback((id: string) => {
    setTabs((now) => (now.some((x) => x.id === id) ? now.filter((x) => x.id !== id) : now));
  }, []);
  const registry = useMemo(() => ({ register, unregister, choose: setChosen }), [register, unregister]);

  // The chosen tab may be gone (a server deleted, a Page removed): the first one takes over.
  const current = tabs.some((x) => x.id === chosen) ? chosen : (tabs[0]?.id ?? null);

  function onKey(e: KeyboardEvent<HTMLButtonElement>, index: number) {
    const last = tabs.length - 1;
    const to =
      e.key === 'ArrowRight' ? (index === last ? 0 : index + 1)
      : e.key === 'ArrowLeft' ? (index === 0 ? last : index - 1)
      : e.key === 'Home' ? 0
      : e.key === 'End' ? last
      : -1;
    if (to < 0) return;
    e.preventDefault();
    const id = tabs[to]?.id;
    if (!id) return;
    setChosen(id);
    buttons.current[id]?.focus();
  }

  return (
    <RegistryContext.Provider value={registry}>
      <ActiveContext.Provider value={current}>
        <div className="conn-frame">
          {tabs.length > 0 && (
            <div className="conn-subtabs" role="tablist" aria-label={t('connections.subtabs')}>
              {tabs.map((tab, index) => {
                const on = tab.id === current;
                return (
                  <button
                    key={tab.id}
                    ref={(el) => {
                      buttons.current[tab.id] = el;
                    }}
                    type="button"
                    role="tab"
                    id={`conn-tab-${tab.id}`}
                    aria-controls={`conn-panel-${tab.id}`}
                    aria-selected={on}
                    tabIndex={on ? 0 : -1}
                    className="conn-subtab"
                    onClick={() => setChosen(tab.id)}
                    onKeyDown={(e) => onKey(e, index)}
                  >
                    <ConnLogo id={tab.logo} className="conn-subtab-logo" />
                    <span className="conn-subtab-name">{tab.label}</span>
                    <i className={`conn-dot conn-dot-${tab.state}`} aria-hidden="true" />
                  </button>
                );
              })}
            </div>
          )}
          <div className="conn-panels">{children}</div>
        </div>
      </ActiveContext.Provider>
    </RegistryContext.Provider>
  );
}

interface ConnTabProps {
  id: string;
  /** Tabs sort by this first: GitHub 10, Meta 20, Threads 30, Google 40, MCP servers 100. */
  order: number;
  label: string;
  /** The id of the logo (ConnLogo); no logo of its own gives the plug. */
  logo: string;
  state?: ConnState;
  /** Phone: the second line of the row, and the small button drawn at its right ("Kết nối"). */
  sub?: string;
  pill?: string;
  /** Phone: the card waits for a press (a sign-in just came back): its sheet opens by itself. */
  waiting?: boolean;
  /** A form is open in the card: turned upright, a phone opens its sheet. */
  editing?: boolean;
  /** Phone: the sheet opens or closes. */
  onSheet?: (open: boolean) => void;
  /** The card; a function gets what closes the sheet it is in (nothing to close on a computer). */
  children: ReactNode | ((close: () => void) => ReactNode);
}

const nothing = () => undefined;

/** One connection: its tab, and its card as the panel of that tab. */
export function ConnTab(props: ConnTabProps) {
  const phone = usePhone();
  return phone ? <ConnRow {...props} /> : <ConnPanel {...props} />;
}

function ConnRow({ id, label, logo, state = 'ok', sub, pill, waiting = false, onSheet, children }: ConnTabProps) {
  const [open, setOpen] = useKept(`conn.${id}.open`, waiting);
  function turn(on: boolean) {
    setOpen(on);
    onSheet?.(on);
  }
  return (
    <PhoneItem
      mark={<ConnLogo id={logo} className="conn-ph-logo" />}
      title={label}
      sub={sub}
      className={state === 'error' ? 'bad' : undefined}
      onOpen={() => turn(true)}
      right={
        pill ? (
          <span className="ph-pill" aria-hidden="true">
            {pill}
          </span>
        ) : undefined
      }
      go={!pill}
    >
      {open ? (
        <Sheet title={label} tall className="fold conn-sheet" onClose={() => turn(false)}>
          <div className="sheet-text ph-one">{typeof children === 'function' ? children(() => turn(false)) : children}</div>
        </Sheet>
      ) : null}
    </PhoneItem>
  );
}

function ConnPanel({ id, order, label, logo, state = 'ok', editing = false, children }: ConnTabProps) {
  const registry = useContext(RegistryContext);
  const active = useContext(ActiveContext);
  // A phone on its side: the connection whose sheet was open is the one shown, and a card with a form
  // the person started opens its sheet when the phone is upright again.
  const [open, setOpen] = useKept(`conn.${id}.open`, false);
  const [turned] = useState(open);
  useEffect(() => {
    if (editing) setOpen(true);
  }, [editing, setOpen]);
  const shown = useRef(false);
  useEffect(() => {
    if (turned) registry?.choose(id);
  }, [turned, registry, id]);
  useEffect(() => {
    if (shown.current && active !== id) setOpen(false);
    shown.current = active === id;
  }, [active, id, setOpen]);

  useEffect(() => {
    if (!registry) return undefined;
    registry.register({ id, order, label, logo, state });
    return () => registry.unregister(id);
  }, [registry, id, order, label, logo, state]);

  const card = typeof children === 'function' ? children(nothing) : children;
  if (!registry) return <>{card}</>;
  return (
    <div
      role="tabpanel"
      id={`conn-panel-${id}`}
      aria-labelledby={`conn-tab-${id}`}
      className="conn-tabpanel"
      hidden={active !== id}
      onInputCapture={() => setOpen(true)}
    >
      {card}
    </div>
  );
}
