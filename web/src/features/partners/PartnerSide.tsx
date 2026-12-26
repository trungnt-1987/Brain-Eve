// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The right column of the Trợ lý page: Eve Core's Model and chats; an assistant's settings,
// documents, chats and what it learned; a workflow's progress, steps and run history, or the
// form that creates or edits one (as in ma_nguon-mau doc 07).
import {
  Archive,
  ArrowDown,
  ArrowUp,
  ChevronDown,
  ChevronRight,
  Folder,
  HelpCircle,
  MessageSquare,
  MoreHorizontal,
  Paperclip,
  Pin,
  Plus,
  X,
} from 'lucide-react';
import { type FormEvent, type KeyboardEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { ApiError, type Conversation } from '../../api';
import { PhoneChatRow, useChatRows } from '../../chat/phone';
import { type MenuAt, type RowAction, RowMenu } from '../../chat/RowMenu';
import type { ToolMode } from '../../chat/socket';
import { type PersonaView, usePersonaView } from '../../pages/ChatPage';
import { formatDateTime } from '../../ui/datetime';
import { ActionSheet, useUnsaved } from '../../ui/Sheet';
import { Toggletip } from '../../ui/Toggletip';
import { useLongPress } from '../../ui/useLongPress';
import { useKept, useKeptAnswer, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { useTurn } from '../../ui/useTurn';
import { FieldError, focusFirstInvalid, invalidProps, RequiredMark } from '../../ui/FieldError';
import { defaultMascot, mascotString } from '../../ui/mascots';
import { ModelSelect, useProviders } from '../models/ModelSelect';
import { AutoSection, GoalsSection, MethodSection, PresentationSection, ReviewerSection } from '../resonance/ResonancePanels';
import { listSkills, type SkillSummary } from '../skills/api';
import {
  addLesson,
  type AgentDetail,
  type AgentInput,
  type AgentJob,
  type AgentSummary,
  type CoreState,
  createAgent,
  createWorkflow,
  editLesson,
  getAgent,
  getRun,
  type Lesson,
  listAgentJobs,
  listLessons,
  listRuns,
  stopRun,
  removeAgentAvatar,
  restoreLesson,
  revokeLesson,
  setCoreModel,
  updateAgent,
  updateWorkflow,
  uploadAgentAvatar,
  workflowExportUrl,
  type WorkflowInput,
  type WorkflowRun,
  type WorkflowStep,
  type WorkflowSummary,
} from './api';
import { AgentProcedures } from '../improvement/AgentProcedures';
import type { Project } from '../projects/api';
import { ChatSearch, inScope, PhoneProjectFilter, ProjectFilter, usePersonaSearch } from './AgentProjects';
import { AgentDocsDrawer } from './AgentDocs';
import { AgentJobs } from './AgentJobs';
import { AvatarEditor } from './AvatarEditor';
import { SideTabs } from './SideTabs';

const TOOL_MODES: ToolMode[] = ['off', 'readonly', 'safe', 'full'];
const VARS = { input: '{{input}}', prev: '{{prev}}', interpolation: { escapeValue: false } };

interface Props {
  persona: string;
  creating: 'agent' | 'workflow' | null;
  agents: AgentSummary[];
  workflows: WorkflowSummary[];
  core: CoreState | null;
  onCreated: (key: string) => void;
  onCancelCreate: () => void;
  onChanged: () => Promise<void>;
  onToast: (text: string, back?: () => unknown) => void;
}

function message(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

export function PartnerSide({ persona, creating, agents, workflows, core, onCreated, onCancelCreate, onChanged, onToast }: Props) {
  const view = usePersonaView();
  const slug = persona.split(':')[1] ?? '';
  let body;
  if (creating === 'agent') body = <AgentForm onDone={(s) => onCreated(`agent:${s}`)} onCancel={onCancelCreate} />;
  else if (creating === 'workflow')
    body = <WorkflowEditor agents={agents} onDone={(s) => onCreated(`workflow:${s}`)} onCancel={onCancelCreate} />;
  else if (persona === 'core') body = <CorePanel core={core} view={view} onChanged={onChanged} />;
  else if (persona.startsWith('agent:'))
    body = <AgentPanel key={slug} slug={slug} agents={agents} view={view} onChanged={onChanged} onToast={onToast} />;
  else {
    const flow = workflows.find((w) => w.slug === slug);
    body = flow ? <WorkflowPanel key={slug} flow={flow} agents={agents} view={view} onChanged={onChanged} /> : null;
  }
  return <aside className="cx-side pt-side">{body}</aside>;
}

/** One chat row of an assistant's history: open it, or its "..." menu (v0.1.16 #18). */
function ChatRow({
  chat,
  view,
  archived,
  menuOpen,
  onMenu,
  renaming,
  onRename,
  project,
}: {
  chat: Conversation;
  view: PersonaView;
  archived: boolean;
  menuOpen: boolean;
  onMenu: (button: HTMLElement) => void;
  renaming: string | null;
  onRename: (value: string | null) => void;
  /** The project the chat is in, tagged on the row when every chat is listed (#15). */
  project?: Project;
}) {
  const { t } = useTranslation();
  const title = chat.title || t('chat.untitled');
  // Leaving the rename puts the focus back on the row's "..." button, not on the page.
  const done = () => {
    onRename(null);
    window.setTimeout(() => document.querySelector<HTMLElement>(`[data-chat-more="${chat.id}"]`)?.focus(), 0);
  };
  if (renaming !== null)
    return (
      <li>
        <form
          className="pt-chat-rename"
          onSubmit={(e) => {
            e.preventDefault();
            const next = renaming.trim();
            done();
            if (!next || next === chat.title) return;
            // Not taken: the box opens again with the text.
            void view.rename(chat, next).then((ok) => ok || onRename(next));
          }}
        >
          <input
            aria-label={t('chat.menu.renameLabel', { title })}
            value={renaming}
            maxLength={200}
            autoFocus
            onChange={(e) => onRename(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') done();
            }}
          />
          <button type="button" className="cx-ghost pt-small" onClick={done}>
            {t('common.cancel')}
          </button>
          <button type="submit" className="cx-primary pt-small">
            {t('chat.menu.save')}
          </button>
        </form>
      </li>
    );
  return (
    <li className={menuOpen ? 'pt-chat-menu-open' : undefined}>
      <button
        type="button"
        className="pt-chat-open"
        aria-current={chat.id === view.activeId ? 'true' : undefined}
        disabled={view.busy}
        onClick={() => view.open(chat)}
      >
        {chat.pinned && !archived && <Pin aria-hidden="true" className="pt-chat-pin" />}
        <span>{title}</span>
        {project && (
          <span className="pt-chat-tag" title={project.name}>
            <Folder aria-hidden="true" />
            {project.name}
          </span>
        )}
        <small>{formatDateTime(chat.updated_at)}</small>
        {chat.unread && <span className="pt-dot" aria-label={t('partners.unread', { count: 1 })} />}
      </button>
      <button
        type="button"
        className="icon-btn pt-chat-more"
        data-chat-more={chat.id}
        aria-label={t('partners.agent.chatMenu', { title })}
        aria-haspopup="menu"
        aria-expanded={menuOpen}
        onClick={(e) => onMenu(e.currentTarget)}
      >
        <MoreHorizontal aria-hidden="true" />
      </button>
    </li>
  );
}

/** The history of a Trợ lý on a phone: a search box, one strip of chips, one line per chat. */
function PhoneChats({ view, agent }: { view: PersonaView; agent?: string }) {
  const { t } = useTranslation();
  const hold = useLongPress();
  const { rows, sheets } = useChatRows({ name: `agent.${agent ?? ''}`, projects: view.projects, busy: view.busy, onAction: view.act, onRename: view.rename });
  const [acting, setActing] = useState<Conversation | null>(null);
  const [archived, setArchived] = useState(false);
  const [query, setQuery] = useState('');
  const [searchFailed, setSearchFailed] = useState(false);
  const hits = usePersonaSearch(agent ? query : '', agent ?? '');
  const scope = agent ? view.scopeProject : null;
  const kept = inScope(view.archived, scope);
  const chats = archived ? kept : inScope(view.chats, scope);
  const shown = [...chats.filter((c) => c.pinned), ...chats.filter((c) => !c.pinned)].slice(0, 30);
  const searching = Boolean(agent && query.trim());
  return (
    <section aria-label={t('partners.agent.chats')} className="cx-ph-list pt-ph-chats">
      {agent && (
        <ChatSearch
          query={query}
          onQuery={(value) => {
            setQuery(value);
            setSearchFailed(false);
          }}
          hits={hits}
          view={view}
          onFailed={() => setSearchFailed(true)}
        />
      )}
      {searchFailed && (
        <p className="error" role="alert">
          {t('chat.actionFailed')}
        </p>
      )}
      {!searching && (
        <>
          {(agent || archived || kept.length > 0) && (
            <div className="ph-strip">
              <div className="ph-chips">
                {agent && <PhoneProjectFilter view={view} />}
                {(archived || kept.length > 0) && (
                  <button type="button" className="ph-chip" aria-pressed={archived} onClick={() => setArchived((on) => !on)}>
                    <Archive aria-hidden="true" />
                    {t('chat.archived.row')} <em>{kept.length}</em>
                  </button>
                )}
              </div>
            </div>
          )}
          {shown.length === 0 ? (
            <p className="ph-empty">
              {archived ? t('chat.archived.empty') : scope === null ? t('partners.agent.noChats') : t('partners.projects.empty')}
            </p>
          ) : (
            <ul className="ph-list">
              {shown.map((c) => (
                <PhoneChatRow
                  key={c.id}
                  chat={c}
                  active={c.id === view.activeId}
                  project={agent && scope === null ? view.projects.find((p) => p.id === c.project_id)?.name : undefined}
                  disabled={view.busy}
                  onOpen={() => view.open(c)}
                  onMenu={() => setActing(c)}
                  press={hold(() => setActing(c))}
                />
              ))}
            </ul>
          )}
        </>
      )}
      {acting && <ActionSheet title={acting.title || t('chat.untitled')} items={rows(acting)} onClose={() => setActing(null)} />}
      {sheets}
    </section>
  );
}

function ChatsSection({ view, agent }: { view: PersonaView | null; agent?: string }) {
  const phone = usePhone();
  if (!view) return null;
  return phone ? <PhoneChats view={view} agent={agent} /> : <ChatsColumn view={view} agent={agent} />;
}

/** ``agent``: an assistant's history, with its project filter and search (#15). */
function ChatsColumn({ view, agent }: { view: PersonaView; agent?: string }) {
  const { t } = useTranslation();
  const [menu, setMenu] = useState<{ id: string; at: MenuAt; trigger: HTMLElement } | null>(null);
  const [renaming, setRenaming] = useState<{ id: string; value: string } | null>(null);
  const [showArchived, setShowArchived] = useState(false);
  const [query, setQuery] = useState('');
  const [searchFailed, setSearchFailed] = useState(false);
  const hits = usePersonaSearch(agent ? query : '', agent ?? '');
  const scope = agent ? view.scopeProject : null;
  const chats = inScope(view.chats, scope);
  const archivedChats = inScope(view.archived, scope);
  const projectOf = (c: Conversation) =>
    agent && scope === null && c.project_id ? view.projects.find((p) => p.id === c.project_id) : undefined;
  const searching = Boolean(agent && query.trim());
  const all = [...view.chats, ...view.archived];
  const menuChat = menu ? all.find((c) => c.id === menu.id) : undefined;
  const closeMenu = (restoreFocus: boolean) => {
    const trigger = menu?.trigger;
    setMenu(null);
    if (restoreFocus) trigger?.focus();
  };
  const openMenu = (chat: Conversation, button: HTMLElement) => {
    if (menu?.id === chat.id) return setMenu(null);
    const r = button.getBoundingClientRect();
    setMenu({ id: chat.id, at: { x: r.right, y: r.bottom + 4, above: r.top - 4, alignRight: true }, trigger: button });
  };
  const act = (chat: Conversation, action: RowAction) => {
    if (action.type === 'rename') {
      closeMenu(false);
      setRenaming({ id: chat.id, value: chat.title });
      return;
    }
    closeMenu(true);
    view.act(chat, action);
  };
  // Pinned chats first, then the newest (the server's order within each).
  const rows = [...chats.filter((c) => c.pinned), ...chats.filter((c) => !c.pinned)].slice(0, 30);
  const row = (c: Conversation, archived: boolean) => (
    <ChatRow
      key={c.id}
      chat={c}
      view={view}
      archived={archived}
      menuOpen={menu?.id === c.id}
      onMenu={(button) => openMenu(c, button)}
      renaming={renaming?.id === c.id ? renaming.value : null}
      onRename={(value) => setRenaming(value === null ? null : { id: c.id, value })}
      project={projectOf(c)}
    />
  );
  return (
    <section aria-labelledby="pt-chats">
      <h3 id="pt-chats">
        <MessageSquare aria-hidden="true" />
        {t('partners.agent.chats')}
      </h3>
      <button type="button" className="cx-ghost pt-small" disabled={view.busy} onClick={() => view.open(null)}>
        <Plus aria-hidden="true" />
        {t('partners.agent.newChat')}
      </button>
      {agent && (
        <>
          <ProjectFilter view={view} />
          <ChatSearch
            query={query}
            onQuery={(value) => {
              setQuery(value);
              setSearchFailed(false);
            }}
            hits={hits}
            view={view}
            onFailed={() => setSearchFailed(true)}
          />
          {searchFailed && (
            <p className="error" role="alert">
              {t('chat.actionFailed')}
            </p>
          )}
        </>
      )}
      {searching ? null : rows.length === 0 ? (
        <p className="muted">{scope === null ? t('partners.agent.noChats') : t('partners.projects.empty')}</p>
      ) : (
        <ul className="pt-chat-list">{rows.map((c) => row(c, false))}</ul>
      )}
      {!searching && archivedChats.length > 0 && (
        <>
          <button
            type="button"
            className="cx-ghost pt-small pt-arch-toggle"
            aria-expanded={showArchived}
            onClick={() => setShowArchived((v) => !v)}
          >
            <Archive aria-hidden="true" />
            {t('chat.archived.row')} <span className="pt-count">{archivedChats.length}</span>
            {showArchived ? <ChevronDown aria-hidden="true" /> : <ChevronRight aria-hidden="true" />}
          </button>
          {showArchived && <ul className="pt-chat-list">{archivedChats.slice(0, 30).map((c) => row(c, true))}</ul>}
        </>
      )}
      {menu && menuChat && (
        <RowMenu
          chat={menuChat}
          at={menu.at}
          projects={view.projects}
          busy={view.busy}
          onAction={(action) => act(menuChat, action)}
          onClose={closeMenu}
        />
      )}
    </section>
  );
}

function ToolsSection({ view }: { view: PersonaView | null }) {
  const { t } = useTranslation();
  if (!view?.toolsEnabled) return null;
  return (
    <section aria-labelledby="pt-tools">
      <label id="pt-tools" htmlFor="pt-tool-mode" className="cx-field">
        {t('partners.agent.tools')}
      </label>
      <select
        id="pt-tool-mode"
        value={view.toolMode}
        disabled={view.busy}
        onChange={(e) => view.onToolMode(e.target.value as ToolMode)}
      >
        {TOOL_MODES.map((mode) => (
          <option key={mode} value={mode}>
            {t(`chat.toolModes.${mode}`)}
          </option>
        ))}
      </select>
      <p className="muted">{t(`chat.side.modeHelp.${view.toolMode}`)}</p>
    </section>
  );
}

function CorePanel({ core, view, onChanged }: { core: CoreState | null; view: PersonaView | null; onChanged: () => Promise<void> }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const providers = useProviders();
  const [error, setError] = useState<string | null>(null);
  return (
    <SideTabs name="core" tabs={['history', 'settings']}>
      {(tab) =>
        tab === 'history' ? (
          <>
            {!phone && <ToolsSection view={view} />}
            <ChatsSection view={view} />
          </>
        ) : (
          <>
            {phone && <ToolsSection view={view} />}
            <section aria-labelledby="pt-core">
              <h3 id="pt-core">{t('partners.core.model')}</h3>
              <ModelSelect
                id="pt-core-model"
                labelledBy="pt-core"
                providers={providers}
                provider={core?.provider ?? ''}
                model={core?.model ?? ''}
                emptyLabel={t('partners.core.followOrder')}
                onChange={(p, m) => {
                  setCoreModel(p || null, m || null)
                    .then(() => onChanged())
                    .then(() => setError(null))
                    .catch((err: unknown) => setError(message(err)));
                }}
              />
              <p className="muted">{t('partners.core.modelHelp')}</p>
              {error && (
                <p className="error" role="alert">
                  {t('partners.saveFailed', { message: error })}
                </p>
              )}
            </section>
          </>
        )
      }
    </SideTabs>
  );
}

const LEVELS = ['off', 'low', 'medium', 'high', 'xhigh', 'ultra'] as const;

/** The settings form; without ``agent`` it creates one. Ctrl+S saves (sample). */
function AgentForm({
  agent,
  onDone,
  onCancel,
  onOpenDocs,
}: {
  agent?: AgentDetail;
  onDone: (slug: string) => void;
  onCancel?: () => void;
  onOpenDocs?: () => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const providers = useProviders();
  // Chat tools turned off on the server: no tool level to choose (as the old in-chat picker).
  const toolsShown = usePersonaView()?.toolsEnabled !== false;
  const [skills, setSkills] = useState<SkillSummary[] | null>(null);
  // A new assistant starts with a mascot of its own, saved with it (never re-picked from its name).
  const [firstMascot] = useKept('agent.new.mascot', () => mascotString(defaultMascot(`new-${Math.random()}`)));
  const start = useMemo<AgentInput>(
    () => ({
      name: agent?.name ?? '',
      role: agent?.role ?? '',
      prompt: agent?.prompt ?? '',
      skills: agent?.skills ?? [],
      provider: agent?.provider ?? '',
      model: agent?.model ?? '',
      tags: agent?.tags ?? [],
      avatar: agent ? (agent.avatar ?? '') : firstMascot,
      reasoning: agent?.reasoning ?? '',
      tool_mode: agent?.tool_mode ?? '',
    }),
    [agent, firstMascot],
  );
  const [form, setForm] = useKept<AgentInput>(`agent.${agent?.slug ?? 'new'}`, start);
  // undefined = keep the saved picture, null = remove it, Blob = a new one (with its preview).
  const [picture, setPicture] = useKeptAnswer<{ png: Blob | null; preview: string | null } | undefined>(`agent.${agent?.slug ?? 'new'}.picture`, undefined);
  const [state, setState] = useState<'idle' | 'saving' | 'saved'>('idle');
  const [error, setError] = useKeptNote<string | null>(`agent.${agent?.slug ?? 'new'}.error`, null);
  const [nameError, setNameError] = useKeptNote<string | null>(`agent.${agent?.slug ?? 'new'}.nameError`, null);
  const formRef = useRef<HTMLFormElement>(null);
  // Saved text comes back trimmed, and the keyboard of a phone leaves a space after a word it completes.
  const told = (input: AgentInput) => JSON.stringify(input, phone ? (_, value: unknown) => (typeof value === 'string' ? value.trim() : value) : undefined);
  const dirty = told(form) !== told(start) || picture !== undefined;
  useUnsaved(dirty);

  // The assistant changed behind the form (a document was attached): fields not touched follow.
  const seen = useRef(start);
  useEffect(() => {
    const before = seen.current;
    seen.current = start;
    setForm((f) => (JSON.stringify(f) === JSON.stringify(before) ? start : f));
  }, [start, setForm]);

  useEffect(() => {
    let live = true;
    listSkills()
      .then((rows) => live && setSkills(rows.filter((s) => s.enabled)))
      .catch(() => live && setSkills([]));
    return () => {
      live = false;
    };
  }, []);

  async function save(event?: FormEvent) {
    event?.preventDefault();
    if (!form.name.trim()) {
      // UI-047: the line sits under the name field, which is scrolled into sight and focused.
      setNameError(t('partners.agent.needName'));
      focusFirstInvalid(formRef.current);
      return;
    }
    setNameError(null);
    setState('saving');
    try {
      const png = picture?.png ?? null;
      // A new picture replaces the mascot on the server; a mascot picked replaces the picture.
      const payload = { ...form, avatar: png ? '' : form.avatar };
      const done = agent
        ? await updateAgent(agent.slug, { ...payload, base_hash: agent.content_hash })
        : await createAgent(payload);
      const slug = done.slug ?? agent?.slug ?? '';
      if (picture !== undefined && slug) {
        if (png) await uploadAgentAvatar(slug, png);
        else if (agent?.avatar_url) await removeAgentAvatar(slug);
      }
      setError(null);
      setPicture(undefined);
      setState('saved');
      onDone(slug);
    } catch (err) {
      setState('idle');
      setError(err instanceof ApiError && err.status === 409 ? t('partners.changed') : t('partners.saveFailed', { message: message(err) }));
    }
  }

  function onKey(event: KeyboardEvent<HTMLFormElement>) {
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
      event.preventDefault();
      void save();
    }
  }

  const set = (patch: Partial<AgentInput>) => {
    setForm((f) => ({ ...f, ...patch }));
    setState('idle');
  };

  // What the avatar editor shows: the new picture, else the saved one unless a mascot was picked.
  const savedUrl = agent?.avatar_url ?? null;
  const imageUrl = picture ? picture.preview : form.avatar !== start.avatar ? null : savedUrl;
  const docCount = (agent?.file_list.length ?? 0) + (agent?.link_list.length ?? 0) + (agent?.repo_list?.length ?? 0);

  const untrusted = Boolean(agent?.untrusted);
  return (
    <form ref={formRef} className="pt-form" noValidate onSubmit={(e) => void save(e)} onKeyDown={onKey}>
      <h3>{agent ? t('partners.agent.settings') : t('partners.newAgent')}</h3>
      {untrusted && (
        <p className="pt-warn" role="note">
          {t('partners.untrusted')}
        </p>
      )}
      {agent?.from_store && (
        <p className="muted" role="note">
          {t('partners.fromStore')}
        </p>
      )}
      <AvatarEditor
        slug={agent?.slug ?? firstMascot}
        avatar={form.avatar ?? ''}
        imageUrl={imageUrl}
        onMascot={(value) => {
          setPicture(undefined);
          set({ avatar: value });
        }}
        onPicture={(png, preview) => {
          setPicture({ png, preview });
          setState('idle');
        }}
      />
      <div className="pt-frow">
        <label htmlFor="pt-name">
          {t('partners.agent.name')}
          <RequiredMark />
        </label>
        <div className="pt-ctl">
          <input
            id="pt-name"
            value={form.name}
            maxLength={80}
            aria-required="true"
            {...invalidProps('pt-name-error', nameError)}
            onChange={(e) => {
              set({ name: e.target.value });
              if (nameError) setNameError(null);
            }}
          />
          <FieldError id="pt-name-error" text={nameError} />
        </div>
      </div>
      <div className="pt-frow">
        <label htmlFor="pt-role">{t('partners.agent.role')}</label>
        <input
          id="pt-role"
          value={form.role}
          maxLength={300}
          placeholder={t('partners.agent.rolePlaceholder')}
          onChange={(e) => set({ role: e.target.value })}
        />
      </div>
      <div className="pt-frow pt-docfield">
        <span className="pt-label">
          {t('partners.agent.docs')}
          <Toggletip label={t('partners.docs.infoLabel')} text={t('partners.docs.info')}>
            <HelpCircle aria-hidden="true" />
          </Toggletip>
        </span>
        <div className="pt-ctl">
          <button type="button" className="pt-docbtn" disabled={!agent || !onOpenDocs} onClick={onOpenDocs}>
            <Paperclip aria-hidden="true" />
            <span>{t('partners.docs.open')}</span>
            {docCount > 0 && <span className="pt-count">{docCount}</span>}
          </button>
        </div>
        {!agent && <HelpLine text={t('partners.agent.docsNeedSave')} />}
      </div>
      <label htmlFor="pt-prompt">{t('partners.agent.prompt')}</label>
      <textarea id="pt-prompt" rows={8} value={form.prompt} maxLength={100_000} onChange={(e) => set({ prompt: e.target.value })} />
      {toolsShown && (
        <div className="pt-frow">
          <label htmlFor="pt-agent-tool">{t('partners.agent.toolDefault')}</label>
          <div className="pt-ctl">
            <select
              id="pt-agent-tool"
              value={form.tool_mode || 'full'}
              onChange={(e) => set({ tool_mode: e.target.value === 'full' && !start.tool_mode ? '' : e.target.value })}
            >
              {TOOL_MODES.map((mode) => (
                <option key={mode} value={mode}>
                  {t(`chat.toolModes.${mode}`)}
                </option>
              ))}
            </select>
          </div>
          <HelpLine text={`${t(`chat.side.modeHelp.${form.tool_mode || 'full'}`)} ${t('partners.agent.toolDefaultHelp')}`} />
        </div>
      )}
      <fieldset className="pt-group pt-skills">
        <legend>{t('partners.agent.skills')}</legend>
        {skills !== null && skills.length === 0 && <p className="muted">{t('partners.agent.noVaultSkills')}</p>}
        {(skills ?? []).map((s) => (
          <label key={s.slug} className="pt-check" title={s.description}>
            <input
              type="checkbox"
              checked={form.skills.includes(s.slug)}
              onChange={(e) =>
                set({ skills: e.target.checked ? [...form.skills, s.slug] : form.skills.filter((x) => x !== s.slug) })
              }
            />
            {s.name}
          </label>
        ))}
      </fieldset>
      <div className="pt-group">
        <div className="pt-frow">
          <label htmlFor="pt-model">{t('partners.agent.model')}</label>
          <ModelSelect
            id="pt-model"
            providers={providers}
            provider={form.provider}
            model={form.model}
            emptyLabel={t('partners.agent.modelDefault')}
            onChange={(provider, model) => set({ provider, model })}
          />
        </div>
        <div className="pt-frow">
          <label htmlFor="pt-reasoning">{t('partners.reasoning.label')}</label>
          <div className="pt-ctl">
            <select id="pt-reasoning" value={form.reasoning ?? ''} onChange={(e) => set({ reasoning: e.target.value })}>
              <option value="">{t('partners.reasoning.follow')}</option>
              {LEVELS.map((level) => (
                <option key={level} value={level}>
                  {t(`chat.effort.levels.${level}`)}
                </option>
              ))}
            </select>
          </div>
          <HelpLine text={t('partners.reasoning.help')} />
        </div>
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="pt-savebar">
        <span className={dirty ? 'pt-dirty' : 'muted'}>
          {state === 'saving' ? t('partners.saving') : dirty ? t('partners.unsaved') : state === 'saved' || agent ? t('partners.saved') : ''}
        </span>
        {onCancel && (
          <button type="button" className="cx-ghost pt-small" onClick={onCancel}>
            {t('partners.agent.cancel')}
          </button>
        )}
        <button
          type="submit"
          className="cx-primary pt-small"
          disabled={state === 'saving' || (agent !== undefined && !dirty && !untrusted)}
        >
          {untrusted && !dirty ? t('partners.trust') : agent ? t('partners.agent.save') : t('partners.agent.create')}
        </button>
      </div>
    </form>
  );
}

/**
 * The help under a settings row (v0.1.22, owner 19/12): its own full-width line under the label and
 * the control, kept to ONE line. When the side column is too narrow the end is cut with "…"; a click
 * (or Enter) shows the whole text, and the full text is always in the tooltip and for screen readers.
 */
function HelpLine({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  return (
    <button
      type="button"
      className={`pt-help${open ? ' open' : ''}`}
      title={open ? undefined : text}
      aria-expanded={open}
      onClick={() => setOpen((v) => !v)}
    >
      {text}
    </button>
  );
}

function AgentPanel({
  slug,
  agents,
  view,
  onChanged,
  onToast,
}: {
  slug: string;
  agents: AgentSummary[];
  view: PersonaView | null;
  onChanged: () => Promise<void>;
  onToast: (text: string, back?: () => unknown) => void;
}) {
  const { t } = useTranslation();
  const [agent, setAgent] = useState<AgentDetail | null>(null);
  const [lessons, setLessons] = useState<Lesson[] | null>(null);
  const [error, setError] = useKeptNote<string | null>(`agent.${slug}.rule.error`, null);
  const [rule, setRule] = useKept(`agent.${slug}.rule`, '');
  const [editing, setEditing] = useKept<{ id: number; text: string } | null>(`agent.${slug}.lesson`, null);
  const [docs, setDocs] = useKept(`agent.${slug}.docs`, false);
  const [jobs, setJobs] = useState<AgentJob[] | null>(null);
  const [jobsFailed, setJobsFailed] = useState(false);

  const load = useCallback(async () => {
    try {
      const [detail, learned] = await Promise.all([getAgent(slug), listLessons(slug)]);
      setAgent(detail);
      setLessons(learned);
      setError(null);
    } catch (err) {
      setError(message(err));
    }
  }, [slug, setError]);

  useEffect(() => {
    let live = true;
    Promise.all([getAgent(slug), listLessons(slug)])
      .then(([detail, learned]) => {
        if (!live) return;
        setAgent(detail);
        setLessons(learned);
      })
      .catch((err: unknown) => live && setError(message(err)));
    return () => {
      live = false;
    };
  }, [slug, setError]);

  // A finished answer may have taught a lesson: the list shows it.
  const chatsSeen = view?.chats.map((c) => c.updated_at).join('|');
  useEffect(() => {
    if (chatsSeen === undefined) return;
    listLessons(slug)
      .then(setLessons)
      .catch(() => undefined);
  }, [chatsSeen, slug]);

  // The jobs of the assistant: loaded once and again when a chat has just finished an answer.
  useEffect(() => {
    let live = true;
    listAgentJobs(slug)
      .then((answer) => {
        if (!live) return;
        setJobs(answer.jobs);
        setJobsFailed(false);
      })
      .catch(() => live && setJobsFailed(true));
    return () => {
      live = false;
    };
  }, [slug, chatsSeen]);

  async function act(run: () => Promise<unknown>) {
    try {
      await run();
      setError(null);
    } catch (err) {
      setError(message(err));
    }
    await load();
    await onChanged();
  }

  if (!agent) return error ? <p className="error pt-pad">{error}</p> : <p className="muted pt-pad">{t('common.loading')}</p>;

  const waiting = (jobs ?? []).filter((j) => j.bucket === 'needs_you').length;
  const others = agents.map((a) => ({ slug: a.slug, name: a.name }));
  return (
    <>
      <SideTabs name={`agent.${agent.slug}`} tabs={['history', 'work', 'settings']} badges={{ work: waiting }}>
        {(tab) => {
          if (tab === 'history')
            return <ChatsSection view={view} agent={`agent:${slug}`} />;
          if (tab === 'work')
            return (
              <>
                <AgentJobs jobs={jobs} failed={jobsFailed} />
                <AgentProcedures slug={agent.slug} others={others} />
                <section aria-labelledby="pt-learned">
                  <h3 id="pt-learned">{t('partners.agent.learned')}</h3>
                  <p className="muted">{t('partners.agent.learnedHelp')}</p>
                  {lessons !== null && lessons.length === 0 && <p className="muted">{t('partners.agent.noLessons')}</p>}
                  <ul className="pt-lessons">
                    {(lessons ?? []).map((l) => (
                      <li key={l.id}>
                        {editing?.id === l.id ? (
                          <form
                            className="pt-inline"
                            onSubmit={(e) => {
                              e.preventDefault();
                              const text = editing.text.trim();
                              if (text)
                                void act(async () => {
                                  await editLesson(slug, l.id, text);
                                  setEditing(null);
                                });
                            }}
                          >
                            <input
                              value={editing.text}
                              maxLength={300}
                              aria-label={t('partners.agent.edit')}
                              onChange={(e) => setEditing({ id: l.id, text: e.target.value })}
                            />
                            <button type="submit" className="cx-ghost pt-small">
                              {t('partners.agent.save2')}
                            </button>
                          </form>
                        ) : (
                          <p>{l.text}</p>
                        )}
                        <small className="muted">
                          {t(`partners.agent.where.${l.where}`, { defaultValue: l.where })} ·{' '}
                          {t(`partners.agent.source.${l.source}`, { defaultValue: l.source })} · {formatDateTime(l.created_at)}
                        </small>
                        <span className="pt-inline">
                          <button type="button" className="cx-ghost pt-small" onClick={() => setEditing({ id: l.id, text: l.text })}>
                            {t('partners.agent.edit')}
                          </button>
                          <button
                            type="button"
                            className="cx-ghost pt-small"
                            onClick={() =>
                              void act(async () => {
                                await revokeLesson(slug, l.id);
                                onToast(t('partners.agent.revoked'), () => restoreLesson(slug, l.id).then(() => load()));
                              })
                            }
                          >
                            {t('partners.agent.revoke')}
                          </button>
                        </span>
                      </li>
                    ))}
                  </ul>
                  <form
                    className="pt-inline"
                    onSubmit={(e) => {
                      e.preventDefault();
                      const text = rule.trim();
                      if (!text) return;
                      void act(async () => {
                        await addLesson(slug, text);
                        setRule('');
                      });
                    }}
                  >
                    <input
                      value={rule}
                      maxLength={300}
                      placeholder={t('partners.agent.addRule')}
                      aria-label={t('partners.agent.addRule')}
                      onChange={(e) => setRule(e.target.value)}
                    />
                    <button type="submit" className="cx-ghost pt-small">
                      {t('partners.agent.addRuleButton')}
                    </button>
                  </form>
                </section>
                <PresentationSection slug={slug} refreshKey={chatsSeen} />
                <MethodSection slug={slug} refreshKey={chatsSeen} />
                <ReviewerSection slug={slug} candidates={agents} />
                <GoalsSection slug={slug} refreshKey={chatsSeen} />
                <AutoSection slug={slug} />
                <section aria-labelledby="pt-memory">
                  <h3 id="pt-memory">{t('partners.agent.memory')}</h3>
                  <Link className="cx-side-link" to={`/brain?note=${encodeURIComponent(agent.memory_path)}`}>
                    {t('partners.agent.memoryOpen', { path: agent.memory_path })}
                  </Link>
                  {agent.workflows.length > 0 && (
                    <p className="muted">{t('partners.agent.usedBy', { list: agent.workflows.join(', ') })}</p>
                  )}
                </section>
              </>
            );
          return <AgentForm key={slug} agent={agent} onDone={() => void act(async () => undefined)} onOpenDocs={() => setDocs(true)} />;
        }}
      </SideTabs>
      {docs && <AgentDocsDrawer slug={slug} onClose={() => setDocs(false)} onChanged={() => void act(async () => undefined)} />}
      {error && (
        <p className="error pt-pad" role="alert">
          {error}
        </p>
      )}
    </>
  );
}

function statusText(t: (key: string) => string, status: string): string {
  return t(`partners.workflow.status.${status}`);
}

function WorkflowPanel({
  flow,
  agents,
  view,
  onChanged,
}: {
  flow: WorkflowSummary;
  agents: AgentSummary[];
  view: PersonaView | null;
  onChanged: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [editing, setEditing] = useKept(`workflow.${flow.slug}.editing`, false);
  const [runs, setRuns] = useState<WorkflowRun[] | null>(null);
  const [open, setOpen] = useState<WorkflowRun | null>(null);
  const openTurn = useTurn();
  const run = view?.run ?? null;
  const finished = run?.finished ?? false;

  useEffect(() => {
    let live = true;
    listRuns(flow.slug)
      .then((rows) => live && setRuns(rows))
      .catch(() => live && setRuns([]));
    return () => {
      live = false;
    };
  }, [flow.slug, finished]);

  // A run is background work (QA5-002, v0.1.28): it goes on after its page was closed, left
  // or reloaded. Such a run is not on this page's socket, so the history is read again every
  // few seconds while one is running, and "Dừng" for it is a call of its own.
  const liveHere = run !== null && !run.finished;
  const background = !liveHere && (runs ?? []).some((r) => r.status === 'running');
  const wasRunning = useRef<Set<string>>(new Set());
  const activeId = view?.activeId ?? null;
  const reopen = () => {
    const chat = view?.chats.find((c) => c.id === activeId);
    if (chat && !view?.busy) view?.open(chat);
  };
  const reopenRef = useRef(reopen);
  useEffect(() => {
    reopenRef.current = reopen;
  });
  useEffect(() => {
    const now = new Set((runs ?? []).filter((r) => r.status === 'running').map((r) => r.id));
    const ended = (runs ?? []).filter((r) => wasRunning.current.has(r.id) && !now.has(r.id));
    wasRunning.current = now;
    // The run of the chat on screen ended in the background: show its answer.
    if (!liveHere && ended.some((r) => r.conversation_id !== null && r.conversation_id === activeId)) reopenRef.current();
  }, [runs, liveHere, activeId]);
  useEffect(() => {
    if (!background) return undefined;
    const timer = window.setInterval(() => {
      listRuns(flow.slug)
        .then(setRuns)
        .catch(() => undefined);
    }, 3000);
    return () => window.clearInterval(timer);
  }, [background, flow.slug]);

  if (editing)
    return (
      <WorkflowEditor
        flow={flow}
        agents={agents}
        onDone={() => {
          setEditing(false);
          void onChanged();
        }}
        onCancel={() => setEditing(false)}
      />
    );

  return (
    <SideTabs name={`flow.${flow.slug}`} tabs={['history', 'settings']}>
      {(tab) =>
        tab === 'history' ? (
          <>
            {run && (
              <section aria-labelledby="pt-progress">
                <h3 id="pt-progress">{t('partners.workflow.progress', { number: run.number })}</h3>
                <ol className="pt-steps">
                  {run.steps.map((s) => (
                    <li key={s.i} className={`pt-step pt-step-${s.status}`}>
                      <span>{s.name}</span>
                      <small>
                        {statusText(t, s.status)}
                        {s.verified === true && ` · ${t('partners.workflow.verified')}`}
                        {s.verified === false && ` · ${t('partners.workflow.failedVerify')}`}
                      </small>
                      {s.error && <small className="error">{s.error}</small>}
                    </li>
                  ))}
                </ol>
              </section>
            )}
            {!phone && <ToolsSection view={view} />}
            <ChatsSection view={view} />
            <section aria-labelledby="pt-runs">
              <h3 id="pt-runs">{t('partners.workflow.runs')}</h3>
              {runs !== null && runs.length === 0 && <p className="muted">{t('partners.workflow.noRuns')}</p>}
              <ul className="pt-runs">
                {(runs ?? []).map((r) => (
                  <li key={r.id}>
                    <button
                      type="button"
                      aria-expanded={open?.id === r.id}
                      onClick={() => {
                        const mine = openTurn();
                        if (open?.id === r.id) setOpen(null);
                        else
                          void getRun(r.id)
                            .catch(() => r)
                            .then((read) => mine() && setOpen(read));
                      }}
                    >
                      {open?.id === r.id ? <ChevronDown aria-hidden="true" /> : <ChevronRight aria-hidden="true" />}
                      <span>{t('partners.workflow.run', { number: r.number })}</span>
                      <small>
                        {statusText(t, r.status)} · {t('partners.workflow.seconds', { count: Math.round(r.seconds) })} ·{' '}
                        {formatDateTime(r.started_at)}
                      </small>
                    </button>
                    {r.status === 'running' && !liveHere && (
                      <p className="pt-run-stop">
                        <span className="muted">{t('partners.workflow.background')}</span>
                        <button
                          type="button"
                          className="cx-ghost pt-small"
                          aria-label={t('partners.workflow.stopRun', { number: r.number })}
                          onClick={() => {
                            void stopRun(r.id)
                              .catch(() => undefined)
                              .then(() => listRuns(flow.slug))
                              .then(setRuns)
                              .catch(() => undefined);
                          }}
                        >
                          {t('partners.workflow.stop')}
                        </button>
                      </p>
                    )}
                    {open?.id === r.id && <RunDetail run={open} view={view} />}
                  </li>
                ))}
              </ul>
            </section>
          </>
        ) : (
          <>
            {phone && <ToolsSection view={view} />}
            <section aria-labelledby="pt-wf">
              <h3 id="pt-wf">{t('partners.workflow.steps')}</h3>
              {flow.untrusted && (
                <p className="pt-warn" role="note">
                  {t('partners.untrusted')}
                </p>
              )}
              {flow.missing_agents.length > 0 && (
                <p className="error">{t('partners.workflow.missing', { list: flow.missing_agents.join(', ') })}</p>
              )}
              <ol className="pt-steps">
                {flow.steps.map((s, i) => (
                  <li key={i}>
                    <b>{s.agent_name || s.agent}</b>
                    <small className="muted">{s.task.slice(0, 160)}</small>
                    {s.verify_agent && (
                      <small className="muted">
                        {t('partners.workflow.editor.verify')}: {s.verify_name || s.verify_agent} · {s.max_retries}
                      </small>
                    )}
                  </li>
                ))}
              </ol>
              <div className="pt-inline">
                <button type="button" className="cx-ghost pt-small" onClick={() => setEditing(true)}>
                  {t('partners.workflow.edit')}
                </button>
                <a className="cx-ghost pt-small" href={workflowExportUrl(flow.slug)}>
                  {t('partners.workflow.export')}
                </a>
              </div>
            </section>
          </>
        )
      }
    </SideTabs>
  );
}

function RunDetail({ run, view }: { run: WorkflowRun; view: PersonaView | null }) {
  const { t } = useTranslation();
  const chat = view?.chats.find((c) => c.id === run.conversation_id);
  return (
    <div className="pt-run">
      {run.input && (
        <p>
          <b>{t('partners.workflow.input')}:</b> {run.input.slice(0, 400)}
        </p>
      )}
      {run.steps.map((s) => (
        <div key={s.i} className="pt-run-step">
          <p>
            <b>{s.agent_name || s.agent}</b> · {statusText(t, s.status)}
            {s.verified === true && ` · ${t('partners.workflow.verified')}`}
            {s.verified === false && ` · ${t('partners.workflow.failedVerify')}`}
            {s.attempts > 1 && ` · ${t('partners.workflow.attempts', { count: s.attempts })}`}
          </p>
          {s.error && <p className="error">{s.error}</p>}
          {s.output && <pre>{s.output.slice(0, 1200)}</pre>}
          {s.calls.length > 0 && (
            <details>
              <summary>{t('partners.workflow.calls')}</summary>
              <ul>
                {s.calls.map((c, i) => (
                  <li key={i}>
                    <code>{c.tool}</code> · {c.status}
                    {c.arguments && <pre>{c.arguments}</pre>}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      ))}
      {run.error && <p className="error">{run.error}</p>}
      {chat && run.conversation_id !== view?.activeId && (
        <button type="button" className="cx-ghost pt-small" onClick={() => view?.open(chat)}>
          {t('partners.workflow.openChat')}
        </button>
      )}
    </div>
  );
}

const blankStep = (agent = ''): WorkflowStep => ({ agent, task: '', verify_agent: '', max_retries: 1 });

function WorkflowEditor({
  flow,
  agents,
  onDone,
  onCancel,
}: {
  flow?: WorkflowSummary;
  agents: AgentSummary[];
  onDone: (slug: string) => void;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  const kept = `workflow.${flow?.slug ?? 'new'}`;
  const [form, setForm] = useKept<WorkflowInput>(`${kept}.form`, () => ({
    name: flow?.name ?? '',
    description: flow?.description ?? '',
    group: flow?.group ?? t('partners.workflow.editor.groupDefault'),
    steps: flow?.steps.map((s) => ({ ...s })) ?? [blankStep(agents[0]?.slug)],
  }));
  /** An existing workflow opens with every step folded, a new one with its step open (sample). */
  const [unfolded, setUnfolded] = useKept<boolean[]>(`${kept}.unfolded`, () => form.steps.map(() => !flow));
  const [error, setError] = useKeptNote<string | null>(`${kept}.error`, null);
  const [saving, setSaving] = useState(false);
  const [untouched] = useKept(`${kept}.untouched`, () => JSON.stringify(form));
  useUnsaved(JSON.stringify(form) !== untouched);

  if (agents.length === 0)
    return (
      <section>
        <p className="muted">{t('partners.workflow.editor.needAgent')}</p>
        <button type="button" className="cx-ghost pt-small" onClick={onCancel}>
          {t('partners.workflow.editor.cancel')}
        </button>
      </section>
    );

  const setStep = (i: number, patch: Partial<WorkflowStep>) =>
    setForm((f) => ({ ...f, steps: f.steps.map((s, k) => (k === i ? { ...s, ...patch } : s)) }));
  const move = (i: number, to: number) => {
    const swap = <T,>(list: T[]) => {
      const next = [...list];
      const [item] = next.splice(i, 1);
      if (item !== undefined) next.splice(to, 0, item);
      return next;
    };
    setForm((f) => ({ ...f, steps: swap(f.steps) }));
    setUnfolded(swap);
  };

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!form.name.trim()) return setError(t('partners.workflow.editor.needName'));
    const empty = form.steps.findIndex((s) => !s.task.trim());
    if (empty >= 0) return setError(t('partners.workflow.editor.needTask', { n: empty + 1 }));
    setSaving(true);
    try {
      const steps = form.steps.map(({ agent, task, verify_agent, max_retries }) => ({ agent, task, verify_agent, max_retries }));
      const body = { ...form, group: form.group.trim() || t('partners.workflow.editor.groupDefault'), steps };
      const done = flow
        ? await updateWorkflow(flow.slug, { ...body, base_hash: flow.content_hash })
        : await createWorkflow(body);
      onDone(done.slug ?? flow?.slug ?? '');
    } catch (err) {
      setError(err instanceof ApiError && err.status === 409 ? t('partners.changed') : t('partners.saveFailed', { message: message(err) }));
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="pt-form" onSubmit={(e) => void save(e)}>
      <h3>{flow ? t('partners.workflow.editor.titleEdit', { name: flow.name }) : t('partners.workflow.editor.titleNew')}</h3>
      {flow?.untrusted && (
        <p className="pt-warn" role="note">
          {t('partners.untrusted')}
        </p>
      )}
      <label htmlFor="wf-name">{t('partners.workflow.editor.name')}</label>
      <input id="wf-name" value={form.name} maxLength={80} onChange={(e) => setForm({ ...form, name: e.target.value })} />
      <label htmlFor="wf-desc">{t('partners.workflow.editor.description')}</label>
      <input id="wf-desc" value={form.description} maxLength={300} onChange={(e) => setForm({ ...form, description: e.target.value })} />
      <label htmlFor="wf-group">{t('partners.workflow.editor.group')}</label>
      <input id="wf-group" value={form.group} maxLength={60} onChange={(e) => setForm({ ...form, group: e.target.value })} />
      <p className="cx-field">{t('partners.workflow.editor.steps', VARS)}</p>
      <ol className="pt-edit-steps">
        {form.steps.map((s, i) => {
          const name = agents.find((a) => a.slug === s.agent)?.name ?? s.agent;
          const open = unfolded[i] ?? true;
          return (
            <li key={i} className="pt-edit-step">
              <div
                className="pt-edit-head"
                onClick={(e) => {
                  if (e.target === e.currentTarget) setUnfolded((u) => u.map((v, k) => (k === i ? !v : v)));
                }}
              >
                <b>{i + 1}</b>
                <span className="pt-edit-sum">
                  {name} · {s.task.slice(0, 60)}
                </span>
                <select
                  aria-label={t('partners.workflow.editor.agent')}
                  value={s.agent}
                  onChange={(e) => setStep(i, { agent: e.target.value })}
                >
                  {!agents.some((a) => a.slug === s.agent) && <option value={s.agent}>{s.agent}</option>}
                  {agents.map((a) => (
                    <option key={a.slug} value={a.slug}>
                      {a.name}
                    </option>
                  ))}
                </select>
                <button type="button" className="cx-icon" disabled={i === 0} aria-label={t('partners.workflow.editor.up')} onClick={() => move(i, i - 1)}>
                  <ArrowUp aria-hidden="true" />
                </button>
                <button
                  type="button"
                  className="cx-icon"
                  disabled={i === form.steps.length - 1}
                  aria-label={t('partners.workflow.editor.down')}
                  onClick={() => move(i, i + 1)}
                >
                  <ArrowDown aria-hidden="true" />
                </button>
                <button
                  type="button"
                  className="cx-icon"
                  disabled={form.steps.length === 1}
                  aria-label={t('partners.workflow.editor.removeStep')}
                  onClick={() => {
                    setForm((f) => ({ ...f, steps: f.steps.filter((_, k) => k !== i) }));
                    setUnfolded((u) => u.filter((_, k) => k !== i));
                  }}
                >
                  <X aria-hidden="true" />
                </button>
              </div>
              {open && (
                <div className="pt-edit-body">
                  <label htmlFor={`wf-task-${i}`}>{t('partners.workflow.editor.task')}</label>
                  <textarea
                    id={`wf-task-${i}`}
                    rows={4}
                    value={s.task}
                    maxLength={8000}
                    onChange={(e) => setStep(i, { task: e.target.value })}
                  />
                  <label htmlFor={`wf-verify-${i}`}>{t('partners.workflow.editor.verify')}</label>
                  <select id={`wf-verify-${i}`} value={s.verify_agent} onChange={(e) => setStep(i, { verify_agent: e.target.value })}>
                    <option value="">{t('partners.workflow.editor.noVerify')}</option>
                    {agents.map((a) => (
                      <option key={a.slug} value={a.slug}>
                        {a.name}
                      </option>
                    ))}
                  </select>
                  {s.verify_agent && (
                    <>
                      <label htmlFor={`wf-retries-${i}`}>{t('partners.workflow.editor.retries')}</label>
                      <input
                        id={`wf-retries-${i}`}
                        type="number"
                        min={0}
                        max={5}
                        value={s.max_retries}
                        onChange={(e) => setStep(i, { max_retries: Math.max(0, Math.min(5, Number(e.target.value) || 0)) })}
                      />
                    </>
                  )}
                </div>
              )}
            </li>
          );
        })}
      </ol>
      <button
        type="button"
        className="cx-ghost pt-small"
        disabled={form.steps.length >= 20}
        onClick={() => {
          setForm((f) => ({ ...f, steps: [...f.steps, blankStep(agents[0]?.slug)] }));
          setUnfolded((u) => [...u, true]);
        }}
      >
        {t('partners.workflow.editor.addStep')}
      </button>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="pt-savebar">
        <button type="button" className="cx-ghost pt-small" onClick={onCancel}>
          {t('partners.workflow.editor.cancel')}
        </button>
        <button type="submit" className="cx-primary pt-small" disabled={saving}>
          {t('partners.workflow.editor.save')}
        </button>
      </div>
    </form>
  );
}
