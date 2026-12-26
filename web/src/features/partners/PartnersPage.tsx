// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Trợ lý page (v0.0.3 A1, A8; as in ma_nguon-mau doc 07): two tabs Trợ lý | Quy trình.
// Left: Eve Core on top, then the assistants (or workflows), with search, a tag (or group)
// filter, unread counts, pin and mute. Middle: the chat with the one picked, which is the main
// chat screen limited to that Trợ lý. Right: its settings and chats, or a workflow's progress
// and run history. Which one is open lives in the address (?p=agent:<slug>), so a link from the
// "/" menu or a notice opens it. On a phone the page without one is the list itself (v0.1.31), and a
// chat goes back to it.
import { confirm } from '../../ui/confirm';
import {
  Bell,
  BellOff,
  Bot,
  Download,
  Ellipsis,
  EllipsisVertical,
  Pencil,
  Pin,
  PinOff,
  Plus,
  Power,
  Search,
  Sparkles,
  Tag as TagIcon,
  Trash2,
  Upload,
  Workflow as WorkflowIcon,
} from 'lucide-react';
import { type RefObject, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';

import { ApiError } from '../../api';
import type { SessionInfo } from '../../api';
import type { MessageLook } from '../../chat/MessageView';
import type { ToolMode } from '../../chat/socket';
import { ChatPage, usePersonaView } from '../../pages/ChatPage';
import { BarButton } from '../../shell/phone/PhoneBar';
import { UserAvatar } from '../../shell/UserAvatar';
import { formatDayMonth, formatTime, sameDay } from '../../ui/datetime';
import { NameSheet, PhoneChips, PhoneItem, PhoneTabs } from '../../ui/phoneKit';
import { ActionSheet, Said, Sheet, type SheetEntry, SheetRows, useUnsaved } from '../../ui/Sheet';
import { useDismiss } from '../../ui/useDismiss';
import { usePhone } from '../../ui/usePhone';
import { AgentAvatar, Mascot } from '../../ui/Mascot';
import { useKept } from '../../ui/useKept';
import '../tasks/i18n';
import { UndoToasts, useUndo } from '../tasks/UndoToasts';
import {
  agentExportUrl,
  type AgentsList,
  type AgentSummary,
  deleteAgent,
  getAgent,
  deleteTag,
  type ImportPlan,
  importShare,
  listAgents,
  listWorkflows,
  type MuteChoice,
  mutePersona,
  openedPersona,
  pinPersona,
  previewShare,
  renameTag,
  setAgentTags,
  setWorkflowActive,
  deleteWorkflow,
  workflowExportUrl,
  type WorkflowSummary,
} from './api';
import { PartnerSide } from './PartnerSide';
import './i18n';
import './partners.css';

type Tab = 'agents' | 'workflows';
const PERSONA = /^(core|(agent|workflow):[a-z0-9][a-z0-9-]{0,63})$/;

/** Accents, case and "đ" folded, so "tro ly" finds "Trợ lý". */
export function fold(value: string): string {
  return value.normalize('NFD').replace(/\p{M}/gu, '').replace(/đ/g, 'd').replace(/Đ/g, 'D').toLowerCase();
}

interface Row {
  key: string;
  name: string;
  sub: string;
  /** Tags shown under the role (assistants only). */
  tags?: string[];
  last: string | null;
  unread: number;
  pinned: boolean;
  muted: boolean;
  off?: boolean;
}

/** The mascot of Eve Core: a screen robot on the blue palette. */
const CORE_MASCOT = { set: 1, shape: 2, pal: 6, eye: 0 };

/** Time of the last activity on a row: the hour today, else the day and month. */
function shortWhen(iso: string): string {
  const when = new Date(iso);
  return sameDay(when, new Date()) ? formatTime(when) : formatDayMonth(when);
}

/** Pinned first, then the latest talked to; the never used after them, by name (sample). */
export function sortRows<T extends Row>(rows: T[]): T[] {
  return [...rows].sort((a, b) => {
    if (a.pinned !== b.pinned) return a.pinned ? -1 : 1;
    if (a.last && b.last) return b.last.localeCompare(a.last);
    if (a.last || b.last) return a.last ? -1 : 1;
    return a.name.localeCompare(b.name, 'vi');
  });
}

/** The tool use a new chat with an assistant starts from (Trợ lý > Cài đặt, v0.1.16). */
export function agentToolMode(persona: string, agents: AgentSummary[]): ToolMode | undefined {
  if (!persona.startsWith('agent:')) return undefined;
  const mode = agents.find((a) => `agent:${a.slug}` === persona)?.tool_mode;
  return mode === 'off' || mode === 'readonly' || mode === 'safe' || mode === 'full' ? mode : undefined;
}

/** An assistant's own Model ("Model riêng"), undefined when it follows the order of use. */
export function agentModel(persona: string, agents: AgentSummary[]): { provider: string; model: string } | undefined {
  if (!persona.startsWith('agent:')) return undefined;
  const agent = agents.find((a) => `agent:${a.slug}` === persona);
  return agent?.provider ? { provider: agent.provider, model: agent.model ?? '' } : undefined;
}

export function PartnersPage({ session }: { session?: SessionInfo } = {}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [params, setParams] = useSearchParams();
  const raw = params.get('p') ?? 'core';
  /** A phone shows one thing at a time: the list, until something in it is picked. */
  const listOnly = phone && !params.has('p');
  const persona = PERSONA.test(raw) ? raw : 'core';
  const [tab, setTab] = useState<Tab>(persona.startsWith('workflow:') || params.get('tab') === 'workflows' ? 'workflows' : 'agents');
  const [data, setData] = useState<AgentsList | null>(null);
  const [workflows, setWorkflows] = useState<WorkflowSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  /** The right column shows a form for a new assistant or workflow. */
  const [creating, setCreating] = useState<'agent' | 'workflow' | null>(null);
  /** Counts presses of "new" while the form is up: it is in the right column, closed on a phone. */
  const [formRequest, setFormRequest] = useState(0);
  const undo = useUndo();
  // Kept here, so that a phone finds the list as it was left when it comes back from a chat.
  const [query, setQuery] = useState('');
  const [filter, setFilter] = useState('');
  const scrolledRef = useRef(0);

  const reload = useCallback(async () => {
    try {
      const [agents, flows] = await Promise.all([listAgents(), listWorkflows()]);
      setData(agents);
      setWorkflows(flows);
      // A tag or group that is gone filters nothing, also not once it exists again.
      setFilter((now) => (now === '-' || agents.tags.some((x) => x.name === now) || flows.some((w) => w.group === now) ? now : ''));
      setError(null);
    } catch (err) {
      setError(t('partners.loadFailed', { message: err instanceof Error ? err.message : String(err) }));
    }
  }, [t]);

  // Opening a Trợ lý reads its chats: its unread count goes, in every tab (sample); then the
  // list is read (also on the first visit). The list alone opens nobody's chats.
  useEffect(() => {
    void (listOnly ? Promise.resolve() : openedPersona(persona).catch(() => undefined)).then(() => reload());
  }, [listOnly, persona, reload]);

  const select = useCallback(
    (key: string) => {
      setCreating(null);
      setParams({ p: key });
    },
    [setParams],
  );

  const agents = data?.agents ?? [];
  const agentName = (key: string) => {
    if (key === 'core') return t('partners.core.name');
    const slug = key.split(':')[1] ?? '';
    return key.startsWith('agent:')
      ? (agents.find((a) => a.slug === slug)?.name ?? slug)
      : (workflows?.find((w) => w.slug === slug)?.name ?? slug);
  };
  const name = agentName(persona);
  const welcome =
    persona === 'core'
      ? t('partners.core.welcome')
      : persona.startsWith('agent:')
        ? t('partners.welcomeAgent', { name })
        : t('partners.welcomeWorkflow', { name, input: '{{input}}', interpolation: { escapeValue: false } });

  // Bubbles with a picture beside each (v0.1.4) in a chat with an assistant or the Core.
  const agent = persona.startsWith('agent:') ? agents.find((a) => a.slug === persona.split(':')[1]) : undefined;
  const look: MessageLook | undefined =
    persona === 'core' || persona.startsWith('agent:')
      ? {
          assistantName: name,
          assistant: agent ? (
            <AgentAvatar slug={agent.slug} avatar={agent.avatar} avatarUrl={agent.avatar_url} size={34} />
          ) : (
            <Mascot spec={CORE_MASCOT} size={34} />
          ),
          owner: session ? (
            <UserAvatar session={session} className="cx-owner-av" />
          ) : (
            <span className="cx-owner-av">{(Array.from(t('chat.you'))[0] ?? '?').toLocaleUpperCase()}</span>
          ),
        }
      : undefined;

  const sideTitle = creating ? t(creating === 'agent' ? 'partners.newAgent' : 'partners.newWorkflow') : name;
  const list = (
    <PartnerList
      page={listOnly}
      look={{ query, setQuery, filter, setFilter, scrolledRef }}
      tab={tab}
      onTab={setTab}
      data={data}
      workflows={workflows}
      persona={creating || listOnly ? null : persona}
      error={error}
      onSelect={select}
      onCreate={(kind) => {
        setCreating(kind);
        setFormRequest((n) => n + 1);
      }}
      onChanged={reload}
      onToast={(text) => undo.push({ text })}
      onError={setError}
    />
  );
  const side = (
    <PartnerSide
      persona={persona}
      creating={creating}
      agents={agents}
      workflows={workflows ?? []}
      core={data?.core ?? null}
      onCreated={(key) => {
        setCreating(null);
        void reload().then(() => select(key));
      }}
      onCancelCreate={() => setCreating(null)}
      onChanged={reload}
      onToast={(text, back) => undo.push({ text, undo: back })}
    />
  );

  if (listOnly) {
    return (
      <>
        {list}
        {creating && (
          <Sheet title={sideTitle} tall className="cx-sheet" onClose={() => setCreating(null)}>
            {side}
          </Sheet>
        )}
        <UndoToasts undo={undo} />
      </>
    );
  }

  return (
    <>
      <ChatPage
        persona={persona}
        personaToolMode={agentToolMode(persona, agents)}
        personaModel={agentModel(persona, agents)}
        look={look}
        welcome={<p>{welcome}</p>}
        onActivity={() => void reload()}
        sideRequest={creating ? formRequest : 0}
        phone={{
          title: name,
          sub: t(persona.startsWith('workflow:') ? 'partners.phone.flow' : 'partners.title'),
          listTitle: t('partners.title'),
          back: {
            label: t('partners.phone.back'),
            onClick: () => {
              setCreating(null);
              setParams({});
            },
          },
          sideTitle,
          settings: persona.startsWith('workflow:') ? undefined : t('partners.phone.settings'),
          onSideClose: () => setCreating(null),
        }}
        list={list}
        side={side}
      />
      <UndoToasts undo={undo} />
    </>
  );
}

/** What the person looks for in the list, and how far down they are. */
interface Look {
  query: string;
  setQuery: (query: string) => void;
  /** '' all, '-' no tag, else a tag (assistants) or a group (workflows). */
  filter: string;
  setFilter: (filter: string) => void;
  scrolledRef: RefObject<number>;
}

interface ListProps {
  /** Phone: the list is the page, with its two buttons at the foot; otherwise it is in a sheet. */
  page: boolean;
  look: Look;
  tab: Tab;
  onTab: (tab: Tab) => void;
  data: AgentsList | null;
  workflows: WorkflowSummary[] | null;
  persona: string | null;
  error: string | null;
  onSelect: (key: string) => void;
  onCreate: (kind: 'agent' | 'workflow') => void;
  onChanged: () => Promise<void>;
  onToast: (text: string) => void;
  onError: (text: string | null) => void;
}

function PartnerList({ page, look, tab, onTab, data, workflows, persona, error, onSelect, onCreate, onChanged, onToast, onError }: ListProps) {
  const { t } = useTranslation();
  const phone = usePhone();
  const view = usePersonaView();
  /** Phone: the sheets of the tag in force and of its new name, and of the times to mute for. */
  const [tagSheet, setTagSheet] = useState<'menu' | 'rename' | null>(null);
  const [muting, setMuting] = useState<string | null>(null);
  const { query, setQuery, setFilter, scrolledRef } = look;
  const groups = useMemo(() => [...new Set((workflows ?? []).map((w) => w.group))].sort(), [workflows]);
  // The tag or group may be gone meanwhile: its last assistant was changed in its chat.
  const sorts = tab === 'agents' ? ['-', ...(data?.tags ?? []).map((x) => x.name)] : groups;
  const filter = sorts.includes(look.filter) ? look.filter : '';
  const rowsBox = useRef<HTMLDivElement | null>(null);
  const filled = data !== null;
  useLayoutEffect(() => {
    if (page && filled) rowsBox.current?.scrollTo?.({ top: scrolledRef.current });
  }, [page, filled, scrolledRef]);
  const [menu, setMenu] = useState<string | null>(null);
  // v0.1.22: the open row's "..." button and menu; a press outside them or Esc closes the menu.
  const menuBox = useRef<HTMLLIElement | null>(null);
  useDismiss(menu !== null, menuBox, (fromKey) => {
    if (fromKey) menuBox.current?.querySelector<HTMLElement>('.pt-row-more')?.focus();
    setMenu(null);
  });
  const [tagging, setTagging] = useKept<AgentSummary | null>('partners.tagging', null);
  const [plan, setPlan] = useState<{ file: File; plan: ImportPlan } | null>(null);
  const fileInput = useRef<HTMLInputElement | null>(null);

  const q = fold(query.trim());
  const agentRows = useMemo(() => {
    const list = (data?.agents ?? []).filter(
      (a) =>
        (!filter || (filter === '-' ? a.tags.length === 0 : a.tags.includes(filter))) &&
        (!q || fold(`${a.name} ${a.slug} ${a.role} ${a.tags.join(' ')}`).includes(q)),
    );
    return sortRows(
      list.map((a) => ({
        key: `agent:${a.slug}`,
        name: a.name,
        sub: a.role || (a.skills.length ? a.skills.join(', ') : t('partners.noSkills')),
        tags: a.tags,
        last: a.last_activity,
        unread: a.unread,
        pinned: a.pinned,
        muted: a.muted,
        agent: a,
      })),
    );
  }, [data, filter, q, t]);
  const flowRows = useMemo(() => {
    const list = (workflows ?? []).filter(
      (w) => (!filter || w.group === filter) && (!q || fold(`${w.name} ${w.slug} ${w.description} ${w.group}`).includes(q)),
    );
    return sortRows(
      list.map((w) => ({
        key: `workflow:${w.slug}`,
        name: w.name,
        sub: w.description || w.steps.map((s) => s.agent_name || s.agent).join(' → '),
        last: w.last_activity,
        unread: w.unread,
        pinned: w.pinned,
        muted: false,
        off: !w.active,
        flow: w,
      })),
    );
  }, [workflows, filter, q]);

  async function act(run: () => Promise<unknown>, name = '') {
    setMenu(null);
    let problem: string | null = null;
    try {
      await run();
    } catch (err) {
      const users = err instanceof ApiError && Array.isArray(err.details.used_by) ? err.details.used_by.map(String) : [];
      if (users.length > 0) problem = t('partners.blockedUsed', { name, list: users.join(', ') });
      else if (err instanceof ApiError && err.status === 409) problem = t('partners.blocked', { message: err.message });
      else problem = err instanceof Error ? err.message : String(err);
    }
    // The list is read again first: reading it clears the error line, so the reason of a
    // refusal is set after it (QA5-003: it used to vanish at once).
    await onChanged();
    onError(problem);
  }

  async function pick(file: File) {
    try {
      setPlan({ file, plan: await previewShare(file) });
    } catch (err) {
      // The reader's own words are English: the usual refusals have a sentence (QA5-006).
      const text = err instanceof Error ? err.message : String(err);
      if (/not a \.zip file/.test(text)) onError(t('partners.share.notZip'));
      else if (/larger than 2 MB|too large/.test(text)) onError(t('partners.share.tooLarge'));
      else onError(t('partners.share.failed', { message: text }));
    }
  }

  async function askDelete(row: { key: string; name: string }, flow: boolean) {
    const slug = row.key.split(':')[1] ?? '';
    let body = t(flow ? 'partners.confirmDeleteWorkflow' : 'partners.confirmDeleteAgent', { name: row.name });
    if (!flow) {
      // The workflows that stop working without it are named (QA3-04).
      const used = await getAgent(slug).then(
        (agent) => agent.workflows,
        () => [],
      );
      if (used.length) body += ` ${t('partners.usedBy', { count: used.length, names: used.map((name) => `"${name}"`).join(', ') })}`;
    }
    if (!(await confirm({ body, confirmLabel: t('partners.menu.delete'), tone: 'danger' }))) return;
    await act(async () => {
      await (flow ? deleteWorkflow(slug) : deleteAgent(slug));
      onToast(t('partners.deleted', { name: row.name }));
      if (persona === row.key) onSelect('core');
    }, row.name);
  }

  /** The new name of the tag that filters the list. */
  const saveTagName = (next: string) =>
    act(async () => {
      await renameTag(filter, next);
      setFilter(next);
    });

  function askRemoveTag() {
    void confirm({ body: t('partners.tags.confirmRemove', { tag: filter }), confirmLabel: t('partners.tags.remove'), tone: 'danger' }).then((ok) => {
      if (!ok) return;
      void act(async () => {
        await deleteTag(filter);
        setFilter('');
      });
    });
  }

  function rowMenu(row: { key: string; name: string; pinned: boolean; muted: boolean; off?: boolean }, agent?: AgentSummary, flow?: WorkflowSummary) {
    const slug = row.key.split(':')[1] ?? '';
    const mute = (choice: MuteChoice | null) => act(() => mutePersona(row.key, choice));
    return (
      <div className="pt-menu" role="menu" aria-label={t('partners.menu.open', { name: row.name })}>
        <button type="button" role="menuitem" onClick={() => void act(() => pinPersona(row.key, !row.pinned))}>
          {t(row.pinned ? 'partners.menu.unpin' : 'partners.menu.pin')}
        </button>
        {row.key !== 'core' && !flow && (
          <button type="button" role="menuitem" onClick={() => agent && (setMenu(null), setTagging(agent))}>
            {t('partners.menu.tags')}
          </button>
        )}
        {!flow &&
          (row.muted ? (
            <button type="button" role="menuitem" onClick={() => void mute(null)}>
              {t('partners.menu.unmute')}
            </button>
          ) : (
            <>
              <p className="pt-menu-head">{t('partners.menu.mute')}</p>
              <button type="button" role="menuitem" onClick={() => void mute('1h')}>
                {t('partners.menu.mute1h')}
              </button>
              <button type="button" role="menuitem" onClick={() => void mute('4h')}>
                {t('partners.menu.mute4h')}
              </button>
              <button type="button" role="menuitem" onClick={() => void mute('morning')}>
                {t('partners.menu.muteMorning')}
              </button>
              <button type="button" role="menuitem" onClick={() => void mute('forever')}>
                {t('partners.menu.muteForever')}
              </button>
            </>
          ))}
        {flow && (
          <button type="button" role="menuitem" onClick={() => void act(() => setWorkflowActive(slug, !flow.active))}>
            {t(flow.active ? 'partners.menu.offAction' : 'partners.menu.on')}
          </button>
        )}
        {row.key !== 'core' && (
          <a role="menuitem" href={flow ? workflowExportUrl(slug) : agentExportUrl(slug)} onClick={() => setMenu(null)}>
            {t('partners.menu.export')}
          </a>
        )}
        {row.key !== 'core' && (
          <button
            type="button"
            role="menuitem"
            className="pt-danger"
            onClick={() => askDelete(row, Boolean(flow))}
          >
            {t('partners.menu.delete')}
          </button>
        )}
      </div>
    );
  }

  function card(row: Row, icon: React.ReactNode, agent?: AgentSummary, flow?: WorkflowSummary) {
    const active = persona === row.key;
    return (
      <li key={row.key} ref={menu === row.key ? menuBox : undefined} className={active ? 'pt-row on' : 'pt-row'}>
        <button
          type="button"
          className="pt-row-main"
          aria-current={active ? 'true' : undefined}
          onClick={() => {
            setMenu(null);
            onSelect(row.key);
          }}
        >
          <span className={`pt-av${row.unread > 0 ? ' unread' : ''}`}>
            {icon}
            {row.unread > 0 && (
              <span className="pt-unread" aria-label={t('partners.unread', { count: row.unread })}>
                {row.unread}
              </span>
            )}
          </span>
          <span className="pt-row-text">
            <span className="pt-row-name">
              {row.name}
              {row.pinned && <Pin className="pt-mini" aria-label={t('partners.pinned')} />}
              {row.muted && <BellOff className="pt-mini" aria-label={t('partners.muted')} />}
              {row.off && <small className="pt-off">{t('partners.off')}</small>}
            </span>
            <span className="pt-row-sub">{row.sub}</span>
            {row.tags && row.tags.length > 0 && (
              <span className="pt-row-tags">
                {row.tags.slice(0, 2).map((tag) => (
                  <span key={tag} className="pt-tag">
                    {tag}
                  </span>
                ))}
              </span>
            )}
          </span>
          {row.last && <span className="pt-row-time">{shortWhen(row.last)}</span>}
        </button>
        <button
          type="button"
          className="cx-icon pt-row-more"
          aria-haspopup="menu"
          aria-expanded={menu === row.key}
          aria-label={t('partners.menu.open', { name: row.name })}
          onClick={() => setMenu((m) => (m === row.key ? null : row.key))}
        >
          <EllipsisVertical aria-hidden="true" />
        </button>
        {menu === row.key && rowMenu(row, agent, flow)}
      </li>
    );
  }

  const core = data?.core;
  const coreRow: Row = {
    key: 'core',
    name: t('partners.core.name'),
    sub: t('partners.core.role'),
    last: core?.last_activity ?? null,
    unread: core?.unread ?? 0,
    pinned: true,
    muted: core?.muted ?? false,
  };
  const tags = data?.tags ?? [];
  const rows = tab === 'agents' ? agentRows : flowRows;
  const loaded = tab === 'agents' ? data !== null : workflows !== null;
  const total = tab === 'agents' ? (data?.agents.length ?? 0) : (workflows?.length ?? 0);

  const importInput = (
    <input
      ref={fileInput}
      type="file"
      accept=".zip"
      hidden
      data-testid="share-input"
      onChange={(e) => {
        const file = e.target.files?.[0];
        e.target.value = '';
        if (file) void pick(file);
      }}
    />
  );
  const tagEditor = tagging && (
    <TagEditor
      agent={tagging}
      all={tags.map((x) => x.name)}
      onClose={() => setTagging(null)}
      onSave={(next) =>
        void act(async () => {
          await setAgentTags(tagging.slug, next);
          setTagging({ ...tagging, tags: next });
        })
      }
    />
  );
  const shareDialog = plan && (
    <ShareDialog
      plan={plan.plan}
      onClose={() => setPlan(null)}
      onConfirm={() =>
        void act(async () => {
          await importShare(plan.file);
          setPlan(null);
          onToast(t('partners.share.done'));
        })
      }
    />
  );

  if (phone) {
    const mute = (key: string, choice: MuteChoice | null) => void act(() => mutePersona(key, choice));
    const phoneMenu = (row: Row, agent?: AgentSummary, flow?: WorkflowSummary): SheetEntry[] => {
      const slug = row.key.split(':')[1] ?? '';
      const core = row.key === 'core';
      return [
        {
          icon: row.pinned ? PinOff : Pin,
          label: t(row.pinned ? 'partners.menu.unpin' : 'partners.menu.pin'),
          onSelect: () => void act(() => pinPersona(row.key, !row.pinned)),
        },
        ...(agent ? [{ icon: TagIcon, label: t('partners.menu.tags'), onSelect: () => setTagging(agent) }] : []),
        ...(flow
          ? [
              {
                icon: Power,
                label: t(flow.active ? 'partners.menu.offAction' : 'partners.menu.on'),
                onSelect: () => void act(() => setWorkflowActive(slug, !flow.active)),
              },
            ]
          : [
              row.muted
                ? { icon: Bell, label: t('partners.menu.unmute'), onSelect: () => mute(row.key, null) }
                : { icon: BellOff, label: t('partners.menu.mute'), onSelect: () => setMuting(row.key) },
            ]),
        ...(core
          ? []
          : [
              {
                icon: Download,
                label: t('partners.menu.export'),
                onSelect: () => window.location.assign(flow ? workflowExportUrl(slug) : agentExportUrl(slug)),
              },
              '-' as const,
              { icon: Trash2, label: t('partners.menu.delete'), danger: true, onSelect: () => askDelete(row, Boolean(flow)) },
            ]),
      ];
    };
    const line = (row: Row, icon: React.ReactNode, agent?: AgentSummary, flow?: WorkflowSummary) => (
      <PhoneItem
        key={row.key}
        className={`tall pt-ph-row${persona === row.key ? ' on' : ''}`}
        mark={icon}
        title={
          <>
            {row.name}
            {row.pinned && row.key !== 'core' && <Pin className="pt-mini" aria-label={t('partners.pinned')} />}
            {row.muted && <BellOff className="pt-mini" aria-label={t('partners.muted')} />}
          </>
        }
        sub={[row.off ? t('partners.off') : '', row.sub].filter(Boolean).join(' · ')}
        current={persona === row.key}
        onOpen={() => {
          onSelect(row.key);
          view?.close();
        }}
        right={
          row.unread > 0 ? (
            <i className="ph-n" aria-label={t('partners.unread', { count: row.unread })}>
              {row.unread}
            </i>
          ) : (
            row.last && <time>{shortWhen(row.last)}</time>
          )
        }
        menu={phoneMenu(row, agent, flow)}
        menuName={row.name}
      />
    );
    const filters = tab === 'agents' ? tags.map((x) => x.name) : groups;
    const createLabel = t(tab === 'agents' ? 'partners.newAgent' : 'partners.newWorkflow');
    const create = () => onCreate(tab === 'agents' ? 'agent' : 'workflow');
    const importFile = () => fileInput.current?.click();
    return (
      <nav className={`pt-ph-list${page ? ' page' : ''}`} aria-label={t('partners.title')}>
        <PhoneTabs<Tab>
          label={t('partners.title')}
          value={tab}
          onChange={(id) => {
            onTab(id);
            setFilter('');
          }}
          tabs={[
            { id: 'agents', label: t('partners.tabs.agents'), count: data?.agents.length },
            { id: 'workflows', label: t('partners.tabs.workflows'), count: workflows?.length },
          ]}
        />
        <label className="ph-find">
          <Search aria-hidden="true" />
          <input
            type="search"
            value={query}
            maxLength={120}
            aria-label={t('partners.search')}
            placeholder={t('partners.search')}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        {(filters.length > 0 || (page && tab === 'agents')) && (
          <PhoneChips
            label={tab === 'agents' ? t('partners.allTags') : t('partners.allGroups')}
            value={filter}
            onChange={setFilter}
            chips={[
              { id: '', label: tab === 'agents' ? t('partners.allTags') : t('partners.allGroups') },
              ...filters.map((name) => ({ id: name, label: name })),
              ...(tab === 'agents' ? [{ id: '-', label: t('partners.noTag') }] : []),
            ]}
            end={
              tab === 'agents' && filter && filter !== '-' ? (
                <BarButton icon={Ellipsis} className="quiet" label={t('phone.moreFor', { name: filter })} aria-haspopup="dialog" onClick={() => setTagSheet('menu')} />
              ) : undefined
            }
          />
        )}
        {error && (
          <Said>
            <p className="error" role="alert">
              {error}
            </p>
          </Said>
        )}
        <div className="pt-ph-rows" ref={rowsBox} onScroll={(e) => (scrolledRef.current = e.currentTarget.scrollTop)}>
          <ul className="ph-list">
            {tab === 'agents' && line(coreRow, <Mascot spec={CORE_MASCOT} size={36} />)}
            {rows.map((row) =>
              'agent' in row
                ? line(
                    row,
                    <AgentAvatar
                      slug={(row.agent as AgentSummary).slug}
                      avatar={(row.agent as AgentSummary).avatar}
                      avatarUrl={(row.agent as AgentSummary).avatar_url}
                      size={36}
                    />,
                    row.agent as AgentSummary,
                  )
                : line(
                    row,
                    <span className="pt-flow-tile">
                      <WorkflowIcon aria-hidden="true" />
                    </span>,
                    undefined,
                    (row as { flow: WorkflowSummary }).flow,
                  ),
            )}
          </ul>
          {loaded && rows.length === 0 && (total > 0 || tab === 'workflows') && (
            <p className="ph-empty">{total === 0 ? t('partners.emptyWorkflows') : t('partners.noMatch')}</p>
          )}
        </div>
        {page ? (
          <div className="pt-ph-foot">
            <button type="button" onClick={create}>
              <Plus aria-hidden="true" />
              {createLabel}
            </button>
            <button type="button" className="secondary" onClick={importFile}>
              <Upload aria-hidden="true" />
              {t('partners.import')}
            </button>
          </div>
        ) : (
          <SheetRows
            onClose={() => undefined}
            items={['-', { icon: Plus, label: createLabel, onSelect: create }, { icon: Upload, label: t('partners.import'), onSelect: importFile }]}
          />
        )}
        {importInput}
        {tagEditor && (
          <Sheet title={t('partners.tags.title', { name: tagging?.name })} className="pt-sheet" onClose={() => setTagging(null)}>
            {tagEditor}
          </Sheet>
        )}
        {shareDialog && (
          <Sheet title={t('partners.share.title')} className="pt-sheet" onClose={() => setPlan(null)}>
            {shareDialog}
          </Sheet>
        )}
        {muting && (
          <ActionSheet
            title={t('partners.menu.mute')}
            onClose={() => setMuting(null)}
            items={(
              [
                ['1h', 'mute1h'],
                ['4h', 'mute4h'],
                ['morning', 'muteMorning'],
                ['forever', 'muteForever'],
              ] as const
            ).map(([choice, label]) => ({ id: choice, label: t(`partners.menu.${label}`), onSelect: () => mute(muting, choice) }))}
          />
        )}
        {tagSheet === 'menu' && (
          <ActionSheet
            title={filter}
            onClose={() => setTagSheet(null)}
            items={[
              { icon: Pencil, label: t('partners.tags.rename'), stay: true, onSelect: () => setTagSheet('rename') },
              '-',
              { icon: Trash2, label: t('partners.tags.remove'), danger: true, onSelect: askRemoveTag },
            ]}
          />
        )}
        {tagSheet === 'rename' && (
          <NameSheet
            title={t('partners.tags.rename')}
            label={t('partners.tags.renamePrompt', { tag: filter })}
            start={filter}
            max={40}
            action={t('chat.menu.save')}
            onClose={() => setTagSheet(null)}
            onSave={(next) => {
              setTagSheet(null);
              if (next !== filter) void saveTagName(next);
            }}
          />
        )}
      </nav>
    );
  }

  return (
    <nav className="cx-list pt-list" aria-label={t('partners.title')}>
      <div className="tabs pt-tabs" role="tablist">
        {(['agents', 'workflows'] as const).map((id) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            onClick={() => {
              onTab(id);
              setFilter('');
            }}
          >
            {t(`partners.tabs.${id}`)}
          </button>
        ))}
      </div>
      <label className="pt-search">
        <Search aria-hidden="true" />
        <span className="visually-hidden">{t('partners.search')}</span>
        <input type="search" value={query} maxLength={120} placeholder={t('partners.search')} onChange={(e) => setQuery(e.target.value)} />
      </label>
      <div className="pt-filter">
        <select aria-label={tab === 'agents' ? t('partners.allTags') : t('partners.allGroups')} value={filter} onChange={(e) => setFilter(e.target.value)}>
          <option value="">{tab === 'agents' ? t('partners.allTags') : t('partners.allGroups')}</option>
          {tab === 'agents' && <option value="-">{t('partners.noTag')}</option>}
          {(tab === 'agents' ? tags.map((x) => x.name) : groups).map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
        {tab === 'agents' && filter && filter !== '-' && (
          <>
            <button
              type="button"
              className="cx-ghost pt-small"
              onClick={() => {
                const next = window.prompt(t('partners.tags.renamePrompt', { tag: filter }), filter)?.trim();
                if (next && next !== filter) void saveTagName(next);
              }}
            >
              {t('partners.tags.rename')}
            </button>
            <button
              type="button"
              className="cx-ghost pt-small"
              onClick={askRemoveTag}
            >
              {t('partners.tags.remove')}
            </button>
          </>
        )}
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <ul className="pt-rows">
        {tab === 'agents' && card(coreRow, <Mascot spec={CORE_MASCOT} size={42} />)}
        {rows.map((row) => {
          if ('agent' in row) {
            const agent = row.agent as AgentSummary;
            return card(
              row,
              <AgentAvatar slug={agent.slug} avatar={agent.avatar} avatarUrl={agent.avatar_url} size={42} />,
              agent,
            );
          }
          return card(
            row,
            <span className="pt-flow-tile">
              <WorkflowIcon aria-hidden="true" />
            </span>,
            undefined,
            (row as { flow: WorkflowSummary }).flow,
          );
        })}
      </ul>
      {loaded && rows.length === 0 && (
        <p className="muted pt-empty">
          {total === 0 ? t(tab === 'agents' ? 'partners.emptyAgents' : 'partners.emptyWorkflows') : t('partners.noMatch')}
        </p>
      )}
      <div className="pt-foot">
        <button type="button" className="cx-primary" onClick={() => onCreate(tab === 'agents' ? 'agent' : 'workflow')}>
          <Plus aria-hidden="true" />
          {t(tab === 'agents' ? 'partners.newAgent' : 'partners.newWorkflow')}
        </button>
        <button type="button" className="cx-ghost" onClick={() => fileInput.current?.click()}>
          <Upload aria-hidden="true" />
          {t('partners.import')}
        </button>
        {importInput}
      </div>
      {tagEditor}
      {shareDialog}
    </nav>
  );
}

function TagEditor({ agent, all, onClose, onSave }: { agent: AgentSummary; all: string[]; onClose: () => void; onSave: (tags: string[]) => void }) {
  const { t } = useTranslation();
  const [fresh, setFresh] = useKept(`agent.${agent.slug}.tag`, '');
  useUnsaved(fresh.trim() !== '');
  const known = [...new Set([...all, ...agent.tags])].sort();
  const toggle = (tag: string) =>
    onSave(agent.tags.includes(tag) ? agent.tags.filter((x) => x !== tag) : [...agent.tags, tag].slice(0, 20));
  return (
    <div className="pt-pop" role="dialog" aria-label={t('partners.tags.title', { name: agent.name })}>
      <p className="pt-pop-title">{t('partners.tags.title', { name: agent.name })}</p>
      <div className="pt-chips">
        {known.map((tag) => (
          <button key={tag} type="button" aria-pressed={agent.tags.includes(tag)} className="pt-chip" onClick={() => toggle(tag)}>
            {tag}
          </button>
        ))}
      </div>
      <form
        className="pt-inline"
        onSubmit={(e) => {
          e.preventDefault();
          const tag = fresh.trim().slice(0, 40);
          if (tag && !agent.tags.includes(tag)) onSave([...agent.tags, tag].slice(0, 20));
          setFresh('');
        }}
      >
        <input value={fresh} maxLength={40} placeholder={t('partners.tags.newTag')} aria-label={t('partners.tags.newTag')} onChange={(e) => setFresh(e.target.value)} />
        <button type="submit" className="cx-ghost pt-small">
          {t('partners.tags.add')}
        </button>
      </form>
      <button type="button" className="cx-primary pt-small" onClick={onClose}>
        {t('partners.tags.done')}
      </button>
    </div>
  );
}

function ShareDialog({ plan, onClose, onConfirm }: { plan: ImportPlan; onClose: () => void; onConfirm: () => void }) {
  const { t } = useTranslation();
  const rows = [
    ...plan.agents.map((a) => ({ key: `a:${a.slug}`, icon: <Bot aria-hidden="true" />, item: a })),
    ...plan.workflows.map((w) => ({ key: `w:${w.slug}`, icon: <WorkflowIcon aria-hidden="true" />, item: w })),
    ...plan.skills.map((s) => ({ key: `s:${s.slug}`, icon: <Sparkles aria-hidden="true" />, item: s })),
  ].map((r) => ({ ...r, name: r.item.name ?? r.item.slug, exists: r.item.exists }));
  const adds = rows.filter((r) => !r.exists);
  return (
    <div className="pt-pop pt-share" role="dialog" aria-label={t('partners.share.title')}>
      <p className="pt-pop-title">
        <Download aria-hidden="true" /> {t('partners.share.title')}
      </p>
      <p className="muted">{t('partners.share.note')}</p>
      <ul className="pt-share-list">
        {rows.map((r) => (
          <li key={r.key} className={r.exists ? 'muted' : undefined}>
            <span>
              {r.icon} {r.name} · {r.exists ? t('partners.share.keep') : t('partners.share.will')}
            </span>
            {!r.exists && (r.item.role || r.item.text) && (
              <details>
                <summary>{t('partners.share.read')}</summary>
                {r.item.role && <p>{r.item.role}</p>}
                {r.item.text && <pre>{r.item.text}</pre>}
                {r.item.files && r.item.files.length > 0 && (
                  <p className="muted">{t('partners.share.files', { list: r.item.files.join(', ') })}</p>
                )}
              </details>
            )}
          </li>
        ))}
      </ul>
      <div className="pt-inline">
        <button type="button" className="cx-primary pt-small" disabled={adds.length === 0} onClick={onConfirm}>
          {t('partners.share.confirm')}
        </button>
        <button type="button" className="cx-ghost pt-small" onClick={onClose}>
          {t('partners.share.close')}
        </button>
      </div>
    </div>
  );
}
