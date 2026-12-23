// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { Archive, ArchiveRestore, FolderOpen, Pin, Plus, Trash2 } from 'lucide-react';
import { type FormEvent, useEffect, useReducer, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate } from 'react-router';

import { useDialogKeys } from '../learning/dialog';
import {
  createProject,
  listProjects,
  type Project,
  type ProjectsMeta,
  type ProjectView,
  projectsMeta,
  restoreProject,
} from './api';
import { EmptyState } from '../../ui/EmptyState';
import { formatDay, PROJECT_ICONS, ProjectTile, projectError } from './common';
import './i18n';
import './projects.css';

const VIEWS: ProjectView[] = ['active', 'archived', 'trash'];

/** The project cards of the current Brain, with Archived and Trash views (EVE-096, Y1). */
export function ProjectsPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [view, setView] = useState<ProjectView>('active');
  const [loaded, setLoaded] = useState<{ view: ProjectView; rows: Project[] } | null>(null);
  const projects = loaded?.view === view ? loaded.rows : null;
  const [meta, setMeta] = useState<ProjectsMeta | null>(null);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [version, reload] = useReducer((n: number) => n + 1, 0);

  useEffect(() => {
    let active = true;
    projectsMeta()
      .then((m) => {
        if (active) setMeta(m);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    listProjects(view)
      .then((rows) => {
        if (active) setLoaded({ view, rows });
      })
      .catch((err: unknown) => {
        if (active) {
          setLoaded({ view, rows: [] });
          setError(projectError(err, t));
        }
      });
    return () => {
      active = false;
    };
  }, [view, version, t]);

  async function restore(project: Project) {
    try {
      await restoreProject(project.id);
      setError(null);
    } catch (err) {
      setError(projectError(err, t));
    }
    reload();
  }

  const emptyText =
    view === 'active' ? t('projects.empty') : view === 'archived' ? t('projects.emptyArchived') : t('projects.emptyTrash');

  return (
    <section className="page projects">
      <div className="proj-toolbar">
        <div className="tabs" role="tablist" aria-label={t('nav.projects')}>
          {VIEWS.map((v) => (
            <button
              key={v}
              type="button"
              role="tab"
              aria-selected={view === v}
              className={view === v ? 'on' : undefined}
              onClick={() => setView(v)}
            >
              {t(`projects.views.${v}`)}
            </button>
          ))}
        </div>
        <span className="spacer" />
        <button type="button" onClick={() => setCreating(true)}>
          <Plus aria-hidden="true" />
          {t('projects.new')}
        </button>
      </div>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      {projects && projects.length === 0 && (
        <EmptyState
          icon={view === 'active' ? FolderOpen : view === 'archived' ? Archive : Trash2}
          title={emptyText}
          action={
            view === 'active' ? (
              <button type="button" onClick={() => setCreating(true)}>
                <Plus aria-hidden="true" />
                {t('projects.createFirst')}
              </button>
            ) : undefined
          }
        />
      )}

      <ul className="proj-grid">
        {(projects ?? []).map((p) => (
          <li key={p.id} className="proj-card">
            {view === 'trash' ? (
              <div className="proj-card-body">
                <div className="proj-card-head">
                  <ProjectTile icon={p.icon} color={p.color} />
                  <strong className="proj-card-name" title={p.name}>{p.name}</strong>
                </div>
                {p.description && <p className="proj-card-desc">{p.description}</p>}
                <p className="proj-card-meta warn-text">
                  {p.purge_at && t('projects.purgeOn', { when: formatDay(p.purge_at) })}
                </p>
                <div>
                  <button type="button" className="secondary" onClick={() => void restore(p)}>
                    <ArchiveRestore aria-hidden="true" />
                    {t('projects.restore')}
                  </button>
                </div>
              </div>
            ) : (
              <Link
                to={`/projects/${p.id}`}
                className="proj-card-body proj-card-link"
              >
                <div className="proj-card-head">
                  <ProjectTile icon={p.icon} color={p.color} />
                  <strong className="proj-card-name" title={p.name}>{p.name}</strong>
                  {p.pinned && (
                    <span className="proj-pin" title={t('projects.pinned')}>
                      <Pin aria-label={t('projects.pinned')} />
                    </span>
                  )}
                </div>
                {p.description && <p className="proj-card-desc">{p.description}</p>}
                <p className="proj-card-meta">
                  {t('projects.counts', { chats: p.chats, documents: p.documents })}
                  {' · '}
                  {t('projects.updated', { when: formatDay(p.updated_at) })}
                </p>
              </Link>
            )}
          </li>
        ))}
      </ul>

      {creating && meta && (
        <CreateDialog
          meta={meta}
          onClose={() => setCreating(false)}
          onCreated={(project) => {
            setCreating(false);
            void navigate(`/projects/${project.id}`);
          }}
        />
      )}
    </section>
  );
}

function CreateDialog({
  meta,
  onClose,
  onCreated,
}: {
  meta: ProjectsMeta;
  onClose: () => void;
  onCreated: (project: Project) => void;
}) {
  const { t } = useTranslation();
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [icon, setIcon] = useState(meta.icons[0] ?? 'folder');
  const [color, setColor] = useState(meta.colors[0] ?? 'blue');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Like the other dialogs: the focus starts in the name box, Tab stays inside, Esc closes and
  // the focus goes back to the button that opened the dialog (QA7-010).
  const box = useRef<HTMLFormElement>(null);
  const first = useRef<HTMLInputElement>(null);
  useDialogKeys(box, first, onClose);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    try {
      onCreated(await createProject({ name: name.trim(), description: description.trim(), icon, color }));
    } catch (err) {
      setError(projectError(err, t));
      setBusy(false);
    }
  }

  return (
    <div className="proj-modal-wrap">
      <div className="proj-modal-scrim" aria-hidden="true" onClick={onClose} />
      <form
        ref={box}
        tabIndex={-1}
        className="proj-modal panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby="proj-create-title"
        onSubmit={(e) => void submit(e)}
      >
        <h2 id="proj-create-title">{t('projects.create.title')}</h2>
        <label className="field">
          <span>{t('projects.create.name')}</span>
          <input ref={first} required maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="field">
          <span>{t('projects.create.description')}</span>
          <textarea rows={2} maxLength={500} value={description} onChange={(e) => setDescription(e.target.value)} />
        </label>
        <fieldset className="field">
          <legend>{t('projects.create.icon')}</legend>
          <div className="proj-icon-pick">
            {meta.icons.map((id) => {
              const Icon = PROJECT_ICONS[id];
              return (
                <button
                  key={id}
                  type="button"
                  className={icon === id ? 'on' : undefined}
                  aria-pressed={icon === id}
                  aria-label={t(`projects.icons.${id}`, { defaultValue: id })}
                  title={t(`projects.icons.${id}`, { defaultValue: id })}
                  onClick={() => setIcon(id)}
                >
                  {Icon ? <Icon aria-hidden="true" /> : id}
                </button>
              );
            })}
          </div>
        </fieldset>
        <fieldset className="field">
          <legend>{t('projects.create.color')}</legend>
          <div className="proj-color-pick">
            {meta.colors.map((id) => (
              <button
                key={id}
                type="button"
                className={`proj-c-${id}${color === id ? ' on' : ''}`}
                aria-pressed={color === id}
                aria-label={t(`projects.colors.${id}`, { defaultValue: id })}
                title={t(`projects.colors.${id}`, { defaultValue: id })}
                onClick={() => setColor(id)}
              />
            ))}
          </div>
        </fieldset>
        <div className="proj-preview">
          <ProjectTile icon={icon} color={color} />
          <strong>{name.trim() || t('projects.create.name')}</strong>
        </div>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="proj-modal-actions">
          <button type="button" className="secondary" onClick={onClose}>
            {t('projects.create.cancel')}
          </button>
          <button type="submit" disabled={busy || !name.trim()}>
            {t('projects.create.submit')}
          </button>
        </div>
      </form>
    </div>
  );
}
