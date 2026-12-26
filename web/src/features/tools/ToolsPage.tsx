// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Tools screen (EVE-103, round 6: B1-B3). Two tabs: every tool the MCP Hub offers, with its level
// and on/off switch, and the Python plugins in the server's plugins folder. Raising a tool to
// full needs the password or PIN (M12; TOTP before), turning a plugin on only the confirm box;
// the server enforces it (secret_required).
import { ListFilter, Puzzle, RefreshCw, Search } from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';

import { ApiError } from '../../api';
import type { ToolLevel } from '../../chat/socket';
import { TotpPrompt } from '../../components/TotpPrompt';
import { fold } from '../../notes/search';
import { PageNote } from '../../shell/phone/PhoneBar';
import { EmptyState } from '../../ui/EmptyState';
import { PhoneChips, PhoneItem, PhoneTabs } from '../../ui/phoneKit';
import { ActionSheet, Said } from '../../ui/Sheet';
import { useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { SandboxLine, useSandboxStatus } from '../audit/AuditPanel';
import {
  disablePlugin,
  enablePlugin,
  listPlugins,
  listTools,
  patchTool,
  type PluginInfo,
  rescanPlugins,
  type ToolInfo,
  type ToolPatch,
} from '../mcp/api';
import { SettingsHead } from '../settings/SettingsHead';
import { toolWords } from './labels';
import './tools.css';

const LEVELS: ToolLevel[] = ['readonly', 'safe', 'full'];
type Tab = 'tools' | 'plugins';
type Kind = 'builtin' | 'mcp' | 'plugin';

export function sourceKind(source: string): Kind {
  if (source.startsWith('mcp:')) return 'mcp';
  if (source.startsWith('plugin:')) return 'plugin';
  return 'builtin';
}

/** Same rule as the server: the change leaves the tool on at full while it was not before. */
export function needsTotp(tool: ToolInfo, patch: ToolPatch): boolean {
  const level = patch.level === undefined ? tool.level : (patch.level ?? tool.default_level);
  const on = patch.enabled ?? tool.enabled;
  const wasFull = tool.enabled && tool.level === 'full';
  return on && level === 'full' && !wasFull;
}

function errorText(err: unknown, fallback: string, t: (k: string) => string): string {
  if (err instanceof ApiError) {
    if (err.code === 'wrong_secret') return t('totp.wrongSecret');
    if (err.code === 'account_locked') return t('totp.locked');
    return err.message;
  }
  return fallback;
}

export function ToolsPage() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const sandbox = useSandboxStatus();
  const tab: Tab = params.get('tab') === 'plugins' ? 'plugins' : 'tools';
  const phone = usePhone();
  const [counts, setCounts] = useState<{ tools?: number; plugins?: number }>({});
  const countTools = useCallback((n: number) => setCounts((c) => (c.tools === n ? c : { ...c, tools: n })), []);
  const countPlugins = useCallback(
    (n: number) => setCounts((c) => (c.plugins === n ? c : { ...c, plugins: n })),
    [],
  );

  function select(next: Tab) {
    setParams(next === 'tools' ? {} : { tab: next }, { replace: true });
  }

  return (
    <section className="page tools-page">
      {phone && (
        <PhoneTabs
          label={t('nav.tools')}
          tabs={(['tools', 'plugins'] as const).map((id) => ({ id, label: t(`tools.tabs.${id}`), count: counts[id] }))}
          value={tab}
          onChange={select}
        />
      )}
      {!phone && (
        <div className="tools-toolbar">
          <div className="tabs" role="tablist" aria-label={t('nav.tools')}>
            {(['tools', 'plugins'] as const).map((id) => (
              <button
                key={id}
                type="button"
                role="tab"
                id={`tools-tab-${id}`}
                aria-selected={tab === id}
                aria-controls={`tools-panel-${id}`}
                className={tab === id ? 'on' : undefined}
                onClick={() => select(id)}
              >
                {t(`tools.tabs.${id}`)}
                {counts[id] !== undefined && <span className="seg-count">{counts[id]}</span>}
              </button>
            ))}
          </div>
        </div>
      )}
      <SandboxLine status={sandbox} />
      <div
        role="tabpanel"
        id={`tools-panel-${tab}`}
        aria-labelledby={phone ? undefined : `tools-tab-${tab}`}
        aria-label={phone ? t(`tools.tabs.${tab}`) : undefined}
      >
        {tab === 'tools' ? (
          <ToolsTab onCount={countTools} />
        ) : (
          <PluginsTab onCount={countPlugins} />
        )}
      </div>
    </section>
  );
}

