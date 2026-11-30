// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Kết nối" (M9.2 UI review G2, owner 30/11): MCP servers, messaging channels and webhooks all
// link Eve with systems outside, so they are three tabs of one screen instead of three rows of
// the menu. Each tab has its own address (/connections, /connections/channels,
// /connections/webhooks); the old /channels and /webhooks send to their tab.
import { Plug, Send, Webhook } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link, Navigate, useParams } from 'react-router';

import { ChannelsPage } from '../channels/ChannelsPage';
import { ConnectionsPage } from '../mcp/ConnectionsPage';
import { WebhooksPage } from '../tasks/WebhooksPage';
import './connect.css';

export const CONNECT_TABS = [
  { id: 'mcp', path: '/connections', icon: Plug },
  { id: 'channels', path: '/connections/channels', icon: Send },
  { id: 'webhooks', path: '/connections/webhooks', icon: Webhook },
] as const;

type TabId = (typeof CONNECT_TABS)[number]['id'];

export function ConnectPage() {
  const { t } = useTranslation();
  const { tab } = useParams();
  if (tab === 'mcp') return <Navigate to="/connections" replace />;
  const known = tab === undefined ? 'mcp' : CONNECT_TABS.find((c) => c.id === tab)?.id;
  if (known === undefined) return <Navigate to="/connections" replace />;
  const current: TabId = known;

  return (
    <div className="page cn-page">
      <nav className="cn-tabs" aria-label={t('connect.tabs')}>
        {CONNECT_TABS.map(({ id, path, icon: Icon }) => (
          <Link key={id} to={path} aria-current={id === current ? 'page' : undefined}>
            <Icon aria-hidden="true" />
            {t(`connect.tab.${id}`)}
          </Link>
        ))}
      </nav>
      {current === 'mcp' && <ConnectionsPage />}
      {current === 'channels' && <ChannelsPage />}
      {current === 'webhooks' && <WebhooksPage />}
    </div>
  );
}
