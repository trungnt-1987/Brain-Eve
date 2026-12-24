// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { confirm } from '../../ui/confirm';
import { Check, Copy, KeyRound, Plus, Power, PowerOff, Search, Trash2, Webhook as WebhookIcon, X } from 'lucide-react';
import { useEffect, useMemo, useReducer, useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  createWebhook,
  deleteWebhook,
  listWebhooks,
  rotateWebhook,
  setWebhookEnabled,
  type Webhook,
  type WebhookSecret,
} from './api';
import { type Column, DataTable } from '../../ui/DataTable';
import { formatDateTime } from '../../ui/datetime';
import { BarButton, PageNote, PhoneHead } from '../../shell/phone/PhoneBar';
import { EmptyState } from '../../ui/EmptyState';
import { PhoneFacts, PhoneItem } from '../../ui/phoneKit';
import { Said, Sheet } from '../../ui/Sheet';
import { useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { FieldError, focusFirstInvalid, invalidProps, RequiredMark } from '../../ui/FieldError';

/** The whole address a sending system needs: this page's own site and the webhook's path
 * (QA3-012: only the path was shown, the owner had to add the site by hand). */
const fullUrl = (path: string) => `${window.location.origin}${path}`;

/** A value to paste elsewhere, with a "Chép" button (the secret is shown only once). */
function CopyLine({ value, label }: { value: string; label: string }) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
    } catch {
      // No clipboard (http on a LAN address): the text is on screen to select.
      setCopied(false);
    }
  }
  return (
    <span className="wh-copy">
      <code>{value}</code>
      <button type="button" className="secondary btn-sm" aria-label={label} onClick={() => void copy()}>
        {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
        {copied ? t('tasks.webhooks.copied') : t('tasks.webhooks.copy')}
      </button>
    </span>
  );
}

/** Incoming webhooks (EVE-040): their own screen in the Kết nối group since round 10 (B3);
 * they used to sit under the reminders. A secret is shown once, when made or rotated.
 * D1 (M12a): the list comes first; "Tạo webhook" opens a form with a label and a line of help
 * per field (F7), an empty list shows a box with that button (F3), and the signature details
 * sit in a folded "Chi tiết kỹ thuật" (F4). */
