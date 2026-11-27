// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Quản lý bộ não" under System (EVE-092, PR 2b-1): create, rename, sort, default and pause.
// Each Brain keeps its own notes, chats, projects, tasks, channels and key; the account, PIN,
// AI engines and screen settings are shared. Delete (30-day trash), .zip export and import and
// opening an existing folder arrive with PR 2b-2.
import { ArrowDown, ArrowUp, Brain, Pause, Pencil, Play, Plus, Star } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { HOME_PATH } from '../shell/nav';
import { type BrainInfo, createBrain, makeDefault, openBrain, pauseBrain, renameBrain, reorderBrains } from './api';
import { useBrains } from './BrainsContext';
import { brainError, LABEL_MAX } from './errors';
import './brains.css';

type Status = { ok: boolean; text: string } | null;

export function BrainsPage() {
  const { t } = useTranslation();
  const { current, brains, maxBrains, reload } = useBrains();
  const [status, setStatus] = useState<Status>(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const [name, setName] = useState('');
  const [label, setLabel] = useState('');
  const full = brains.length >= maxBrains;

  async function run(action: () => Promise<unknown>, done: string) {
    setBusy(true);
    setStatus(null);
    try {
      await action();
      await reload();
      setStatus({ ok: true, text: done });
      return true;
    } catch (err) {
      setStatus({ ok: false, text: brainError(t, err, maxBrains) });
      return false;
    } finally {
      setBusy(false);
    }
  }

  function move(index: number, by: -1 | 1) {
    const ids = brains.map((b) => b.id);
    const other = ids[index + by];
    if (other === undefined) return;
    ids[index + by] = ids[index] ?? other;
    ids[index] = other;
    void run(() => reorderBrains(ids), t('brains.saved'));
  }

  async function create(event: FormEvent) {
    event.preventDefault();
    if (await run(() => createBrain(label), t('brains.created', { name: label.trim() }))) setLabel('');
  }

  async function rename(event: FormEvent, brain: BrainInfo) {
    event.preventDefault();
    if (await run(() => renameBrain(brain.id, name), t('brains.saved'))) setEditing(null);
  }

  return (
    <div className="page">
      <section className="panel acct-sec brains-sec" aria-labelledby="brains-list">
        <h2 id="brains-list">{t('brains.listTitle')}</h2>
        <p className="muted">{t('brains.lead')}</p>
        <ol className="brains-rows">
          {brains.map((b, index) => (
            <li key={b.id} className={editing === b.id ? 'brains-row is-editing' : 'brains-row'}>
              <Brain className="brains-icon" aria-hidden="true" />
              {editing === b.id ? (
                <form className="brains-rename" onSubmit={(e) => void rename(e, b)} noValidate>
                  <label>
                    <span className="visually-hidden">{t('brains.name')}</span>
                    <input
                      value={name}
                      maxLength={LABEL_MAX}
                      autoComplete="off"
                      autoFocus
                      onChange={(e) => setName(e.target.value)}
                    />
                  </label>
                  <button type="submit" disabled={busy || name.trim() === ''}>
                    {t('brains.save')}
                  </button>
                  <button type="button" className="btn-soft" onClick={() => setEditing(null)}>
                    {t('brains.cancel')}
                  </button>
                </form>
              ) : (
                <div className="brains-name">
                  <b>{b.label}</b>
                  <span className="brains-tags">
                    {b.id === current.id && <span className="badge badge-on">{t('brains.current')}</span>}
                    {b.is_default && <span className="badge">{t('brains.isDefault')}</span>}
                    {b.paused && <span className="badge badge-changed">{t('brains.paused')}</span>}
                  </span>
                </div>
              )}
              <div className="brains-move">
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={t('brains.up', { name: b.label })}
                  title={t('brains.up', { name: b.label })}
                  disabled={busy || index === 0}
                  onClick={() => move(index, -1)}
                >
                  <ArrowUp aria-hidden="true" />
                </button>
                <button
                  type="button"
                  className="icon-btn"
                  aria-label={t('brains.down', { name: b.label })}
                  title={t('brains.down', { name: b.label })}
                  disabled={busy || index === brains.length - 1}
                  onClick={() => move(index, 1)}
                >
                  <ArrowDown aria-hidden="true" />
                </button>
              </div>
              {editing !== b.id && (
                <div className="brains-actions">
                  <button
                    type="button"
                    className="btn-soft"
                    disabled={busy}
                    onClick={() => {
                      setEditing(b.id);
                      setName(b.label);
                    }}
                  >
                    <Pencil aria-hidden="true" />
                    {t('brains.rename')}
                  </button>
                  {!b.is_default && (
                    <button
                      type="button"
                      className="btn-soft"
                      disabled={busy}
                      onClick={() => void run(() => makeDefault(b.id), t('brains.defaultDone', { name: b.label }))}
                    >
                      <Star aria-hidden="true" />
                      {t('brains.makeDefault')}
                    </button>
                  )}
                  <button
                    type="button"
                    className="btn-soft"
                    disabled={busy}
                    onClick={() =>
                      void run(
                        () => pauseBrain(b.id, !b.paused),
                        t(b.paused ? 'brains.resumed' : 'brains.pausedDone', {
                          name: b.label,
                        }),
                      )
                    }
                  >
                    {b.paused ? <Play aria-hidden="true" /> : <Pause aria-hidden="true" />}
                    {b.paused ? t('brains.resume') : t('brains.pause')}
                  </button>
                  {b.id !== current.id && (
                    <button type="button" className="btn-soft" onClick={() => openBrain(b.id, HOME_PATH)}>
                      {t('brains.open')}
                    </button>
                  )}
                </div>
              )}
            </li>
          ))}
        </ol>
        <p className="muted">{t('brains.pauseHelp')}</p>
        {status && (
          <p role={status.ok ? 'status' : 'alert'} className={status.ok ? 'acct-ok' : 'error'}>
            {status.text}
          </p>
        )}
      </section>
      <section className="panel acct-sec brains-sec" aria-labelledby="brains-new">
        <h2 id="brains-new">{t('brains.createTitle')}</h2>
        <p className="muted">{t('brains.createLead', { count: brains.length, max: maxBrains })}</p>
        <form className="brains-create" onSubmit={(e) => void create(e)} noValidate>
          <label>
            {t('brains.name')}
            <input
              value={label}
              maxLength={LABEL_MAX}
              autoComplete="off"
              disabled={full}
              onChange={(e) => setLabel(e.target.value)}
            />
          </label>
          <button type="submit" disabled={busy || full || label.trim() === ''}>
            <Plus aria-hidden="true" />
            {t('brains.create')}
          </button>
        </form>
        {full && <p className="muted">{t('brains.error.brain_limit', { max: maxBrains })}</p>}
      </section>
      <p className="muted">{t('brains.later')}</p>
    </div>
  );
}
