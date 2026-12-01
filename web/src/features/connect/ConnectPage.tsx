// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Kết nối" (M9.2 UI review G2, owner 30/11): MCP servers, messaging channels and webhooks all
// link Eve with systems outside, so they are three tabs of one screen instead of three rows of
// the menu. Each tab has its own address (/connections, /connections/channels,
// /connections/webhooks); the old /channels and /webhooks send to their tab. A tab whose
// connections need a look (a channel the Overview flags, an MCP server that failed) carries a
// red dot, so a problem is not hidden behind a tab that is not open.
import { Plug, Send, Webhook } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, Navigate, useParams } from 'react-router';

import { request } from '../../api';
import { channelHealth } from '../../overview/data';
import { ChannelsPage } from '../channels/ChannelsPage';
import type { ChannelInfo } from '../channels/api';
import type { ServerInfo } from '../mcp/api';
import { ConnectionsPage } from '../mcp/ConnectionsPage';
import { WebhooksPage } from '../tasks/WebhooksPage';
import './connect.css';

export const CONNECT_TABS = [
  { id: 'mcp', path: '/connections', icon: Plug },
  { id: 'channels', path: '/connections/channels', icon: Send },
  { id: 'webhooks', path: '/connections/webhooks', icon: Webhook },
] as const;

type TabId = (typeof CONNECT_TABS)[number]['id'];

/** Read again this often while the screen is open, so a fixed problem loses its dot. */
const RECHECK_MS = 60_000;

/** Tabs with something that needs a look; read in the background, so it is not activity. */
function useProblems(current: TabId): ReadonlySet<TabId> {
  const [problems, setProblems] = useState<ReadonlySet<TabId>>(new Set());
  useEffect(() => {
    let live = true;
    const bg = { background: true };
    const check = () =>
      Promise.all([
        request<ServerInfo[]>('GET', '/api/mcp/servers', undefined, bg).catch(() => []),
        request<ChannelInfo[]>('GET', '/api/channels', undefined, bg).catch(() => []),
      ]).then(([servers, channels]) => {
        if (!live) return;
        const next = new Set<TabId>();
        if (servers.some((s) => s.enabled && s.last_error)) next.add('mcp');
        if (channels.some((c) => channelHealth(c).state === 'attention')) next.add('channels');
        setProblems(next);
      });
    void check();
    const timer = window.setInterval(() => void check(), RECHECK_MS);
    return () => {
      live = false;
      window.clearInterval(timer);
    };
  }, [current]);
  return problems;
}

export function ConnectPage() {
  const { tab } = useParams();
  if (tab === 'mcp') return <Navigate to="/connections" replace />;
  const known = tab === undefined ? 'mcp' : CONNECT_TABS.find((c) => c.id === tab)?.id;
  if (known === undefined) return <Navigate to="/connections" replace />;
  const current: TabId = known;
  return <ConnectTabs current={current} />;
}

function ConnectTabs({ current }: { current: TabId }) {
  const { t } = useTranslation();
  const problems = useProblems(current);

  return (
    <div className="page cn-page">
      <nav className="cn-tabs" aria-label={t('connect.tabs')}>
        {CONNECT_TABS.map(({ id, path, icon: Icon }) => {
          const name = t(`connect.tab.${id}`);
          const dot = problems.has(id);
          return (
            <Link
              key={id}
              to={path}
              aria-current={id === current ? 'page' : undefined}
              aria-label={dot ? `${name} (${t('connect.attention')})` : undefined}
            >
              <Icon aria-hidden="true" />
              {name}
              {dot && <span className="cn-dot" aria-hidden="true" />}
            </Link>
          );
        })}
      </nav>
      {current === 'mcp' && <ConnectionsPage />}
      {current === 'channels' && <ChannelsPage />}
      {current === 'webhooks' && <WebhooksPage />}
    </div>
  );
}
