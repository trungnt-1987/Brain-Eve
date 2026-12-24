// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Kết nối MCP" (M12, owner 03/12). Messaging channels and webhooks are screens of their own in
// the menu group "Học và kết nối" now; this screen keeps the MCP servers, in two tabs:
// "Đang kết nối" (/connections, the servers added) and "Thư viện MCP" (/connections/library, the
// official servers to add in one step). The first tab carries the number of servers, and a red dot
// when an enabled server failed, so the problem shows from the library tab too.
import { Library, Plug } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, Navigate, useNavigate, useParams } from 'react-router';

import { PhoneTabs } from '../../ui/phoneKit';
import { usePhone } from '../../ui/usePhone';
import type { ServerInfo } from '../mcp/api';
import { ConnectionsPage } from '../mcp/ConnectionsPage';
import './connect.css';

export const CONNECT_TABS = [
  { id: 'mine', path: '/connections', icon: Plug },
  { id: 'library', path: '/connections/library', icon: Library },
] as const;

export type ConnectTab = (typeof CONNECT_TABS)[number]['id'];

export function ConnectPage() {
  const { tab } = useParams();
  if (tab === undefined) return <ConnectTabs current="mine" />;
  if (tab === 'library') return <ConnectTabs current="library" />;
  return <Navigate to="/connections" replace />;
}

function ConnectTabs({ current }: { current: ConnectTab }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const navigate = useNavigate();
  const [servers, setServers] = useState<ServerInfo[] | null>(null);
  const failed = (servers ?? []).some((s) => s.enabled && s.last_error);

  if (phone) {
    return (
      <section className="page">
        <PhoneTabs
          label={t('connect.tabs')}
          value={current}
          onChange={(id) => void navigate(CONNECT_TABS.find((tab) => tab.id === id)?.path ?? '/connections', { replace: true })}
          tabs={CONNECT_TABS.map(({ id }) => ({
            id,
            label: t(`connect.tab.${id}`),
            count: id === 'mine' && servers ? servers.length : null,
            alert: id === 'mine' && failed,
          }))}
        />
        <ConnectionsPage key={current} view={current} onServers={setServers} />
      </section>
    );
  }

  return (
    <div className="page cn-page">
      <nav className="cn-tabs" aria-label={t('connect.tabs')}>
        {CONNECT_TABS.map(({ id, path, icon: Icon }) => {
          const name = t(`connect.tab.${id}`);
          const count = id === 'mine' && servers ? servers.length : null;
          const dot = id === 'mine' && failed;
          return (
            <Link
              key={id}
              to={path}
              aria-current={id === current ? 'page' : undefined}
              aria-label={dot ? `${name} (${t('connect.attention')})` : undefined}
            >
              <Icon aria-hidden="true" />
              {name}
              {count !== null && (
                <>
                  {' '}
                  <span className="seg-count">{count}</span>
                </>
              )}
              {dot && <span className="cn-dot" aria-hidden="true" />}
            </Link>
          );
        })}
      </nav>
      <ConnectionsPage view={current} onServers={setServers} />
    </div>
  );
}
