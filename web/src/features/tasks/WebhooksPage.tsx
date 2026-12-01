// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { useEffect, useReducer, useState } from 'react';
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

/** Incoming webhooks (EVE-040): their own screen in the Kết nối group since round 10 (B3);
 * they used to sit under the reminders. A secret is shown once, when made or rotated. */
export function WebhooksPage() {
  const { t } = useTranslation();
  const [hooks, setHooks] = useState<Webhook[]>([]);
  const [name, setName] = useState('');
  const [scheme, setScheme] = useState<Webhook['scheme']>('eve');
  const [action, setAction] = useState<Webhook['action']>('inbox');
  const [secret, setSecret] = useState<WebhookSecret | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [version, reload] = useReducer((n: number) => n + 1, 0);

  useEffect(() => {
    let active = true;
    listWebhooks()
      .then((list) => {
        if (active) setHooks(list);
      })
      .catch((err: Error) => {
        if (active) setError(err.message);
      });
    return () => {
      active = false;
    };
  }, [version]);

  async function run(fn: () => Promise<unknown>) {
    try {
      await fn();
      setError(null);
    } catch (err) {
      setError((err as Error).message);
    }
    reload();
  }

  return (
    <section className="tasks-panel webhooks-page">
      <p className="muted">{t('tasks.webhooks.intro')}</p>
      {error && <p className="error">{t('tasks.error', { message: error })}</p>}
      <form
        className="inline-form"
        onSubmit={(e) => {
          e.preventDefault();
          void run(async () => {
            setSecret(await createWebhook({ name, scheme, action }));
            setName('');
          });
        }}
      >
        <input
          required
          aria-label={t('tasks.webhooks.name')}
          placeholder={t('tasks.webhooks.name')}
          maxLength={100}
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <select
          aria-label={t('tasks.webhooks.scheme')}
          value={scheme}
          onChange={(e) => setScheme(e.target.value as Webhook['scheme'])}
        >
          <option value="eve">Eve One (HMAC + timestamp)</option>
          <option value="github">GitHub</option>
        </select>
        <select
          aria-label={t('tasks.webhooks.action')}
          value={action}
          onChange={(e) => setAction(e.target.value as Webhook['action'])}
        >
          <option value="inbox">{t('tasks.webhooks.actions.inbox')}</option>
          <option value="kanban">{t('tasks.webhooks.actions.kanban')}</option>
        </select>
        <button type="submit">{t('tasks.webhooks.create')}</button>
      </form>
      {secret && (
        <div className="secret-once" role="alert">
          <p>{t('tasks.webhooks.secretOnce')}</p>
          <code>{secret.secret}</code>
          <p className="muted">
            {t('tasks.webhooks.url')}: <code>{secret.endpoint.path}</code>
          </p>
        </div>
      )}
      <ul className="job-list">
        {hooks.map((hook) => (
          <li key={hook.id} className={hook.enabled ? '' : 'disabled'}>
            <div>
              <strong>{hook.name}</strong> <span className="tag">{hook.scheme}</span>{' '}
              <span className="tag">{t(`tasks.webhooks.actions.${hook.action}`)}</span>
            </div>
            <div className="muted">
              <code>{hook.path}</code> · {t('tasks.webhooks.received', { count: hook.received_count })}
            </div>
            <div className="inbox-actions">
              <button type="button" onClick={() => void run(async () => setSecret(await rotateWebhook(hook.id)))}>
                {t('tasks.webhooks.rotate')}
              </button>
              <button type="button" onClick={() => void run(() => setWebhookEnabled(hook.id, !hook.enabled))}>
                {hook.enabled ? t('tasks.webhooks.disable') : t('tasks.webhooks.enable')}
              </button>
              <button
                type="button"
                className="icon"
                onClick={() => {
                  if (window.confirm(t('tasks.webhooks.confirmDelete', { name: hook.name })))
                    void run(() => deleteWebhook(hook.id));
                }}
              >
                {t('tasks.webhooks.delete')}
              </button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