interface Pending {
  tool: ToolInfo;
  patch: ToolPatch;
}

function ToolsTab({ onCount }: { onCount: (n: number) => void }) {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const [tools, setTools] = useState<ToolInfo[] | null>(null);
  const [error, setError] = useKeptNote<string | null>('tools.pending.error', null);
  const [busy, setBusy] = useState(false);
  const [query, setQuery] = useState('');
  const [kind, setKind] = useState<'all' | Kind>('all');
  const [level, setLevel] = useState<'all' | ToolLevel | 'off'>('all');
  const [pending, setPending] = useKept<Pending | null>('tools.pending', null);
  const [totpError, setTotpError] = useKeptNote<string | null>('tools.pending.totpError', null);
  const phone = usePhone();
  const [sources, setSources] = useState(false);
  const [opened, setOpened] = useState<string | null>(null);
  const detail = tools?.find((tool) => tool.name === opened) ?? null;

  useEffect(() => {
    let active = true;
    listTools()
      .then((rows) => {
        if (active) setTools(rows);
      })
      .catch(() => {
        if (active) setError(t('tools.loadFailed'));
      });
    return () => {
      active = false;
    };
  }, [t, setError]);

  useEffect(() => {
    if (tools) onCount(tools.length);
  }, [tools, onCount]);

  const shown = useMemo(() => {
    const q = fold(query.trim());
    return (tools ?? []).filter((tool) => {
      if (kind !== 'all' && sourceKind(tool.source) !== kind) return false;
      if (level === 'off' && tool.enabled) return false;
      if (level !== 'all' && level !== 'off' && tool.level !== level) return false;
      if (!q) return true;
      const words = toolWords(tool, lang);
      return fold(`${words.name} ${words.line} ${tool.name} ${tool.description} ${tool.source}`).includes(q);
    });
  }, [tools, query, kind, level, lang]);

  const summary = useMemo(() => {
    const rows = tools ?? [];
    return {
      total: rows.length,
      on: rows.filter((r) => r.enabled).length,
      full: rows.filter((r) => r.enabled && r.level === 'full').length,
    };
  }, [tools]);

  async function apply(tool: ToolInfo, patch: ToolPatch, code?: string) {
    setBusy(true);
    setError(null);
    try {
      setTools(await patchTool(tool.name, code ? { ...patch, code } : patch));
      setPending(null);
      setTotpError(null);
    } catch (err) {
      if (err instanceof ApiError && err.code === 'secret_required') {
        setPending({ tool, patch });
      } else if (code) {
        setTotpError(errorText(err, t('tools.saveFailed'), t));
      } else {
        setError(errorText(err, t('tools.saveFailed'), t));
      }
    } finally {
      setBusy(false);
    }
  }

  function change(tool: ToolInfo, patch: ToolPatch) {
    setTotpError(null);
    if (needsTotp(tool, patch)) {
      setPending({ tool, patch });
      return;
    }
    setPending(null);
    void apply(tool, patch);
  }

  function levelPatch(tool: ToolInfo, value: ToolLevel): ToolPatch {
    return { level: value === tool.default_level ? null : value };
  }

  const prompt = pending && (
    <TotpPrompt
      mode="secret"
      key={`${pending.tool.name}-${String(pending.patch.level)}-${String(pending.patch.enabled)}`}
      title={t('tools.totp.title', { name: toolWords(pending.tool, lang).name })}
      help={t('tools.totp.help')}
      confirmLabel={t('tools.totp.confirm')}
      busy={busy}
      error={totpError}
      onConfirm={(code) => void apply(pending.tool, pending.patch, code)}
      onCancel={() => {
        setPending(null);
        setTotpError(null);
      }}
    />
  );
  if (phone) {
    // Phone (v0.1.29): one row per tool with its switch; the level opens from the bottom edge.
    const levels = [
      { id: 'all' as const, label: t('tools.all'), count: summary.total },
      ...LEVELS.map((l) => ({ id: l, label: t(`tools.levels.${l}`), count: null })),
      { id: 'off' as const, label: t('tools.offOnly'), count: summary.total - summary.on },
    ];
    return (
      <div className="tools-tab">
        <SettingsHead id="tools" search={{ value: query, onChange: setQuery, label: t('tools.search') }} />
        <PageNote text={t('tools.levelsHelp')}>{null}</PageNote>
        <PhoneChips
          label={t('tools.level')}
          chips={levels}
          value={level}
          onChange={setLevel}
          end={
            <button
              type="button"
              className={`pb-ib quiet${kind === 'all' ? '' : ' on'}`}
              aria-label={`${t('tools.source')}: ${kind === 'all' ? t('tools.all') : t(`tools.kinds.${kind}`)}`}
              aria-haspopup="dialog"
              onClick={() => setSources(true)}
            >
              <ListFilter aria-hidden="true" />
            </button>
          }
        />
        {error && (
          <Said>
            <p className="error ph-pad" role="alert">
              {error}
            </p>
          </Said>
        )}
        {prompt}
        {tools === null && !error && <p className="ph-empty">{t('common.loading')}</p>}
        {tools && shown.length === 0 && <p className="ph-empty">{t('tools.noMatch')}</p>}
        {shown.length > 0 && (
          <ul className="ph-list">
            {shown.map((tool) => {
              const { name, line } = toolWords(tool, lang);
              return (
                <PhoneItem
                  key={tool.name}
                  title={name}
                  sub={
                    <>
                      <span className={tool.level === 'full' ? 'tool-full' : undefined}>{t(`tools.levels.${tool.level}`)}</span>
                      {line && ` · ${line}`}
                    </>
                  }
                  onOpen={() => setOpened(tool.name)}
                  right={
                    <label className="switch">
                      <input
                        type="checkbox"
                        role="switch"
                        aria-label={t('tools.enabledOf', { name })}
                        checked={tool.enabled}
                        disabled={busy}
                        onChange={(e) => change(tool, { enabled: e.target.checked })}
                      />
                      <span aria-hidden="true" />
                    </label>
                  }
                />
              );
            })}
          </ul>
        )}
        {sources && (
          <ActionSheet
            title={t('tools.source')}
            onClose={() => setSources(false)}
            items={(['all', 'builtin', 'mcp', 'plugin'] as const).map((k) => ({
              id: k,
              label: k === 'all' ? t('tools.all') : t(`tools.kinds.${k}`),
              checked: kind === k,
              onSelect: () => setKind(k),
            }))}
          />
        )}
        {detail && (
          <ActionSheet
            title={toolWords(detail, lang).name}
            onClose={() => setOpened(null)}
            items={[
              ...(toolWords(detail, lang).line ? [{ note: toolWords(detail, lang).line }] : []),
              { heading: t('tools.level') },
              ...LEVELS.map((l) => ({
                id: l,
                label: l === detail.default_level ? `${t(`tools.levels.${l}`)} (${t('tools.default')})` : t(`tools.levels.${l}`),
                checked: detail.level === l,
                disabled: busy,
                onSelect: () => {
                  if (l !== detail.level) change(detail, levelPatch(detail, l));
                },
              })),
              { note: `${t('tools.source')}: ${t(`tools.kinds.${sourceKind(detail.source)}`)}${toolWords(detail, lang).known ? ` · ${detail.name}` : ''}` },
            ]}
          />
        )}
      </div>
    );
  }
  return (
    <div className="tools-tab">
      <p className="muted tools-help">{t('tools.levelsHelp')}</p>
      {tools && (
        <p className="tools-summary">
          {t('tools.summary', { total: tools.length, on: summary.on, full: summary.full })}
        </p>
      )}
      <div className="tools-filters">
        <label className="tools-search">
          <Search aria-hidden="true" />
          <input
            type="search"
            value={query}
            placeholder={t('tools.search')}
            aria-label={t('tools.search')}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <label className="tools-filter">
          <span>{t('tools.source')}</span>
          <select value={kind} onChange={(e) => setKind(e.target.value as 'all' | Kind)}>
            <option value="all">{t('tools.all')}</option>
            {(['builtin', 'mcp', 'plugin'] as const).map((k) => (
              <option key={k} value={k}>
                {t(`tools.kinds.${k}`)}
              </option>
            ))}
          </select>
        </label>
        <label className="tools-filter">
          <span>{t('tools.level')}</span>
          <select value={level} onChange={(e) => setLevel(e.target.value as 'all' | ToolLevel | 'off')}>
            <option value="all">{t('tools.all')}</option>
            {LEVELS.map((l) => (
              <option key={l} value={l}>
                {t(`tools.levels.${l}`)}
              </option>
            ))}
            <option value="off">{t('tools.offOnly')}</option>
          </select>
        </label>
      </div>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      {prompt}

      {tools === null && !error && <p className="muted">{t('common.loading')}</p>}
      {tools && shown.length === 0 && <p className="muted">{t('tools.noMatch')}</p>}
      {shown.length > 0 && (
        <div className="tools-table-wrap">
          <table className="tools-table">
            <thead>
              <tr>
                <th scope="col">{t('tools.name')}</th>
                <th scope="col">{t('tools.source')}</th>
                <th scope="col">{t('tools.level')}</th>
                <th scope="col">{t('tools.enabled')}</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((tool) => {
                const k = sourceKind(tool.source);
                const { name, line, known } = toolWords(tool, lang);
                const origin = tool.source.includes(':') ? tool.source.split(':').slice(1).join(':') : '';
                return (
                  <tr key={tool.name} className={tool.enabled ? undefined : 'is-off'}>
                    <td>
                      {known && <b className="tool-title">{name}</b>} <code className="tool-name">{tool.name}</code>
                      {line && <span className="tool-desc">{line}</span>}
                    </td>
                    <td>
                      <span className={`tool-src tool-src-${k}`}>
                        {t(`tools.kinds.${k}`)}
                        {origin && ` · ${origin}`}
                      </span>
                    </td>
                    <td>
                      <select
                        className={`level-${tool.level}`}
                        aria-label={t('tools.levelOf', { name })}
                        value={tool.level}
                        disabled={busy}
                        onChange={(e) => change(tool, levelPatch(tool, e.target.value as ToolLevel))}
                      >
                        {LEVELS.map((l) => (
                          <option key={l} value={l}>
                            {t(`tools.levels.${l}`)}
                            {l === tool.default_level ? ` (${t('tools.default')})` : ''}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td>
                      <label className="switch">
                        <input
                          type="checkbox"
                          role="switch"
                          aria-label={t('tools.enabledOf', { name })}
                          checked={tool.enabled}
                          disabled={busy}
                          onChange={(e) => change(tool, { enabled: e.target.checked })}
                        />
                        <span aria-hidden="true" />
                      </label>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function PluginsTab({ onCount }: { onCount: (n: number) => void }) {
  const { t } = useTranslation();
  const [plugins, setPlugins] = useState<PluginInfo[] | null>(null);
  const [error, setError] = useKeptNote<string | null>('plugins.enabling.error', null);
  const [busy, setBusy] = useState(false);
  const [enabling, setEnabling] = useKept<PluginInfo | null>('plugins.enabling', null);
  const [ack, setAck] = useKept('plugins.ack', false);
  const [totpError, setTotpError] = useKeptNote<string | null>('plugins.enabling.totpError', null);

  const load = useCallback(async (scan = false) => {
    const rows = await (scan ? rescanPlugins() : listPlugins());
    setPlugins(rows);
  }, []);

  useEffect(() => {
    let active = true;
    listPlugins()
      .then((rows) => {
        if (active) setPlugins(rows);
      })
      .catch(() => {
        if (active) setError(t('tools.loadFailed'));
      });
    return () => {
      active = false;
    };
  }, [t, setError]);

  useEffect(() => {
    if (plugins) onCount(plugins.length);
  }, [plugins, onCount]);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(errorText(err, t('tools.saveFailed'), t));
    } finally {
      setBusy(false);
    }
  }

  async function confirmEnable(plugin: PluginInfo) {
    setBusy(true);
    setTotpError(null);
    try {
      await enablePlugin(plugin.id);
      setEnabling(null);
      setAck(false);
      await load();
    } catch (err) {
      setTotpError(errorText(err, t('tools.saveFailed'), t));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="plugins-tab">
      <div className="plugins-head">
        <PageNote text={t('tools.plugins.help')}>
          <p className="muted">{t('tools.plugins.help')}</p>
        </PageNote>
        <button type="button" className="secondary" disabled={busy} onClick={() => void run(() => load(true))}>
          <RefreshCw aria-hidden="true" />
          {t('tools.plugins.rescan')}
        </button>
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {plugins === null && !error && <p className="muted">{t('common.loading')}</p>}
      {plugins && plugins.length === 0 && <EmptyState icon={Puzzle} title={t('tools.plugins.none')} />}
      <ul className="plugin-grid">
        {(plugins ?? []).map((plugin) => (
          <li key={plugin.id} className={`plugin-card plugin-${plugin.status}`}>
            <div className="plugin-top">
              <strong>{plugin.name ?? plugin.id}</strong>
              {plugin.version && <span className="muted">v{plugin.version}</span>}
              <span className={`plugin-status status-${plugin.status}`}>
                {t(`tools.plugins.status.${plugin.status}`)}
              </span>
            </div>
            <p className="plugin-meta muted">
              <code>{plugin.id}</code>
              {plugin.author && ` · ${plugin.author}`}
              {plugin.license && ` · ${plugin.license}`}
            </p>
            {plugin.description && <p className="plugin-desc">{plugin.description}</p>}
            {plugin.error && <p className="error">{plugin.error}</p>}
            {plugin.tools.length > 0 && (
              <ul className="plugin-tools" aria-label={t('tools.plugins.toolsOf', { name: plugin.name ?? plugin.id })}>
                {plugin.tools.map((tool) => (
                  <li key={tool.name}>
                    <code>{tool.name}</code> <span className={`lvl lvl-${tool.level}`}>{t(`tools.levels.${tool.level}`)}</span>
                  </li>
                ))}
              </ul>
            )}
            {plugin.sha256 && (
              <p className="plugin-hash muted" title={plugin.sha256}>
                SHA-256 {plugin.sha256.slice(0, 12)}…
              </p>
            )}
            {enabling?.id === plugin.id ? (
              <TotpPrompt
                mode="none"
                title={t(
                  plugin.status === 'changed' ? 'tools.plugins.totpApprove' : 'tools.plugins.totpEnable',
                  { name: plugin.name ?? plugin.id },
                )}
                help={t('tools.plugins.warn', { id: plugin.id })}
                confirmLabel={plugin.status === 'changed' ? t('tools.plugins.approve') : t('tools.plugins.enable')}
                busy={busy}
                error={totpError}
                ready={ack}
                notReadyHint={t('tools.plugins.ackHint')}
                onConfirm={() => void confirmEnable(plugin)}
                onCancel={() => {
                  setEnabling(null);
                  setAck(false);
                  setTotpError(null);
                }}
              >
                <label className="totp-check">
                  <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />
                  <span>{t('tools.plugins.ack')}</span>
                </label>
              </TotpPrompt>
            ) : (
              <div className="plugin-actions">
                {plugin.status === 'on' ? (
                  <button
                    type="button"
                    className="secondary"
                    disabled={busy}
                    onClick={() => void run(async () => {
                      await disablePlugin(plugin.id);
                      await load();
                    })}
                  >
                    {t('tools.plugins.disable')}
                  </button>
                ) : (
                  plugin.status !== 'invalid' && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => {
                        setEnabling(plugin);
                        setAck(false);
                        setTotpError(null);
                      }}
                    >
                      {plugin.status === 'changed' ? t('tools.plugins.approve') : t('tools.plugins.enable')}
                    </button>
                  )
                )}
              </div>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}
