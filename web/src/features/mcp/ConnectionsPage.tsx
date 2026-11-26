// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Kết nối MCP" screen (EVE-104, round 6: C1-C3). The owner's connected MCP servers, a small
// catalog of official servers to add in one step, and a form to add or edit any other server.
// Secrets are write-only: the screen shows which keys are set, never their values (C2). Adding or
// editing a stdio server, or widening a server's levels, needs a fresh TOTP code (C3); the server
// enforces it with 400 totp_required and the prompt opens either way.
import { BookOpen, ExternalLink, KeyRound, Pencil, Plug, Plus, RefreshCw, Trash2 } from 'lucide-react';
import { type FormEvent, type ReactNode, useCallback, useEffect, useState } from 'react';
import type { TFunction } from 'i18next';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { ApiError } from '../../api';
import type { ToolLevel } from '../../chat/socket';
import { TotpPrompt } from '../../components/TotpPrompt';
import {
  type CatalogEntry,
  createFromCatalog,
  createServer,
  deleteServer,
  listCatalog,
  listServers,
  parsePairs,
  refreshServer,
  serverConfig,
  type ServerInfo,
  type ServerInput,
  startOAuth,
  updateServer,
} from './api';
import './connections.css';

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

function hostOf(url: string | null): string {
  try {
    return new URL(url ?? '').host;
  } catch {
    return url ?? '';
  }
}

function errorText(err: unknown, t: TFunction): string {
  if (!(err instanceof ApiError)) return t('connections.failed');
  if (err.code === 'wrong_code') return t('totp.wrong');
  if (err.code === 'account_locked') return t('totp.locked');
  if (err.code === 'conflict') return t('connections.idTaken');
  const again = /^enter the value of (.+) again$/.exec(err.message);
  if (again) return t('connections.reenter', { key: again[1] });
  const required = /^(.+) is required$/.exec(err.message);
  if (required) return t('connections.required');
  return err.message;
}

export function ConnectionsPage() {
  const { t } = useTranslation();
  const [servers, setServers] = useState<ServerInfo[] | null>(null);
  const [catalog, setCatalog] = useState<CatalogEntry[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState<{ mode: 'add' } | { mode: 'edit'; server: ServerInfo } | null>(null);
  const [adding, setAdding] = useState<string | null>(null);

  const load = useCallback(async () => {
    setServers(await listServers());
  }, []);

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
  }, [t]);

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

  return (
    <section className="page connections-page">
      <div className="conn-head">
        <p className="muted">{t('connections.help')}</p>
        <button
          type="button"
          className="btn-soft"
          disabled={form?.mode === 'add'}
          onClick={() => setForm({ mode: 'add' })}
        >
          <Plus aria-hidden="true" /> {t('connections.addCustom')}
        </button>
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      {form && (
        <ServerForm
          key={form.mode === 'edit' ? form.server.id : 'add'}
          server={form.mode === 'edit' ? form.server : null}
          onDone={async () => {
            setForm(null);
            await load();
          }}
          onCancel={() => setForm(null)}
        />
      )}

      <section aria-labelledby="conn-mine">
        <h2 id="conn-mine" className="conn-title">
          {t('connections.mine')} {servers && <span className="seg-count">{servers.length}</span>}
        </h2>
        {servers && servers.length === 0 && <p className="muted">{t('connections.none')}</p>}
        <ul className="conn-grid">
          {(servers ?? []).map((server) => (
            <ServerCard
              key={server.id}
              server={server}
              busy={busy}
              onRefresh={() => void run(() => refreshServer(server.id))}
              onSignIn={() => void signIn(server)}
              onEdit={() => setForm({ mode: 'edit', server })}
              onDelete={() => void run(() => deleteServer(server.id))}
            />
          ))}
        </ul>
      </section>

      <section aria-labelledby="conn-catalog">
        <h2 id="conn-catalog" className="conn-title">
          {t('connections.catalogTitle')}
        </h2>
        <p className="muted conn-sub">{t('connections.catalogHelp')}</p>
        <ul className="conn-grid">
          {catalog.map((entry) => (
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
          ))}
        </ul>
      </section>
    </section>
  );
}

