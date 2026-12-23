// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Kết nối MCP" screen (EVE-104, round 6: C1-C3). The owner's connected MCP servers, a small
// catalog of official servers to add in one step, and a form to add or edit any other server.
// Since M12 (owner 03/12) the two lists are two tabs: "Đang kết nối" and "Thư viện MCP".
// Secrets are write-only: the screen shows which keys are set, never their values (C2). Adding or
// editing a stdio server, or widening a server's levels, needs a fresh TOTP code (C3); the server
// enforces it with 400 totp_required and the prompt opens either way.
import { BookOpen, ExternalLink, KeyRound, Library, LogIn, Pencil, Plug, Plus, RefreshCw, Trash2, Unplug } from 'lucide-react';
import { Link } from 'react-router';
import { type FormEvent, type ReactNode, useCallback, useEffect, useState } from 'react';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';

import { ApiError } from '../../api';
import { BarButton, PageNote, PhoneHead } from '../../shell/phone/PhoneBar';
import { PhoneChips, PhoneItem } from '../../ui/phoneKit';
import { Said, Sheet, type SheetEntry, SheetRows, useUnsaved } from '../../ui/Sheet';
import { useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import type { ToolLevel } from '../../chat/socket';
import { TotpPrompt } from '../../components/TotpPrompt';
import { FieldError, focusFirstInvalid, invalidProps, isWebAddress, RequiredMark } from '../../ui/FieldError';
import { EmptyState } from '../../ui/EmptyState';
import { PageIntro } from '../../ui/PageIntro';
import { GitHubCard } from '../github/GitHubCard';
import { GoogleCard } from '../google/GoogleCard';
import { MetaCard } from '../meta/MetaCard';
import { ThreadsCard } from '../meta/ThreadsCard';
import {
  type CatalogEntry,
  connectServer,
  createFromCatalog,
  createServer,
  deleteServer,
  disconnectServer,
  listCatalog,
  listServers,
  parsePairs,
  refreshServer,
  serverConfig,
  type ServerConfig,
  type ServerInfo,
  type ServerInput,
  startOAuth,
  updateServer,
} from './api';
import { ConnLogo } from './ConnLogo';
import { ConnTab, ConnTabs } from './ConnTabs';
import './connections.css';

/** The order of the kinds in the filter (v0.1.14); a kind the library has no card for is left out. */
const KIND_ORDER = ['social', 'office', 'docs', 'dev', 'infra', 'marketing', 'apps'];
const LEVELS: ToolLevel[] = ['readonly', 'safe', 'full'];
// Same as the server: words joined by single "_", so one id is never the prefix of another's tools.
const ID_PATTERN = '[a-z][a-z0-9]*(_[a-z0-9]+)*';
const ID_RE = new RegExp(`^${ID_PATTERN}$`);

interface Shape {
  transport: 'stdio' | 'http';
  default_level: ToolLevel;
  trust_annotations: boolean;
  enabled?: boolean;
}

/** Same rule as the server (C3): stdio, or a switched-on server becomes full or trusting when it
 * was not. A move to another address is only known to the server, which then asks (totp_required). */
export function needsServerTotp(old: Shape | null, next: Shape): boolean {
  if (next.transport === 'stdio') return true;
  const wide = next.default_level === 'full' || next.trust_annotations;
  if (next.enabled === false || !wide) return false;
  if (!old || old.enabled === false) return true;
  if (next.default_level === 'full' && old.default_level !== 'full') return true;
  return next.trust_annotations && !old.trust_annotations;
}

/** Why a server could not be reached, in words: the server sends a code (QA4-006), never
 * the text of its own exception. An unknown code reads as the general sentence. */
export function problemText(code: string, t: TFunction): string {
  return t(`connections.problem.${/^[a-z_]{1,40}$/.test(code) ? code : 'failed'}`, {
    defaultValue: t('connections.problem.failed'),
  });
}

function errorText(err: unknown, t: TFunction): string {
  if (!(err instanceof ApiError)) return t('connections.failed');
  if (err.code === 'mcp_server_error' && typeof err.details.reason === 'string') return problemText(err.details.reason, t);
  if (err.code === 'wrong_secret') return t('totp.wrongSecret');
  if (err.code === 'account_locked') return t('totp.locked');
  if (err.code === 'conflict') return t('connections.idTaken');
  const again = /^enter the value of (.+) again$/.exec(err.message);
  if (again) return t('connections.reenter', { key: again[1] });
  const required = /^(.+) is required$/.exec(err.message);
  if (required) return t('connections.required');
  return err.message;
}

interface PageProps {
  /** Which list the tab shows: the servers added, or the library of official servers. */
  view?: 'mine' | 'library';
  /** Told every time the list of servers is read, for the tab's count and red dot. */
  onServers?: (servers: ServerInfo[]) => void;
}

export function ConnectionsPage({ view = 'mine', onServers }: PageProps) {
  const { t } = useTranslation();
  const phone = usePhone();
  /** Phone: the words the library is searched with. */
  const [query, setQuery] = useState('');
  const [servers, setServersState] = useState<ServerInfo[] | null>(null);
  const setServers = useCallback(
    (rows: ServerInfo[]) => {
      setServersState(rows);
      onServers?.(rows);
    },
    [onServers],
  );
  const [catalog, setCatalog] = useState<CatalogEntry[]>([]);
  const [error, setError] = useKeptNote<string | null>('mcp.form.error', null);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useKept<{ mode: 'add' } | { mode: 'edit'; server: ServerInfo } | null>('mcp.form', null);
  const [adding, setAdding] = useKept<string | null>('mcp.adding', null);
  const [kind, setKind] = useState<string>('');

  const load = useCallback(async () => {
    setServers(await listServers());
  }, [setServers]);

  useEffect(() => {
    let active = true;
    Promise.all([listServers(), listCatalog()])
      .then(([rows, entries]) => {
        if (!active) return;
        setServers(rows);
        setCatalog(entries);
      })
      .catch(() => {
        if (active) setError(t('connections.loadFailed'));
      });
    return () => {
      active = false;
    };
  }, [t, setServers, setError]);

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      await load();
    } catch (err) {
      setError(errorText(err, t));
    } finally {
      setBusy(false);
    }
  }

  async function signIn(server: ServerInfo) {
    await run(async () => {
      const { authorization_url } = await startOAuth(server.id);
      window.open(authorization_url, '_blank', 'noopener,noreferrer');
    });
  }

  const added = new Set((servers ?? []).map((s) => s.url).filter(Boolean));
  // The kinds present in the library: the three cards of this screen plus the catalog's own.
  const kinds = KIND_ORDER.filter((k) => k === 'social' || k === 'office' || catalog.some((e) => e.category === k));
  const words = phone ? query.trim().toLocaleLowerCase('vi') : '';
  const shows = (category: string, ...texts: string[]) =>
    (!kind || kind === category) && (!words || texts.join(' ').toLocaleLowerCase('vi').includes(words));
  const social = { meta: shows('social', t('meta.title'), t('meta.desc')), threads: shows('social', t('threads.title'), t('threads.desc')) };
  const google = shows('office', 'Google Workspace', t('google.desc'));
  const entries = catalog.filter((entry) => shows(entry.category, entry.name, t(`connections.catalog.${entry.id}.desc`)));

  const serverForm = form && (
    <ServerForm
      key={form.mode === 'edit' ? form.server.id : 'add'}
      server={form.mode === 'edit' ? form.server : null}
      onDone={async () => {
        setForm(null);
        await load();
      }}
      onCancel={() => setForm(null)}
    />
  );
  const none = servers && servers.length === 0 && (
    <EmptyState
      icon={Plug}
      title={t('connections.none')}
      action={
        <Link className="btn-primary" to="/connections/library">
          <Library aria-hidden="true" />
          {t('connections.openLibrary')}
        </Link>
      }
    />
  );
  const serverCards = (servers ?? []).map((server) => (
    <ServerCard
      key={server.id}
      server={server}
      busy={busy}
      onRefresh={() => void run(() => refreshServer(server.id))}
      onSignIn={() => void signIn(server)}
      onEdit={() => setForm({ mode: 'edit', server })}
      onDelete={() => void run(() => deleteServer(server.id))}
      onDisconnect={() => void run(() => disconnectServer(server.id))}
      onChanged={load}
    />
  ));
  const catalogCards = entries.map((entry) => (
    <CatalogCard
      key={entry.id}
      entry={entry}
      added={added.has(entry.url)}
      open={adding === entry.id}
      onOpen={() => setAdding(entry.id)}
      onClose={() => setAdding(null)}
      onAdded={async () => {
        setAdding(null);
        await load();
      }}
    />
  ));

  if (phone) {
    return (
      <>
        <PhoneHead search={view === 'library' ? { value: query, onChange: setQuery, label: t('connections.phone.search') } : undefined}>
          <BarButton icon={Plus} main label={t('connections.addCustom')} onClick={() => setForm({ mode: 'add' })} />
        </PhoneHead>
        <PageNote text={t('connections.helpMore')}>{null}</PageNote>
        {error && (
          <Said>
            <p className="error" role="alert">
              {error}
            </p>
          </Said>
        )}
        {view === 'mine' ? (
          <>
            <ul className="ph-list" aria-label={t('connections.mine')}>
              <GitHubCard />
              <MetaCard view="mine" />
              <ThreadsCard view="mine" />
              <GoogleCard view="mine" />
              {serverCards}
            </ul>
            {none}
          </>
        ) : (
          <>
            <PageNote text={t('connections.catalogHelp')}>{null}</PageNote>
            <PhoneChips
              label={t('connections.kind')}
              value={kind}
              onChange={setKind}
              chips={['', ...kinds].map((id) => ({ id, label: id ? t(`connections.categories.${id}`) : t('connections.kindAll') }))}
            />
            <ul className="ph-list" aria-label={t('connections.catalogTitle')}>
              {social.meta && <MetaCard view="library" />}
              {social.threads && <ThreadsCard view="library" />}
              {google && <GoogleCard view="library" />}
              {catalogCards}
            </ul>
            {!social.meta && !social.threads && !google && entries.length === 0 && (
              <p className="ph-empty">{t('connections.phone.noMatch')}</p>
            )}
          </>
        )}
        {form && (
          <Sheet
            title={form.mode === 'edit' ? t('connections.editTitle', { name: form.server.name }) : t('connections.addCustom')}
            tall
            className="fold conn-sheet"
            onClose={() => setForm(null)}
          >
            <div className="sheet-text ph-one">{serverForm}</div>
          </Sheet>
        )}
      </>
    );
  }

  return (
    <section className="page connections-page">
      <div className="conn-head">
        {/* The line under the title already says what MCP is (v0.1.10): the intro gives the next step. */}
        <PageIntro text={t('connections.helpMore')} />
        <div className="conn-head-tools">
          {view === 'library' && (
            <label className="conn-kind-filter">
              <span>{t('connections.kind')}</span>
              <select value={kind} onChange={(e) => setKind(e.target.value)}>
                <option value="">{t('connections.kindAll')}</option>
                {kinds.map((k) => (
                  <option key={k} value={k}>
                    {t(`connections.categories.${k}`)}
                  </option>
                ))}
              </select>
            </label>
          )}
          <button
            type="button"
            className="secondary conn-add"
            disabled={form?.mode === 'add'}
            onClick={() => setForm({ mode: 'add' })}
          >
            <Plus aria-hidden="true" /> {t('connections.addCustom')}
          </button>
        </div>
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      {serverForm}

      {view === 'mine' && (
        <section aria-label={t('connections.mine')}>
          {none}
          {/* v0.1.19: one tab per connection; the card of the chosen tab fills the width. */}
          <ConnTabs>
            <GitHubCard />
            <MetaCard view="mine" />
            <ThreadsCard view="mine" />
            <GoogleCard view="mine" />
            {serverCards}
          </ConnTabs>
        </section>
      )}

      {view === 'library' && (
        <section aria-label={t('connections.catalogTitle')}>
          <p className="muted conn-sub">{t('connections.catalogHelp')}</p>
          {/* One grid for every card, all the same size, filtered by kind (v0.1.14). */}
          <div className="conn-grid conn-uniform">
            {social.meta && <MetaCard view="library" />}
            {social.threads && <ThreadsCard view="library" />}
            {google && <GoogleCard view="library" />}
            {catalogCards}
          </div>
        </section>
      )}
    </section>
  );
}

