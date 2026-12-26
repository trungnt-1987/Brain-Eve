// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Team (v0.0.3 A4), as ma_nguon-mau's teams page: the list of teams on the left, one team on the
// right with its tabs (Trò chuyện, Việc, Chờ duyệt, Tài liệu, Lên tiếng, Mục tiêu) and "Cài đặt
// Team" (owner 05/12 R2). On a
// phone the list and the team take the whole width in turn. Messages poll every 3 s while the
// page is open; every change goes through the owner's session with its CSRF header.
import { confirm } from '../../ui/confirm';
import {
  Archive,
  ArrowLeft,
  ArrowUp,
  ArrowUpToLine,
  Check,
  ChevronDown,
  ChevronRight,
  CircleStop,
  Copy,
  Download,
  Ellipsis,
  FileText,
  Folder,
  FolderInput,
  FolderOpen,
  Image,
  Link2,
  ListTodo,
  Megaphone,
  MessageSquareText,
  Paperclip,
  Pause,
  Pencil,
  Pin,
  Play,
  Plus,
  RotateCcw,
  Search,
  Send,
  Settings2,
  ShieldCheck,
  Square,
  Target,
  Trash2,
  Undo2,
  Upload,
  Users,
  X,
} from 'lucide-react';
import { type ReactNode, type RefObject, type SyntheticEvent, useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';
import { ApiError } from '../../api';
import { copyOrSay } from '../../ui/copy';

import { filterSlash, SlashMenu, slashToken, useSlashItems } from '../../chat/SlashMenu';
import { BarButton, PageNote, PhoneHead } from '../../shell/phone/PhoneBar';
import { formatDateTime } from '../../ui/datetime';
import { EmptyState } from '../../ui/EmptyState';
import { KeptDetails } from '../../ui/KeptDetails';
import { PhoneFacts, PhoneFold, PhoneItem, PhoneSelect, PhoneTabs } from '../../ui/phoneKit';
import { ActionSheet, Said, Sheet, type SheetEntry, SheetRows, useUnsaved } from '../../ui/Sheet';
import { useDismiss } from '../../ui/useDismiss';
import { useLongPress } from '../../ui/useLongPress';
import { useForget, useKept, useKeptNote } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import { useTurn } from '../../ui/useTurn';
import { useDialogKeys } from '../learning/dialog';
import { type FileEntry, rawUrl, searchFiles, uploadFile } from '../files/api';
import { type AgentSummary, listAgents } from '../partners/api';
import '../settings/settings.css';
import '../skills/skills.css';
import {
  type Acceptance,
  type Quality,
  type Usage,
  addMember,
  addDoc,
  type Approval,
  type ApprovalMode,
  archiveTeam,
  type CapName,
  clickKey,
  createTeam,
  type Criterion,
  type CriterionKind,
  decide,
  decideAcceptance,
  decideOpportunity,
  decideProposal,
  type Decision,
  deleteTeam,
  getAcceptance,
  getJobUsage,
  getQuality,
  getAssets,
  getDocs,
  getJob,
  getJudge,
  getMandate,
  getTeam,
  type Job,
  type JobAction,
  jobCommand,
  type JudgeDecision,
  type JudgeLabel,
  type JudgePage,
  labelDecision,
  listApprovals,
  listJobs,
  listMessages,
  listReactions,
  reactToMessage,
  listTeams,
  makeUploadFolder,
  type Mandate,
  type MandateIn,
  type MandatePage,
  type OpportunityCard,
  type OpportunityKind,
  type Pending,
  pinDecision,
  postMessage,
  putAcceptance,
  putAcceptanceTemplate,
  putQualityPolicy,
  putMandate,
  type Reaction,
  removeDoc,
  removeMember,
  revokeMandate,
  setEagerness,
  setFolder,
  setMandateStatus,
  stopReplies,
  type Team,
  type TeamAsset,
  type TeamDoc,
  type TeamDocs,
  type TeamList,
  type TeamMessage,
  unpinDecision,
  teamExportUrl,
  updateTeam,
} from './api';
import './i18n';
import '../../chat/chat.css';
import './teams.css';
import { TeamTrialsPanel } from '../improvement/TeamTrialsPanel';
import { ExportTeam, ImportTeam } from './TeamShare';

type Tab = 'chat' | 'jobs' | 'approvals' | 'docs' | 'judge' | 'goal' | 'trial';
/** Files sent with one message (like ma_nguon-mau's MAX_PER_SEND). */
const MAX_CLIP = 10;
const TABS: Tab[] = ['chat', 'jobs', 'approvals', 'docs', 'judge', 'goal', 'trial'];
const MODES: ApprovalMode[] = ['outside', 'plan', 'step', 'auto'];
const LEVELS = [1, 2, 3] as const;
const CAPS: CapName[] = [
  'task_turns',
  'task_steps',
  'help_depth',
  'mentions',
  'auto_jobs',
  'judge_daily',
  'volunteer_k',
  'react_k',
];
/** Limits that are always a number (no "Không giới hạn"). */
const NUMBER_ONLY: CapName[] = ['mentions', 'auto_jobs', 'volunteer_k', 'react_k'];
/** Turns of the judge ("who should speak up"), shown as one line instead of a name typing. */
const JUDGE_ROLES = ['judge', 'judge_related', 'judge_wait'];
const KINDS: OpportunityKind[] = ['file_changed', 'job_failed', 'test_failing', 'connection_down'];
const AUTONOMY = ['act', 'approve', 'propose', 'watch'] as const;
type Autonomy = (typeof AUTONOMY)[number];
/** Stops "Thử lại" does not undo: a decision is waited for (approvals, acceptance) or a limit. */
const NO_RETRY = ['approval', 'limit', 'acceptance_checking', 'acceptance_review'];
const MESSAGE_POLL = 3000;
const LIST_POLL = 15000;

function message(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

/** Call ``work`` now and every ``ms`` while mounted; state is set in its callbacks only. */
function usePoll(work: () => Promise<unknown>, ms: number): void {
  useEffect(() => {
    let timer = 0;
    const tick = () => {
      void work().finally(() => {
        timer = window.setTimeout(tick, ms);
      });
    };
    timer = window.setTimeout(tick, 0);
    return () => window.clearTimeout(timer);
  }, [work, ms]);
}

export function TeamsPage() {
  const { t } = useTranslation();
  const phone = usePhone();
  const importId = useId();
  const [params, setParams] = useSearchParams();
  const selected = params.get('team');
  const [archived, setArchived] = useState(false);
  const [list, setList] = useState<TeamList | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  const listTurn = useTurn();
  const load = useCallback(async () => {
    const mine = listTurn();
    try {
      const next = await listTeams(archived);
      if (!mine()) return; // the other list was picked meanwhile
      setList(next);
      setFailed(null);
    } catch (err) {
      if (mine()) setFailed(t('teams.loadFailed', { message: message(err) }));
    }
  }, [archived, listTurn, t]);

  usePoll(load, LIST_POLL);

  function open(id: string | null) {
    const p = new URLSearchParams(params);
    if (id) p.set('team', id);
    else p.delete('team');
    p.delete('tab');
    setParams(p);
  }

  const teams = list?.teams ?? [];
  const pane = selected && (
    <TeamPane
      key={selected}
      teamId={selected}
      capRanges={list?.cap_ranges}
      onBack={() => open(null)}
      onChanged={() => void load()}
      onGone={() => {
        open(null);
        void load();
      }}
    />
  );
  const createDialog = creating ? (
    <CreateDialog
      count={list?.count ?? 0}
      overloadAt={list?.overload_at ?? 5}
      onClose={() => setCreating(false)}
      onCreated={(team) => {
        setCreating(false);
        setArchived(false);
        void load();
        open(team.id);
      }}
    />
  ) : null;
  const importTeam = (
    <ImportTeam
      inputId={phone ? importId : undefined}
      onError={(text) => setFailed(text)}
      onImported={(team) => {
        void load();
        open(team.id);
      }}
    />
  );

  if (phone) {
    if (pane) return pane;
    return (
      <section className="page">
        <PhoneHead menu={[{ icon: Upload, label: t('teams.phone.import'), onSelect: () => document.getElementById(importId)?.click() }]}>
          <BarButton icon={Plus} main label={t('teams.add')} onClick={() => setCreating(true)} />
        </PhoneHead>
        <PageNote text={t('teams.help')}>{null}</PageNote>
        <PhoneTabs
          label={t('teams.scope')}
          value={archived ? 'archived' : 'active'}
          onChange={(id) => setArchived(id === 'archived')}
          tabs={(['active', 'archived'] as const).map((id) => ({ id, label: t(`teams.${id}`) }))}
        />
        {failed ? (
          <Said>
            <p className="error" role="alert">
              {failed}
            </p>
          </Said>
        ) : null}
        {list && teams.length === 0 ? <p className="ph-empty">{archived ? t('teams.emptyArchived') : t('teams.empty')}</p> : null}
        {teams.length > 0 ? (
          <ul className="ph-list">
            {teams.map((team) => (
              <PhoneItem
                key={team.id}
                icon={Users}
                title={team.name}
                sub={[
                  t('teams.members', { count: team.members.length }),
                  ...(team.jobs_open ? [t('teams.phone.jobs', { count: team.jobs_open })] : []),
                ].join(' · ')}
                onOpen={() => open(team.id)}
                right={
                  team.approvals ? (
                    <span className="ph-n" title={t('teams.tab.approvals')}>
                      <span className="visually-hidden">{t('teams.tab.approvals')} </span>
                      {team.approvals}
                    </span>
                  ) : undefined
                }
                go
              />
            ))}
          </ul>
        ) : null}
        {importTeam}
        {createDialog}
      </section>
    );
  }

  return (
    <section className={`page tm-page${selected ? ' tm-has-team' : ''}`}>
      <aside className="tm-list" aria-label={t('nav.teams')}>
        <div className="tm-list-head">
          <div className="pill-seg tm-scope" role="tablist" aria-label={t('teams.scope')}>
            {[false, true].map((on) => (
              <button
                key={String(on)}
                type="button"
                role="tab"
                aria-selected={archived === on}
                className={archived === on ? 'on' : ''}
                onClick={() => setArchived(on)}
              >
                {on ? t('teams.archived') : t('teams.active')}
              </button>
            ))}
          </div>
          <div className="tm-list-btns">
            <button type="button" className="sk-btn" onClick={() => setCreating(true)}>
              <Plus aria-hidden="true" /> {t('teams.add')}
            </button>
            {importTeam}
          </div>
        </div>
        {failed ? <p className="error">{failed}</p> : null}
        {list && teams.length === 0 ? (
          <p className="muted tm-pad">{archived ? t('teams.emptyArchived') : t('teams.empty')}</p>
        ) : null}
        <ul className="tm-rows">
          {teams.map((team) => (
            <li key={team.id}>
              <button
                type="button"
                className={`tm-row${team.id === selected ? ' on' : ''}`}
                onClick={() => open(team.id)}
                aria-current={team.id === selected ? 'true' : undefined}
              >
                <Users aria-hidden="true" />
                <span className="tm-row-text">
                  <span className="tm-row-name">{team.name}</span>
                  <span className="tm-row-sub">
                    {t('teams.members', { count: team.members.length })}
                    {team.jobs_open ? ` · ${t('teams.tab.jobs')} ${team.jobs_open}` : ''}
                  </span>
                </span>
                {team.approvals ? (
                  <span className="tm-count" title={t('teams.tab.approvals')}>
                    {team.approvals}
                  </span>
                ) : null}
              </button>
            </li>
          ))}
        </ul>
        <p className="muted tm-pad tm-help">{t('teams.help')}</p>
      </aside>
      <div className="tm-main">
        {pane ? (
          pane
        ) : (
          <EmptyState icon={Users} title={t('teams.pick')} text={t('teams.help')} />
        )}
      </div>
      {createDialog}
    </section>
  );
}

// -- one team ------------------------------------------------------------------------------------

function TeamPane({
  teamId,
  capRanges,
  onBack,
  onChanged,
  onGone,
}: {
  teamId: string;
  capRanges?: TeamList['cap_ranges'];
  onBack: () => void;
  onChanged: () => void;
  onGone: () => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [params, setParams] = useSearchParams();
  const tab = ((TABS as string[]).includes(params.get('tab') ?? '') ? params.get('tab') : 'chat') as Tab;
  const [team, setTeam] = useState<Team | null>(null);
  const [decisions, setDecisions] = useState<Decision[]>([]);
  const [failed, setFailed] = useState<string | null>(null);
  const [settings, setSettings] = useKept(`team.${teamId}.settings`, false);

  const reload = useCallback(async () => {
    try {
      const detail = await getTeam(teamId);
      setTeam(detail.team);
      setDecisions(detail.decisions);
      setFailed(null);
    } catch (err) {
      // A link to a team that is gone, or of another Brain (404), or that is no team id at
      // all (422): one sentence in the page's language, not the server's words (QA7-007).
      const gone = err instanceof ApiError && (err.status === 404 || err.status === 422);
      setFailed(gone ? t('teams.notFound') : message(err));
    }
  }, [teamId, t]);

  usePoll(reload, 10000);

  function setTab(next: Tab) {
    const p = new URLSearchParams(params);
    p.set('tab', next);
    setParams(p, { replace: true });
  }

  if (!team && phone) {
    return (
      <section className="page">
        <PhoneHead title={t('nav.teams')} back={{ label: t('teams.back'), onClick: onBack }} noHelp />
        {failed ? <p className="ph-empty">{failed}</p> : null}
      </section>
    );
  }
  if (!team) return <div className="tm-pad">{failed ? <p className="error">{failed}</p> : null}</div>;
  const leader = team.members.find((m) => m.leader);
  const content = tab === 'chat' ? (
    <ChatPane
      team={team}
      leaderName={leader?.name ?? ''}
      onChanged={() => void reload()}
      onHint={(agent) => {
        const p = new URLSearchParams(params);
        p.set('tab', 'judge');
        p.set('agent', agent);
        setParams(p, { replace: true });
      }}
    />
  ) : tab === 'jobs' ? (
    <JobsPane team={team} onChanged={() => void reload()} />
  ) : tab === 'docs' ? (
    <DocsPane team={team} />
  ) : tab === 'judge' ? (
    <JudgePane team={team} />
  ) : tab === 'goal' ? (
    <GoalPane team={team} onChanged={() => void reload()} />
  ) : tab === 'trial' ? (
    <TeamTrialsPanel teamId={team.id} />
  ) : (
    <ApprovalsPane team={team} onChanged={() => void reload()} />
  );
  const settingsDialog = settings ? (
    <SettingsDialog
      team={team}
      decisions={decisions}
      capRanges={capRanges}
      onClose={() => setSettings(false)}
      onSaved={(next) => {
        setTeam(next);
        void reload();
        onChanged();
      }}
      onDecisions={() => void reload()}
      onGone={onGone}
    />
  ) : null;

  if (phone) {
    const menu: SheetEntry[] = [
      { icon: Settings2, label: t('teams.settings'), onSelect: () => setSettings(true) },
      { icon: Download, label: t('teams.phone.export'), sub: t('teams.phone.exportHint'), onSelect: () => saveTeamFile(team.id) },
    ];
    return (
      <section className={`page tm-ph${tab === 'chat' ? ' chatting' : ''}`}>
        <PhoneHead
          title={team.name}
          sub={team.members.map((m) => (m.leader ? `${m.name} (${t('teams.leader')})` : m.name)).join(', ')}
          back={{ label: t('teams.back'), onClick: onBack }}
          bell={false}
          partOnly
          menu={menu}
        />
        <PhoneTabs
          label={t('teams.tabs')}
          value={tab}
          onChange={setTab}
          tabs={TABS.map((id) => ({
            id,
            label: t(`teams.tab.${id}`),
            count: id === 'jobs' ? team.jobs_open || null : id === 'approvals' ? team.approvals : null,
            alert: id === 'approvals',
          }))}
        />
        {content}
        {settingsDialog}
      </section>
    );
  }

  return (
    <div className="tm-team">
      <header className="tm-head">
        <button type="button" className="ibtn tm-back" onClick={onBack} aria-label={t('teams.back')}>
          <ArrowLeft aria-hidden="true" />
        </button>
        <div className="tm-head-text">
          <h2>{team.name}</h2>
          <p className="muted">
            {team.members.map((m) => (
              <span key={m.slug} className={`tm-member${m.missing ? ' gone' : ''}`}>
                {m.name}
                {m.leader ? ` (${t('teams.leader')})` : ''}
              </span>
            ))}
          </p>
        </div>
        <ExportTeam teamId={team.id} withDecisions />
        <button type="button" className="secondary sk-btn" onClick={() => setSettings(true)}>
          <Settings2 aria-hidden="true" /> {t('teams.settings')}
        </button>
      </header>
      <div className="tabs tm-tabs" role="tablist" aria-label={t('teams.tabs')}>
        {TABS.map((id) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            className={tab === id ? 'on' : ''}
            onClick={() => setTab(id)}
          >
            {t(`teams.tab.${id}`)}
            {id === 'jobs' && team.jobs_open ? <span className="tm-count">{team.jobs_open}</span> : null}
            {id === 'approvals' && team.approvals ? <span className="tm-count warn">{team.approvals}</span> : null}
          </button>
        ))}
      </div>
      {content}
      {settingsDialog}
    </div>
  );
}

/** The browser saves the team's file, as the link "Xuất team" does on a computer. */
function saveTeamFile(id: string) {
  const link = document.createElement('a');
  link.href = teamExportUrl(id, true);
  link.download = '';
  link.click();
}

// -- chat ----------------------------------------------------------------------------------------

function ChatPane({
  team,
  leaderName,
  onChanged,
  onHint,
}: {
  team: Team;
  leaderName: string;
  onChanged: () => void;
  onHint: (agent: string) => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [plus, setPlus] = useState(false);
  const [messages, setMessages] = useState<TeamMessage[]>([]);
  // Emoji the assistants placed (4D, like ma_nguon-mau's team reactions), by message id.
  const [reactions, setReactions] = useState<Map<number, Reaction[]>>(new Map());
  const lastReaction = useRef(0);
  const [pending, setPending] = useState<Pending[]>([]);
  const [text, setText] = useKept(`team.${team.id}.box`, '');
  const [caret, setCaret] = useState(0);
  const [slashAt, setSlashAt] = useState(0);
  const [slashOff, setSlashOff] = useState<number | null>(null);
  const [asJob, setAsJob] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>(`team.${team.id}.box.error`, null);
  // Files sent with the next message (the clip, like ma_nguon-mau's team box, table 5 F3):
  // uploaded into the team's folder at once, attached to the team when the message goes.
  const [files, setFiles] = useState<{ name: string; path: string }[]>([]);
  const [uploading, setUploading] = useState<string | null>(null);
  const clip = useRef<HTMLInputElement>(null);
  const draftKey = useRef(clickKey());
  const bottom = useRef<HTMLDivElement>(null);
  const last = useRef(0);
  const archived = team.status === 'archived';

  /** The owner's emoji of one message, from the answer of the server (no wait for the poll). */
  const setOwnerReactions = useCallback((messageId: number, rows: Reaction[]) => {
    setReactions((old) => {
      const next = new Map(old);
      const others = (next.get(messageId) ?? []).filter((r) => r.reactor !== 'owner');
      const merged = [...others, ...rows.filter((r) => r.reactor === 'owner')];
      if (merged.length) next.set(messageId, merged);
      else next.delete(messageId);
      return next;
    });
  }, []);

  const poll = useCallback(async () => {
    try {
      const page = await listMessages(team.id, last.current);
      const newest = page.messages.at(-1);
      if (newest) {
        last.current = newest.id;
        setMessages((old) => {
          const seen = new Set(old.map((m) => m.id));
          return [...old, ...page.messages.filter((m) => !seen.has(m.id))];
        });
      }
      setPending(page.pending);
      const placed = await listReactions(team.id, lastReaction.current);
      if (placed.length) lastReaction.current = Math.max(lastReaction.current, ...placed.map((r) => r.id));
      // The owner's own emoji come back whole each time, so one that was changed or taken away
      // (on another device too) is followed; the assistants' are only added.
      setReactions((old) => mergeReactions(old, placed));
    } catch (err) {
      setError(message(err));
    }
  }, [team.id, setError]);

  usePoll(poll, MESSAGE_POLL);

  useEffect(() => {
    bottom.current?.scrollIntoView?.({ block: 'end' });
  }, [messages.length]);
  // On a phone the line "… đang trả lời" takes room of the list: the newest message stays in view.
  const answering = pending.length > 0;
  // Emoji that come a moment later push it down as well; whoever scrolled up to read stays there.
  useEffect(() => {
    const list = phone ? bottom.current?.parentElement : null;
    if (list && list.scrollHeight - list.scrollTop - list.clientHeight < 160) bottom.current?.scrollIntoView?.({ block: 'end' });
  }, [phone, answering, reactions]);

  // "/" in the box offers the Brain's skills (like the main chat): "/slug" in a message or a job
  // puts that skill in the turn's prompt (ma_nguon-mau's /skill, F11).
  const slash = slashOff === null ? slashToken(text, caret) : null;
  const slashAll = useSlashItems(slash !== null, false);
  const skills = slash ? filterSlash(slashAll.filter((item) => item.kind === 'skill'), slash).slice(0, 40) : [];

  function pickSkill(item: { slug: string }) {
    if (!slash) return;
    const next = `${text.slice(0, slash.start)}/${item.slug} ${text.slice(slash.end)}`;
    setText(next);
    setCaret(slash.start + item.slug.length + 2);
    setSlashOff(null);
  }

  async function attach(picked: FileList | null) {
    if (!picked?.length) return;
    const list = Array.from(picked).slice(0, MAX_CLIP - files.length);
    setError(null);
    try {
      const folder = (await makeUploadFolder(team.id)).path;
      for (const file of list) {
        setUploading(file.name);
        const change = await uploadFile(folder, file);
        setFiles((old) => (old.length >= MAX_CLIP ? old : [...old, { name: file.name, path: change.path }]));
      }
    } catch (err) {
      setError(message(err));
    } finally {
      setUploading(null);
      if (clip.current) clip.current.value = '';
    }
  }

  async function send() {
    const body = text.trim();
    if ((!body && !files.length) || busy || uploading) return;
    setBusy(true);
    setError(null);
    try {
      await postMessage(
        team.id,
        body,
        draftKey.current,
        asJob,
        files.map((f) => f.path),
      );
      draftKey.current = clickKey();
      setText('');
      setFiles([]);
      setAsJob(false);
      await poll();
      onChanged();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  async function proposal(msg: TeamMessage, accept: boolean) {
    setError(null);
    try {
      const next = await decideProposal(team.id, msg.id, accept);
      setMessages((old) => old.map((m) => (m.id === next.id ? next : m)));
      onChanged();
    } catch (err) {
      setError(message(err));
    }
  }

  async function opportunity(msg: TeamMessage, accept: boolean) {
    const card = msg.meta.opportunity;
    if (!card) return;
    setError(null);
    try {
      const next = await decideOpportunity(team.id, card.id, accept);
      const merged: OpportunityCard = { ...card, status: next.status, job_id: next.job_id };
      setMessages((old) => old.map((m) => (m.id === msg.id ? { ...m, meta: { ...m.meta, opportunity: merged } } : m)));
      onChanged();
    } catch (err) {
      setError(message(err));
    }
  }

  async function pin(msg: TeamMessage) {
    setError(null);
    try {
      await pinDecision(team.id, { message_id: msg.id });
      setMessages((old) => old.map((m) => (m.id === msg.id ? { ...m, meta: { ...m.meta, pinnedHere: true } } : m)));
    } catch (err) {
      setError(message(err));
    }
  }

  const judging = pending.some((p) => JUDGE_ROLES.includes(p.role));
  const speaking = pending.filter((p) => !JUDGE_ROLES.includes(p.role));
  const running = speaking.filter((p) => p.status === 'running');
  const queued = speaking.filter((p) => p.status === 'queued' && p.job_id === null);
  const talk = (
    <>
      <ol className="tm-msgs" aria-live="polite">
        {messages.length === 0 ? <li className="muted tm-pad">{t('teams.noMessages')}</li> : null}
        {messages.map((msg) => (
          <MessageRow
            key={msg.id}
            teamId={team.id}
            msg={msg}
            reactions={reactions.get(msg.id)}
            onReacted={(rows) => setOwnerReactions(msg.id, rows)}
            onProposal={proposal}
            onOpportunity={opportunity}
            onPin={pin}
            onHint={onHint}
            archived={archived}
          />
        ))}
        <div ref={bottom} />
      </ol>
      {running.length || queued.length || judging ? (
        <div className="tm-typing muted" role="status">
          {judging ? <span>{t('teams.judging')}</span> : null}
          {running.map((p) => (
            <span key={`${p.agent}-${p.role}`}>
              {p.job_id === null ? t('teams.typingReply', { name: p.name }) : t('teams.typingWork', { name: p.name })}
            </span>
          ))}
          {queued.length ? <span>{t('teams.waiting', { names: queued.map((p) => p.name).join(', ') })}</span> : null}
          {queued.length ? (
            <button type="button" className="secondary tm-small" onClick={() => void stopReplies(team.id).then(poll)}>
              <CircleStop aria-hidden="true" /> {t('teams.stop')}
            </button>
          ) : null}
        </div>
      ) : null}
      {error ? <p className="error tm-pad">{error}</p> : null}
    </>
  );
  const above = (
    <>
      <label className="visually-hidden" htmlFor={`tm-text-${team.id}`}>
        {t('teams.composer')}
      </label>
      {skills.length ? (
        <SlashMenu
          items={skills}
          index={Math.min(slashAt, skills.length - 1)}
          grouped={!slash?.query}
          onHover={setSlashAt}
          onPick={pickSkill}
        />
      ) : null}
    </>
  );
  const box = (
    <textarea
      id={`tm-text-${team.id}`}
      value={text}
      rows={phone ? 1 : 2}
      maxLength={8000}
      placeholder={asJob ? t('teams.placeholderJob') : t(phone ? 'teams.phone.placeholder' : 'teams.placeholder')}
      onChange={(e) => {
        setText(e.target.value);
        setCaret(e.target.selectionStart ?? e.target.value.length);
        setSlashAt(0);
        setSlashOff(null);
      }}
      onSelect={(e) => setCaret(e.currentTarget.selectionStart ?? 0)}
      onKeyDown={(e) => {
        if (skills.length) {
          if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
            e.preventDefault();
            const step = e.key === 'ArrowDown' ? 1 : -1;
            setSlashAt((Math.min(slashAt, skills.length - 1) + step + skills.length) % skills.length);
            return;
          }
          if ((e.key === 'Enter' || e.key === 'Tab') && !e.nativeEvent.isComposing) {
            e.preventDefault();
            const item = skills[Math.min(slashAt, skills.length - 1)];
            if (item) pickSkill(item);
            return;
          }
          if (e.key === 'Escape') {
            e.preventDefault();
            setSlashOff(slash?.start ?? null);
            return;
          }
        }
        if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
          e.preventDefault();
          void send();
        }
      }}
    />
  );
  const clips = files.length || uploading ? (
    <ul className="tm-clips" aria-label={t('teams.clip.list')}>
      {files.map((f) => (
        <li key={f.path} className="tm-clip">
          <FileText aria-hidden="true" /> {f.name}
          <button
            type="button"
            className="ibtn"
            aria-label={t('teams.clip.remove', { name: f.name })}
            onClick={() => setFiles((old) => old.filter((x) => x.path !== f.path))}
          >
            <X aria-hidden="true" />
          </button>
        </li>
      ))}
      {uploading ? <li className="tm-clip muted">{t('teams.docs.uploading', { name: uploading })}</li> : null}
    </ul>
  ) : null;
  const picker = (
    <input
      ref={clip}
      type="file"
      multiple
      hidden
      data-testid="team-clip"
      onChange={(e) => void attach(e.target.files)}
    />
  );

  if (phone) {
    return (
      <div className="tm-chat">
        {leaderName ? <PageNote text={t('teams.routeHint')}>{null}</PageNote> : null}
        {talk}
        {archived ? null : (
          <form
            className="cx-composer"
            onSubmit={(e) => {
              e.preventDefault();
              void send();
            }}
          >
            {above}
            {asJob ? (
              <span className="tm-ph-job">
                <ListTodo aria-hidden="true" /> {t('teams.phone.asJobOn')}
                <button type="button" aria-label={t('teams.phone.asJobOff')} onClick={() => setAsJob(false)}>
                  <X aria-hidden="true" />
                </button>
              </span>
            ) : null}
            {clips}
            <div className="cx-composer-box">
              {picker}
              <button type="button" className="cx-plus-btn" aria-haspopup="dialog" aria-label={t('teams.phone.plus')} onClick={() => setPlus(true)}>
                <Plus aria-hidden="true" />
              </button>
              {box}
              <button
                type="submit"
                className="cx-send"
                aria-label={t('teams.send')}
                disabled={busy || uploading !== null || (!text.trim() && !files.length)}
              >
                <ArrowUp aria-hidden="true" />
              </button>
            </div>
          </form>
        )}
        {plus ? (
          <PlusSheet
            asJob={asJob}
            full={files.length >= MAX_CLIP || uploading !== null}
            onJob={() => setAsJob(!asJob)}
            onFile={() => clip.current?.click()}
            onClose={() => setPlus(false)}
          />
        ) : null}
      </div>
    );
  }

  return (
    <div className="tm-chat">
      {talk}
      {archived ? null : (
        <form
          className="tm-composer"
          onSubmit={(e) => {
            e.preventDefault();
            void send();
          }}
        >
          {above}
          {box}
          {clips}
          <div className="tm-composer-bar">
            {picker}
            <button
              type="button"
              className="ibtn"
              title={t('teams.clip.add')}
              aria-label={t('teams.clip.add')}
              disabled={files.length >= MAX_CLIP || uploading !== null}
              onClick={() => clip.current?.click()}
            >
              <Paperclip aria-hidden="true" />
            </button>
            <label className="tm-asjob" title={t('teams.asJobHint')}>
              <span className="switch">
                <input type="checkbox" role="switch" checked={asJob} onChange={(e) => setAsJob(e.target.checked)} />
                <span />
              </span>
              <ListTodo aria-hidden="true" /> {t('teams.asJob')}
            </label>
            <span className="muted tm-route">{leaderName ? t('teams.routeHint') : ''}</span>
            <button
              type="submit"
              className="sk-btn"
              disabled={busy || uploading !== null || (!text.trim() && !files.length)}
            >
              <Send aria-hidden="true" /> {t('teams.send')}
            </button>
          </div>
        </form>
      )}
    </div>
  );
}

/** What "+" of the team's message box offers on a phone. */
function PlusSheet({
  asJob,
  full,
  onJob,
  onFile,
  onClose,
}: {
  asJob: boolean;
  full: boolean;
  onJob: () => void;
  onFile: () => void;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  return (
    <ActionSheet
      title={t('teams.phone.plus')}
      onClose={onClose}
      items={[
        { icon: Paperclip, label: t('teams.clip.add'), disabled: full, onSelect: onFile },
        { icon: ListTodo, label: t('teams.asJob'), sub: t('teams.asJobHint'), checked: asJob, onSelect: onJob },
      ]}
    />
  );
}

/** Actions of one message on a phone: an emoji for an assistant, pinning, copying. */
function MessageSheet({
  teamId,
  msg,
  current,
  onReacted,
  onPin,
  onClose,
}: {
  teamId: string;
  msg: TeamMessage;
  current?: Reaction;
  onReacted: (rows: Reaction[]) => void;
  onPin: (msg: TeamMessage) => void;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const [failed, setFailed] = useState(false);
  async function pick(value: string | null) {
    setFailed(false);
    try {
      onReacted(await reactToMessage(teamId, msg.id, value));
      onClose();
    } catch {
      setFailed(true);
    }
  }
  return (
    <Sheet title={t('teams.phone.message')} onClose={onClose}>
      {msg.author.startsWith('agent:') ? (
        <div className="cx-ph-react" role="group" aria-label={t('teams.react.pick')}>
          {REACTION_CHOICES.map(([value, emoji]) => {
            const on = current?.emoji === emoji;
            return (
              <button
                key={value}
                type="button"
                aria-pressed={on}
                aria-label={on ? t('teams.react.remove', { emoji }) : t(`teams.react.${value}`)}
                onClick={() => void pick(on ? null : value)}
              >
                <span aria-hidden="true">{emoji}</span>
              </button>
            );
          })}
        </div>
      ) : null}
      {failed ? (
        <p className="error sheet-text" role="alert">
          {t('teams.react.failed')}
        </p>
      ) : null}
      <SheetRows
        onClose={onClose}
        items={[
          { icon: Copy, label: t('teams.phone.copy'), onSelect: () => void copyOrSay(msg.text) },
          {
            icon: Pin,
            label: msg.meta.pinnedHere ? t('teams.pinned') : t('teams.pin'),
            disabled: Boolean(msg.meta.pinnedHere),
            onSelect: () => onPin(msg),
          },
        ]}
      />
    </Sheet>
  );
}

function MessageRow({
  teamId,
  msg,
  reactions,
  onReacted,
  onProposal,
  onOpportunity,
  onPin,
  onHint,
  archived,
}: {
  teamId: string;
  msg: TeamMessage;
  reactions?: Reaction[];
  onReacted: (rows: Reaction[]) => void;
  onProposal: (msg: TeamMessage, accept: boolean) => void;
  onOpportunity: (msg: TeamMessage, accept: boolean) => void;
  onPin: (msg: TeamMessage) => void;
  onHint: (agent: string) => void;
  archived: boolean;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const press = useLongPress();
  const [acting, setActing] = useState(false);
  const mine = msg.author === 'owner';
  const system = msg.author === 'system';
  const who = mine ? t('teams.owner') : system ? t('teams.system') : msg.author_name;
  const cls = `tm-msg ${mine ? 'mine' : system ? 'sys' : 'agent'} kind-${msg.kind}${msg.meta.asks_owner ? ' asks' : ''}`;
  const mineOf = reactions?.find((r) => r.reactor === 'owner');
  /** On a phone holding the message opens its actions. */
  const actions = phone && !system && !archived;
  return (
    <li className={cls} {...(actions ? press(() => setActing(true)) : {})}>
      <div className="tm-msg-head">
        <strong>{who}</strong>
        {msg.kind === 'result' ? <span className="sbadge brand plain">{t('teams.result')}</span> : null}
        {msg.kind === 'job' ? <span className="sbadge brand plain">{t('teams.asJob')}</span> : null}
        {msg.meta.asks_owner ? <span className="sbadge warn plain">{t('teams.asksOwner')}</span> : null}
        {msg.meta.volunteer ? (
          <span className="sbadge plain" title={t('teams.volunteerHint')}>
            <Megaphone aria-hidden="true" /> {t('teams.volunteer')}
          </span>
        ) : null}
        {msg.meta.untrusted ? <span className="sbadge plain">{t('teams.untrusted')}</span> : null}
        <time className="muted" dateTime={msg.created_at}>
          {formatDateTime(msg.created_at)}
        </time>
        {!system && !archived && !phone ? (
          <button
            type="button"
            className="ibtn tm-pin"
            title={msg.meta.pinnedHere ? t('teams.pinned') : t('teams.pin')}
            aria-label={t('teams.pin')}
            disabled={Boolean(msg.meta.pinnedHere)}
            onClick={() => onPin(msg)}
          >
            <Pin aria-hidden="true" />
          </button>
        ) : null}
      </div>
      <div className="tm-msg-text">{msg.text}</div>
      {msg.meta.attachments?.length ? (
        <ul className="tm-clips">
          {msg.meta.attachments.map((f) => (
            <li key={f.path} className="tm-clip">
              <FileText aria-hidden="true" />
              <a href={rawUrl(f.path)} target="_blank" rel="noopener noreferrer">
                {f.name}
              </a>
            </li>
          ))}
        </ul>
      ) : null}
      {msg.kind === 'proposal' ? (
        <div className="tm-proposal">
          {msg.meta.brief ? <p className="muted">{msg.meta.brief}</p> : null}
          {msg.meta.status === 'open' && !archived ? (
            <div className="tm-actions">
              <button type="button" className="sk-btn" onClick={() => onProposal(msg, true)}>
                <Check aria-hidden="true" /> {t('teams.proposalAccept')}
              </button>
              <button type="button" className="secondary" onClick={() => onProposal(msg, false)}>
                {t('teams.proposalDismiss')}
              </button>
            </div>
          ) : (
            <p className="muted">
              {msg.meta.status === 'accepted' ? t('teams.proposalAccepted') : t('teams.proposalDismissed')}
            </p>
          )}
        </div>
      ) : null}
      {system && msg.meta.acceptance ? (
        <div className="tm-proposal">
          {msg.meta.acceptance.decided ? (
            <p className="muted">
              {t(`teams.accept.decided.${msg.meta.acceptance.decided}`, { defaultValue: msg.meta.acceptance.decided })}
            </p>
          ) : !archived ? (
            <AcceptanceDecide
              teamId={teamId}
              job={msg.meta.acceptance.job}
              revision={msg.meta.acceptance.revision}
              round={msg.meta.acceptance.round}
              contractVersion={msg.meta.acceptance.contract_version}
              manifestHash={msg.meta.acceptance.manifest_hash}
            />
          ) : null}
        </div>
      ) : null}
      {msg.kind === 'opportunity' && msg.meta.opportunity ? (
        <OpportunityBox card={msg.meta.opportunity} archived={archived} onDecide={(accept) => onOpportunity(msg, accept)} />
      ) : null}
      {reactions?.length ? <ReactionRow reactions={reactions} /> : null}
      {!mine && !system && msg.author.startsWith('agent:') && !archived && !phone ? (
        <OwnerReact teamId={teamId} messageId={msg.id} current={mineOf} onReacted={onReacted} />
      ) : null}
      {msg.meta.judge_hint ? (
        <button type="button" className="link tm-note" onClick={() => onHint(msg.meta.judge_hint?.agent ?? '')}>
          {t('teams.hintLink', { name: msg.meta.judge_hint.name })}
        </button>
      ) : null}
      {msg.meta.tools?.length ? <p className="muted tm-note">{t('teams.tools', { tools: msg.meta.tools.join(', ') })}</p> : null}
      {msg.meta.notes?.length ? (
        <ul className="muted tm-note">
          {msg.meta.notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      ) : null}
      {actions ? (
        <button
          type="button"
          className="hidden-until-focus"
          aria-haspopup="dialog"
          aria-label={t('teams.phone.message')}
          onClick={() => setActing(true)}
        >
          <Ellipsis aria-hidden="true" />
        </button>
      ) : null}
      {acting ? (
        <MessageSheet teamId={teamId} msg={msg} current={mineOf} onReacted={onReacted} onPin={onPin} onClose={() => setActing(false)} />
      ) : null}
    </li>
  );
}

/** Put the owner's emoji on an assistant's message: one button, the six open beside it (v0.1.0, F5). */
function OwnerReact({
  teamId,
  messageId,
  current,
  onReacted,
}: {
  teamId: string;
  messageId: number;
  current?: Reaction;
  onReacted: (rows: Reaction[]) => void;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [failed, setFailed] = useState(false);
  // v0.1.22: a press outside or Esc closes the emoji choice.
  const box = useRef<HTMLDivElement | null>(null);
  useDismiss(open, box, (fromKey) => {
    setOpen(false);
    if (fromKey) box.current?.querySelector<HTMLElement>('.tm-react-btn')?.focus();
  });
  async function pick(value: string | null) {
    setOpen(false);
    setFailed(false);
    try {
      onReacted(await reactToMessage(teamId, messageId, value));
    } catch {
      setFailed(true);
    }
  }
  return (
    <div className="tm-react" ref={box}>
      <button
        type="button"
        className="tm-react-btn"
        aria-haspopup="true"
        aria-expanded={open}
        aria-pressed={current ? true : undefined}
        title={current ? t('teams.react.remove', { emoji: current.emoji }) : t('teams.react.add')}
        aria-label={current ? t('teams.react.remove', { emoji: current.emoji }) : t('teams.react.add')}
        onClick={() => (current ? void pick(null) : setOpen((v) => !v))}
      >
        <span aria-hidden="true">{current ? current.emoji : '☺'}</span>
      </button>
      {open ? (
        <div role="group" aria-label={t('teams.react.pick')} className="tm-react-pick">
          {REACTION_CHOICES.map(([value, emoji]) => (
            <button key={value} type="button" title={t(`teams.react.${value}`)} aria-label={t(`teams.react.${value}`)} onClick={() => void pick(value)}>
              <span aria-hidden="true">{emoji}</span>
            </button>
          ))}
        </div>
      ) : null}
      {failed ? <span role="alert" className="err tm-note">{t('teams.react.failed')}</span> : null}
    </div>
  );
}

const REACTION_CHOICES: [string, string][] = [
  ['like', '👍'],
  ['love', '❤️'],
  ['haha', '😂'],
  ['wow', '😮'],
  ['sad', '😢'],
  ['angry', '😡'],
];

/** Fold what the server sent into what is shown: the owner's emoji are replaced, the others added. */
function mergeReactions(old: Map<number, Reaction[]>, placed: Reaction[]): Map<number, Reaction[]> {
  const next = new Map<number, Reaction[]>();
  for (const [id, rows] of old) {
    const kept = rows.filter((r) => r.reactor !== 'owner');
    if (kept.length) next.set(id, kept);
  }
  for (const r of placed) {
    const row = next.get(r.message_id) ?? [];
    if (!row.some((x) => x.id === r.id)) next.set(r.message_id, [...row, r]);
  }
  return next;
}

/** The assistants' emoji under a message, one chip per emoji with who placed it. */
function ReactionRow({ reactions }: { reactions: Reaction[] }) {
  const { t } = useTranslation();
  const groups = new Map<string, string[]>();
  for (const r of reactions) groups.set(r.emoji, [...(groups.get(r.emoji) ?? []), r.reactor === 'owner' ? t('teams.react.you') : r.name]);
  return (
    <ul className="tm-reactions">
      {[...groups.entries()].map(([emoji, names]) => (
        <li key={emoji} className="tm-reaction" title={names.join(', ')}>
          <span aria-hidden="true">{emoji}</span>
          <span className="visually-hidden">{names.join(', ')}</span>
          {names.length > 1 ? <span className="tm-count">{names.length}</span> : null}
        </li>
      ))}
    </ul>
  );
}

/** A card the department goal put in the chat (like ma_nguon-mau's opportunity card). */
function OpportunityBox({
  card,
  archived,
  onDecide,
}: {
  card: OpportunityCard;
  archived: boolean;
  onDecide: (accept: boolean) => void;
}) {
  const { t } = useTranslation();
  const open = card.status === 'open' || card.status === 'proposed';
  return (
    <div className="tm-proposal tm-opportunity">
      <p>
        <Target aria-hidden="true" /> <strong>{t('teams.opportunity.title')}</strong> ·{' '}
        {t(`teams.goal.kind.${card.kind}`, { defaultValue: card.kind })}
      </p>
      {card.reason ? <p>{card.reason}</p> : null}
      {card.benefit ? <p className="muted">{t('teams.opportunity.benefit', { text: card.benefit })}</p> : null}
      {card.evidence.length ? (
        <details>
          <summary>{t('teams.opportunity.evidence')}</summary>
          <ul className="muted tm-note">
            {card.evidence.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </details>
      ) : null}
      {open && !archived ? (
        <div className="tm-actions">
          <button type="button" className="sk-btn" onClick={() => onDecide(true)}>
            <Check aria-hidden="true" /> {t('teams.opportunity.accept')}
          </button>
          <button type="button" className="secondary" onClick={() => onDecide(false)}>
            {t('teams.opportunity.dismiss')}
          </button>
        </div>
      ) : (
        <p className="muted">
          {t(`teams.opportunity.status.${card.status}`, { defaultValue: card.status })}
          {card.job_id ? ` · ${t('teams.goal.job', { id: card.job_id })}` : ''}
        </p>
      )}
    </div>
  );
}

// -- jobs ----------------------------------------------------------------------------------------

function JobsPane({ team, onChanged }: { team: Team; onChanged: () => void }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [jobs, setJobs] = useState<Job[] | null>(null);
  const [open, setOpen] = useKept<number | null>(`team.${team.id}.job`, null);
  const [error, setError] = useKeptNote<string | null>(`team.${team.id}.job.error`, null);

  const load = useCallback(async () => {
    try {
      setJobs(await listJobs(team.id));
    } catch (err) {
      setError(message(err));
    }
  }, [team.id, setError]);

  usePoll(load, 5000);

  async function act(job: Job, action: JobAction, brief?: string) {
    if (action === 'cancel' && !(await confirm({ body: t('teams.job.cancelConfirm', { title: job.title }), tone: 'danger' }))) return;
    setError(null);
    try {
      await jobCommand(team.id, job.id, action, brief);
      await load();
      onChanged();
    } catch (err) {
      setError(message(err));
    }
  }

  if (!jobs) return error ? <p className="error tm-pad">{error}</p> : null;
  const rows = jobs.map((job) => (
    <JobRow
      key={job.id}
      team={team}
      job={job}
      open={open === job.id}
      onToggle={() => setOpen(open === job.id ? null : job.id)}
      onAct={(action, brief) => void act(job, action, brief)}
    />
  ));
  if (phone) {
    return (
      <>
        {error ? (
          <Said>
            <p className="error" role="alert">
              {error}
            </p>
          </Said>
        ) : null}
        {jobs.length === 0 ? <p className="ph-empty">{t('teams.job.empty')}</p> : <ul className="ph-list">{rows}</ul>}
      </>
    );
  }
  return (
    <div className="tm-pane">
      {error ? <p className="error">{error}</p> : null}
      {jobs.length === 0 ? <p className="muted">{t('teams.job.empty')}</p> : null}
      <ul className="sk-list">
        {rows}
      </ul>
    </div>
  );
}

const JOB_CLASS: Partial<Record<Job['status'], string>> = { done: 'ok', blocked: 'warn', failed: 'err', cancelled: 'quiet', queued: 'quiet' };

function JobRow({
  team,
  job,
  open,
  onToggle,
  onAct,
}: {
  team: Team;
  job: Job;
  open: boolean;
  onToggle: () => void;
  onAct: (action: JobAction, brief?: string) => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [detail, setDetail] = useState<Job | null>(null);
  const [editing, setEditing] = useKept<string | null>(`team.${team.id}.job.${job.id}.brief`, null);
  const live = ['queued', 'running', 'blocked'].includes(job.status);
  const names = useMemo(() => Object.fromEntries(team.members.map((m) => [m.slug, m.name])), [team.members]);
  const opener = job.opened_by === 'owner' ? t('teams.owner') : names[job.opened_by.replace(/^(agent|chat):/, '')] ?? job.opened_by;

  useEffect(() => {
    if (!open) return;
    let alive = true;
    const fetch = () => void getJob(team.id, job.id).then((d) => alive && setDetail(d)).catch(() => undefined);
    fetch();
    const timer = window.setInterval(fetch, 5000);
    return () => {
      alive = false;
      window.clearInterval(timer);
    };
  }, [open, team.id, job.id, job.updated_at]);

  const editor = (
    <div className="sk-form tm-edit">
      <textarea value={editing ?? ''} rows={4} maxLength={8000} onChange={(e) => setEditing(e.target.value)} />
      <p className="muted">{t('teams.job.editHint')}</p>
      <div className="tm-actions">
        <button
          type="button"
          disabled={!editing?.trim()}
          onClick={() => {
            if (editing) onAct('edit', editing);
            setEditing(null);
          }}
        >
          {t('teams.job.editSave')}
        </button>
        <button type="button" className="secondary" onClick={() => setEditing(null)}>
          {t('teams.form.cancel')}
        </button>
      </div>
    </div>
  );
  const steps = (
    <>
      <p className="muted">{job.brief}</p>
      {job.result ? (
        <>
          <h4>{t('teams.job.result')}</h4>
          <div className="tm-output">{job.result}</div>
        </>
      ) : null}
      <AcceptancePanel team={team} job={job} />
      <h4>{t('teams.job.steps')}</h4>
      {detail && detail.step_list.length ? (
        <ol className="tm-step-list">
          {detail.step_list.map((s) => (
            <li key={s.id} className={`st-${s.status}`}>
              <div>
                <strong>{t(`teams.job.kind.${s.kind}`)}</strong> · {names[s.agent] ?? s.agent} ·{' '}
                <span className="muted">{t(`teams.job.stepStatus.${s.status}`, { defaultValue: s.status })}</span>
              </div>
              {s.brief ? <div className="muted">{s.brief}</div> : null}
              {s.output ? (
                <details>
                  <summary>{t('teams.job.result')}</summary>
                  <div className="tm-output">{s.output}</div>
                </details>
              ) : null}
            </li>
          ))}
        </ol>
      ) : (
        <p className="muted">{t('teams.job.noSteps')}</p>
      )}
    </>
  );

  if (phone) {
    const active = team.status === 'active';
    const canRetry = (job.status === 'blocked' && !NO_RETRY.includes(job.blocked)) || job.status === 'failed';
    const why = job.status === 'blocked' && job.blocked ? t(`teams.job.blocked.${job.blocked}`, { defaultValue: job.blocked }) : null;
    const menu: SheetEntry[] = [];
    if (active && job.status === 'blocked' && job.blocked === 'limit')
      menu.push({ icon: Play, label: t('teams.job.extend'), onSelect: () => onAct('extend') });
    if (active && canRetry) menu.push({ icon: RotateCcw, label: t('teams.job.retry'), onSelect: () => onAct('retry') });
    if (active && live) {
      menu.push(
        { icon: ArrowUpToLine, label: t('teams.job.top'), onSelect: () => onAct('top') },
        { icon: Pencil, label: t('teams.job.edit'), onSelect: () => setEditing(job.brief) },
        '-',
        { icon: X, label: t('teams.job.cancel'), danger: true, onSelect: () => onAct('cancel') },
      );
    }
    const Icon = job.status === 'done' ? Check : job.status === 'running' ? Play : job.status === 'blocked' ? Pause : ListTodo;
    return (
      <PhoneItem
        mark={<Icon className={JOB_CLASS[job.status]} aria-hidden="true" />}
        title={`#${job.id} ${job.title}`}
        sub={[why ?? t(`teams.job.status.${job.status}`), t('teams.job.by', { name: opener }), formatDateTime(job.updated_at)].join(' · ')}
        onOpen={onToggle}
        menu={menu}
        go={menu.length === 0}
      >
        {open ? (
          <Sheet title={`#${job.id} ${job.title}`} tall className="fold" onClose={onToggle}>
            <div className="sheet-text ph-one tm-one tm-steps">
              {job.blocked_note && job.status !== 'done' ? <p className="tm-blocked">{job.blocked_note}</p> : null}
              {steps}
              <p className="muted">{t('teams.job.usage', { turns: job.turns, steps: job.steps })}</p>
            </div>
          </Sheet>
        ) : null}
        {editing !== null ? (
          <Sheet title={t('teams.job.edit')} className="fold" unsaved={editing.trim() !== job.brief.trim()} onClose={() => setEditing(null)}>
            <div className="sheet-text ph-one tm-one">{editor}</div>
          </Sheet>
        ) : null}
      </PhoneItem>
    );
  }

  return (
    <li className={`sk-item tm-job st-${job.status}`}>
      <div className="sk-main">
        <div className="sk-title">
          <button type="button" className="ibtn" onClick={onToggle} aria-expanded={open} aria-label={job.title}>
            {open ? <ChevronDown aria-hidden="true" /> : <ChevronRight aria-hidden="true" />}
          </button>
          <strong>
            #{job.id} {job.title}
          </strong>
          <span className={`sbadge brand plain tm-st-${job.status}`}>{t(`teams.job.status.${job.status}`)}</span>
          {job.status === 'blocked' && job.blocked ? (
            <span className="sbadge warn plain">{t(`teams.job.blocked.${job.blocked}`, { defaultValue: job.blocked })}</span>
          ) : null}
        </div>
        <p className="muted sk-meta">
          <span>{t('teams.job.by', { name: opener })}</span>
          <span>{t('teams.job.usage', { turns: job.turns, steps: job.steps })}</span>
          <time dateTime={job.updated_at}>{formatDateTime(job.updated_at)}</time>
        </p>
        {job.blocked_note && job.status !== 'done' ? <p className="tm-blocked">{job.blocked_note}</p> : null}
        {editing !== null ? (
          editor
        ) : null}
        {open ? (
          <div className="tm-steps">
            {steps}
          </div>
        ) : null}
      </div>
      {team.status === 'active' ? (
        <div className="sk-actions tm-job-actions">
          {live ? (
            <button type="button" className="secondary tm-small" onClick={() => onAct('top')}>
              {t('teams.job.top')}
            </button>
          ) : null}
          {live ? (
            <button type="button" className="secondary tm-small" onClick={() => setEditing(job.brief)}>
              {t('teams.job.edit')}
            </button>
          ) : null}
          {job.status === 'blocked' && job.blocked === 'limit' ? (
            <button type="button" className="tm-small" onClick={() => onAct('extend')}>
              {t('teams.job.extend')}
            </button>
          ) : null}
          {(job.status === 'blocked' && !NO_RETRY.includes(job.blocked)) || job.status === 'failed' ? (
            <button type="button" className="tm-small" onClick={() => onAct('retry')}>
              {t('teams.job.retry')}
            </button>
          ) : null}
          {live ? (
            <button type="button" className="secondary tm-small tm-danger" onClick={() => onAct('cancel')}>
              {t('teams.job.cancel')}
            </button>
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

// -- acceptance of a job (4E) --------------------------------------------------------------------
const CRITERION_KINDS: CriterionKind[] = ['file_exists', 'file_contains', 'json_keys', 'command_ok', 'owner_confirm'];

interface CriterionDraft {
  kind: CriterionKind;
  label: string;
  path: string;
  min_chars: string;
  lines: string;
  command: string;
}

function draftOf(c: Criterion): CriterionDraft {
  return {
    kind: c.kind,
    label: c.label ?? '',
    path: c.path ?? '',
    min_chars: c.min_chars ? String(c.min_chars) : '',
    lines: (c.kind === 'json_keys' ? c.keys : c.must_contain)?.join('\n') ?? '',
    command: c.command ?? '',
  };
}

function criterionOf(d: CriterionDraft): Criterion {
  const lines = d.lines
    .split('\n')
    .map((x) => x.trim())
    .filter(Boolean);
  const base = { kind: d.kind, label: d.label.trim() };
  if (d.kind === 'command_ok') return { ...base, command: d.command.trim() };
  if (d.kind === 'owner_confirm') return { ...base, path: d.path.trim() };
  if (d.kind === 'file_contains')
    return { ...base, path: d.path.trim(), min_chars: Number(d.min_chars) || 0, must_contain: lines };
  if (d.kind === 'json_keys') return { ...base, path: d.path.trim(), keys: lines };
  return { ...base, path: d.path.trim() };
}

const EMPTY_DRAFT: CriterionDraft = { kind: 'file_exists', label: '', path: '', min_chars: '', lines: '', command: '' };

/** The rows of acceptance criteria being edited (a job's, or the team template's). */
function CriteriaFields({ form, onChange }: { form: CriterionDraft[]; onChange: (form: CriterionDraft[]) => void }) {
  const { t } = useTranslation();
  function change(i: number, patch: Partial<CriterionDraft>) {
    onChange(form.map((d, j) => (j === i ? { ...d, ...patch } : d)));
  }
  return (
    <>
            {form.map((d, i) => (
              <fieldset key={i} className="tm-acc-row">
                <select
                  aria-label={t('teams.accept.title')}
                  value={d.kind}
                  onChange={(e) => change(i, { kind: e.target.value as CriterionKind })}
                >
                  {CRITERION_KINDS.map((k) => (
                    <option key={k} value={k}>
                      {t(`teams.accept.kind.${k}`)}
                    </option>
                  ))}
                </select>
                <input
                  placeholder={t('teams.accept.label')}
                  aria-label={t('teams.accept.label')}
                  maxLength={200}
                  value={d.label}
                  onChange={(e) => change(i, { label: e.target.value })}
                />
                {d.kind === 'command_ok' ? (
                  <input
                    placeholder={t('teams.accept.command')}
                    aria-label={t('teams.accept.command')}
                    maxLength={400}
                    value={d.command}
                    onChange={(e) => change(i, { command: e.target.value })}
                  />
                ) : (
                  <input
                    placeholder={d.kind === 'owner_confirm' ? t('teams.accept.pathConfirm') : t('teams.accept.path')}
                    aria-label={d.kind === 'owner_confirm' ? t('teams.accept.pathConfirm') : t('teams.accept.path')}
                    maxLength={400}
                    value={d.path}
                    onChange={(e) => change(i, { path: e.target.value })}
                  />
                )}
                {d.kind === 'file_contains' ? (
                  <input
                    type="number"
                    min={0}
                    placeholder={t('teams.accept.minChars')}
                    aria-label={t('teams.accept.minChars')}
                    value={d.min_chars}
                    onChange={(e) => change(i, { min_chars: e.target.value })}
                  />
                ) : null}
                {d.kind === 'file_contains' || d.kind === 'json_keys' ? (
                  <textarea
                    rows={2}
                    placeholder={d.kind === 'json_keys' ? t('teams.accept.keys') : t('teams.accept.mustContain')}
                    aria-label={d.kind === 'json_keys' ? t('teams.accept.keys') : t('teams.accept.mustContain')}
                    value={d.lines}
                    onChange={(e) => change(i, { lines: e.target.value })}
                  />
                ) : null}
                <button
                  type="button"
                  className="ibtn"
                  aria-label={t('teams.accept.remove')}
                  title={t('teams.accept.remove')}
                  onClick={() => onChange(form.filter((_, j) => j !== i))}
                >
                  <X aria-hidden="true" />
                </button>
              </fieldset>
            ))}
            {form.length < 12 ? (
              <button type="button" className="secondary tm-small" onClick={() => onChange([...form, { ...EMPTY_DRAFT }])}>
                <Plus aria-hidden="true" /> {t('teams.accept.add')}
              </button>
            ) : null}
    </>
  );
}

/** "Nghiệm thu" of a job: the owner's criteria, the last check with its evidence, the rounds,
 * and the decision when it waits for the owner (like ma_nguon-mau's acceptance panel). */
function AcceptancePanel({ team, job }: { team: Team; job: Job }) {
  const { t } = useTranslation();
  const [data, setData] = useState<Acceptance | null | undefined>(undefined);
  const [form, setForm] = useKept<CriterionDraft[] | null>(`team.${team.id}.job.${job.id}.criteria`, null);
  const [rounds, setRounds] = useKept(`team.${team.id}.job.${job.id}.rounds`, 2);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>(`team.${team.id}.job.${job.id}.criteria.error`, null);
  const [saved, setSaved] = useState(false);

  const load = useCallback(async () => {
    try {
      setData((await getAcceptance(team.id, job.id)).acceptance);
    } catch (err) {
      setError(message(err));
    }
  }, [team.id, job.id, setError]);

  usePoll(load, 5000);

  const live = ['queued', 'running', 'blocked'].includes(job.status);
  const locked = job.status === 'blocked' && ['acceptance_checking', 'acceptance_review'].includes(job.blocked);
  // With the team's quality policy on, a waiting contract can be amended too (like the sample).
  const canEdit = team.status === 'active' && live && (data ? data.editable : !locked);

  function startEdit() {
    setForm(data ? data.criteria.map(draftOf) : [{ ...EMPTY_DRAFT }]);
    setRounds(data ? data.fix_rounds : 2);
    setSaved(false);
    setError(null);
  }

  async function save() {
    if (!form) return;
    setBusy(true);
    setError(null);
    try {
      setData((await putAcceptance(team.id, job.id, form.map(criterionOf), rounds)).acceptance);
      setForm(null);
      setSaved(true);
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  const criteria = JSON.stringify(data ? data.criteria.map(draftOf) : [EMPTY_DRAFT]);
  useUnsaved(form !== null && (JSON.stringify(form) !== criteria || rounds !== (data ? data.fix_rounds : 2)));

  if (data === undefined) return error ? <p className="error">{error}</p> : null;
  const byIdx = new Map((data?.last ?? []).map((c) => [c.idx, c]));
  return (
    <section className="tm-accept" aria-label={t('teams.accept.title')}>
      <h4>
        {t('teams.accept.title')}
        {data ? <span className={`sbadge brand plain tm-acc-${data.status}`}>{t(`teams.accept.status.${data.status}`)}</span> : null}
      </h4>
      {!data && !form ? <p className="muted">{t('teams.accept.none')}</p> : null}
      {data && data.origin !== 'owner' ? (
        <p className="muted">
          {data.origin === 'template'
            ? t('teams.accept.origin.template', { version: data.template_version ?? 0 })
            : t('teams.accept.origin.fallback')}
        </p>
      ) : null}
      {data && !form ? (
        <>
          <ul className="tm-acc-list">
            {data.criteria.map((c, i) => {
              const check = byIdx.get(i);
              return (
                <li key={i} className={check ? `v-${check.verdict}` : undefined}>
                  <div>
                    <strong>{c.label || t(`teams.accept.kind.${c.kind}`)}</strong>{' '}
                    <span className="muted">{c.path || c.command || ''}</span>
                    {check ? <span className={`sbadge brand plain tm-v-${check.verdict}`}>{t(`teams.accept.verdict.${check.verdict}`)}</span> : null}
                  </div>
                  {check?.evidence.detail ? <div className="muted">{check.evidence.detail}</div> : null}
                  {check && typeof check.evidence.exit === 'number' ? (
                    <div className="muted">{t('teams.accept.exit', { code: check.evidence.exit })}</div>
                  ) : null}
                  {check?.evidence.output ? (
                    <details>
                      <summary>{t('teams.accept.output')}</summary>
                      <pre className="tm-output">{check.evidence.output}</pre>
                    </details>
                  ) : null}
                </li>
              );
            })}
            {(data.last ?? [])
              .filter((c) => c.idx >= data.criteria.length)
              .map((c) => (
                <li key={`x${c.idx}`} className={`v-${c.verdict}`}>
                  <div>
                    <strong>{t(`teams.accept.kind.${c.kind}`)}</strong>{' '}
                    <span className="muted">{c.evidence.path ?? ''}</span>
                    <span className={`sbadge brand plain tm-v-${c.verdict}`}>{t(`teams.accept.verdict.${c.verdict}`)}</span>
                  </div>
                  {c.evidence.detail ? <div className="muted">{c.evidence.detail}</div> : null}
                </li>
              ))}
          </ul>
          {!data.last.length && (data.expected_outputs.length || data.source_refs.length) ? (
            <p className="muted">
              {t('teams.accept.contractExtra', {
                outputs: data.expected_outputs.map((o) => o.path || t('teams.accept.kind.expected_message')).join(', ') || '-',
                sources: data.source_refs.map((o) => o.path).join(', ') || '-',
              })}
            </p>
          ) : null}
          <p className="muted">{t('teams.accept.rounds', { used: data.rounds_used, max: data.fix_rounds })}</p>
          {data.confirmed_by ? <p className="muted">{t('teams.accept.confirmedBy', { name: data.confirmed_by })}</p> : null}
          {data.stale.length ? <p className="warn">{t('teams.accept.stale', { paths: data.stale.join(', ') })}</p> : null}
          {job.status === 'done' && data.verification === 'legacy_unverified' ? (
            <p className="muted">{t('teams.quality.unverified')}</p>
          ) : null}
          {data.history.length > 1 ? (
            <details>
              <summary>{t('teams.accept.history')}</summary>
              <ol className="muted">
                {data.history.map((h) => (
                  <li key={h.round}>
                    {t('teams.accept.round', { round: h.round })} · {t(`teams.accept.verdict.${h.verdict}`)} ·{' '}
                    <time dateTime={h.at}>{formatDateTime(h.at)}</time>
                  </li>
                ))}
              </ol>
            </details>
          ) : null}
          {data.waiting && team.status === 'active' ? (
            <AcceptanceDecide
              teamId={team.id}
              job={job.id}
              revision={data.revision}
              round={data.round}
              contractVersion={data.contract_version}
              manifestHash={data.manifest_hash}
              onDone={() => void load()}
            />
          ) : null}
        </>
      ) : null}
      {form ? (
        <div className="sk-form tm-acc-form">
          <p className="muted">{t('teams.accept.help')}</p>
          <CriteriaFields form={form} onChange={setForm} />
          <label>
            {t('teams.accept.fixRounds')}
            <input type="number" min={0} max={5} value={rounds} onChange={(e) => setRounds(Number(e.target.value))} />
          </label>
          {error ? <p className="error">{error}</p> : null}
          <div className="tm-actions">
            <button type="button" disabled={busy || !form.length} onClick={() => void save()}>
              {t('teams.accept.save')}
            </button>
            <button type="button" className="secondary" onClick={() => setForm(null)}>
              {t('teams.form.cancel')}
            </button>
          </div>
        </div>
      ) : null}
      {!form && canEdit ? (
        <button type="button" className="secondary tm-small" onClick={startEdit}>
          {data ? t('teams.accept.edit') : t('teams.accept.add')}
        </button>
      ) : null}
      {!form && locked && team.status === 'active' ? <p className="muted">{t('teams.accept.locked')}</p> : null}
      {saved ? <p className="muted">{t('teams.accept.saved')}</p> : null}
      {!form && error ? <p className="error">{error}</p> : null}
      <JobUsage teamId={team.id} jobId={job.id} />
    </section>
  );
}

/** Model calls and tokens of a job (4E usage, like the sample's task usage), loaded when opened. */
function JobUsage({ teamId, jobId }: { teamId: string; jobId: number }) {
  const { t } = useTranslation();
  const [usage, setUsage] = useState<Usage | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function open(e: SyntheticEvent<HTMLDetailsElement>) {
    if (!e.currentTarget.open) return;
    try {
      setUsage(await getJobUsage(teamId, jobId));
    } catch (err) {
      setError(message(err));
    }
  }

  return (
    <details className="tm-usage" onToggle={(e) => void open(e)}>
      <summary>{t('teams.quality.task_usage')}</summary>
      {error ? <p className="error">{error}</p> : null}
      {usage ? <UsageBlock usage={usage} /> : null}
    </details>
  );
}

function UsageBlock({ usage }: { usage: Usage }) {
  const { t } = useTranslation();
  const money = (v: number | null) => (v === null ? t('teams.quality.unknown') : `${v.toFixed(4)} USD`);
  const measured = (usage.money.reported_usd ?? 0) + (usage.money.estimated_usd ?? 0);
  return (
    <div className="muted tm-usage-body">
      <div>
        {t('teams.quality.attempts')}: {usage.attempts} · {t('teams.quality.requests')}: {usage.requests}
      </div>
      <div>
        {t('teams.quality.tokens')}: {usage.tokens_in} / {usage.tokens_out}
      </div>
      <div>
        {t('teams.quality.reported')}: {money(usage.money.reported_usd)}
      </div>
      <div>
        {t('teams.quality.estimated')}: {money(usage.money.estimated_usd)}
      </div>
      <div>
        {t('teams.quality.subscription')}: {money(usage.money.subscription_equivalent_usd)}
      </div>
      {usage.coverage.status !== 'observed' ? <div>{t('teams.quality.partial')}</div> : null}
      {usage.reference_usd !== null && measured > usage.reference_usd ? (
        <div>{t('teams.quality.above_reference')}</div>
      ) : null}
      {Object.keys(usage.roles).length ? (
        <details>
          <summary>{t('teams.quality.roles')}</summary>
          {Object.entries(usage.roles).map(([role, r]) => (
            <div key={role}>
              {t(`teams.quality.role.${role}`, { defaultValue: role })}: {r.attempts} · {r.tokens_in} / {r.tokens_out}
            </div>
          ))}
        </details>
      ) : null}
    </div>
  );
}

interface PolicyDraft {
  enabled: boolean;
  migration: '' | 'retain' | 'observe';
  reference: string;
}

function policyDraft(data: Quality | null): PolicyDraft {
  const p = data?.policy;
  return {
    enabled: p?.enabled ?? false,
    migration: p?.limit_migration_selected ? p.limit_migration : '',
    reference: p ? String(p.reference_usd ?? '') : '',
  };
}

interface TemplateDraft {
  criteria: CriterionDraft[];
  /** "Chủ xác nhận" of the final message. */
  confirm: boolean;
  rounds: number;
}

function templateDraft(data: Quality | null): TemplateDraft {
  const tpl = data?.template;
  const ofMessage = (c: Criterion) => c.kind === 'owner_confirm' && !c.path;
  return {
    criteria: tpl ? tpl.criteria.filter((c) => !ofMessage(c)).map(draftOf) : [],
    confirm: tpl ? tpl.criteria.some(ofMessage) : true,
    rounds: tpl ? tpl.fix_rounds : 2,
  };
}

/** "Chất lượng và nghiệm thu" of a team (4E, owner table 7 E4, like the sample): the
 * opt-in policy, the one-time choice for the turn limit already set, a reference amount that is
 * only observed, the versioned default criteria, and the team's Model usage. */
function QualitySection({ team }: { team: Team }) {
  const { t } = useTranslation();
  const [data, setData] = useState<Quality | null>(null);
  // What the owner changed and did not save yet; without it the form shows what the server holds.
  const [policy, setPolicy] = useKept<PolicyDraft | null>(`team.${team.id}.policy`, null);
  const [template, setTemplate] = useKept<TemplateDraft | null>(`team.${team.id}.template`, null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useKeptNote<string | null>(`team.${team.id}.policy.error`, null);
  const archived = team.status !== 'active';

  const { enabled, migration, reference } = policy ?? policyDraft(data);
  const change = (part: Partial<PolicyDraft>) => setPolicy({ enabled, migration, reference, ...part });
  useUnsaved(
    (policy !== null && JSON.stringify(policy) !== JSON.stringify(policyDraft(data))) ||
      (template !== null && JSON.stringify(template) !== JSON.stringify(templateDraft(data))),
  );

  useEffect(() => {
    let alive = true;
    getQuality(team.id)
      .then((q) => {
        if (alive) setData(q);
      })
      .catch((err: unknown) => {
        if (alive) setError(message(err));
      });
    return () => {
      alive = false;
    };
  }, [team.id, setError]);

  async function run(work: () => Promise<Quality>, done: string) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      setData(await work());
      setNotice(done);
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  function savePolicy() {
    const value = reference.trim() === '' ? null : Number(reference);
    if ((enabled && !migration) || (value !== null && (!Number.isFinite(value) || value < 0))) {
      setError(t('teams.quality.invalid'));
      return;
    }
    void run(async () => {
      const q = await putQualityPolicy(team.id, {
        enabled,
        reference_usd: value,
        ...(migration ? { limit_migration: migration } : {}),
      });
      setPolicy(null);
      return q;
    }, t('teams.quality.saved'));
  }

  function saveTemplate() {
    if (!template) return;
    const criteria = template.criteria.map(criterionOf);
    if (template.confirm) criteria.push({ kind: 'owner_confirm', label: '' });
    if (!criteria.length) {
      setError(t('teams.quality.needCriteria'));
      return;
    }
    const tpl = data?.template;
    void run(async () => {
      const q = await putAcceptanceTemplate(team.id, {
        expected_version: tpl?.version ?? 0,
        criteria,
        fix_rounds: template.rounds,
        expected_outputs: tpl?.expected_outputs ?? [],
        source_refs: (tpl?.source_refs ?? []).map(({ target, path, label }) => ({ target, path, label })),
      });
      setTemplate(null);
      return q;
    }, t('teams.quality.templateSaved'));
  }

  if (!data) return error ? <p className="error">{error}</p> : null;
  const tpl = data.template;
  return (
    <section className="tm-quality" aria-label={t('teams.quality.title')}>
      <h3>{t('teams.quality.title')}</h3>
      <p className="muted">{t('teams.quality.explain')}</p>
      <fieldset className="sk-form" disabled={archived || busy}>
        <label className="tm-check">
          <input type="checkbox" checked={enabled} onChange={(e) => change({ enabled: e.target.checked })} />{' '}
          {t('teams.quality.enable')}
        </label>
        <label>
          {t('teams.quality.limit_choice')}
          <select value={migration} onChange={(e) => change({ migration: e.target.value as PolicyDraft['migration'] })}>
            <option value="">{t('teams.quality.choose')}</option>
            <option value="observe">{t('teams.quality.observe')}</option>
            <option value="retain">{t('teams.quality.retain')}</option>
          </select>
        </label>
        {data.policy.enabled && data.policy.limit_migration === 'observe' ? (
          <p className="muted">{t('teams.quality.caps_explain')}</p>
        ) : null}
        <label>
          {t('teams.quality.reference')}
          <input type="number" min={0} step="any" value={reference} onChange={(e) => change({ reference: e.target.value })} />
        </label>
        <div className="tm-actions">
          <button type="button" onClick={savePolicy}>
            {t('teams.quality.savePolicy')}
          </button>
        </div>
      </fieldset>
      <KeptDetails
        name={`team.${team.id}.template`}
        summary={
          <>
            {t('teams.quality.template')}
            {tpl ? ` · ${t('teams.quality.version', { version: tpl.version })}` : ''}
          </>
        }
      >
        {!template ? (
          <>
            {tpl ? (
              <ul className="tm-acc-list">
                {tpl.criteria.map((c, i) => (
                  <li key={i}>
                    <strong>{c.label || t(`teams.accept.kind.${c.kind}`)}</strong>{' '}
                    <span className="muted">{c.path || c.command || ''}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="muted">{t('teams.quality.noTemplate')}</p>
            )}
            {!archived ? (
              <button type="button" className="secondary tm-small" disabled={busy} onClick={() => setTemplate(templateDraft(data))}>
                {t('teams.quality.editTemplate')}
              </button>
            ) : null}
          </>
        ) : (
          <div className="sk-form tm-acc-form">
            <p className="muted">{t('teams.accept.help')}</p>
            <label className="tm-check">
              <input type="checkbox" checked={template.confirm} onChange={(e) => setTemplate({ ...template, confirm: e.target.checked })} />{' '}
              {t('teams.quality.confirmMessage')}
            </label>
            <CriteriaFields form={template.criteria} onChange={(criteria) => setTemplate({ ...template, criteria })} />
            <label>
              {t('teams.accept.fixRounds')}
              <input type="number" min={0} max={5} value={template.rounds} onChange={(e) => setTemplate({ ...template, rounds: Number(e.target.value) })} />
            </label>
            <div className="tm-actions">
              <button type="button" disabled={busy} onClick={saveTemplate}>
                {t('teams.quality.saveTemplate')}
              </button>
              <button type="button" className="secondary" onClick={() => setTemplate(null)}>
                {t('teams.form.cancel')}
              </button>
            </div>
          </div>
        )}
      </KeptDetails>
      <details>
        <summary>{t('teams.quality.usage')}</summary>
        <p className="muted">{t('teams.quality.usage_explain')}</p>
        <UsageBlock usage={data.usage} />
      </details>
      {notice ? <p className="muted">{notice}</p> : null}
      {error ? <p className="error">{error}</p> : null}
    </section>
  );
}

/** The owner's "Đạt" / "Chưa đạt" on a product waiting for acceptance, bound to the checked
 * revision and round; one key per click, so a retried click decides once. */
function AcceptanceDecide({
  teamId,
  job,
  revision,
  round,
  contractVersion,
  manifestHash,
  onDone,
}: {
  teamId: string;
  job: number;
  revision: number;
  round: number;
  contractVersion?: number;
  manifestHash?: string;
  onDone?: () => void;
}) {
  const { t } = useTranslation();
  const [note, setNote] = useKept(`team.${teamId}.job.${job}.verdict`, '');
  useUnsaved(note.trim() !== '');
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useKeptNote<string | null>(`team.${teamId}.job.${job}.verdict.error`, null);
  const keys = useRef<Record<string, string>>({});
  const noteId = useId();

  async function go(decision: 'accept' | 'reject') {
    if (decision === 'reject' && !note.trim()) {
      setError(t('teams.accept.needNote'));
      return;
    }
    keys.current[decision] ??= clickKey();
    setBusy(true);
    setError(null);
    try {
      await decideAcceptance(teamId, job, {
        decision,
        note: note.trim(),
        revision,
        round,
        contract_version: contractVersion,
        manifest_hash: manifestHash,
        decision_key: keys.current[decision],
      });
      setDone(decision);
      onDone?.();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  if (done) return <p className="muted">{t(`teams.accept.decided.${done}`)}</p>;
  return (
    <div className="sk-form tm-acc-decide">
      <label htmlFor={noteId} className="muted">
        {t('teams.accept.note')}
      </label>
      <textarea id={noteId} rows={2} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} />
      {error ? <p className="error">{error}</p> : null}
      <div className="tm-actions">
        <button type="button" className="sk-btn" disabled={busy} onClick={() => void go('accept')}>
          <Check aria-hidden="true" /> {t('teams.accept.accept')}
        </button>
        <button type="button" className="secondary" disabled={busy} onClick={() => void go('reject')}>
          {t('teams.accept.reject')}
        </button>
      </div>
    </div>
  );
}

// -- approvals -----------------------------------------------------------------------------------

// -- documents, links and the working folder (4C) -------------------------------------------------
const DOC_ICONS = { file: FileText, folder: Folder, image: Image, link: Link2 } as const;

function DocsPane({ team }: { team: Team }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [adding, setAdding] = useKept<'menu' | 'brain' | 'link' | null>(`team.${team.id}.adding`, null);
  const uploadId = useId();
  const [data, setData] = useState<TeamDocs | null>(null);
  const [error, setError] = useKeptNote<string | null>(`team.${team.id}.adding.error`, null);
  const [busy, setBusy] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [found, setFound] = useState<FileEntry[] | null>(null);
  const [url, setUrl] = useKept(`team.${team.id}.url`, '');
  const [linkName, setLinkName] = useKept(`team.${team.id}.linkName`, '');
  const [assets, setAssets] = useState<{ files: TeamAsset[]; links: TeamAsset[] } | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const archived = team.status !== 'active';

  const load = useCallback(async () => {
    try {
      const [docs, found] = await Promise.all([getDocs(team.id), getAssets(team.id)]);
      setData(docs);
      setAssets(found);
    } catch (err) {
      setError(message(err));
    }
  }, [team.id, setError]);

  usePoll(load, 15000);

  useEffect(() => {
    const term = query.trim();
    if (term.length < 2) return;
    let alive = true;
    const timer = window.setTimeout(() => {
      searchFiles(term, 'name')
        .then((rows) => alive && setFound(rows.slice(0, 20)))
        .catch((err: unknown) => alive && setError(message(err)));
    }, 300);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [query, setError]);

  async function run(label: string, work: () => Promise<unknown>) {
    setError(null);
    setBusy(label);
    try {
      await work();
      await load();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(null);
    }
  }

  async function upload(files: FileList | null) {
    if (!data || !files?.length) return;
    const list = Array.from(files);
    await run('upload', async () => {
      const folder = (await makeUploadFolder(team.id)).path;
      for (const file of list) {
        setBusy(t('teams.docs.uploading', { name: file.name }));
        const change = await uploadFile(folder, file);
        await addDoc(team.id, { path: change.path });
      }
    });
    if (fileInput.current) fileInput.current.value = '';
  }

  if (!data) return error ? <p className="error tm-pad">{error}</p> : null;
  const full = data.docs.length >= data.max_docs;
  const shown = query.trim().length >= 2 ? found : null;
  const uploadInput = (
    <input
      ref={fileInput}
      id={uploadId}
      type="file"
      multiple
      hidden
      data-testid="team-doc-upload"
      onChange={(e) => void upload(e.target.files)}
    />
  );
  const linkForm = (
    <form
      className="tm-doc-link"
      onSubmit={(e) => {
        e.preventDefault();
        if (!url.trim()) return;
        void run('link', async () => {
          await addDoc(team.id, { url: url.trim(), name: linkName.trim() });
          setUrl('');
          setLinkName('');
          setAdding(null);
        });
      }}
    >
      <input
        type="url"
        value={url}
        maxLength={2000}
        placeholder={t('teams.docs.linkUrl')}
        aria-label={t('teams.docs.linkUrl')}
        onChange={(e) => setUrl(e.target.value)}
      />
      <input
        type="text"
        value={linkName}
        maxLength={200}
        placeholder={t('teams.docs.linkName')}
        aria-label={t('teams.docs.linkName')}
        onChange={(e) => setLinkName(e.target.value)}
      />
      <button type="submit" className="secondary tm-small" disabled={full || busy !== null || !url.trim()}>
        <Link2 aria-hidden="true" /> {t('teams.docs.linkAdd')}
      </button>
    </form>
  );

  if (phone) {
    const chatAssets = assets ? [...assets.files, ...assets.links] : [];
    return (
      <>
        <PageNote text={t('teams.docs.help')}>{null}</PageNote>
        <PageNote text={`${t('teams.docs.folderTitle')}: ${t('teams.docs.folderHint')}`}>{null}</PageNote>
        {error ? (
          <Said>
            <p className="error" role="alert">
              {error}
            </p>
          </Said>
        ) : null}
        {data.folder ? (
          <ul className="ph-list">
            <PhoneItem
              icon={FolderOpen}
              title={t('teams.docs.folderTitle')}
              sub={data.folder}
              menu={
                archived
                  ? []
                  : [{ icon: X, label: t('teams.docs.folderClear'), disabled: busy !== null, onSelect: () => void run('folder', () => setFolder(team.id, null)) }]
              }
            />
          </ul>
        ) : null}
        {data.docs.length === 0 ? (
          <p className="ph-empty">{t('teams.docs.empty')}</p>
        ) : (
          <ul className="ph-list">
            {data.docs.map((doc) => (
              <DocRow
                key={doc.id}
                doc={doc}
                disabled={archived || busy !== null}
                onRemove={() => void run('remove', () => removeDoc(team.id, doc.id))}
              />
            ))}
          </ul>
        )}
        {busy && !['upload', 'folder', 'remove', 'attach', 'link'].includes(busy) ? (
          <p className="ph-h" role="status">
            {busy}
          </p>
        ) : null}
        {archived ? null : (
          <button
            type="button"
            className={`ph-more${data.docs.length === 0 ? ' top' : ''}`}
            aria-haspopup="dialog"
            disabled={busy !== null}
            onClick={() => setAdding('menu')}
          >
            <Plus aria-hidden="true" />
            {t('teams.phone.addDoc')}
          </button>
        )}
        {chatAssets.length > 0 ? (
          <>
            <PageNote text={`${t('teams.docs.chatTitle')}: ${t('teams.docs.chatHint')}`}>{null}</PageNote>
            <h2 className="ph-h">{t('teams.docs.chatTitle')}</h2>
            <ul className="ph-list">
              {chatAssets.map((a) => {
                const href = a.kind === 'link' ? a.url : a.exists ? rawUrl(a.path) : null;
                return (
                  <PhoneItem
                    key={`${a.kind}:${a.path || a.url}`}
                    icon={a.kind === 'link' ? Link2 : FileText}
                    title={a.name}
                    sub={`${a.kind === 'link' ? a.url : a.path}${a.kind === 'file' && !a.exists ? ` (${t('teams.docs.moved')})` : ''}`}
                    onOpen={href ? () => window.open(href, '_blank', 'noopener,noreferrer') : undefined}
                    go={href !== null}
                  />
                );
              })}
            </ul>
          </>
        ) : null}
        {uploadInput}
        {adding === 'menu' ? (
          <ActionSheet
            title={t('teams.phone.addDoc')}
            onClose={() => setAdding(null)}
            items={[
              {
                icon: Upload,
                label: t('teams.docs.upload'),
                sub: t('teams.docs.uploadHint', { folder: data.upload_folder }),
                disabled: full,
                onSelect: () => document.getElementById(uploadId)?.click(),
              },
              { icon: FolderInput, label: t('teams.docs.brainTitle'), onSelect: () => setAdding('brain') },
              { icon: Link2, label: t('teams.docs.linkTitle'), disabled: full, onSelect: () => setAdding('link') },
              { note: t('teams.docs.count', { count: data.docs.length, max: data.max_docs }) },
            ]}
          />
        ) : null}
        {adding === 'link' ? (
          <Sheet
            title={t('teams.docs.linkTitle')}
            className="fold"
            unsaved={url.trim() !== '' || linkName.trim() !== ''}
            onClose={() => {
              setAdding(null);
              setUrl('');
              setLinkName('');
            }}
          >
            <div className="sheet-text ph-one tm-one">{linkForm}</div>
          </Sheet>
        ) : null}
        {adding === 'brain' ? (
          <Sheet title={t('teams.docs.brainTitle')} tall className="fold" onClose={() => setAdding(null)}>
            <div className="ph-find">
              <Search aria-hidden="true" />
              <input
                type="search"
                autoFocus
                value={query}
                maxLength={200}
                placeholder={t('teams.docs.search')}
                aria-label={t('teams.docs.search')}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
            {shown && shown.length === 0 ? <p className="ph-empty">{t('teams.docs.searchEmpty')}</p> : null}
            {shown && shown.length > 0 ? (
              <ul className="ph-list">
                {shown.map((entry) => {
                  const cut = entry.path.lastIndexOf('/');
                  const attach = () => {
                    setAdding(null);
                    void run('attach', () => addDoc(team.id, { path: entry.path }));
                  };
                  return (
                    <PhoneItem
                      key={entry.path}
                      icon={entry.kind === 'dir' ? Folder : FileText}
                      title={entry.path.slice(cut + 1)}
                      sub={cut > 0 ? entry.path.slice(0, cut) : undefined}
                      onOpen={full || busy !== null ? undefined : attach}
                      menu={
                        entry.kind === 'dir'
                          ? [
                              { icon: Plus, label: t('teams.docs.attach'), disabled: full || busy !== null, onSelect: attach },
                              {
                                icon: FolderOpen,
                                label: t('teams.docs.useFolder'),
                                disabled: busy !== null,
                                onSelect: () => {
                                  setAdding(null);
                                  void run('folder', () => setFolder(team.id, entry.path));
                                },
                              },
                            ]
                          : undefined
                      }
                    />
                  );
                })}
              </ul>
            ) : null}
          </Sheet>
        ) : null}
      </>
    );
  }

  return (
    <div className="tm-pane tm-docs">
      <p className="muted">{t('teams.docs.help')}</p>
      {error ? <p className="error">{error}</p> : null}

      <section className="tm-docs-sec">
        <h3>{t('teams.docs.folderTitle')}</h3>
        <p className="muted">{t('teams.docs.folderHint')}</p>
        {data.folder ? (
          <p className="tm-doc-folder">
            <FolderOpen aria-hidden="true" /> <code>{data.folder}</code>
            {archived ? null : (
              <button
                type="button"
                className="secondary tm-small"
                disabled={busy !== null}
                onClick={() => void run('folder', () => setFolder(team.id, null))}
              >
                <X aria-hidden="true" /> {t('teams.docs.folderClear')}
              </button>
            )}
          </p>
        ) : (
          <p className="muted">{t('teams.docs.folderNone')}</p>
        )}
      </section>

      <section className="tm-docs-sec">
        <h3>
          {t('teams.tab.docs')} <span className="muted">{t('teams.docs.count', { count: data.docs.length, max: data.max_docs })}</span>
        </h3>
        {data.docs.length === 0 ? <p className="muted">{t('teams.docs.empty')}</p> : null}
        <ul className="sk-list">
          {data.docs.map((doc) => (
            <DocRow
              key={doc.id}
              doc={doc}
              disabled={archived || busy !== null}
              onRemove={() => void run('remove', () => removeDoc(team.id, doc.id))}
            />
          ))}
        </ul>
      </section>

      {assets && (assets.files.length || assets.links.length) ? (
        <section className="tm-docs-sec">
          <h3>{t('teams.docs.chatTitle')}</h3>
          <p className="muted">{t('teams.docs.chatHint')}</p>
          <ul className="tm-doc-found">
            {[...assets.files, ...assets.links].map((a) => (
              <li key={`${a.kind}:${a.path || a.url}`}>
                {a.kind === 'link' ? <Link2 aria-hidden="true" /> : <FileText aria-hidden="true" />}
                {a.kind === 'link' || a.exists ? (
                  <a
                    className="tm-doc-path"
                    href={a.kind === 'link' ? a.url : rawUrl(a.path)}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {a.name}
                  </a>
                ) : (
                  <span className="tm-doc-path">{a.name}</span>
                )}
                <span className="muted">
                  {a.kind === 'link' ? a.url : a.path}
                  {a.kind === 'file' && !a.exists ? ` (${t('teams.docs.moved')})` : ''}
                </span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {archived ? null : (
        <>
          <section className="tm-docs-sec">
            <div className="tm-actions">
              {uploadInput}
              <button
                type="button"
                className="secondary tm-small"
                disabled={full || busy !== null}
                onClick={() => fileInput.current?.click()}
              >
                <Upload aria-hidden="true" /> {t('teams.docs.upload')}
              </button>
              {busy && busy !== 'upload' ? <span className="muted">{busy}</span> : null}
            </div>
            <p className="muted">{t('teams.docs.uploadHint', { folder: data.upload_folder })}</p>
          </section>

          <section className="tm-docs-sec">
            <h3>{t('teams.docs.brainTitle')}</h3>
            <input
              type="search"
              value={query}
              maxLength={200}
              placeholder={t('teams.docs.search')}
              aria-label={t('teams.docs.search')}
              onChange={(e) => setQuery(e.target.value)}
            />
            {shown && shown.length === 0 ? <p className="muted">{t('teams.docs.searchEmpty')}</p> : null}
            {shown && shown.length ? (
              <ul className="tm-doc-found">
                {shown.map((entry) => (
                  <li key={entry.path}>
                    {entry.kind === 'dir' ? <Folder aria-hidden="true" /> : <FileText aria-hidden="true" />}
                    <span className="tm-doc-path">{entry.path}</span>
                    <button
                      type="button"
                      className="secondary tm-small"
                      disabled={full || busy !== null}
                      onClick={() => void run('attach', () => addDoc(team.id, { path: entry.path }))}
                    >
                      {t('teams.docs.attach')}
                    </button>
                    {entry.kind === 'dir' ? (
                      <button
                        type="button"
                        className="secondary tm-small"
                        disabled={busy !== null}
                        onClick={() => void run('folder', () => setFolder(team.id, entry.path))}
                      >
                        {t('teams.docs.useFolder')}
                      </button>
                    ) : null}
                  </li>
                ))}
              </ul>
            ) : null}
          </section>

          <section className="tm-docs-sec">
            <h3>{t('teams.docs.linkTitle')}</h3>
            {linkForm}
          </section>
        </>
      )}
    </div>
  );
}

function DocRow({ doc, disabled, onRemove }: { doc: TeamDoc; disabled: boolean; onRemove: () => void }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const Icon = DOC_ICONS[doc.kind] ?? FileText;
  const href = doc.kind === 'link' ? doc.url : doc.kind === 'folder' ? null : rawUrl(doc.path);
  if (phone) {
    const facts = [t(`teams.docs.kind.${doc.kind}`)];
    if (doc.untrusted) facts.push(t('teams.docs.outside'));
    if (doc.truncated) facts.push(t('teams.docs.truncated'));
    if (doc.kind === 'image') facts.push(t('teams.docs.imageNote'));
    facts.push(doc.kind === 'link' ? doc.url : doc.path);
    return (
      <PhoneItem
        icon={Icon}
        title={doc.name}
        sub={facts.join(' · ')}
        onOpen={href ? () => window.open(href, '_blank', 'noopener,noreferrer') : undefined}
        menu={[{ icon: Trash2, label: t('teams.docs.remove'), sub: t('teams.docs.removeHint'), danger: true, disabled, onSelect: onRemove }]}
        menuName={doc.name}
      />
    );
  }
  return (
    <li className="sk-item tm-doc">
      <div className="sk-main">
        <div className="sk-title">
          <Icon aria-hidden="true" className="tm-doc-icon" />
          <strong>{doc.name}</strong>
          <span className="sbadge brand plain">{t(`teams.docs.kind.${doc.kind}`)}</span>
          {doc.untrusted ? <span className="sbadge warn plain">{t('teams.docs.outside')}</span> : null}
          {doc.truncated ? <span className="sbadge brand plain">{t('teams.docs.truncated')}</span> : null}
        </div>
        <p className="muted sk-meta">
          <span className="tm-doc-path">{doc.kind === 'link' ? doc.url : doc.path}</span>
          {doc.kind === 'image' ? <span>{t('teams.docs.imageNote')}</span> : null}
          {doc.chars ? <span>{t('teams.docs.chars', { count: doc.chars })}</span> : null}
          <time dateTime={doc.added_at}>{formatDateTime(doc.added_at)}</time>
        </p>
      </div>
      <div className="sk-actions tm-actions">
        {href ? (
          <a className="secondary tm-small" href={href} target="_blank" rel="noopener noreferrer">
            {t('teams.docs.open')}
          </a>
        ) : null}
        <button
          type="button"
          className="ibtn tm-danger"
          disabled={disabled}
          aria-label={t('teams.docs.remove')}
          title={`${t('teams.docs.remove')}. ${t('teams.docs.removeHint')}`}
          onClick={onRemove}
        >
          <Trash2 aria-hidden="true" />
        </button>
      </div>
    </li>
  );
}

function ApprovalsPane({ team, onChanged }: { team: Team; onChanged: () => void }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [rows, setRows] = useState<Approval[] | null>(null);
  /** Jobs that wait for the lead's acceptance: they wait for a decision too (QA5-007). */
  const [review, setReview] = useState<Job[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      // The cards never wait for the job list: without it only the acceptance part is missing.
      const [cards, jobs] = await Promise.all([listApprovals(team.id), listJobs(team.id).catch(() => [] as Job[])]);
      setRows(cards);
      setReview(jobs.filter((j) => j.status === 'blocked' && j.blocked === 'acceptance_review'));
    } catch (err) {
      setError(message(err));
    }
  }, [team.id]);

  usePoll(load, 5000);

  if (!rows) return error ? <p className="error tm-pad">{error}</p> : null;
  const cards = rows.map((row) => (
    <ApprovalCard
      key={row.id}
      team={team}
      row={row}
      onDone={() => {
        void load();
        onChanged();
      }}
    />
  ));
  if (phone) {
    return (
      <>
        <PageNote text={t('teams.approval.shared')}>{null}</PageNote>
        {error ? (
          <Said>
            <p className="error" role="alert">
              {error}
            </p>
          </Said>
        ) : null}
        {rows.length === 0 && review.length === 0 ? <p className="ph-empty">{t('teams.approval.empty')}</p> : null}
        {review.length > 0 ? (
          <>
            <h2 className="ph-h">{t('teams.approval.acceptance')}</h2>
            <ul className="ph-list">
              {review.map((job) => (
                <PhoneFold key={job.id} name={`team.job.${job.id}.accept`} icon={ShieldCheck} title={job.title} sub={t('teams.approval.job', { id: job.id })}>
                  <div className="sheet-text ph-one tm-one">
                    <AcceptancePanel team={team} job={job} />
                  </div>
                </PhoneFold>
              ))}
            </ul>
          </>
        ) : null}
        {rows.length > 0 ? <ul className="ph-list">{cards}</ul> : null}
      </>
    );
  }
  return (
    <div className="tm-pane">
      {error ? <p className="error">{error}</p> : null}
      <p className="muted">{t('teams.approval.shared')}</p>
      {rows.length === 0 && review.length === 0 ? <p className="muted">{t('teams.approval.empty')}</p> : null}
      {review.length > 0 ? (
        <section aria-label={t('teams.approval.acceptance')}>
          <h3>{t('teams.approval.acceptance')}</h3>
          <ul className="sk-list">
            {review.map((job) => (
              <li key={job.id} className="sk-card">
                <strong>
                  {t('teams.approval.job', { id: job.id })}: {job.title}
                </strong>
                <AcceptancePanel team={team} job={job} />
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      <ul className="sk-list">
        {cards}
      </ul>
    </div>
  );
}

function ApprovalCard({ team, row, onDone }: { team: Team; row: Approval; onDone: () => void }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [note, setNote] = useKept(`team.${team.id}.approval.${row.id}`, '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>(`team.${team.id}.approval.${row.id}.error`, null);
  // One key per click: a retry of the same click (network) decides once.
  const keys = useRef<Record<string, string>>({});
  const noteId = useId();

  async function go(action: 'approve' | 'changes' | 'reject') {
    if (action === 'changes' && !note.trim()) {
      setError(t('teams.approval.needNote'));
      return;
    }
    keys.current[action] ??= clickKey();
    setBusy(true);
    setError(null);
    try {
      await decide(team.id, row.id, action, keys.current[action], note.trim());
      onDone();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  const body = (
    <>
      {row.detail ? <div className="tm-output">{row.detail}</div> : null}
      {row.held_ops.length ? (
        <div className="tm-calls">
          <p className="muted">{t('teams.approval.calls')}</p>
          <ul>
            {row.held_ops.map((op, i) => (
              <li key={i}>
                <code>{op.tool}</code>
                <pre>{JSON.stringify(op.arguments, null, 2)}</pre>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {team.status === 'active' ? (
        <div className="sk-form">
          <label htmlFor={noteId} className="muted">
            {t('teams.approval.note')}
          </label>
          <textarea id={noteId} rows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
          {error ? <p className="error">{error}</p> : null}
          <div className="tm-actions">
            <button type="button" disabled={busy} onClick={() => void go('approve')}>
              {t('teams.approval.approve')}
            </button>
            <button type="button" className="secondary" disabled={busy} onClick={() => void go('changes')}>
              {t('teams.approval.changes')}
            </button>
            <button type="button" className="secondary tm-danger" disabled={busy} onClick={() => void go('reject')}>
              {t('teams.approval.reject')}
            </button>
          </div>
        </div>
      ) : null}
    </>
  );
  if (phone) {
    return (
      <PhoneFold
        name={`team.approval.${row.id}`}
        icon={ShieldCheck}
        title={row.title}
        unsaved={note.trim() !== ''}
        onLeave={() => setNote('')}
        sub={[t(`teams.approval.kind.${row.kind}`), t('teams.approval.job', { id: row.job_id }), formatDateTime(row.created_at)].join(' · ')}
      >
        <div className="sheet-text ph-one tm-one">{body}</div>
      </PhoneFold>
    );
  }

  return (
    <li className="sk-item tm-approval">
      <ShieldCheck aria-hidden="true" className="tm-approval-icon" />
      <div className="sk-main">
        <div className="sk-title">
          <span className="sbadge brand plain">{t(`teams.approval.kind.${row.kind}`)}</span>
          <strong>{row.title}</strong>
        </div>
        <p className="muted sk-meta">
          <span>{t('teams.approval.job', { id: row.job_id })}</span>
          <time dateTime={row.created_at}>{formatDateTime(row.created_at)}</time>
        </p>
        {body}
      </div>
    </li>
  );
}

// -- speaking up (4D) ----------------------------------------------------------------------------

/** "Lên tiếng": how eager each assistant is and the judge's recent decisions, with ratings. */
function JudgePane({ team }: { team: Team }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [reading, setReading] = useState<number | null>(null);
  const [params, setParams] = useSearchParams();
  const agent = params.get('agent') ?? '';
  const [page, setPage] = useState<JudgePage | null>(null);
  const [error, setError] = useState<string | null>(null);
  const archived = team.status === 'archived';

  const pageTurn = useTurn();
  const load = useCallback(async () => {
    const mine = pageTurn();
    try {
      const next = await getJudge(team.id, agent);
      if (!mine()) return; // another assistant was picked meanwhile
      setPage(next);
      setError(null);
    } catch (err) {
      if (mine()) setError(message(err));
    }
  }, [team.id, agent, pageTurn]);

  usePoll(load, 10000);

  function pickAgent(next: string) {
    const p = new URLSearchParams(params);
    if (next) p.set('agent', next);
    else p.delete('agent');
    setParams(p, { replace: true });
  }

  async function eager(slug: string, value: string) {
    setError(null);
    try {
      await setEagerness(team.id, slug, value as 'low' | 'medium' | 'high');
      await load();
    } catch (err) {
      setError(message(err));
    }
  }

  async function rate(row: JudgeDecision, label: JudgeLabel) {
    setError(null);
    try {
      const next = await labelDecision(team.id, row.id, label);
      setPage((old) => (old ? { ...old, decisions: old.decisions.map((d) => (d.id === next.id ? next : d)) } : old));
      await load();
    } catch (err) {
      setError(message(err));
    }
  }

  if (!page) return error ? <p className="error tm-pad">{error}</p> : null;
  if (phone) {
    const read = page.decisions.find((d) => d.id === reading) ?? null;
    return (
      <>
        <PageNote text={t('teams.judge.help')}>{null}</PageNote>
        {error ? (
          <Said>
            <p className="error" role="alert">
              {error}
            </p>
          </Said>
        ) : null}
        <h2 className="ph-h">{t('teams.judge.membersTitle')}</h2>
        <ul className="ph-list">
          {page.members.map((m) => (
            <PhoneSelect
              key={m.agent}
              title={m.name}
              value={m.eagerness}
              disabled={archived}
              onChange={(value) => void eager(m.agent, value)}
              options={(['low', 'medium', 'high'] as const).map((level) => ({ value: level, label: t(`teams.judge.eagerness.${level}`) }))}
              note={[
                t('teams.judge.threshold', { value: m.threshold.toFixed(2) }),
                ...(m.offset ? [t('teams.judge.offset', { value: m.offset > 0 ? `+${m.offset.toFixed(2)}` : m.offset.toFixed(2) })] : []),
                t(m.resonance ? 'teams.judge.resonanceOn' : 'teams.judge.resonanceOff'),
              ].join(' · ')}
            />
          ))}
        </ul>
        <h2 className="ph-h">{t('teams.judge.decisionsTitle')}</h2>
        <ul className="ph-list">
          <PhoneSelect
            title={t('teams.phone.judgeOf')}
            value={agent}
            onChange={pickAgent}
            options={[{ value: '', label: t('teams.judge.all') }, ...page.members.map((m) => ({ value: m.agent, label: m.name }))]}
          />
          {page.decisions.map((row) => (
            <PhoneItem
              key={row.id}
              icon={row.verdict === 'speak' ? Megaphone : MessageSquareText}
              title={`${row.name}: ${t(`teams.judge.verdict.${row.verdict}`)}`}
              sub={row.excerpt || row.reason || formatDateTime(row.created_at)}
              onOpen={() => setReading(row.id)}
              go
            />
          ))}
        </ul>
        {page.decisions.length === 0 ? <p className="ph-empty">{t('teams.judge.empty')}</p> : null}
        {read ? (
          <Sheet title={`${read.name}: ${t(`teams.judge.verdict.${read.verdict}`)}`} onClose={() => setReading(null)}>
            {read.excerpt ? <p className="sheet-text tm-excerpt">“{read.excerpt}”</p> : null}
            <PhoneFacts
              facts={[
                [t('teams.phone.judgeWhen'), t(`teams.judge.kind.${read.kind}`, { defaultValue: read.kind })],
                ...((read.code || read.reason
                  ? [
                      [
                        t('teams.phone.judgeWhy'),
                        [read.code ? t(`teams.judge.code.${read.code}`, { defaultValue: read.code }) : '', read.reason].filter(Boolean).join(' · '),
                      ],
                    ]
                  : []) as [string, string][]),
                ...((read.score !== null && read.threshold !== null
                  ? [[t('teams.phone.judgeScore'), `${read.score.toFixed(2)} / ${read.threshold.toFixed(2)}`]]
                  : []) as [string, string][]),
                [t('teams.phone.judgeAt'), formatDateTime(read.created_at)],
              ]}
            />
            {read.ask_clarify ? <p className="sheet-note">{read.ask_clarify}</p> : null}
            {read.react ? <p className="sheet-note">{t('teams.judge.reacted', { emoji: read.react })}</p> : null}
            {archived ? null : (
              <div className="ph-row">
                {(['should_speak', 'should_silent'] as const).map((label) => (
                  <button
                    key={label}
                    type="button"
                    className={`grow ${read.label === label ? 'tint' : 'secondary'}`}
                    aria-pressed={read.label === label}
                    onClick={() => void rate(read, read.label === label ? '' : label)}
                  >
                    {t(label === 'should_speak' ? 'teams.judge.labelSpeak' : 'teams.judge.labelSilent')}
                  </button>
                ))}
              </div>
            )}
            {read.label_effect ? (
              <p className="sheet-note">{t(`teams.judge.effect.${read.label_effect}`, { defaultValue: read.label_effect })}</p>
            ) : null}
          </Sheet>
        ) : null}
      </>
    );
  }
  return (
    <div className="tm-pane tm-judge">
      <p className="muted">{t('teams.judge.help')}</p>
      {error ? <p className="error">{error}</p> : null}
      <h3>{t('teams.judge.membersTitle')}</h3>
      <ul className="sk-list tm-judge-members">
        {page.members.map((m) => (
          <li key={m.agent} className="tm-judge-member">
            <strong>{m.name}</strong>
            <label className="visually-hidden" htmlFor={`eager-${m.agent}`}>
              {t('teams.judge.membersTitle')}
            </label>
            <select
              id={`eager-${m.agent}`}
              value={m.eagerness}
              disabled={archived}
              onChange={(e) => void eager(m.agent, e.target.value)}
            >
              {(['low', 'medium', 'high'] as const).map((level) => (
                <option key={level} value={level}>
                  {t(`teams.judge.eagerness.${level}`)}
                </option>
              ))}
            </select>
            <span className="muted">
              {t('teams.judge.threshold', { value: m.threshold.toFixed(2) })}
              {m.offset ? ` · ${t('teams.judge.offset', { value: m.offset > 0 ? `+${m.offset.toFixed(2)}` : m.offset.toFixed(2) })}` : ''}
            </span>
            <span className="muted tm-note">{m.resonance ? t('teams.judge.resonanceOn') : t('teams.judge.resonanceOff')}</span>
          </li>
        ))}
      </ul>
      <div className="tm-judge-head">
        <h3>{t('teams.judge.decisionsTitle')}</h3>
        <select aria-label={t('teams.judge.all')} value={agent} onChange={(e) => pickAgent(e.target.value)}>
          <option value="">{t('teams.judge.all')}</option>
          {page.members.map((m) => (
            <option key={m.agent} value={m.agent}>
              {m.name}
            </option>
          ))}
        </select>
      </div>
      {page.decisions.length === 0 ? <p className="muted">{t('teams.judge.empty')}</p> : null}
      <ul className="sk-list">
        {page.decisions.map((row) => (
          <li key={row.id} className={`tm-decision verdict-${row.verdict}`}>
            <div className="tm-msg-head">
              <strong>{row.name}</strong>
              <span className={`sbadge plain${row.verdict === 'speak' ? ' brand' : ''}`}>
                {t(`teams.judge.verdict.${row.verdict}`)}
              </span>
              <span className="muted">{t(`teams.judge.kind.${row.kind}`, { defaultValue: row.kind })}</span>
              <time className="muted" dateTime={row.created_at}>
                {formatDateTime(row.created_at)}
              </time>
            </div>
            {row.excerpt ? <p className="muted tm-excerpt">“{row.excerpt}”</p> : null}
            <p>
              {row.code ? t(`teams.judge.code.${row.code}`, { defaultValue: row.code }) : null}
              {row.code && row.reason ? ' · ' : null}
              {row.reason}
            </p>
            {row.score !== null && row.threshold !== null ? (
              <p className="muted tm-note">
                {t('teams.judge.score', { score: row.score.toFixed(2), threshold: row.threshold.toFixed(2) })}
              </p>
            ) : null}
            {row.ask_clarify ? <p className="muted tm-note">{row.ask_clarify}</p> : null}
            {row.react ? <p className="muted tm-note">{t('teams.judge.reacted', { emoji: row.react })}</p> : null}
            {archived ? null : (
              <div className="tm-actions">
                <button
                  type="button"
                  className={row.label === 'should_speak' ? 'sk-btn' : 'secondary'}
                  aria-pressed={row.label === 'should_speak'}
                  onClick={() => void rate(row, row.label === 'should_speak' ? '' : 'should_speak')}
                >
                  {t('teams.judge.labelSpeak')}
                </button>
                <button
                  type="button"
                  className={row.label === 'should_silent' ? 'sk-btn' : 'secondary'}
                  aria-pressed={row.label === 'should_silent'}
                  onClick={() => void rate(row, row.label === 'should_silent' ? '' : 'should_silent')}
                >
                  {t('teams.judge.labelSilent')}
                </button>
                {row.label_effect ? (
                  <span className="muted">{t(`teams.judge.effect.${row.label_effect}`, { defaultValue: row.label_effect })}</span>
                ) : null}
              </div>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

// -- department goal (4D) ------------------------------------------------------------------------

interface GoalForm {
  outcome: string;
  metrics: string;
  sources: string;
  scope: string;
  cadence: number;
  observe: number;
  jobs: number;
  maxOpen: string;
  levels: Record<OpportunityKind, Autonomy>;
}

function goalForm(m: Mandate | null): GoalForm {
  const levels = Object.fromEntries(KINDS.map((k) => [k, 'propose'])) as Record<OpportunityKind, Autonomy>;
  if (m) {
    for (const k of KINDS) {
      levels[k] = m.autonomy.act.includes(k)
        ? 'act'
        : m.autonomy.approve.includes(k)
          ? 'approve'
          : m.autonomy.propose.includes(k)
            ? 'propose'
            : 'watch';
    }
  }
  return {
    outcome: m?.outcome ?? '',
    metrics: (m?.metrics ?? []).join('\n'),
    sources: (m?.sources ?? []).join('\n'),
    scope: m?.scope ?? '',
    cadence: m?.cadence_min ?? 60,
    observe: m?.budget.observe_per_day ?? 48,
    jobs: m?.budget.jobs_per_day ?? 3,
    maxOpen: m?.stop.max_open_jobs !== undefined ? String(m.stop.max_open_jobs) : '',
    levels,
  };
}

function goalBody(f: GoalForm): MandateIn {
  const lines = (text: string) =>
    text
      .split('\n')
      .map((x) => x.trim())
      .filter(Boolean);
  const pick = (level: Autonomy) => KINDS.filter((k) => f.levels[k] === level);
  return {
    outcome: f.outcome.trim(),
    metrics: lines(f.metrics),
    sources: lines(f.sources),
    scope: f.scope.trim(),
    budget: { observe_per_day: f.observe, jobs_per_day: f.jobs },
    cadence_min: f.cadence,
    autonomy: { act: pick('act'), approve: pick('approve'), propose: pick('propose') },
    stop: { max_open_jobs: f.maxOpen.trim() === '' ? null : Number(f.maxOpen) },
  };
}

/** "Mục tiêu": the team's department goal (like ma_nguon-mau's mandate), off until turned on. */
function GoalPane({ team, onChanged }: { team: Team; onChanged: () => void }) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [page, setPage] = useState<MandatePage | null>(null);
  const [form, setForm] = useKept<GoalForm | null>(`team.${team.id}.goal`, null);
  const [refused, setError] = useKeptNote<string | null>(`team.${team.id}.goal.error`, null);
  /** The page could not be read; the next reading that works takes this back, not what was refused. */
  const [unread, setUnread] = useState<string | null>(null);
  const error = refused ?? unread;
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const archived = team.status === 'archived';
  const id = useId();

  const load = useCallback(async () => {
    try {
      const next = await getMandate(team.id);
      setPage(next);
      setForm((old) => old ?? goalForm(next.mandate));
      setUnread(null);
    } catch (err) {
      setUnread(message(err));
    }
  }, [team.id, setForm]);

  usePoll(load, 15000);

  async function run(work: () => Promise<MandatePage>, fresh = false) {
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      const next = await work();
      setPage(next);
      if (fresh) {
        setForm(goalForm(next.mandate));
        setSaved(true);
      }
      onChanged();
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  if (!page || !form) return error ? <p className="error tm-pad">{error}</p> : null;
  const m = page.mandate;
  const set = (patch: Partial<GoalForm>) => setForm((old) => (old ? { ...old, ...patch } : old));
  const fields = (
    <form
      className="tm-goal-form"
      onSubmit={(e) => {
        e.preventDefault();
        void run(() => putMandate(team.id, goalBody(form)), true);
      }}
    >
      <label htmlFor={`${id}-outcome`}>{t('teams.goal.outcome')}</label>
      <textarea
        id={`${id}-outcome`}
        rows={2}
        maxLength={1000}
        required
        disabled={archived}
        placeholder={t('teams.goal.outcomePlaceholder')}
        value={form.outcome}
        onChange={(e) => set({ outcome: e.target.value })}
      />
      <label htmlFor={`${id}-sources`}>{t('teams.goal.sources')}</label>
      <textarea
        id={`${id}-sources`}
        rows={3}
        required
        disabled={archived}
        value={form.sources}
        onChange={(e) => set({ sources: e.target.value })}
      />
      <p className="muted tm-note">{t('teams.goal.sourcesHint')}</p>
      <label htmlFor={`${id}-metrics`}>{t('teams.goal.metrics')}</label>
      <textarea
        id={`${id}-metrics`}
        rows={2}
        disabled={archived}
        value={form.metrics}
        onChange={(e) => set({ metrics: e.target.value })}
      />
      <label htmlFor={`${id}-scope`}>{t('teams.goal.scope')}</label>
      <textarea
        id={`${id}-scope`}
        rows={2}
        maxLength={1000}
        disabled={archived}
        value={form.scope}
        onChange={(e) => set({ scope: e.target.value })}
      />
      <fieldset className="tm-caps">
        {(
          [
            ['cadence', 'teams.goal.cadence', 5, 10080],
            ['observe', 'teams.goal.observePerDay', 0, 1000],
            ['jobs', 'teams.goal.jobsPerDay', 0, 1000],
          ] as const
        ).map(([key, label, lo, hi]) => (
          <div key={key} className="tm-cap">
            <label htmlFor={`${id}-${key}`}>{t(label)}</label>
            <span />
            <input
              id={`${id}-${key}`}
              type="number"
              min={lo}
              max={hi}
              disabled={archived}
              value={form[key]}
              onChange={(e) => set({ [key]: Math.max(lo, Math.min(hi, Number(e.target.value) || lo)) })}
            />
          </div>
        ))}
        <div className="tm-cap">
          <label htmlFor={`${id}-max`}>{t('teams.goal.maxOpen')}</label>
          <span />
          <input
            id={`${id}-max`}
            type="number"
            min={0}
            max={1000}
            disabled={archived}
            value={form.maxOpen}
            onChange={(e) => set({ maxOpen: e.target.value })}
          />
        </div>
      </fieldset>
      <fieldset className="tm-caps">
        <legend>{t('teams.goal.autonomyTitle')}</legend>
        {KINDS.map((kind) => (
          <div key={kind} className="tm-cap">
            <label htmlFor={`${id}-${kind}`}>{t(`teams.goal.kind.${kind}`)}</label>
            <span />
            <select
              id={`${id}-${kind}`}
              disabled={archived}
              value={form.levels[kind]}
              onChange={(e) => set({ levels: { ...form.levels, [kind]: e.target.value as Autonomy } })}
            >
              {AUTONOMY.map((level) => (
                <option key={level} value={level}>
                  {t(`teams.goal.autonomy.${level}`)}
                </option>
              ))}
            </select>
          </div>
        ))}
      </fieldset>
      {archived ? null : (
        <div className="tm-actions">
          <button type="submit" className="sk-btn" disabled={busy || !form.outcome.trim() || !form.sources.trim()}>
            <Check aria-hidden="true" /> {t('teams.goal.save')}
          </button>
          {saved ? <span className="muted">{t('teams.goal.saved')}</span> : null}
        </div>
      )}
    </form>
  );
  const opportunities = (
    <>
      {page.opportunities.length === 0 ? <p className="muted">{t('teams.goal.noOpportunities')}</p> : null}
      <ul className="sk-list">
        {page.opportunities.map((opp) => (
          <li key={opp.id} className="tm-decision">
            <div className="tm-msg-head">
              <strong>{t(`teams.goal.kind.${opp.kind}`, { defaultValue: opp.kind })}</strong>
              <span className="sbadge plain">{t(`teams.opportunity.status.${opp.status}`, { defaultValue: opp.status })}</span>
              <time className="muted" dateTime={opp.created_at}>
                {formatDateTime(opp.created_at)}
              </time>
            </div>
            <p>{opp.reason}</p>
            <p className="muted tm-note">
              {opp.source === opp.ref ? opp.source : `${opp.source}:${opp.ref}`}
              {opp.job_id ? ` · ${t('teams.goal.job', { id: opp.job_id })}` : ''}
            </p>
          </li>
        ))}
      </ul>
    </>
  );
  const observations = (
    <>
      {page.observations.length === 0 ? <p className="muted">{t('teams.goal.noObservations')}</p> : null}
      <ul className="sk-list">
        {page.observations.map((o) => (
          <li key={o.id} className="tm-observation">
            <span className={`sbadge plain${o.ok ? '' : ' warn'}`}>{o.ok ? t('teams.goal.ok') : t('teams.goal.notOk')}</span>{' '}
            <span>{o.source === o.ref ? o.source : `${o.source}:${o.ref}`}</span>{' '}
            <time className="muted" dateTime={o.observed_at}>
              {formatDateTime(o.observed_at)}
            </time>
          </li>
        ))}
      </ul>
    </>
  );
  const revoke = () => {
    void confirm({ body: t('teams.goal.revokeConfirm'), confirmLabel: t('teams.goal.revoke'), tone: 'danger' }).then((ok) => {
      if (ok) void run(() => revokeMandate(team.id));
    });
  };

  if (phone) {
    const menu: SheetEntry[] = [];
    if (m && !archived && m.status !== 'revoked') {
      if (m.status !== 'active')
        menu.push({ icon: Play, label: t('teams.goal.start'), disabled: busy, onSelect: () => void run(() => setMandateStatus(team.id, 'active')) });
      else menu.push({ icon: Pause, label: t('teams.goal.pause'), disabled: busy, onSelect: () => void run(() => setMandateStatus(team.id, 'paused')) });
      if (m.status !== 'off')
        menu.push({ icon: Square, label: t('teams.goal.stop'), disabled: busy, onSelect: () => void run(() => setMandateStatus(team.id, 'off')) });
      menu.push('-', { icon: Undo2, label: t('teams.goal.revoke'), danger: true, disabled: busy, onSelect: revoke });
    }
    return (
      <>
        <PageNote text={t('teams.goal.help')}>{null}</PageNote>
        {error ? (
          <Said>
            <p className="error" role="alert">
              {error}
            </p>
          </Said>
        ) : null}
        <ul className="ph-list">
          <PhoneItem
            mark={<Target className={m?.status === 'active' ? undefined : 'quiet'} aria-hidden="true" />}
            title={m ? t(`teams.goal.status.${m.status}`) : t('teams.goal.none')}
            sub={
              m
                ? `${t('teams.goal.version', { version: m.version })} · ${
                    m.observed_at ? t('teams.goal.observedAt', { at: formatDateTime(m.observed_at) }) : t('teams.goal.neverObserved')
                  }`
                : undefined
            }
            menu={menu}
            menuName={t('teams.tab.goal')}
          />
          <PhoneFold
            name={`team.${team.id}.goal.edit`}
            title={m ? t('teams.goal.outcome') : t('teams.phone.setGoal')}
            sub={m?.outcome}
            tall
            unsaved={JSON.stringify(form) !== JSON.stringify(goalForm(m))}
            onLeave={() => setForm(goalForm(m))}
          >
            <div className="sheet-text ph-one tm-one">{fields}</div>
          </PhoneFold>
          <PhoneFold title={t('teams.goal.opportunitiesTitle')} value={page.opportunities.length}>
            <div className="sheet-text ph-one tm-one">{opportunities}</div>
          </PhoneFold>
          <PhoneFold title={t('teams.goal.observationsTitle')} value={page.observations.length}>
            <div className="sheet-text ph-one tm-one">{observations}</div>
          </PhoneFold>
        </ul>
      </>
    );
  }

  return (
    <div className="tm-pane tm-goal">
      <p className="muted">{t('teams.goal.help')}</p>
      {m ? (
        <div className="tm-goal-state">
          <span className={`sbadge plain${m.status === 'active' ? ' brand' : ''}`}>{t(`teams.goal.status.${m.status}`)}</span>
          <span className="muted">{t('teams.goal.version', { version: m.version })}</span>
          <span className="muted">
            {m.observed_at ? t('teams.goal.observedAt', { at: formatDateTime(m.observed_at) }) : t('teams.goal.neverObserved')}
          </span>
          {archived || m.status === 'revoked' ? null : (
            <span className="tm-actions">
              {m.status !== 'active' ? (
                <button type="button" className="sk-btn" disabled={busy} onClick={() => void run(() => setMandateStatus(team.id, 'active'))}>
                  {t('teams.goal.start')}
                </button>
              ) : (
                <button type="button" className="secondary" disabled={busy} onClick={() => void run(() => setMandateStatus(team.id, 'paused'))}>
                  {t('teams.goal.pause')}
                </button>
              )}
              {m.status !== 'off' ? (
                <button type="button" className="secondary" disabled={busy} onClick={() => void run(() => setMandateStatus(team.id, 'off'))}>
                  {t('teams.goal.stop')}
                </button>
              ) : null}
              <button
                type="button"
                className="secondary tm-danger"
                disabled={busy}
                onClick={revoke}
              >
                {t('teams.goal.revoke')}
              </button>
            </span>
          )}
        </div>
      ) : (
        <p className="muted">{t('teams.goal.none')}</p>
      )}
      {error ? <p className="error">{error}</p> : null}
      {fields}

      <h3>{t('teams.goal.opportunitiesTitle')}</h3>
      {opportunities}

      <h3>{t('teams.goal.observationsTitle')}</h3>
      {observations}
    </div>
  );
}

// -- dialogs -------------------------------------------------------------------------------------

interface DialogProps {
  title: string;
  onClose: () => void;
  first: RefObject<HTMLElement | null>;
  children: ReactNode;
  foot?: ReactNode;
  /** Text not saved yet: on a phone the sheet asks before it closes. */
  unsaved?: boolean;
}

/** A sheet from the bottom edge on a phone, a dialog elsewhere. */
function Dialog(props: DialogProps) {
  const phone = usePhone();
  if (!phone) return <BoxDialog {...props} />;
  return (
    <Sheet title={props.title} tall className="fold tm-form" unsaved={props.unsaved} onClose={props.onClose}>
      {props.children}
      {props.foot ? <div className="ph-row ph-foot">{props.foot}</div> : null}
    </Sheet>
  );
}

function BoxDialog({ title, onClose, first, children, foot }: DialogProps) {
  const { t } = useTranslation();
  const titleId = useId();
  const box = useRef<HTMLDivElement>(null);
  useDialogKeys(box, first, onClose);
  return createPortal(
    <div className="key-scrim" onPointerDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="key-dialog sk-dialog" role="dialog" aria-modal="true" aria-labelledby={titleId} ref={box} tabIndex={-1}>
        <div className="key-dialog-head">
          <h2 id={titleId}>{title}</h2>
          <button type="button" className="ibtn" onClick={onClose} aria-label={t('teams.form.close')}>
            <X aria-hidden="true" />
          </button>
        </div>
        <div className="key-dialog-body sk-dialog-body">{children}</div>
        {foot ? <div className="sk-dialog-foot">{foot}</div> : null}
      </div>
    </div>,
    document.body,
  );
}

function useAgents(): { agents: AgentSummary[]; error: string | null } {
  const [agents, setAgents] = useState<AgentSummary[]>([]);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    listAgents()
      .then((list) => setAgents(list.agents))
      .catch((err: unknown) => setError(message(err)));
  }, []);
  return { agents, error };
}

function CreateDialog({
  count,
  overloadAt,
  onClose,
  onCreated,
}: {
  count: number;
  overloadAt: number;
  onClose: () => void;
  onCreated: (team: Team) => void;
}) {
  const { t } = useTranslation();
  const first = useRef<HTMLInputElement>(null);
  const { agents, error: agentsError } = useAgents();
  const [name, setName] = useKept('team.new.name', '');
  const [purpose, setPurpose] = useKept('team.new.purpose', '');
  const [members, setMembers] = useKept<string[]>('team.new.members', []);
  const [leader, setLeader] = useKept('team.new.leader', '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>('team.new.name.error', null);
  const lead = members.includes(leader) ? leader : members[0] ?? '';

  async function save() {
    setBusy(true);
    setError(null);
    try {
      onCreated(await createTeam({ name: name.trim(), purpose: purpose.trim(), members, leader: lead }));
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      title={t('teams.add')}
      onClose={onClose}
      first={first}
      unsaved={name.trim() !== '' || purpose.trim() !== '' || members.length > 0}
      foot={
        <>
          <button type="button" className="secondary" onClick={onClose}>
            {t('teams.form.cancel')}
          </button>
          <button type="button" disabled={busy || !name.trim() || members.length === 0} onClick={() => void save()}>
            {t('teams.form.create')}
          </button>
        </>
      }
    >
      <div className="sk-form">
        {count + 1 >= overloadAt ? (
          <p className="rc-warn tm-warn" role="alert">
            {t('teams.form.overload', { count, at: overloadAt })}
          </p>
        ) : null}
        <label>
          {t('teams.form.name')}
          <input ref={first} value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
        </label>
        <label>
          {t('teams.form.purpose')}
          <textarea value={purpose} rows={2} maxLength={2000} onChange={(e) => setPurpose(e.target.value)} />
        </label>
        <fieldset className="tm-pick">
          <legend>{t('teams.form.members')}</legend>
          {agentsError ? <p className="error">{agentsError}</p> : null}
          {agents.length === 0 && !agentsError ? <p className="muted">{t('teams.form.noAgents')}</p> : null}
          {agents.map((a) => (
            <label key={a.slug} className="tm-check">
              <input
                type="checkbox"
                checked={members.includes(a.slug)}
                disabled={!members.includes(a.slug) && members.length >= 12}
                onChange={(e) =>
                  setMembers((old) => (e.target.checked ? [...old, a.slug] : old.filter((s) => s !== a.slug)))
                }
              />
              <span>
                {a.name}
                {a.role ? <span className="muted"> · {a.role}</span> : null}
              </span>
            </label>
          ))}
        </fieldset>
        {members.length ? (
          <label>
            {t('teams.form.leader')}
            <select value={lead} onChange={(e) => setLeader(e.target.value)}>
              {members.map((slug) => (
                <option key={slug} value={slug}>
                  {agents.find((a) => a.slug === slug)?.name ?? slug}
                </option>
              ))}
            </select>
          </label>
        ) : null}
        {error ? <p className="error">{error}</p> : null}
      </div>
    </Dialog>
  );
}

function SettingsDialog({
  team,
  decisions,
  capRanges,
  onClose,
  onSaved,
  onDecisions,
  onGone,
}: {
  team: Team;
  decisions: Decision[];
  capRanges?: TeamList['cap_ranges'];
  onClose: () => void;
  onSaved: (team: Team) => void;
  onDecisions: () => void;
  onGone: () => void;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const first = useRef<HTMLInputElement>(null);
  const { agents } = useAgents();
  const kept = `team.${team.id}.set`;
  useForget(`${kept}.fold.`);
  const [name, setName] = useKept(`${kept}.name`, team.name);
  const [purpose, setPurpose] = useKept(`${kept}.purpose`, team.purpose);
  const [leader, setLeader] = useKept(`${kept}.leader`, team.leader);
  const [approval, setApproval] = useKept<ApprovalMode>(`${kept}.approval`, team.approval);
  const [level, setLevel] = useKept<1 | 2 | 3>(`${kept}.level`, team.level);
  const [caps, setCaps] = useKept<Record<CapName, number | null>>(`${kept}.caps`, { ...team.caps });
  const [adding, setAdding] = useState('');
  const [decision, setDecision] = useKept(`${kept}.decision`, '');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useKeptNote<string | null>(`${kept}.error`, null);
  const unsaved =
    name.trim() !== team.name.trim() ||
    purpose.trim() !== team.purpose.trim() ||
    leader !== team.leader ||
    approval !== team.approval ||
    level !== team.level ||
    JSON.stringify(caps) !== JSON.stringify(team.caps) ||
    decision.trim() !== '';
  const archived = team.status === 'archived';
  const outside = agents.filter((a) => !team.members.some((m) => m.slug === a.slug));

  async function run(work: () => Promise<unknown>, done?: string) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await work();
      if (done) setNotice(done);
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }

  async function save() {
    const autoChange = approval === 'auto' && team.approval !== 'auto';
    const level3Change = level === 3 && team.level !== 3;
    let agreed = false;
    if (autoChange) agreed = await confirm({ body: t('teams.set.autoConfirm'), tone: 'danger' });
    if (!agreed && level3Change) agreed = await confirm({ body: t('teams.set.level3Confirm'), tone: 'danger' });
    if (autoChange && !agreed) return;
    if (level3Change && !agreed) return;
    await run(async () => {
      const next = await updateTeam(team.id, {
        rev: team.rev,
        name: name.trim(),
        purpose,
        leader,
        approval,
        level,
        caps,
        confirm: agreed,
      });
      onSaved(next);
    }, t('teams.set.saved'));
  }

  function archive() {
    const go = () => void run(async () => onSaved(await archiveTeam(team.id, !archived)));
    if (archived) go();
    else void confirm({ body: t('teams.set.archiveConfirm'), confirmLabel: t('teams.set.archive') }).then((ok) => {
      if (ok) go();
    });
  }

  function remove() {
    void confirm({ body: t('teams.set.deleteConfirm', { name: team.name }), confirmLabel: t('teams.set.delete'), tone: 'danger' }).then((ok) => {
      if (!ok) return;
      void run(async () => {
        await deleteTeam(team.id);
        onClose();
        onGone();
      });
    });
  }

  const limits = (
    <>
      <p className="muted">{t('teams.set.limitsHint')}</p>
      {CAPS.map((cap) => {
        const [lo, hi] = capRanges?.[cap] ?? [1, 1000];
        const value = caps[cap];
        return (
          <div key={cap} className="tm-cap">
            <label htmlFor={`cap-${cap}`}>{t(`teams.set.cap.${cap}`)}</label>
            {!NUMBER_ONLY.includes(cap) ? (
              <label className="tm-check">
                <input
                  type="checkbox"
                  checked={value === null}
                  disabled={archived}
                  onChange={(e) => setCaps((old) => ({ ...old, [cap]: e.target.checked ? null : Math.max(lo, 12) }))}
                />
                {t('teams.set.unlimited')}
              </label>
            ) : null}
            <input
              id={`cap-${cap}`}
              type="number"
              min={lo}
              max={hi}
              value={value ?? ''}
              disabled={archived || value === null}
              onChange={(e) => {
                const n = Number(e.target.value);
                setCaps((old) => ({ ...old, [cap]: Number.isFinite(n) && e.target.value !== '' ? n : lo }));
              }}
            />
          </div>
        );
      })}
      <div className="tm-cap">
        <label htmlFor="cap-judge_off_batch">{t('teams.set.cap.judge_off_batch')}</label>
        <span />
        <select
          id="cap-judge_off_batch"
          value={String(caps.judge_off_batch ?? 1)}
          disabled={archived}
          onChange={(e) => setCaps((old) => ({ ...old, judge_off_batch: Number(e.target.value) }))}
        >
          {[1, 0].map((v) => (
            <option key={v} value={v}>
              {t(`teams.set.offBatch.${v}`)}
            </option>
          ))}
        </select>
      </div>
      <p className="muted">{t('teams.set.autoJobsHint')}</p>
      <p className="muted">{t('teams.set.judgeHint')}</p>
    </>
  );
  const memberFields = (
    <>
      <ul className="tm-member-list">
        {team.members.map((m) => (
          <li key={m.slug}>
            <span>
              {m.name}
              {m.leader ? <span className="muted"> ({t('teams.leader')})</span> : null}
              {m.missing ? <span className="error"> ({t('teams.missing')})</span> : null}
            </span>
            {archived || team.members.length <= 1 ? null : (
              <button
                type="button"
                className="ibtn"
                aria-label={t('teams.set.removeMember')}
                title={t('teams.set.removeMember')}
                onClick={() => {
                  void confirm({ body: t('teams.set.removeConfirm', { name: m.name }), confirmLabel: t('teams.set.removeMember'), tone: 'danger' }).then((ok) => {
                    if (ok) void run(async () => onSaved(await removeMember(team.id, m.slug)));
                  });
                }}
              >
                <Trash2 aria-hidden="true" />
              </button>
            )}
          </li>
        ))}
      </ul>
      {archived || outside.length === 0 ? null : (
        <div className="tm-inline">
          <select value={adding} onChange={(e) => setAdding(e.target.value)} aria-label={t('teams.set.addMember')}>
            <option value="">{t('teams.set.addMember')}</option>
            {outside.map((a) => (
              <option key={a.slug} value={a.slug}>
                {a.name}
              </option>
            ))}
          </select>
          <button
            type="button"
            className="secondary"
            disabled={!adding || busy}
            onClick={() =>
              void run(async () => {
                onSaved(await addMember(team.id, adding));
                setAdding('');
              })
            }
          >
            <Plus aria-hidden="true" /> {t('teams.set.addMember')}
          </button>
        </div>
      )}
    </>
  );
  const decisionFields = (
    <>
      <p className="muted">{t('teams.set.decisionsHint')}</p>
      <ul className="tm-member-list">
        {decisions.map((d) => (
          <li key={d.id}>
            <span>{d.text}</span>
            {archived ? null : (
              <button
                type="button"
                className="ibtn"
                aria-label={t('teams.set.unpin')}
                title={t('teams.set.unpin')}
                onClick={() => void run(async () => {
                  await unpinDecision(team.id, d.id);
                  onDecisions();
                })}
              >
                <X aria-hidden="true" />
              </button>
            )}
          </li>
        ))}
      </ul>
      {archived ? null : (
        <div className="tm-inline">
          <input
            value={decision}
            maxLength={500}
            placeholder={t('teams.set.decisionPlaceholder')}
            aria-label={t('teams.set.decisionAdd')}
            onChange={(e) => setDecision(e.target.value)}
          />
          <button
            type="button"
            className="secondary"
            disabled={!decision.trim() || busy}
            onClick={() =>
              void run(async () => {
                await pinDecision(team.id, { text: decision.trim() });
                setDecision('');
                onDecisions();
              })
            }
          >
            <Pin aria-hidden="true" /> {t('teams.set.decisionAdd')}
          </button>
        </div>
      )}
    </>
  );

  if (phone) {
    return (
      <Sheet title={t('teams.settings')} tall className="fold tm-form tm-set" unsaved={unsaved} onClose={onClose}>
        <div className="sk-form">
          {error ? <p className="error" role="alert">{error}</p> : null}
          <label>
            {t('teams.form.name')}
            <input value={name} maxLength={120} disabled={archived} onChange={(e) => setName(e.target.value)} />
          </label>
          <label>
            {t('teams.form.purpose')}
            <textarea value={purpose} rows={2} maxLength={2000} disabled={archived} onChange={(e) => setPurpose(e.target.value)} />
          </label>
        </div>
        <ul className="ph-list">
          <PhoneSelect
            title={t('teams.form.leader')}
            value={leader}
            disabled={archived}
            onChange={setLeader}
            options={team.members.map((m) => ({ value: m.slug, label: m.name }))}
          />
          <PhoneSelect
            title={t('teams.phone.approval')}
            value={approval}
            disabled={archived}
            onChange={setApproval}
            options={MODES.map((mode) => ({ value: mode, label: t(`teams.set.approval.${mode}`), sub: t(`teams.set.approvalHint.${mode}`) }))}
          />
          <PhoneSelect
            title={t('teams.phone.level')}
            value={String(level)}
            disabled={archived}
            onChange={(value) => setLevel(Number(value) as 1 | 2 | 3)}
            options={LEVELS.map((n) => ({ value: String(n), label: t(`teams.set.level.${n}`), sub: t(`teams.set.levelHint.${n}`) }))}
          />
          <PhoneFold name={`${kept}.fold.limits`} title={t('teams.set.limitsTitle')} tall>
            <div className="sheet-text ph-one tm-one tm-limits">{limits}</div>
          </PhoneFold>
          <PhoneFold name={`${kept}.fold.quality`} title={t('teams.quality.title')} tall>
            <div className="sheet-text ph-one tm-one">
              <QualitySection team={team} />
            </div>
          </PhoneFold>
          <PhoneFold name={`${kept}.fold.members`} title={t('teams.set.membersTitle')} value={team.members.length}>
            <div className="sheet-text ph-one tm-one">{memberFields}</div>
          </PhoneFold>
          <PhoneFold name={`${kept}.fold.decisions`} title={t('teams.set.decisionsTitle')} value={decisions.length}>
            <div className="sheet-text ph-one tm-one">{decisionFields}</div>
          </PhoneFold>
        </ul>
        <ul className="ph-list tm-end">
          <PhoneItem icon={Archive} title={archived ? t('teams.set.restore') : t('teams.set.archive')} onOpen={archive} />
          <PhoneItem icon={Trash2} className="danger" title={t('teams.set.delete')} onOpen={remove} />
        </ul>
        {archived ? null : (
          <div className="ph-row ph-foot">
            {notice ? (
              <span className="muted tm-notice" role="status">
                {notice}
              </span>
            ) : null}
            <button type="button" className="grow" disabled={busy || !name.trim()} onClick={() => void save()}>
              {t('teams.set.save')}
            </button>
          </div>
        )}
      </Sheet>
    );
  }

  return (
    <Dialog
      title={`${t('teams.settings')}: ${team.name}`}
      onClose={onClose}
      first={first}
      foot={
        <>
          {notice ? <span className="muted tm-notice">{notice}</span> : null}
          <button type="button" className="secondary" onClick={onClose}>
            {t('teams.form.close')}
          </button>
          {archived ? null : (
            <button type="button" disabled={busy || !name.trim()} onClick={() => void save()}>
              {t('teams.set.save')}
            </button>
          )}
        </>
      }
    >
      <div className="sk-form tm-settings">
        {error ? <p className="error" role="alert">{error}</p> : null}
        <h3>{t('teams.set.general')}</h3>
        <label>
          {t('teams.form.name')}
          <input ref={first} value={name} maxLength={120} disabled={archived} onChange={(e) => setName(e.target.value)} />
        </label>
        <label>
          {t('teams.form.purpose')}
          <textarea value={purpose} rows={2} maxLength={2000} disabled={archived} onChange={(e) => setPurpose(e.target.value)} />
        </label>
        <label>
          {t('teams.form.leader')}
          <select value={leader} disabled={archived} onChange={(e) => setLeader(e.target.value)}>
            {team.members.map((m) => (
              <option key={m.slug} value={m.slug}>
                {m.name}
              </option>
            ))}
          </select>
        </label>

        <fieldset className="tm-radio">
          <legend>{t('teams.set.approvalTitle')}</legend>
          {MODES.map((mode) => (
            <label key={mode} className="tm-check">
              <input
                type="radio"
                name={`approval-${team.id}`}
                checked={approval === mode}
                disabled={archived}
                onChange={() => setApproval(mode)}
              />
              <span>
                <strong>{t(`teams.set.approval.${mode}`)}</strong>
                <span className="muted"> {t(`teams.set.approvalHint.${mode}`)}</span>
              </span>
            </label>
          ))}
        </fieldset>

        <fieldset className="tm-radio">
          <legend>{t('teams.set.levelTitle')}</legend>
          {LEVELS.map((n) => (
            <label key={n} className="tm-check">
              <input
                type="radio"
                name={`level-${team.id}`}
                checked={level === n}
                disabled={archived}
                onChange={() => setLevel(n)}
              />
              <span>
                <strong>{t(`teams.set.level.${n}`)}</strong>
                <span className="muted"> {t(`teams.set.levelHint.${n}`)}</span>
              </span>
            </label>
          ))}
        </fieldset>

        <fieldset className="tm-caps">
          <legend>{t('teams.set.limitsTitle')}</legend>
          {limits}
        </fieldset>

        <QualitySection team={team} />

        <h3>{t('teams.set.membersTitle')}</h3>
        {memberFields}

        <h3>{t('teams.set.decisionsTitle')}</h3>
        {decisionFields}

        <div className="tm-actions tm-danger-zone">
          <button
            type="button"
            className="secondary"
            onClick={archive}
          >
            {archived ? t('teams.set.restore') : t('teams.set.archive')}
          </button>
          <button
            type="button"
            className="secondary tm-danger"
            onClick={remove}
          >
            <Trash2 aria-hidden="true" /> {t('teams.set.delete')}
          </button>
        </div>
      </div>
    </Dialog>
  );
}