export function WebhooksPage() {
  const { t } = useTranslation();
  const phone = usePhone();
  const [reading, setReading] = useState<string | null>(null);
  const [hooks, setHooks] = useState<Webhook[]>([]);
  const [name, setName] = useKept('webhook.new', '');
  const [scheme, setScheme] = useState<Webhook['scheme']>('eve');
  const [action, setAction] = useState<Webhook['action']>('inbox');
  const [secret, setSecret] = useState<WebhookSecret | null>(null);
  const [error, setError] = useKeptNote<string | null>('webhook.new.error', null);
  const [open, setOpen] = useState(false);
  const [nameError, setNameError] = useKeptNote<string | null>('webhook.new.nameError', null);
  const [loaded, setLoaded] = useState(false);

  const [version, reload] = useReducer((n: number) => n + 1, 0);

  useEffect(() => {
    let active = true;
    listWebhooks()
      .then((list) => {
        if (active) {
          setHooks(list);
          setLoaded(true);
        }
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [version, setError]);

  async function run(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      setError(null);
    } catch (err) {
      setError((err as Error).message);
    }
    reload();
  }

  function closeForm() {
    setError(null);
    setOpen(false);
    setNameError(null);
    setName('');
    setScheme('eve');
    setAction('inbox');
  }

  const [query, setQuery] = useState('');
  const shown = useMemo(() => {
    const q = query.trim().toLocaleLowerCase('vi');
    return q ? hooks.filter((h) => h.name.toLocaleLowerCase('vi').includes(q)) : hooks;
  }, [hooks, query]);

  function remove(hook: Webhook) {
    void confirm({
      body: t('tasks.webhooks.confirmDelete', { name: hook.name }),
      confirmLabel: t('tasks.webhooks.delete'),
      tone: 'danger',
    }).then((ok) => {
      if (ok) void run(() => deleteWebhook(hook.id));
    });
  }

  const rotate = (hook: Webhook) => void run(async () => setSecret(await rotateWebhook(hook.id)));

  /** Phone: "Đổi khoá" stands next to other rows of a sheet, so it asks first. */
  function askRotate(hook: Webhook) {
    void confirm({ body: t('tasks.webhooks.confirmRotate', { name: hook.name }), confirmLabel: t('tasks.webhooks.rotate') }).then((ok) => {
      if (ok) rotate(hook);
    });
  }

  // v0.1.10 (doc 07 section 10): the list is the shared table. The path sits under the name in
  // small mono text so it can still be read and selected in full; row actions are icon buttons.
  const columns: Column<Webhook>[] = [
    {
      id: 'name',
      header: t('tasks.webhooks.col.name'),
      sort: (h) => h.name,
      cell: (h) => (
        <div className="wh-name">
          <strong title={h.name}>{h.name}</strong>
          <code title={fullUrl(h.path)}>{fullUrl(h.path)}</code>
          {!h.enabled && <span className="sbadge wh-off-inline">{t('tasks.webhooks.off')}</span>}
        </div>
      ),
    },
    {
      id: 'scheme',
      header: t('tasks.webhooks.col.scheme'),
      width: '140px',
      secondary: true,
      sort: (h) => h.scheme,
      cell: (h) => <span className="sbadge plain">{t(`tasks.webhooks.schemes.${h.scheme}`)}</span>,
    },
    {
      id: 'action',
      header: t('tasks.webhooks.col.action'),
      width: '190px',
      secondary: true,
      sort: (h) => h.action,
      cell: (h) => t(`tasks.webhooks.actions.${h.action}`),
    },
    {
      id: 'received',
      header: t('tasks.webhooks.col.received'),
      width: '96px',
      align: 'end',
      secondary: true,
      sort: (h) => h.received_count,
      cell: (h) => h.received_count.toLocaleString(),
    },
    {
      id: 'last',
      header: t('tasks.webhooks.col.last'),
      width: '150px',
      secondary: true,
      sort: (h) => h.last_received_at,
      cell: (h) => (h.last_received_at ? formatDateTime(h.last_received_at) : <span className="muted">{t('tasks.webhooks.never')}</span>),
    },
    {
      id: 'status',
      header: t('tasks.webhooks.col.status'),
      width: '112px',
      secondary: true,
      sort: (h) => (h.enabled ? 0 : 1),
      cell: (h) => (
        <span className={`sbadge ${h.enabled ? 'ok' : ''}`}>{h.enabled ? t('tasks.webhooks.on') : t('tasks.webhooks.off')}</span>
      ),
    },
    {
      id: 'tools',
      header: t('tasks.webhooks.col.tools'),
      width: '140px',
      align: 'end',
      cell: (h) => (
        <div className="ibtn-row">
          <button
            type="button"
            className="ibtn"
            aria-label={`${t('tasks.webhooks.rotate')}: ${h.name}`}
            title={t('tasks.webhooks.rotate')}
            onClick={() => rotate(h)}
          >
            <KeyRound aria-hidden="true" />
          </button>
          <button
            type="button"
            className="ibtn"
            aria-label={`${h.enabled ? t('tasks.webhooks.disable') : t('tasks.webhooks.enable')}: ${h.name}`}
            title={h.enabled ? t('tasks.webhooks.disable') : t('tasks.webhooks.enable')}
            onClick={() => void run(() => setWebhookEnabled(h.id, !h.enabled))}
          >
            {h.enabled ? <PowerOff aria-hidden="true" /> : <Power aria-hidden="true" />}
          </button>
          <button
            type="button"
            className="ibtn danger"
            aria-label={`${t('tasks.webhooks.delete')}: ${h.name}`}
            title={t('tasks.webhooks.delete')}
            onClick={() => remove(h)}
          >
            <Trash2 aria-hidden="true" />
          </button>
        </div>
      ),
    },
  ];

  const createButton = (
    <button type="button" onClick={() => setOpen(true)}>
      <Plus aria-hidden="true" />
      {hooks.length === 0 ? t('tasks.webhooks.createFirst') : t('tasks.webhooks.create')}
    </button>
  );

  const secretBox = secret && (
    <div className="alert warn wh-secret" role="alert">
      <KeyRound aria-hidden="true" />
      <div className="alert-body">
        <p className="alert-title">{t('tasks.webhooks.secretTitle')}</p>
        <p>{t('tasks.webhooks.secretOnce')}</p>
        <CopyLine key={secret.secret} value={secret.secret} label={t('tasks.webhooks.copySecret')} />
        <p className="muted">{t('tasks.webhooks.url')}:</p>
        <CopyLine key={secret.endpoint.path} value={fullUrl(secret.endpoint.path)} label={t('tasks.webhooks.copyUrl')} />
      </div>
      <button type="button" className="ibtn" aria-label={t('tasks.webhooks.close')} title={t('tasks.webhooks.close')} onClick={() => setSecret(null)}>
        <X aria-hidden="true" />
      </button>
    </div>
  );
  const form = open && (
    <form
      className="wh-form panel"
      aria-labelledby="wh-form-title"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        // A missing name is said under the box, in the interface language (UI-044).
        if (!name.trim()) {
          setNameError(t('common.form.required', { field: t('tasks.form.webhook') }));
          focusFirstInvalid(e.currentTarget);
          return;
        }
        setNameError(null);
        void run(async () => {
          setSecret(await createWebhook({ name, scheme, action }));
          closeForm();
        });
      }}
    >
      <h3 id="wh-form-title">{t('tasks.webhooks.create')}</h3>
      <div className="wh-field">
        <label htmlFor="wh-name">
          {t('tasks.webhooks.name')}
          <RequiredMark />
        </label>
        <input
          id="wh-name"
          aria-required="true"
          maxLength={100}
          placeholder={t('tasks.webhooks.namePlaceholder')}
          value={name}
          {...invalidProps('wh-name-error', nameError)}
          onChange={(e) => {
            setName(e.target.value);
            if (nameError && e.target.value.trim()) setNameError(null);
          }}
        />
        <FieldError id="wh-name-error" text={nameError} />
      </div>
      <div className="wh-field">
        <label htmlFor="wh-scheme">{t('tasks.webhooks.scheme')}</label>
        <select
          id="wh-scheme"
          value={scheme}
          aria-describedby="wh-scheme-help"
          onChange={(e) => setScheme(e.target.value as Webhook['scheme'])}
        >
          <option value="eve">{t('tasks.webhooks.schemes.eve')}</option>
          <option value="github">{t('tasks.webhooks.schemes.github')}</option>
        </select>
        <small id="wh-scheme-help" className="muted">
          {t(`tasks.webhooks.schemeHelp.${scheme}`)}
        </small>
      </div>
      <div className="wh-field">
        <label htmlFor="wh-action">{t('tasks.webhooks.action')}</label>
        <select
          id="wh-action"
          value={action}
          aria-describedby="wh-action-help"
          onChange={(e) => setAction(e.target.value as Webhook['action'])}
        >
          <option value="inbox">{t('tasks.webhooks.actions.inbox')}</option>
          <option value="kanban">{t('tasks.webhooks.actions.kanban')}</option>
        </select>
        <small id="wh-action-help" className="muted">
          {t('tasks.webhooks.actionHelp')}
        </small>
      </div>
      <details className="wh-details">
        <summary>{t('tasks.webhooks.details')}</summary>
        <p className="muted">{t(`tasks.webhooks.detailsText.${scheme}`)}</p>
      </details>
      <div className="wh-actions">
        <button type="submit">
          {t('tasks.webhooks.create')}
        </button>
        <button type="button" className="secondary" onClick={closeForm}>
          {t('tasks.webhooks.cancel')}
        </button>
      </div>
    </form>
  );

  if (phone) {
    const read = hooks.find((h) => h.id === reading) ?? null;
    return (
      <section className="page wh-ph">
        <PhoneHead search={hooks.length > 0 ? { value: query, onChange: setQuery, label: t('tasks.webhooks.search') } : undefined}>
          <BarButton icon={Plus} main label={t('tasks.webhooks.create')} onClick={() => setOpen(true)} />
        </PhoneHead>
        <PageNote text={t('tasks.webhooks.intro')}>{null}</PageNote>
        {error && <Said><p className="error">{t('tasks.error', { message: error })}</p></Said>}
        {secretBox}
        {loaded && hooks.length === 0 && <EmptyState icon={WebhookIcon} title={t('tasks.webhooks.empty')} action={createButton} />}
        {hooks.length > 0 && shown.length === 0 && <p className="ph-empty">{t('tasks.webhooks.noMatch')}</p>}
        {shown.length > 0 && (
          <ul className="ph-list">
            {[...shown].sort((a, b) => a.name.localeCompare(b.name, 'vi', { numeric: true, sensitivity: 'base' })).map((h) => (
              <PhoneItem
                key={h.id}
                mark={<WebhookIcon className={h.enabled ? undefined : 'quiet'} aria-hidden="true" />}
                title={h.name}
                sub={[
                  ...(h.enabled ? [] : [t('tasks.webhooks.off')]),
                  t(`tasks.webhooks.schemes.${h.scheme}`),
                  t(`tasks.webhooks.actions.${h.action}`),
                ].join(' · ')}
                onOpen={() => setReading(h.id)}
                menu={[
                  { icon: KeyRound, label: t('tasks.webhooks.rotate'), onSelect: () => askRotate(h) },
                  {
                    icon: h.enabled ? PowerOff : Power,
                    label: h.enabled ? t('tasks.webhooks.disable') : t('tasks.webhooks.enable'),
                    onSelect: () => void run(() => setWebhookEnabled(h.id, !h.enabled)),
                  },
                  '-',
                  { icon: Trash2, label: t('tasks.webhooks.delete'), danger: true, onSelect: () => remove(h) },
                ]}
                menuName={h.name}
              />
            ))}
          </ul>
        )}
        {read && (
          <Sheet title={read.name} onClose={() => setReading(null)}>
            <PhoneFacts
              facts={[
                [t('tasks.webhooks.col.status'), read.enabled ? t('tasks.webhooks.on') : t('tasks.webhooks.off')],
                [t('tasks.webhooks.col.scheme'), t(`tasks.webhooks.schemes.${read.scheme}`)],
                [t('tasks.webhooks.col.action'), t(`tasks.webhooks.actions.${read.action}`)],
                [t('tasks.webhooks.col.received'), read.received_count.toLocaleString()],
                [
                  t('tasks.webhooks.col.last'),
                  read.last_received_at ? formatDateTime(read.last_received_at) : t('tasks.webhooks.never'),
                ],
              ]}
            />
            <div className="sheet-text">
              <CopyLine value={fullUrl(read.path)} label={t('tasks.webhooks.copyUrl')} />
            </div>
          </Sheet>
        )}
        {open && (
          <Sheet title={t('tasks.webhooks.create')} tall className="fold" onClose={closeForm}>
            <div className="sheet-text ph-one">{form}</div>
          </Sheet>
        )}
      </section>
    );
  }

  return (
    <section className="tasks-panel webhooks-page">
      <div className="wh-head">
        <p className="muted">{t('tasks.webhooks.intro')}</p>
        {loaded && hooks.length > 0 && !open && createButton}
      </div>
      {error && <p className="error">{t('tasks.error', { message: error })}</p>}
      {secretBox}
      {form}
      {loaded && hooks.length === 0 && !open && (
        <EmptyState icon={WebhookIcon} title={t('tasks.webhooks.empty')} action={createButton} />
      )}
      {loaded && hooks.length > 0 && (
        <DataTable<Webhook>
          id="webhooks"
          label={t('tasks.webhooks.tableLabel')}
          columns={columns}
          rows={shown}
          rowKey={(h) => h.id}
          rowClass={(h) => (h.enabled ? '' : 'wh-off')}
          empty={{ title: t('tasks.webhooks.empty') }}
          defaultSort={{ id: 'name', dir: 'asc' }}
          toolbar={
            <label className="wh-search">
              <Search aria-hidden="true" />
              <input
                type="search"
                aria-label={t('tasks.webhooks.search')}
                placeholder={t('tasks.webhooks.search')}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
          }
        />
      )}
    </section>
  );
}