function Status({ server }: { server: ServerInfo }) {
  const { t } = useTranslation();
  let kind = 'idle';
  if (!server.enabled) kind = 'off';
  else if (server.last_error) kind = 'error';
  else if (server.oauth && !server.oauth_connected) kind = 'signin';
  else if (server.connected || server.tools.length > 0) kind = 'ok';
  return <span className={`conn-status conn-${kind}`}>{t(`connections.status.${kind}`)}</span>;
}

function ServerCard({
  server,
  busy,
  onRefresh,
  onSignIn,
  onEdit,
  onDelete,
}: {
  server: ServerInfo;
  busy: boolean;
  onRefresh: () => void;
  onSignIn: () => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const { t } = useTranslation();
  const [confirming, setConfirming] = useState(false);
  const secrets = [...server.header_keys, ...server.env_keys];
  const stdio = server.transport === 'stdio';
  return (
    <li className="conn-card">
      <div className="conn-top">
        <Plug aria-hidden="true" className="conn-icon" />
        <strong>{server.name}</strong>
        <code className="muted">{server.id}</code>
        <Status server={server} />
      </div>
      {/* Where the stored token goes: the host is enough on the card, the full URL is on hover. */}
      <p className="conn-where">
        {stdio && <span className="conn-kind">stdio</span>}
        <code title={stdio ? undefined : (server.url ?? undefined)}>
          {stdio ? [server.command, ...server.args].join(' ') : hostOf(server.url)}
        </code>
      </p>
      <p className="conn-meta">
        <span className={`lvl lvl-${server.default_level}`}>
          {t('connections.level', { level: t(`tools.levels.${server.default_level}`) })}
        </span>
        {server.trust_annotations && (
          <span className="conn-chip" title={t('connections.trustedHelp')}>
            {t('connections.trusted')}
          </span>
        )}
        {server.tools.length > 0 ? (
          <Link className="conn-tools-link" to={`/tools?q=${encodeURIComponent(`mcp:${server.id}`)}`}>
            {t('connections.toolCount', { count: server.tools.length })}
          </Link>
        ) : (
          <span>{t('connections.toolCount', { count: 0 })}</span>
        )}
        {secrets.length > 0 && (
          <span className="conn-key" title={secrets.join(', ')}>
            <KeyRound aria-hidden="true" />
            {secrets.length === 1 ? t('connections.secretSet') : t('connections.secretsSet', { count: secrets.length })}
          </span>
        )}
      </p>
      {server.oauth && (
        <p className="conn-meta">
          {server.oauth_connected ? t('connections.oauthOk') : t('connections.oauthNeeded')}
        </p>
      )}
      {server.last_error && <p className="error conn-error">{server.last_error}</p>}
      {confirming ? (
        <div className="conn-confirm" role="group" aria-label={t('connections.deleteTitle', { name: server.name })}>
          <p>{t('connections.deleteAsk', { name: server.name })}</p>
          <div className="conn-actions">
            <button type="button" className="btn-soft" onClick={() => setConfirming(false)}>
              {t('totp.cancel')}
            </button>
            <button type="button" className="btn-danger" disabled={busy} onClick={onDelete}>
              {t('connections.delete')}
            </button>
          </div>
        </div>
      ) : (
        <div className="conn-actions conn-card-actions">
          <button type="button" className="btn-soft" disabled={busy || !server.enabled} onClick={onRefresh}>
            <RefreshCw aria-hidden="true" /> {t('connections.refresh')}
          </button>
          {server.oauth && (
            <button type="button" className="btn-soft" disabled={busy} onClick={onSignIn}>
              {t('connections.signIn')}
            </button>
          )}
          {/* Edit and delete stay together on one row (VM test feedback, 26/11). */}
          <span className="conn-icons">
            <button
              type="button"
              className="btn-icon"
              disabled={busy}
              onClick={onEdit}
              aria-label={t('connections.editOf', { name: server.name })}
              title={t('connections.edit')}
            >
              <Pencil aria-hidden="true" />
            </button>
            <button
              type="button"
              className="btn-icon btn-icon-danger"
              disabled={busy}
              onClick={() => setConfirming(true)}
              aria-label={t('connections.deleteOf', { name: server.name })}
              title={t('connections.delete')}
            >
              <Trash2 aria-hidden="true" />
            </button>
          </span>
        </div>
      )}
    </li>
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
  const [values, setValues] = useState<Record<string, string>>({});
  const [id, setId] = useState(entry.id);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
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
      if (err instanceof ApiError && err.code === 'totp_required') setAsking(true);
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

  return (
    <li className={`conn-card conn-cat${open ? ' is-open' : ''}`}>
      <div className="conn-top">
        <strong>{entry.name}</strong>
        <span className="conn-chip">{t(`connections.categories.${entry.category}`)}</span>
        {added && <span className="conn-status conn-ok">{t('connections.added')}</span>}
      </div>
      <p className="conn-desc">{t(`connections.catalog.${entry.id}.desc`)}</p>
      <p className="conn-meta">
        <span className={`lvl lvl-${entry.default_level}`}>
          {t('connections.level', { level: t(`tools.levels.${entry.default_level}`) })}
        </span>
        <span>{t(`connections.auth.${entry.auth}`)}</span>
        {entry.needs_totp && <span className="conn-chip conn-chip-warn">{t('connections.needsTotp')}</span>}
      </p>
      {!open ? (
        <div className="conn-actions">
          <button type="button" className="btn-primary" disabled={added} onClick={onOpen}>
            <Plus aria-hidden="true" /> {t('connections.add')}
          </button>
          <a className="conn-link" href={entry.docs} target="_blank" rel="noopener noreferrer">
            <BookOpen aria-hidden="true" /> {t('connections.docs')}
          </a>
        </div>
      ) : asking ? (
        <TotpPrompt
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
            <button type="button" className="btn-soft" onClick={onClose}>
              {t('totp.cancel')}
            </button>
            <button type="submit" className="btn-primary" disabled={busy || !ready}>
              {t('connections.add')}
            </button>
          </div>
        </form>
      )}
    </li>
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
  const [id, setId] = useState(server?.id ?? '');
  const [name, setName] = useState(server?.name ?? '');
  const [transport, setTransport] = useState<'stdio' | 'http'>(server?.transport ?? 'http');
  const [command, setCommand] = useState(server?.command ?? '');
  const [args, setArgs] = useState((server?.args ?? []).join('\n'));
  const [env, setEnv] = useState(pairs(server?.env_keys ?? [], '='));
  const [url, setUrl] = useState(server?.url ?? '');
  const [headers, setHeaders] = useState(pairs(server?.header_keys ?? [], ':'));
  const [oauth, setOauth] = useState(server?.oauth ?? false);
  const [level, setLevel] = useState<ToolLevel>(server?.default_level ?? 'full');
  const [trust, setTrust] = useState(server?.trust_annotations ?? false);
  const [enabled, setEnabled] = useState(server?.enabled ?? true);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!server) return;
    let active = true;
    // The edit form gets cwd/scope and the exact key names; values always come back blank.
    serverConfig(server.id)
      .then((cfg) => {
        if (!active) return;
        setEnv(pairs(Object.keys(cfg.env ?? {}), '='));
        setHeaders(pairs(Object.keys(cfg.headers ?? {}), ':'));
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [server]);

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
      if (err instanceof ApiError && err.code === 'totp_required') setAsking(true);
      else setError(errorText(err, t));
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    const next = { transport, default_level: level, trust_annotations: trust, enabled };
    if (needsServerTotp(server, next)) setAsking(true);
    else void send();
  }

  const title = editing ? t('connections.editTitle', { name: server.name }) : t('connections.addCustom');

  if (asking) {
    return (
      <div>
        <TotpPrompt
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
    <form className="conn-panel conn-form" onSubmit={submit} aria-label={title}>
      <h2 className="conn-title">{title}</h2>
      <div className="conn-row">
        <label>
          {t('connections.id')}
          <input
            value={id}
            required
            disabled={editing}
            pattern={ID_PATTERN}
            maxLength={24}
            onChange={(e) => setId(e.target.value.toLowerCase())}
          />
          <small className="muted">{t('connections.idHint')}</small>
        </label>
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
            {t('connections.command')}
            <input value={command} required spellCheck={false} onChange={(e) => setCommand(e.target.value)} />
          </label>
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
            URL
            <input type="url" value={url} required spellCheck={false} onChange={(e) => setUrl(e.target.value)} />
          </label>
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
        <button type="button" className="btn-soft" onClick={onCancel}>
          {t('totp.cancel')}
        </button>
        <button type="submit" className="btn-primary" disabled={busy || !id}>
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