function statusOf(server: ServerInfo): 'off' | 'error' | 'signin' | 'ok' | 'idle' {
  if (!server.enabled) return 'off';
  if (server.last_error) return 'error';
  if (server.oauth && !server.oauth_connected) return 'signin';
  return server.connected || server.tools.length > 0 ? 'ok' : 'idle';
}

function Status({ server }: { server: ServerInfo }) {
  const { t } = useTranslation();
  const kind = statusOf(server);
  const tone: Record<string, string> = { ok: 'ok', error: 'danger', signin: 'warn', idle: '', off: '' };
  return <span className={`sbadge ${tone[kind]} conn-${kind}`}>{t(`connections.status.${kind}`)}</span>;
}

function ServerCard({
  server,
  busy,
  onRefresh,
  onSignIn,
  onEdit,
  onDelete,
  onDisconnect,
  onChanged,
}: {
  server: ServerInfo;
  busy: boolean;
  onRefresh: () => void;
  onSignIn: () => void;
  onEdit: () => void;
  onDelete: () => void;
  onDisconnect: () => void;
  onChanged: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [mode, setMode] = useKept<'delete' | 'disconnect' | 'rekey' | 'connect' | null>(`mcp.${server.id}.mode`, null);
  const [working, setWorking] = useState(false);
  const [error, setError] = useKeptNote<string | null>(`mcp.${server.id}.mode.error`, null);
  const secrets = [...server.header_keys, ...server.env_keys];
  const stdio = server.transport === 'stdio';
  const locked = busy || working;
  // A token server "signs in again" by getting a new token; an OAuth one by a new sign-in.
  const canRelogin = server.oauth ? server.oauth_connected : secrets.length > 0;

  async function connect(code?: string) {
    setWorking(true);
    setError(null);
    try {
      await connectServer(server.id, code);
      setMode(null);
      await onChanged();
    } catch (err) {
      if (err instanceof ApiError && err.code === 'secret_required') setMode('connect');
      else if (err instanceof ApiError && err.code === 'conflict') {
        // The server was edited while connecting (review F1): show the new state, decide again.
        setMode(null);
        setError(t('connections.changedMeanwhile'));
        await onChanged();
      } else setError(errorText(err, t));
    } finally {
      setWorking(false);
    }
  }

  function startConnect() {
    const shape = { transport: server.transport, default_level: server.default_level, trust_annotations: server.trust_annotations };
    if (needsServerTotp({ ...shape, enabled: false }, { ...shape, enabled: true })) setMode('connect');
    else void connect();
  }

  function relogin() {
    if (server.oauth) onSignIn();
    else setMode('rekey');
  }

  /** What can be done with the server, as the rows of its sheet on a phone. */
  function rows(close: () => void) {
    const items: SheetEntry[] = [];
    if (server.enabled) {
      items.push({ icon: RefreshCw, label: t('connections.refresh'), stay: true, disabled: locked, onSelect: onRefresh });
      if (server.oauth && !server.oauth_connected)
        items.push({ icon: LogIn, label: t('connections.signIn'), stay: true, disabled: locked, onSelect: onSignIn });
      if (canRelogin) items.push({ icon: LogIn, label: t('connections.relogin'), stay: true, disabled: locked, onSelect: relogin });
    } else items.push({ icon: Plug, label: t('connections.reconnect'), stay: true, disabled: locked, onSelect: startConnect });
    items.push({ icon: Pencil, label: t('connections.edit'), disabled: locked, onSelect: onEdit });
    if (server.enabled)
      items.push({ icon: Unplug, label: t('connections.disconnect'), stay: true, disabled: locked, onSelect: () => setMode('disconnect') });
    items.push('-', { icon: Trash2, label: t('connections.delete'), danger: true, stay: true, disabled: locked, onSelect: () => setMode('delete') });
    return (
      <div className="conn-sheet-rows">
        <SheetRows items={items} onClose={close} />
      </div>
    );
  }

  let body: ReactNode;
  if (mode === 'delete' || mode === 'disconnect') {
    const del = mode === 'delete';
    body = (
      <div
        className="conn-confirm"
        role="group"
        aria-label={del ? t('connections.deleteTitle', { name: server.name }) : t('connections.disconnectTitle', { name: server.name })}
      >
        <p>{del ? t('connections.deleteAsk', { name: server.name }) : t('connections.disconnectAsk', { name: server.name })}</p>
        <div className="conn-actions">
          <button type="button" className="secondary" onClick={() => setMode(null)}>
            {t('totp.cancel')}
          </button>
          <button
            type="button"
            className="btn-danger"
            disabled={locked}
            onClick={() => {
              setMode(null);
              if (del) onDelete();
              else onDisconnect();
            }}
          >
            {del ? t('connections.delete') : t('connections.disconnect')}
          </button>
        </div>
      </div>
    );
  } else if (mode === 'connect') {
    body = (
      <TotpPrompt
        mode="secret"
        title={t('connections.reconnectOf', { name: server.name })}
        help={stdio ? t('connections.totpStdio') : t('connections.totpConnect')}
        confirmLabel={t('connections.reconnect')}
        busy={working}
        error={error}
        onConfirm={(code) => void connect(code)}
        onCancel={() => {
          setMode(null);
          setError(null);
        }}
      />
    );
  } else if (mode === 'rekey') {
    body = (
      <RekeyForm
        server={server}
        onDone={async () => {
          setMode(null);
          await onChanged();
        }}
        onCancel={() => setMode(null)}
      />
    );
  } else if (!phone) {
    const icons = (
      // Edit and delete stay together on one row (VM test feedback, 26/11).
      <span className="conn-icons">
        <button
          type="button"
          className="ibtn"
          disabled={locked}
          onClick={onEdit}
          aria-label={t('connections.editOf', { name: server.name })}
          title={t('connections.edit')}
        >
          <Pencil aria-hidden="true" />
        </button>
        <button
          type="button"
          className="ibtn danger"
          disabled={locked}
          onClick={() => setMode('delete')}
          aria-label={t('connections.deleteOf', { name: server.name })}
          title={t('connections.delete')}
        >
          <Trash2 aria-hidden="true" />
        </button>
      </span>
    );
    body = server.enabled ? (
      <>
        <div className="conn-actions conn-card-actions">
          <button type="button" className="secondary" disabled={locked} onClick={onRefresh}>
            <RefreshCw aria-hidden="true" /> {t('connections.refresh')}
          </button>
          {server.oauth && !server.oauth_connected && (
            <button type="button" className="secondary" disabled={locked} onClick={onSignIn}>
              <LogIn aria-hidden="true" /> {t('connections.signIn')}
            </button>
          )}
          {icons}
        </div>
        <div className="conn-more">
          {canRelogin && (
            <button type="button" className="conn-more-btn" disabled={locked} onClick={relogin}>
              <LogIn aria-hidden="true" /> {t('connections.relogin')}
            </button>
          )}
          <button type="button" className="conn-more-btn" disabled={locked} onClick={() => setMode('disconnect')}>
            <Unplug aria-hidden="true" /> {t('connections.disconnect')}
          </button>
        </div>
      </>
    ) : (
      <div className="conn-actions conn-card-actions">
        <button type="button" className="secondary" disabled={locked} onClick={startConnect}>
          <Plug aria-hidden="true" /> {t('connections.reconnect')}
        </button>
        {icons}
      </div>
    );
  }

  const tabState = !server.enabled ? 'off' : server.last_error ? 'error' : 'ok';
  return (
    <ConnTab
      id={`server-${server.id}`}
      order={100}
      label={server.name}
      logo={server.id}
      state={tabState}
      sub={[
        t(`connections.status.${statusOf(server)}`),
        t('connections.level', { level: t(`tools.levels.${server.default_level}`) }),
      ].join(' · ')}
      onSheet={(on) => {
        if (!on) setMode(null);
      }}
    >
    {(close) => (
      <div role="article" className="conn-card" aria-label={server.name}>
        {/* Card head (v0.1.10, doc 07 section 9): icon, name with its id under it, status badge
            on the right. */}
        <div className="conn-top conn-server-top">
          <ConnLogo id={server.id} className="conn-icon" />
          <span className="conn-name">
            <strong>{server.name}</strong>
            <code className="conn-id">{server.id}</code>
          </span>
          <Status server={server} />
        </div>
        {/* An http server's address is set by the catalog or the form: the card leaves it out.
            A stdio command runs on the Eve host, so the card keeps showing what runs. */}
        {stdio && (
          <p className="conn-where">
            <span className="conn-kind">stdio</span>
            <code>{[server.command, ...server.args].join(' ')}</code>
          </p>
        )}
        <p className="conn-meta">
          <span className={`lvl lvl-${server.default_level}`}>
            {t('connections.level', { level: t(`tools.levels.${server.default_level}`) })}
          </span>
          {server.trust_annotations && (
            <span className="sbadge plain" title={t('connections.trustedHelp')}>
              {t('connections.trusted')}
            </span>
          )}
          {secrets.length > 0 && (
            <span className="conn-key" title={secrets.join(', ')}>
              <KeyRound aria-hidden="true" />
              {secrets.length === 1 ? t('connections.secretSet') : t('connections.secretsSet', { count: secrets.length })}
            </span>
          )}
        </p>
        {server.oauth && server.enabled && !server.oauth_connected && (
          <p className="conn-meta">{t('connections.oauthNeeded')}</p>
        )}
        {server.last_error && <p className="error conn-error">{problemText(server.last_error, t)}</p>}
        {error && mode === null && (
          <p className="error conn-error" role="alert">
            {error}
          </p>
        )}
        {body ?? (phone ? rows(close) : null)}
      </div>
    )}
    </ConnTab>
  );
}

/** "Đăng nhập lại" for a token server: type a new token; a blank field keeps the stored one. */
function RekeyForm({
  server,
  onDone,
  onCancel,
}: {
  server: ServerInfo;
  onDone: () => Promise<void>;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  const [config, setConfig] = useState<ServerConfig | null>(null);
  const [values, setValues] = useKept<Record<string, string>>(`mcp.${server.id}.rekey`, {});
  const [asking, setAsking] = useKept(`mcp.${server.id}.rekeying`, false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>(`mcp.${server.id}.rekey.error`, null);
  const title = t('connections.rekeyTitle', { name: server.name });
  // Also while the PIN or the code is asked for: nothing went out yet.
  useUnsaved(!busy && Object.values(values).some((value) => value.trim() !== ''));

  useEffect(() => {
    let active = true;
    serverConfig(server.id)
      .then((cfg) => {
        if (active) setConfig(cfg);
      })
      .catch(() => {
        if (active) setError(t('connections.loadFailed'));
      });
    return () => {
      active = false;
    };
  }, [server.id, t, setError]);

  const keys = [
    ...Object.keys(config?.headers ?? {}).map((key) => ({ key, where: 'headers' as const })),
    ...Object.keys(config?.env ?? {}).map((key) => ({ key, where: 'env' as const })),
  ];

  async function send(code?: string) {
    if (!config) return;
    setBusy(true);
    setError(null);
    const fill = (stored: Record<string, string> | undefined, where: 'headers' | 'env') =>
      Object.fromEntries(Object.keys(stored ?? {}).map((key) => [key, values[`${where}:${key}`]?.trim() ?? '']));
    try {
      await updateServer(
        {
          id: server.id,
          name: server.name,
          transport: server.transport,
          enabled: server.enabled,
          default_level: server.default_level,
          trust_annotations: server.trust_annotations,
          config: { ...config, headers: fill(config.headers, 'headers'), env: fill(config.env, 'env') },
        },
        code,
      );
      await onDone();
    } catch (err) {
      if (err instanceof ApiError && err.code === 'secret_required') setAsking(true);
      else setError(errorText(err, t));
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!Object.values(values).some((v) => v.trim())) {
      setError(t('connections.rekeyEmpty'));
      return;
    }
    // Only a stdio server needs a code here: a new token at the same place never widens anything.
    if (server.transport === 'stdio') setAsking(true);
    else void send();
  }

  if (asking) {
    return (
      <TotpPrompt
        mode="secret"
        title={title}
        help={t('connections.totpStdio')}
        confirmLabel={t('connections.save')}
        busy={busy}
        error={error}
        onConfirm={(code) => void send(code)}
        onCancel={() => {
          setAsking(false);
          setError(null);
        }}
      />
    );
  }

  return (
    <form className="conn-rekey" onSubmit={submit} aria-label={title}>
      <p className="muted">{t('connections.rekeyHelp')}</p>
      {keys.map(({ key, where }) => (
        <label key={`${where}:${key}`}>
          {key}
          <input
            type="password"
            autoComplete="off"
            spellCheck={false}
            maxLength={4096}
            value={values[`${where}:${key}`] ?? ''}
            onChange={(e) => setValues((v) => ({ ...v, [`${where}:${key}`]: e.target.value }))}
          />
        </label>
      ))}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="conn-actions">
        <button type="button" className="secondary" onClick={onCancel}>
          {t('totp.cancel')}
        </button>
        <button type="submit" disabled={busy || !config}>
          {t('connections.save')}
        </button>
      </div>
    </form>
  );
}

function CatalogCard({
  entry,
  added,
  open,
  onOpen,
  onClose,
  onAdded,
}: {
  entry: CatalogEntry;
  added: boolean;
  open: boolean;
  onOpen: () => void;
  onClose: () => void;
  onAdded: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [values, setValues] = useKept<Record<string, string>>(`mcp.add.${entry.id}.values`, {});
  const [id, setId] = useKept(`mcp.add.${entry.id}.id`, entry.id);
  const [asking, setAsking] = useKept(`mcp.add.${entry.id}.asking`, false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>(`mcp.add.${entry.id}.values.error`, null);
  const steps = t(`connections.catalog.${entry.id}.steps`, { returnObjects: true }) as unknown;

  async function send(code?: string) {
    setBusy(true);
    setError(null);
    try {
      await createFromCatalog({ catalog_id: entry.id, id, values, code });
      setValues({});
      setAsking(false);
      await onAdded();
    } catch (err) {
      if (err instanceof ApiError && err.code === 'secret_required') setAsking(true);
      else setError(errorText(err, t));
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (entry.needs_totp) setAsking(true);
    else void send();
  }

  const ready = entry.fields.every((f) => (values[f.key] ?? '').trim()) && ID_RE.test(id) && id.length <= 24;

  const facts = (
    <p className="conn-meta">
      <span className={`lvl lvl-${entry.default_level}`}>
        {t('connections.level', { level: t(`tools.levels.${entry.default_level}`) })}
      </span>
      <span>{t(`connections.auth.${entry.auth}`)}</span>
      {entry.needs_totp && <span className="conn-chip conn-chip-warn">{t('connections.needsTotp')}</span>}
    </p>
  );
  const docs = (
    <a className="conn-link" href={entry.docs} target="_blank" rel="noopener noreferrer">
      <BookOpen aria-hidden="true" /> {t('connections.docs')}
    </a>
  );
  const fields = asking ? (
    <TotpPrompt
      mode="secret"
      title={t('connections.totpAdd', { name: entry.name })}
      help={t('connections.totpHelp')}
      confirmLabel={t('connections.add')}
      busy={busy}
      error={error}
      onConfirm={(code) => void send(code)}
      onCancel={() => {
        setAsking(false);
        setError(null);
      }}
    />
  ) : (
    <form className="conn-form" onSubmit={submit} aria-label={t('connections.addOf', { name: entry.name })}>
      {Array.isArray(steps) && (
        <ol className="conn-steps">
          {(steps as string[]).map((step) => (
            <li key={step}>{step}</li>
          ))}
        </ol>
      )}
      {entry.setup_url && (
        <a className="conn-link" href={entry.setup_url} target="_blank" rel="noopener noreferrer">
          <ExternalLink aria-hidden="true" /> {t(`connections.catalog.${entry.id}.setup`)}
        </a>
      )}
      {entry.fields.map((field) => (
        <label key={field.key}>
          {t(`connections.catalog.${entry.id}.${field.key}`)}
          <input
            type="password"
            autoComplete="off"
            spellCheck={false}
            value={values[field.key] ?? ''}
            onChange={(e) => setValues({ ...values, [field.key]: e.target.value })}
          />
        </label>
      ))}
      <label>
        {t('connections.id')}
        <input value={id} pattern={ID_PATTERN} maxLength={24} onChange={(e) => setId(e.target.value.toLowerCase())} />
        <small className="muted">{t('connections.idHint')}</small>
      </label>
      {entry.auth === 'oauth' && <p className="muted">{t('connections.oauthLater')}</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="conn-actions">
        <button type="button" className="secondary" onClick={onClose}>
          {t('totp.cancel')}
        </button>
        <button type="submit" disabled={busy || !ready}>
          {t('connections.add')}
        </button>
      </div>
    </form>
  );

  if (phone) {
    return (
      <PhoneItem
        mark={<ConnLogo id={entry.id} className="conn-ph-logo" />}
        title={entry.name}
        sub={`${t('connections.level', { level: t(`tools.levels.${entry.default_level}`) })} · ${t(`connections.auth.${entry.auth}`)}`}
        onOpen={onOpen}
        openLabel={added ? undefined : t('connections.addOf', { name: entry.name })}
        right={
          added ? (
            <span className="muted ph-val">{t('connections.added')}</span>
          ) : (
            <span className="ph-pill" aria-hidden="true">
              {t('connections.add')}
            </span>
          )
        }
      >
        {open ? (
          <Sheet
            title={entry.name}
            tall
            className="fold conn-sheet"
            unsaved={!added && (id !== entry.id || Object.values(values).some((text) => text.trim() !== ''))}
            onClose={() => {
              setValues({});
              setId(entry.id);
              setAsking(false);
              setError(null);
              onClose();
            }}
          >
            <div className="sheet-text ph-one">
              <p>{t(`connections.catalog.${entry.id}.desc`)}</p>
              {facts}
              {docs}
              {added ? null : fields}
            </div>
          </Sheet>
        ) : null}
      </PhoneItem>
    );
  }

  return (
    <div className={`conn-card conn-cat${open ? ' is-open' : ''}`}>
      <div className="conn-top">
        <ConnLogo id={entry.id} className="conn-icon" />
        <strong>{entry.name}</strong>
        {added && <span className="conn-status conn-ok">{t('connections.added')}</span>}
        <span className="conn-chip conn-tag">{t(`connections.categories.${entry.category}`)}</span>
      </div>
      <p className="conn-desc">{t(`connections.catalog.${entry.id}.desc`)}</p>
      {facts}
      {!open ? (
        <div className="conn-actions">
          <button type="button" disabled={added} onClick={onOpen}>
            <Plus aria-hidden="true" /> {t('connections.add')}
          </button>
          {docs}
        </div>
      ) : (
        fields
      )}
    </div>
  );
}

function pairs(keys: string[], separator: string): string {
  return keys.map((k) => `${k}${separator} `).join('\n');
}

function ServerForm({
  server,
  onDone,
  onCancel,
}: {
  server: ServerInfo | null;
  onDone: () => Promise<void>;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  const editing = server !== null;
  const kept = `mcp.form.${server?.id ?? 'new'}`;
  const [id, setId] = useKept(`${kept}.id`, server?.id ?? '');
  const [name, setName] = useKept(`${kept}.name`, server?.name ?? '');
  const [transport, setTransport] = useKept<'stdio' | 'http'>(`${kept}.transport`, server?.transport ?? 'http');
  const [command, setCommand] = useKept(`${kept}.command`, server?.command ?? '');
  const [args, setArgs] = useKept(`${kept}.args`, (server?.args ?? []).join('\n'));
  const [env, setEnv] = useKept(`${kept}.env`, pairs(server?.env_keys ?? [], '='));
  const [url, setUrl] = useKept(`${kept}.url`, server?.url ?? '');
  const [headers, setHeaders] = useKept(`${kept}.headers`, pairs(server?.header_keys ?? [], ':'));
  const [oauth, setOauth] = useKept(`${kept}.oauth`, server?.oauth ?? false);
  const [level, setLevel] = useKept<ToolLevel>(`${kept}.level`, server?.default_level ?? 'full');
  const [trust, setTrust] = useKept(`${kept}.trust`, server?.trust_annotations ?? false);
  const [enabled, setEnabled] = useKept(`${kept}.enabled`, server?.enabled ?? true);
  useUnsaved([id, name, url, command].some((v, i) => v !== [server?.id, server?.name, server?.url, server?.command].map((x) => x ?? '')[i]));
  const [asking, setAsking] = useKept(`${kept}.asking`, false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>(`${kept}.error`, null);
  // UI-049: "Lưu" stays pressable; each wrong field says why under itself.
  const [bad, setBad] = useKeptNote<Record<string, string>>(`${kept}.bad`, {});

  const [loaded, setLoaded] = useKept(`${kept}.loaded`, false);
  useEffect(() => {
    // Once for one form: after a turn it holds what the person typed.
    if (!server || loaded) return;
    let active = true;
    // The edit form gets cwd/scope and the exact key names; values always come back blank.
    serverConfig(server.id)
      .then((cfg) => {
        if (!active) return;
        setEnv(pairs(Object.keys(cfg.env ?? {}), '='));
        setHeaders(pairs(Object.keys(cfg.headers ?? {}), ':'));
      })
      .catch(() => undefined)
      .finally(() => active && setLoaded(true));
    return () => {
      active = false;
    };
  }, [server, loaded, setEnv, setHeaders, setLoaded]);

  function body(): ServerInput {
    const config =
      transport === 'stdio'
        ? {
            command,
            args: args.split('\n').map((a) => a.trim()).filter(Boolean),
            env: parsePairs(env),
          }
        : { url, headers: parsePairs(headers, ':'), oauth };
    return { id, name: name || id, transport, enabled, default_level: level, trust_annotations: trust, config };
  }

  async function send(code?: string) {
    setBusy(true);
    setError(null);
    try {
      if (editing) await updateServer(body(), code);
      else await createServer(body(), code);
      await onDone();
    } catch (err) {
      if (err instanceof ApiError && err.code === 'secret_required') setAsking(true);
      else setError(errorText(err, t));
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const wrong: Record<string, string> = {};
    if (!id) wrong.id = t('common.form.required', { field: t('connections.id') });
    else if (!new RegExp(`^${ID_PATTERN}$`).test(id)) wrong.id = t('connections.idBad');
    if (transport === 'stdio' && !command.trim()) wrong.command = t('common.form.required', { field: t('connections.command') });
    if (transport === 'http')
      wrong.url = !url.trim() ? t('common.form.required', { field: 'URL' }) : isWebAddress(url) ? '' : t('common.form.url');
    if (!wrong.url) delete wrong.url;
    setBad(wrong);
    if (Object.keys(wrong).length > 0) {
      focusFirstInvalid(event.currentTarget);
      return;
    }
    const next = { transport, default_level: level, trust_annotations: trust, enabled };
    if (needsServerTotp(server, next)) setAsking(true);
    else void send();
  }

  const title = editing ? t('connections.editTitle', { name: server.name }) : t('connections.addCustom');

  if (asking) {
    return (
      <div>
        <TotpPrompt
          mode="secret"
          title={title}
          help={transport === 'stdio' ? t('connections.totpStdio') : t('connections.totpWiden')}
          confirmLabel={t('connections.save')}
          busy={busy}
          error={error}
          onConfirm={(code) => void send(code)}
          onCancel={() => {
            setAsking(false);
            setError(null);
          }}
        />
      </div>
    );
  }

  return (
    <form className="conn-panel conn-form" noValidate onSubmit={submit} aria-label={title}>
      <h2 className="conn-title">{title}</h2>
      <div className="conn-row">
        <div className="conn-cell">
          <label>
            <span>
              {t('connections.id')}
              <RequiredMark />
            </span>
            <input
              value={id}
              aria-required="true"
              disabled={editing}
              maxLength={24}
              {...invalidProps('conn-id-error', bad.id)}
              onChange={(e) => setId(e.target.value.toLowerCase())}
            />
            <small className="muted">{t('connections.idHint')}</small>
          </label>
          <FieldError id="conn-id-error" text={bad.id} />
        </div>
        <label>
          {t('connections.name')}
          <input className="conn-plain" value={name} maxLength={100} onChange={(e) => setName(e.target.value)} />
        </label>
        <label>
          {t('connections.transport')}
          <select value={transport} onChange={(e) => setTransport(e.target.value as 'stdio' | 'http')}>
            <option value="http">HTTP</option>
            <option value="stdio">stdio</option>
          </select>
        </label>
      </div>
      {transport === 'stdio' ? (
        <>
          <p className="conn-warn">{t('connections.stdioWarn')}</p>
          <label>
            <span>
              {t('connections.command')}
              <RequiredMark />
            </span>
            <input
              value={command}
              aria-required="true"
              spellCheck={false}
              {...invalidProps('conn-command-error', bad.command)}
              onChange={(e) => setCommand(e.target.value)}
            />
          </label>
          <FieldError id="conn-command-error" text={bad.command} />
          <label>
            {t('connections.args')}
            <textarea rows={2} value={args} spellCheck={false} onChange={(e) => setArgs(e.target.value)} />
          </label>
          <Secrets label={t('connections.env')} hint={editing ? t('connections.keepHint') : null}>
            <textarea rows={2} value={env} autoComplete="off" spellCheck={false} onChange={(e) => setEnv(e.target.value)} />
          </Secrets>
        </>
      ) : (
        <>
          <label>
            <span>
              URL
              <RequiredMark />
            </span>
            <input
              type="url"
              value={url}
              aria-required="true"
              spellCheck={false}
              {...invalidProps('conn-url-error', bad.url)}
              onChange={(e) => setUrl(e.target.value)}
            />
          </label>
          <FieldError id="conn-url-error" text={bad.url} />
          <Secrets label={t('connections.headers')} hint={editing ? t('connections.keepHint') : null}>
            <textarea
              rows={2}
              value={headers}
              autoComplete="off"
              spellCheck={false}
              onChange={(e) => setHeaders(e.target.value)}
            />
          </Secrets>
          <label>
            <input type="checkbox" checked={oauth} onChange={(e) => setOauth(e.target.checked)} />
            {t('connections.useOauth')}
          </label>
        </>
      )}
      <div className="conn-row">
        <label>
          {t('connections.defaultLevel')}
          <select value={level} onChange={(e) => setLevel(e.target.value as ToolLevel)}>
            {LEVELS.map((l) => (
              <option key={l} value={l}>
                {t(`tools.levels.${l}`)}
              </option>
            ))}
          </select>
        </label>
      </div>
      <p className="muted conn-sub">{t('connections.levelHelp')}</p>
      <label>
        <input type="checkbox" checked={trust} onChange={(e) => setTrust(e.target.checked)} />
        {t('connections.trust')}
      </label>
      {editing && (
        <label>
          <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />
          {t('connections.enabled')}
        </label>
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="conn-actions">
        <button type="button" className="secondary" onClick={onCancel}>
          {t('totp.cancel')}
        </button>
        <button type="submit" disabled={busy}>
          {t('connections.save')}
        </button>
      </div>
    </form>
  );
}

function Secrets({ label, hint, children }: { label: string; hint: string | null; children: ReactNode }) {
  return (
    <label>
      {label}
      {children}
      {hint && <small className="muted">{hint}</small>}
    </label>
  );
}
