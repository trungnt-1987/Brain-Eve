// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { confirm } from '../../ui/confirm';
import { Plus, Webhook as WebhookIcon } from 'lucide-react';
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
import { EmptyState } from '../../ui/EmptyState';
import { FieldError, focusFirstInvalid, invalidProps, RequiredMark } from '../../ui/FieldError';

/** Incoming webhooks (EVE-040): their own screen in the Kết nối group since round 10 (B3);
 * they used to sit under the reminders. A secret is shown once, when made or rotated.
 * D1 (M12a): the list comes first; "Tạo webhook" opens a form with a label and a line of help
 * per field (F7), an empty list shows a box with that button (F3), and the signature details
 * sit in a folded "Chi tiết kỹ thuật" (F4). */
export function WebhooksPage() {
  const { t } = useTranslation();
  const [hooks, setHooks] = useState<Webhook[]>([]);
  const [name, setName] = useState('');
  const [scheme, setScheme] = useState<Webhook['scheme']>('eve');
  const [action, setAction] = useState<Webhook['action']>('inbox');
  const [secret, setSecret] = useState<WebhookSecret | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [nameError, setNameError] = useState<string | null>(null);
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

  function closeForm() {
    setOpen(false);
    setNameError(null);
    setName('');
    setScheme('eve');
    setAction('inbox');
  }

  const createButton = (
    <button type="button" className="btn-primary" onClick={() => setOpen(true)}>
      <Plus aria-hidden="true" />
      {hooks.length === 0 ? t('tasks.webhooks.createFirst') : t('tasks.webhooks.create')}
    </button>
  );

  return (
    <section className="tasks-panel webhooks-page">
      <div className="wh-head">
        <p className="muted">{t('tasks.webhooks.intro')}</p>
        {loaded && hooks.length > 0 && !open && createButton}
      </div>
      {error && <p className="error">{t('tasks.error', { message: error })}</p>}
      {secret && (
        <div className="secret-once" role="alert">
          <p>{t('tasks.webhooks.secretOnce')}</p>
          <code>{secret.secret}</code>
          <p className="muted">
            {t('tasks.webhooks.url')}: <code>{secret.endpoint.path}</code>
          </p>
        </div>
      )}
      {open && (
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
            <button type="submit" className="btn-primary">
              {t('tasks.webhooks.create')}
            </button>
            <button type="button" className="btn-soft" onClick={closeForm}>
              {t('tasks.webhooks.cancel')}
            </button>
          </div>
        </form>
      )}
      {loaded && hooks.length === 0 && !open && (
        <EmptyState icon={WebhookIcon} title={t('tasks.webhooks.empty')} action={createButton} />
      )}
      <ul className="job-list">
        {hooks.map((hook) => (
          <li key={hook.id} className={hook.enabled ? '' : 'disabled'}>
            <div>
              <strong>{hook.name}</strong> <span className="tag">{t(`tasks.webhooks.schemes.${hook.scheme}`)}</span>{' '}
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
                  void confirm({ body: t('tasks.webhooks.confirmDelete', { name: hook.name }), confirmLabel: t('tasks.webhooks.delete'), tone: 'danger' }).then((ok) => {
                    if (ok) void run(() => deleteWebhook(hook.id));
                  });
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
