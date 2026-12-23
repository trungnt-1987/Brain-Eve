// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// An assistant's history by project (#15): the filter menu over its chats, each project's own
// "⋮" menu (pin, open, icon, rename, delete), and the search box of its chats. The projects are
// the Brain's own, shared with the Projects page; deleting one here takes this assistant's chats
// out of it on the server, in the same step and only once the code is right (QA W1), so they
// are never deleted with it.
import {
  ChevronDown,
  Folder,
  FolderPlus,
  MoreVertical,
  Pencil,
  Pin,
  PinOff,
  Search,
  Smile,
  Trash2,
  X,
} from 'lucide-react';
import { type FocusEvent, type FormEvent, type KeyboardEvent, type ReactNode, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';

import { type Conversation, getConversation, type PersonaProjectCount, type SearchHit, searchMessages } from '../../api';
import { useTwoFactorOn } from '../../auth/twoFactor';
import { StepUpField, stepUpReady } from '../../components/StepUpField';
import type { PersonaView } from '../../pages/ChatPage';
import { NameSheet } from '../../ui/phoneKit';
import { ActionSheet, type SheetEntry } from '../../ui/Sheet';
import { createProject, patchProject, type Project, trashProject } from '../projects/api';
import { PROJECT_ICONS, projectError } from '../projects/common';
import '../projects/i18n';

/** Wait this long after the last key before searching. */
export const SEARCH_DELAY_MS = 280;
const NAME_MAX = 120;

/** Pinned projects first, in the server's order within each. */
export function sortedProjects(projects: Project[]): Project[] {
  return [...projects.filter((p) => p.pinned), ...projects.filter((p) => !p.pinned)];
}

/** The chats of ``scope``: every chat (null), those outside projects ('none') or one project's. */
export function inScope(chats: Conversation[], scope: string | null): Conversation[] {
  if (scope === null) return chats;
  if (scope === 'none') return chats.filter((c) => !c.project_id);
  return chats.filter((c) => c.project_id === scope);
}

type Count = { count: number; unread: boolean };

/** The menu's numbers for ``scope`` (null: every chat; 'none': outside projects): from the
 * server's counts over all of the assistant's chats when it has them (QA W4), else from the
 * chats the page has. ``archived`` adds the archived chats (the "delete" question). */
export function countOf(
  counts: PersonaProjectCount[] | null,
  chats: Conversation[],
  scope: string | null,
  archived: Conversation[] = [],
  withArchived = false,
): Count {
  if (counts) {
    const rows = scope === null ? counts : counts.filter((r) => r.project_id === (scope === 'none' ? null : scope));
    return {
      count: rows.reduce((n, r) => n + r.count + (withArchived ? r.archived : 0), 0),
      unread: rows.some((r) => r.unread > 0),
    };
  }
  const rows = inScope(withArchived ? [...chats, ...archived] : chats, scope);
  return { count: rows.length, unread: rows.some((c) => c.unread && !c.archived) };
}

/** The items of a menu that arrow keys move between (W12). */
function menuItems(menu: HTMLElement): HTMLElement[] {
  return [...menu.querySelectorAll<HTMLElement>('[role="menuitem"], [role="menuitemradio"]')].filter(
    (el) => !(el as HTMLButtonElement).disabled,
  );
}

function ProjectIcon({ icon }: { icon: string }) {
  const Icon = PROJECT_ICONS[icon] ?? Folder;
  return <Icon aria-hidden="true" className="pt-pf-icon" />;
}

type Editing = { id: string; kind: 'rename' | 'icon' | 'delete'; value: string };

/** The same filter on a phone: a chip that opens the projects as a sheet. What changes a project
 * (its name, icon, pin or deleting it) is on the project's own page, one press away. */
export function PhoneProjectFilter({ view }: { view: PersonaView }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const navigate = useNavigate();
  const scope = view.scopeProject;
  const current = scope && scope !== 'none' ? view.projects.find((p) => p.id === scope) : undefined;
  const label = scope === 'none' ? t('partners.projects.none') : current ? current.name : t('partners.projects.all');
  const row = (key: string | null, text: string, icon: typeof Folder): SheetEntry => {
    const info = countOf(view.counts, view.chats, key);
    return {
      id: key ?? 'all',
      icon,
      label: text,
      sub: `${t('partners.projects.count', { count: info.count })}${info.unread ? ` · ${t('partners.projects.hasUnread')}` : ''}`,
      checked: scope === key,
      onSelect: () => view.setScopeProject(key),
    };
  };
  return (
    <>
      <button
        type="button"
        className={`ph-chip${scope !== null ? ' on' : ''}`}
        aria-haspopup="dialog"
        aria-label={t('partners.projects.filter', { name: label })}
        onClick={() => setOpen(true)}
      >
        {label}
        <ChevronDown aria-hidden="true" />
      </button>
      {current && (
        <button type="button" className="ph-chip" onClick={() => void navigate(`/projects/${current.id}`)}>
          {t('chat.phone.openProject')}
        </button>
      )}
      {open && (
        <ActionSheet
          title={t('partners.projects.menuLabel')}
          onClose={() => setOpen(false)}
          items={[
            row(null, t('partners.projects.all'), Folder),
            row('none', t('partners.projects.none'), Folder),
            ...sortedProjects(view.projects).map((p) => row(p.id, p.name, PROJECT_ICONS[p.icon] ?? Folder)),
            '-',
            { icon: FolderPlus, label: t('partners.projects.create'), onSelect: () => setCreating(true) },
          ]}
        />
      )}
      {creating && (
        <NameSheet
          title={t('partners.projects.create')}
          label={t('partners.projects.createName')}
          placeholder={t('partners.projects.createName')}
          start=""
          max={NAME_MAX}
          action={t('partners.projects.createOk')}
          error={error}
          onClose={() => {
            setCreating(false);
            setError(null);
          }}
          onSave={(name) => {
            createProject({ name })
              .then(async (made) => {
                await view.reload();
                view.setScopeProject(made.id);
                setCreating(false);
                setError(null);
              })
              .catch((err: unknown) => setError(projectError(err, t)));
          }}
        />
      )}
    </>
  );
}

/** The filter button over an assistant's history, with its menu of projects. */
export function ProjectFilter({ view }: { view: PersonaView }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const twoFactor = useTwoFactorOn();
  const [open, setOpen] = useState(false);
  const [actions, setActions] = useState<string | null>(null);
  const [editing, setEditing] = useState<Editing | null>(null);
  const [creating, setCreating] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const box = useRef<HTMLDivElement | null>(null);
  const button = useRef<HTMLButtonElement | null>(null);
  const list = useRef<HTMLDivElement | null>(null);

  const scope = view.scopeProject;
  const current = scope && scope !== 'none' ? view.projects.find((p) => p.id === scope) : undefined;
  const label = scope === 'none' ? t('partners.projects.none') : current ? current.name : t('partners.projects.all');

  function close(restoreFocus: boolean) {
    setOpen(false);
    setActions(null);
    setEditing(null);
    setCreating(null);
    setError(null);
    if (restoreFocus) button.current?.focus();
  }

  const showing = open || creating !== null;

  // A click outside the menu closes it.
  useEffect(() => {
    if (!showing) return undefined;
    const onDown = (event: MouseEvent) => {
      if (box.current && !box.current.contains(event.target as Node)) {
        setOpen(false);
        setActions(null);
        setEditing(null);
        setCreating(null);
        setError(null);
      }
    };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [showing]);

  // Opened, the menu takes the focus on the chosen filter, so the arrow keys work at once.
  useEffect(() => {
    if (!open || !list.current) return;
    const items = menuItems(list.current);
    (items.find((el) => el.getAttribute('aria-checked') === 'true') ?? items[0])?.focus();
  }, [open]);

  /** Arrow Up/Down, Home and End move between the menu's items (W12). */
  function onMenuKey(event: KeyboardEvent<HTMLDivElement>) {
    const menu = event.currentTarget;
    const target = event.target as HTMLElement;
    if (!['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) return;
    if (target.closest('input, textarea, form')) return; // typing in a name or a code
    const items = menuItems(menu);
    if (items.length === 0) return;
    event.preventDefault();
    event.stopPropagation();
    const at = items.indexOf(target);
    const next =
      event.key === 'Home'
        ? 0
        : event.key === 'End'
          ? items.length - 1
          : event.key === 'ArrowDown'
            ? (at + 1) % items.length
            : (at - 1 + items.length) % items.length;
    items[next]?.focus();
  }

  /** The focus leaving the menu (Tab past it, a click elsewhere) closes it (W12). */
  function onBlur(event: FocusEvent<HTMLDivElement>) {
    const to = event.relatedTarget as Node | null;
    if (showing && to && box.current && !box.current.contains(to)) close(false);
  }

  function onKey(event: KeyboardEvent) {
    if (event.key === 'Tab' && open && !editing && creating === null) {
      // Tab leaves the menu: it closes, and the focus goes on to the next thing on the page.
      close(false);
      return;
    }
    if (event.key !== 'Escape') return;
    event.preventDefault();
    event.stopPropagation();
    if (editing) setEditing(null);
    else if (creating !== null) setCreating(null);
    else if (actions) setActions(null);
    else close(true);
  }

  function pick(next: string | null) {
    view.setScopeProject(next);
    close(true);
  }

  async function run(work: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await work();
      return true;
    } catch (err) {
      setError(projectError(err, t));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function create(event: FormEvent) {
    event.preventDefault();
    const name = (creating ?? '').trim();
    if (!name) return;
    await run(async () => {
      const made = await createProject({ name });
      await view.reload();
      view.setScopeProject(made.id);
      close(true);
    });
  }

  async function patch(project: Project, change: Parameters<typeof patchProject>[1]) {
    const done = await run(async () => {
      await patchProject(project.id, change);
      await view.reload();
    });
    if (done) {
      setEditing(null);
      setActions(null);
    }
  }

  async function remove(project: Project, code: string) {
    const ok = await run(async () => {
      // The server checks the code first, then takes ALL of this assistant's chats out of the
      // project (kept, outside any project) and trashes it, in one step (QA W1).
      await trashProject(project.id, code.trim(), view.persona);
      if (view.scopeProject === project.id) view.setScopeProject(null);
    });
    await view.reload();
    if (ok) {
      setEditing(null);
      setActions(null);
    } else if (editing) {
      setEditing({ ...editing, value: '' });
    }
  }

  function goTo(project: Project, tab: string | null) {
    close(false);
    void navigate(`/projects/${project.id}${tab ? `?tab=${tab}` : ''}`);
  }

  const counted = (key: string | null) => countOf(view.counts, view.chats, key);
  const all = counted(null);
  const outside = counted('none');

  const row = (key: string | null, text: string, info: Count, icon?: ReactNode, pinned = false) => (
    <button
      type="button"
      role="menuitemradio"
      aria-checked={scope === key}
      className="pt-pf-item"
      onClick={() => pick(key)}
    >
      {icon ?? <Folder aria-hidden="true" className="pt-pf-icon" />}
      <span className="pt-pf-name">{text}</span>
      {pinned && <Pin aria-label={t('partners.projects.pinned')} className="pt-chat-pin" />}
      {info.unread && <span className="pt-dot" aria-label={t('partners.projects.hasUnread')} />}
      <span className="pt-count" aria-label={t('partners.projects.count', { count: info.count })}>
        {info.count}
      </span>
    </button>
  );

  const editor = (project: Project) => {
    if (!editing || editing.id !== project.id) return null;
    if (editing.kind === 'rename')
      return (
        <form
          className="pt-inline pt-pf-form"
          onSubmit={(e) => {
            e.preventDefault();
            const name = editing.value.trim();
            if (name && name !== project.name) void patch(project, { name });
            else setEditing(null);
          }}
        >
          <input
            aria-label={t('partners.projects.renameLabel', { name: project.name })}
            value={editing.value}
            maxLength={NAME_MAX}
            autoFocus
            onChange={(e) => setEditing({ ...editing, value: e.target.value })}
          />
          <button type="submit" className="cx-primary pt-small" disabled={busy || !editing.value.trim()}>
            {t('chat.menu.save')}
          </button>
        </form>
      );
    if (editing.kind === 'icon')
      return (
        <div className="pt-pf-icons" role="group" aria-label={t('partners.projects.iconLabel', { name: project.name })}>
          {Object.entries(PROJECT_ICONS).map(([id, Icon]) => (
            <button
              key={id}
              type="button"
              className="icon-btn"
              aria-pressed={project.icon === id}
              aria-label={t(`projects.icons.${id}`, { defaultValue: id })}
              title={t(`projects.icons.${id}`, { defaultValue: id })}
              disabled={busy}
              onClick={() => void patch(project, { icon: id })}
            >
              <Icon aria-hidden="true" />
            </button>
          ))}
        </div>
      );
    const mine = countOf(view.counts, view.chats, project.id, view.archived, true).count;
    return (
      <form
        className="pt-chat-ask pt-pf-form"
        onSubmit={(e) => {
          e.preventDefault();
          void remove(project, editing.value);
        }}
      >
        <p>{t('partners.projects.deleteAsk', { name: project.name, count: mine })}</p>
        <StepUpField
          className="cx-field"
          autoFocus
          codeLabel={t('partners.projects.deleteCode')}
          value={editing.value}
          onChange={(value) => setEditing({ ...editing, value })}
        />
        <div className="pt-chat-ask-actions">
          <button type="button" className="cx-ghost pt-small" onClick={() => setEditing(null)}>
            {t('common.cancel')}
          </button>
          <button type="submit" className="cx-ghost pt-small pt-danger" disabled={busy || !stepUpReady(editing.value, twoFactor)}>
            {t('partners.projects.delete')}
          </button>
        </div>
      </form>
    );
  };

  const projectMenu = (project: Project) => (
    <div className="pt-menu pt-pf-sub" role="menu" aria-label={t('partners.projects.menu', { name: project.name })}>
      <button type="button" role="menuitem" disabled={busy} onClick={() => void patch(project, { pinned: !project.pinned })}>
        {project.pinned ? <PinOff aria-hidden="true" /> : <Pin aria-hidden="true" />}
        {project.pinned ? t('partners.projects.unpin') : t('partners.projects.pin')}
      </button>
      <button type="button" role="menuitem" onClick={() => goTo(project, null)}>
        {t('partners.projects.openInstructions')}
      </button>
      <button type="button" role="menuitem" onClick={() => goTo(project, 'documents')}>
        {t('partners.projects.openFiles')}
      </button>
      <button type="button" role="menuitem" onClick={() => goTo(project, 'documents')}>
        {t('partners.projects.openLinks')}
      </button>
      <button type="button" role="menuitem" onClick={() => setEditing({ id: project.id, kind: 'icon', value: '' })}>
        <Smile aria-hidden="true" />
        {t('partners.projects.changeIcon')}
      </button>
      <button type="button" role="menuitem" onClick={() => setEditing({ id: project.id, kind: 'rename', value: project.name })}>
        <Pencil aria-hidden="true" />
        {t('partners.projects.rename')}
      </button>
      <button
        type="button"
        role="menuitem"
        className="pt-danger"
        onClick={() => setEditing({ id: project.id, kind: 'delete', value: '' })}
      >
        <Trash2 aria-hidden="true" />
        {t('partners.projects.delete')}
      </button>
    </div>
  );

  return (
    <div className="pt-pf" ref={box} onKeyDown={onKey} onBlur={onBlur}>
      <div className="pt-pf-bar">
        <button
          ref={button}
          type="button"
          className="cx-ghost pt-small pt-pf-btn"
          aria-haspopup="menu"
          aria-expanded={open}
          aria-label={t('partners.projects.filter', { name: label })}
          onClick={() => (open ? close(false) : setOpen(true))}
        >
          {current ? <ProjectIcon icon={current.icon} /> : <Folder aria-hidden="true" />}
          <span className="pt-pf-name">{label}</span>
          <ChevronDown aria-hidden="true" />
        </button>
        {scope !== null && (
          <button type="button" className="icon-btn pt-pf-clear" aria-label={t('partners.projects.clear')} onClick={() => view.setScopeProject(null)}>
            <X aria-hidden="true" />
          </button>
        )}
        <button
          type="button"
          className="icon-btn pt-pf-add"
          aria-label={t('partners.projects.create')}
          title={t('partners.projects.create')}
          aria-expanded={creating !== null}
          onClick={() => {
            if (creating !== null) {
              close(false);
              return;
            }
            setOpen(false);
            setActions(null);
            setEditing(null);
            setError(null);
            setCreating('');
          }}
        >
          <FolderPlus aria-hidden="true" />
        </button>
      </div>
      {showing && (
        <div className="pt-pf-pop">
          {open && (
            <div role="menu" aria-label={t('partners.projects.menuLabel')} className="pt-pf-list" ref={list} onKeyDown={onMenuKey}>
              {row(null, t('partners.projects.all'), all)}
              {row('none', t('partners.projects.none'), outside)}
              {sortedProjects(view.projects).map((p) => (
                <div key={p.id} role="none" className="pt-pf-row">
                  <div role="none" className="pt-pf-line">
                    {row(p.id, p.name, counted(p.id), <ProjectIcon icon={p.icon} />, p.pinned)}
                    <button
                      type="button"
                      role="menuitem"
                      className="icon-btn pt-pf-more"
                      aria-label={t('partners.projects.menu', { name: p.name })}
                      aria-haspopup="menu"
                      aria-expanded={actions === p.id}
                      onClick={() => {
                        setEditing(null);
                        setActions(actions === p.id ? null : p.id);
                      }}
                    >
                      <MoreVertical aria-hidden="true" />
                    </button>
                  </div>
                  {actions === p.id && !editing && projectMenu(p)}
                  {editor(p)}
                </div>
              ))}
            </div>
          )}
          {creating !== null && (
            <form className="pt-inline pt-pf-create" onSubmit={(e) => void create(e)}>
              <input
                aria-label={t('partners.projects.createName')}
                placeholder={t('partners.projects.createName')}
                value={creating}
                maxLength={NAME_MAX}
                autoFocus
                onChange={(e) => setCreating(e.target.value)}
              />
              <button type="submit" className="cx-primary pt-small" disabled={busy || !creating.trim()}>
                {t('partners.projects.createOk')}
              </button>
            </form>
          )}
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

/** Server-side search of one assistant's chats, a moment after the last key. */
export function usePersonaSearch(query: string, persona: string): SearchHit[] | null {
  const [found, setFound] = useState<{ query: string; hits: SearchHit[] } | null>(null);
  const text = query.trim();
  useEffect(() => {
    if (!text) return undefined;
    let live = true;
    const timer = window.setTimeout(() => {
      searchMessages(text, persona).then(
        (hits) => live && setFound({ query: text, hits }),
        () => live && setFound({ query: text, hits: [] }),
      );
    }, SEARCH_DELAY_MS);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [text, persona]);
  return text && found?.query === text ? found.hits : null;
}

/** The search box over an assistant's history; ``hits`` are listed under it. */
export function ChatSearch({
  query,
  onQuery,
  hits,
  view,
  onFailed,
}: {
  query: string;
  onQuery: (value: string) => void;
  hits: SearchHit[] | null;
  view: PersonaView;
  onFailed: () => void;
}) {
  const { t } = useTranslation();
  async function openHit(hit: SearchHit) {
    const known = [...view.chats, ...view.archived].find((c) => c.id === hit.conversation_id);
    const chat = known ?? (await getConversation(hit.conversation_id).catch(() => null));
    if (chat) view.open(chat);
    else onFailed();
  }
  return (
    <>
      <div className="pt-search pt-chat-search">
        <Search aria-hidden="true" />
        <input
          type="search"
          aria-label={t('partners.projects.search')}
          placeholder={t('partners.projects.search')}
          value={query}
          maxLength={200}
          onChange={(e) => onQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Escape' && query) {
              e.preventDefault();
              onQuery('');
            }
          }}
        />
        {query && (
          <button type="button" className="icon-btn" aria-label={t('partners.projects.searchClear')} onClick={() => onQuery('')}>
            <X aria-hidden="true" />
          </button>
        )}
      </div>
      {query.trim() &&
        (hits === null ? (
          <p className="muted" role="status">
            {t('partners.projects.searching')}
          </p>
        ) : hits.length === 0 ? (
          <p className="muted" role="status">
            {t('partners.projects.noHits')}
          </p>
        ) : (
          <ul className="pt-chat-list" aria-label={t('partners.projects.hits')}>
            {hits.map((hit) => (
              <li key={`${hit.conversation_id}-${hit.message_id}`}>
                <button type="button" className="pt-chat-open pt-hit" disabled={view.busy} onClick={() => void openHit(hit)}>
                  <span className="pt-hit-title">{hit.conversation_title || t('chat.untitled')}</span>
                  {hit.role !== 'title' && (
                    <small className="pt-hit-snip">
                      {hit.snippet.map((part, i) => (part.match ? <mark key={i}>{part.text}</mark> : <span key={i}>{part.text}</span>))}
                    </small>
                  )}
                </button>
              </li>
            ))}
          </ul>
        ))}
    </>
  );
}
