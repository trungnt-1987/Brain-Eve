// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
import { type FormEvent, useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import type { ToolLevel } from '../../chat/socket';
import {
  createServer,
  deleteServer,
  disablePlugin,
  enablePlugin,
  listPlugins,
  listServers,
  listTools,
  parsePairs,
  patchTool,
  type PluginInfo,
  refreshServer,
  rescanPlugins,
  type ServerInfo,
  startOAuth,
  type ToolInfo,
} from './api';

const LEVELS: ToolLevel[] = ['readonly', 'safe', 'full'];

/** Tools, plugins and external MCP servers (UI-02, EVE-025..027). */
export function ToolsPanel() {
  const { t } = useTranslation();
  const [tools, setTools] = useState<ToolInfo[]>([]);
  const [plugins, setPlugins] = useState<PluginInfo[]>([]);
  const [servers, setServers] = useState<ServerInfo[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const [toolRows, pluginRows, serverRows] = await Promise.all([
      listTools(),
      listPlugins(),
      listServers(),
    ]);
    setTools(toolRows);
    setPlugins(pluginRows);
    setServers(serverRows);
  }, []);

  useEffect(() => {
    let active = true;
    Promise.all([listTools(), listPlugins(), listServers()])
      .then(([toolRows, pluginRows, serverRows]) => {
        if (!active) return;
        setTools(toolRows);
        setPlugins(pluginRows);
        setServers(serverRows);
      })
      .catch(() => {
        if (active) setError(t('tools.loadFailed'));
      });
    return () => {
      active = false;
    };
  }, [t]);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      await load();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t('tools.loadFailed'));
    } finally {
      setBusy(false);
    }
  }

  function enable(plugin: PluginInfo) {
    if (!window.confirm(t('tools.plugins.warn', { id: plugin.id }))) return;
    void run(() => enablePlugin(plugin.id));
  }

  async function connectOAuth(server: ServerInfo) {
    await run(async () => {
      const { authorization_url } = await startOAuth(server.id);
      window.open(authorization_url, '_blank', 'noopener,noreferrer');
    });
  }

  return (
    <div className="tools-panel">
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      <section aria-labelledby="tools-title">
        <h2 id="tools-title">{t('tools.title')}</h2>
        <p className="muted">{t('tools.levelsHelp')}</p>
        <table>
          <thead>
            <tr>
              <th>{t('tools.name')}</th>
              <th>{t('tools.source')}</th>
              <th>{t('tools.level')}</th>
              <th>{t('tools.enabled')}</th>
            </tr>
          </thead>
          <tbody>
            {tools.map((tool) => (
              <tr key={tool.name}>
                <td title={tool.description}>{tool.name}</td>
                <td>{tool.source}</td>
                <td>
                  <select
                    aria-label={t('tools.levelOf', { name: tool.name })}
                    value={tool.level}
                    disabled={busy}
                    onChange={(e) =>
                      void run(() =>
                        patchTool(tool.name, {
                          level:
                            e.target.value === tool.default_level
                              ? null
                              : (e.target.value as ToolLevel),
                        }),
                      )
                    }
                  >
                    {LEVELS.map((level) => (
                      <option key={level} value={level}>
                        {t(`tools.levels.${level}`)}
                      </option>
                    ))}
                  </select>
                </td>
                <td>
                  <input
                    type="checkbox"
                    aria-label={t('tools.enabledOf', { name: tool.name })}
                    checked={tool.enabled}
                    disabled={busy}
                    onChange={(e) => void run(() => patchTool(tool.name, { enabled: e.target.checked }))}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section aria-labelledby="plugins-title">
        <h2 id="plugins-title">{t('tools.plugins.title')}</h2>
        <button type="button" disabled={busy} onClick={() => void run(rescanPlugins)}>
          {t('tools.plugins.rescan')}
        </button>
        {plugins.length === 0 && <p className="muted">{t('tools.plugins.none')}</p>}
        <ul className="cards">
          {plugins.map((plugin) => (
            <li key={plugin.id}>
              <strong>{plugin.name ?? plugin.id}</strong> {plugin.version && <span>v{plugin.version}</span>}{' '}
              <span className={`badge badge-${plugin.status}`}>{t(`tools.plugins.status.${plugin.status}`)}</span>
              {plugin.description && <p>{plugin.description}</p>}
              {plugin.error && <p className="error">{plugin.error}</p>}
              {plugin.tools.length > 0 && (
                <p className="muted">
                  {plugin.tools.map((tool) => `${tool.name} (${t(`tools.levels.${tool.level}`)})`).join(', ')}
                </p>
              )}
              {plugin.status === 'on' ? (
                <button type="button" disabled={busy} onClick={() => void run(() => disablePlugin(plugin.id))}>
                  {t('tools.plugins.disable')}
                </button>
              ) : (
                plugin.status !== 'invalid' && (
                  <button type="button" disabled={busy} onClick={() => enable(plugin)}>
                    {plugin.status === 'changed' ? t('tools.plugins.approve') : t('tools.plugins.enable')}
                  </button>
                )
              )}
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="servers-title">
        <h2 id="servers-title">{t('tools.servers.title')}</h2>
        <ul className="cards">
          {servers.map((server) => (
            <li key={server.id}>
              <strong>{server.name}</strong> <code>{server.id}</code> · {server.transport} ·{' '}
              {t(`tools.levels.${server.default_level}`)}
              <p className="muted">
                {server.transport === 'stdio'
                  ? [server.command, ...server.args].join(' ')
                  : server.url}
                {server.env_keys.length > 0 && ` · env: ${server.env_keys.join(', ')}`}
                {server.header_keys.length > 0 && ` · headers: ${server.header_keys.join(', ')}`}
              </p>
              <p>
                {t('tools.servers.toolCount', { count: server.tools.length })}
                {server.oauth &&
                  ` · ${server.oauth_connected ? t('tools.servers.oauthOk') : t('tools.servers.oauthNeeded')}`}
              </p>
              {server.last_error && <p className="error">{server.last_error}</p>}
              <button type="button" disabled={busy} onClick={() => void run(() => refreshServer(server.id))}>
                {t('tools.servers.refresh')}
              </button>
              {server.oauth && (
                <button type="button" disabled={busy} onClick={() => void connectOAuth(server)}>
                  {t('tools.servers.connect')}
                </button>
              )}
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  if (window.confirm(t('tools.servers.confirmDelete', { id: server.id }))) {
                    void run(() => deleteServer(server.id));
                  }
                }}
              >
                {t('tools.servers.delete')}
              </button>
            </li>
          ))}
        </ul>
        <AddServer busy={busy} onSubmit={(body) => run(() => createServer(body))} />
      </section>
    </div>
  );
}

function AddServer({
  busy,
  onSubmit,
}: {
  busy: boolean;
  onSubmit: (body: Parameters<typeof createServer>[0]) => Promise<void>;
}) {
  const { t } = useTranslation();
  const [id, setId] = useState('');
  const [name, setName] = useState('');
  const [transport, setTransport] = useState<'stdio' | 'http'>('stdio');
  const [command, setCommand] = useState('');
  const [args, setArgs] = useState('');
  const [env, setEnv] = useState('');
  const [url, setUrl] = useState('');
  const [headers, setHeaders] = useState('');
  const [oauth, setOauth] = useState(false);
  const [level, setLevel] = useState<ToolLevel>('full');
  const [trust, setTrust] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const config =
      transport === 'stdio'
        ? {
            command,
            args: args.split('\n').map((a) => a.trim()).filter(Boolean),
            env: parsePairs(env),
          }
        : { url, headers: parsePairs(headers, ':'), oauth };
    await onSubmit({
      id,
      name: name || id,
      transport,
      enabled: true,
      default_level: level,
      trust_annotations: trust,
      config,
    });
    setEnv('');
    setHeaders('');
  }

  return (
    <form className="add-server" onSubmit={(e) => void submit(e)} aria-label={t('tools.servers.add')}>
      <h3>{t('tools.servers.add')}</h3>
      <label>
        {t('tools.servers.id')}
        <input value={id} required pattern="[a-z][a-z0-9_]{0,23}" onChange={(e) => setId(e.target.value)} />
      </label>
      <label>
        {t('tools.servers.name')}
        <input value={name} maxLength={100} onChange={(e) => setName(e.target.value)} />
      </label>
      <label>
        {t('tools.servers.transport')}
        <select value={transport} onChange={(e) => setTransport(e.target.value as 'stdio' | 'http')}>
          <option value="stdio">stdio</option>
          <option value="http">HTTP</option>
        </select>
      </label>
      {transport === 'stdio' ? (
        <>
          <label>
            {t('tools.servers.command')}
            <input value={command} required onChange={(e) => setCommand(e.target.value)} />
          </label>
          <label>
            {t('tools.servers.args')}
            <textarea rows={2} value={args} onChange={(e) => setArgs(e.target.value)} />
          </label>
          <label>
            {t('tools.servers.env')}
            <textarea rows={2} value={env} autoComplete="off" onChange={(e) => setEnv(e.target.value)} />
          </label>
        </>
      ) : (
        <>
          <label>
            URL
            <input type="url" value={url} required onChange={(e) => setUrl(e.target.value)} />
          </label>
          <label>
            {t('tools.servers.headers')}
            <textarea rows={2} value={headers} autoComplete="off" onChange={(e) => setHeaders(e.target.value)} />
          </label>
          <label className="inline">
            <input type="checkbox" checked={oauth} onChange={(e) => setOauth(e.target.checked)} />
            OAuth 2.1
          </label>
        </>
      )}
      <label>
        {t('tools.servers.defaultLevel')}
        <select value={level} onChange={(e) => setLevel(e.target.value as ToolLevel)}>
          {LEVELS.map((l) => (
            <option key={l} value={l}>
              {t(`tools.levels.${l}`)}
            </option>
          ))}
        </select>
      </label>
      <label className="inline">
        <input type="checkbox" checked={trust} onChange={(e) => setTrust(e.target.checked)} />
        {t('tools.servers.trust')}
      </label>
      <p className="muted">{t('tools.servers.warning')}</p>
      <button type="submit" disabled={busy || !id}>
        {t('tools.servers.save')}
      </button>
    </form>
  );
}
