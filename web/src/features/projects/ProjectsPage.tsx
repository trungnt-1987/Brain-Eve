// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { Archive, ArchiveRestore, FolderOpen, Pin, PinOff, Plus, Settings2, Trash2 } from 'lucide-react';
import { type FormEvent, type RefObject, useEffect, useReducer, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate } from 'react-router';

import { useDialogKeys } from '../learning/dialog';
import {
  createProject,
  listProjects,
  patchProject,
  type Project,
  type ProjectsMeta,
  type ProjectView,
  projectsMeta,
  restoreProject,
} from './api';
import { EmptyState } from '../../ui/EmptyState';
import { formatDay, PROJECT_ICONS, ProjectTile, projectError } from './common';
import { fold } from '../../notes/search';
import { BarButton, PhoneHead } from '../../shell/phone/PhoneBar';
import { PhoneItem, PhoneTabs } from '../../ui/phoneKit';
import { Said, Sheet } from '../../ui/Sheet';
import { useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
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
  const [creating, setCreating] = useKept('project.creating', false);
  const phone = usePhone();
  const [query, setQuery] = useState('');
  const [error, setError] = useKeptNote<string | null>('project.creating.error', null);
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
  }, [view, version, t, setError]);

  async function restore(project: Project) {
    setError(null);
    try {
      await restoreProject(project.id);
      setError(null);
    } catch (err) {
      setError(projectError(err, t));
    }
    reload();
  }

  async function change(project: Project, patch: { pinned?: boolean; archived?: boolean }) {
    setError(null);
    try {
      await patchProject(project.id, patch);
      setError(null);
    } catch (err) {
      setError(projectError(err, t));
    }
    reload();
  }

  const emptyText =
    view === 'active' ? t('projects.empty') : view === 'archived' ? t('projects.emptyArchived') : t('projects.emptyTrash');

  const dialog = creating && meta && (
    <CreateDialog
      meta={meta}
      onClose={() => setCreating(false)}
      onCreated={(project) => {
        setCreating(false);
        void navigate(`/projects/${project.id}`);
      }}
    />
  );

  if (phone) {
    const wanted = fold(query.trim());
    const rows = (projects ?? []).filter((p) => !wanted || fold(`${p.name} ${p.description}`).includes(wanted));
    return (
      <section className="page projects">
        <PhoneHead search={{ value: query, onChange: setQuery, label: t('projects.phone.search') }}>
          <BarButton icon={Plus} main label={t('projects.new')} aria-haspopup="dialog" onClick={() => setCreating(true)} />
        </PhoneHead>
        <PhoneTabs<ProjectView>
          label={t('nav.projects')}
          value={view}
          onChange={setView}
          tabs={VIEWS.map((v) => ({ id: v, label: t(`projects.views.${v}`) }))}
        />
        {error && (
          <Said>
            <p className="error" role="alert">
              {error}
            </p>
          </Said>
        )}
        {rows.length > 0 ? (
          <ul className="ph-list">
            {rows.map((p) => (
              <PhoneItem
                key={p.id}
                className="proj-ph"
                mark={<ProjectTile icon={p.icon} color={p.color} />}
                title={p.name}
                sub={
                  view === 'trash'
                    ? p.purge_at && t('projects.purgeOn', { when: formatDay(p.purge_at) })
                    : `${t('projects.counts', { chats: p.chats, documents: p.documents })} · ${formatDay(p.updated_at)}`
                }
                to={view === 'trash' ? undefined : `/projects/${p.id}`}
                right={p.pinned && view !== 'trash' ? <Pin className="quiet proj-ph-pin" role="img" aria-label={t('projects.pinned')} /> : undefined}
                menu={
                  view === 'trash'
                    ? [{ icon: ArchiveRestore, label: t('projects.restore'), onSelect: () => void restore(p) }]
                    : [
                        ...(p.archived
                          ? []
                          : [
                              {
                                icon: p.pinned ? PinOff : Pin,
                                label: p.pinned ? t('projects.page.unpin') : t('projects.page.pin'),
                                onSelect: () => void change(p, { pinned: !p.pinned }),
                              },
                            ]),
                        {
                          icon: p.archived ? ArchiveRestore : Archive,
                          label: p.archived ? t('projects.page.unarchive') : t('projects.page.archive'),
                          onSelect: () => void change(p, { archived: !p.archived }),
                        },
                        { icon: Settings2, label: t('projects.tabs.settings'), to: `/projects/${p.id}?tab=settings` },
                      ]
                }
              />
            ))}
          </ul>
        ) : (
          <div className="ph-empty">
            {projects === null ? t('common.loading') : wanted ? t('projects.phone.noMatch') : emptyText}
            {projects !== null && !wanted && view === 'active' && (
              <button type="button" onClick={() => setCreating(true)}>
                {t('projects.createFirst')}
              </button>
            )}
          </div>
        )}
        {dialog}
      </section>
    );
  }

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

      {dialog}
    </section>
  );
}

/** The keyboard rules of the box on a computer; the sheet of a phone has its own. */
function BoxKeys({ box, first, onClose }: { box: RefObject<HTMLElement | null>; first: RefObject<HTMLElement | null>; onClose: () => void }) {
  useDialogKeys(box, first, onClose);
  return null;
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
  const [name, setName] = useKept('project.new.name', '');
  const [description, setDescription] = useKept('project.new.description', '');
  const phone = usePhone();
  const [icon, setIcon] = useKept('project.new.icon', meta.icons[0] ?? 'folder');
  const [color, setColor] = useKept('project.new.color', meta.colors[0] ?? 'blue');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>('project.new.name.error', null);

  // Like the other dialogs: the focus starts in the name box, Tab stays inside, Esc closes and
  // the focus goes back to the button that opened the dialog (QA7-010).
  const box = useRef<HTMLFormElement>(null);
  const first = useRef<HTMLInputElement>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    setError(null);
    try {
      onCreated(await createProject({ name: name.trim(), description: description.trim(), icon, color }));
    } catch (err) {
      setError(projectError(err, t));
      setBusy(false);
    }
  }

  const fields = (
    <>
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
    </>
  );

  if (phone) {
    return (
      <Sheet title={t('projects.create.title')} className="fold" unsaved={name.trim() !== '' || description.trim() !== ''} onClose={onClose}>
        <form className="ph-form" onSubmit={(e) => void submit(e)}>
          {fields}
          <button type="submit" disabled={busy || !name.trim()}>
            {t('projects.create.submit')}
          </button>
        </form>
      </Sheet>
    );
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
        <BoxKeys box={box} first={first} onClose={onClose} />
        <h2 id="proj-create-title">{t('projects.create.title')}</h2>
        {fields}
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
