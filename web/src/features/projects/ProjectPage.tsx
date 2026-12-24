// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// One project: chats in the middle, instructions, documents, memory, tasks and settings on
// the right (round 4 layout, like Projects in Claude). Round 10 (B4): the project's tasks and
// reminders are one "Nhiệm vụ" tab, the same page as Nhiệm vụ in the sidebar.
import {
  Archive,
  ArchiveRestore,
  ArrowLeft,
  AudioLines,
  Bookmark,
  FileText,
  type LucideIcon,
  Pin,
  PinOff,
  ScrollText,
  Settings,
  SquareKanban,
} from 'lucide-react';
import { useCallback, useEffect, useReducer, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router';

import { ProjectMeetings } from '../meetings/ProjectMeetings';
import { TasksPage } from '../tasks/TasksPage';
import { getProject, patchProject, type Project, type ProjectsMeta, projectsMeta } from './api';
import { ProjectTile, projectError } from './common';
import { DocumentsPanel, InstructionsPanel, MemoryPanel } from './panels';
import { ProjectChat } from './ProjectChat';
import { SettingsPanel } from './SettingsPanel';
import { PhoneHead } from '../../shell/phone/PhoneBar';
import { Said } from '../../ui/Sheet';
import { PhoneTabs, PhoneWarn } from '../../ui/phoneKit';
import { useKept } from '../../ui/useKept';
import { usePhone } from '../../ui/usePhone';
import './i18n';
import './projects.css';

const TABS = ['instructions', 'documents', 'memory', 'tasks', 'meetings', 'settings'] as const;
type Tab = (typeof TABS)[number];
// Same icons as the sidebar where the screen exists there (Nhiệm vụ, Cài đặt).
const TAB_ICONS: Record<Tab, LucideIcon> = {
  instructions: ScrollText,
  documents: FileText,
  memory: Bookmark,
  tasks: SquareKanban,
  meetings: AudioLines,
  settings: Settings,
};

export function ProjectPage() {
  const { t } = useTranslation();
  const { projectId = '' } = useParams();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [project, setProject] = useState<Project | null>(null);
  const [meta, setMeta] = useState<ProjectsMeta | null>(null);
  const [missing, setMissing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [memoryTick, setMemoryTick] = useState(0);
  const phone = usePhone();
  const [instructions, setInstructions] = useKept<string | null>(`project.${projectId}.instructions`, null);

  const tabParam = params.get('tab') === 'reminders' ? 'tasks' : params.get('tab');
  const tab: Tab = (TABS as readonly string[]).includes(tabParam ?? '') ? (tabParam as Tab) : 'instructions';
  const chatParam = params.get('c');
  const activeChat = chatParam && /^[0-9a-f]{32}$/.test(chatParam) ? chatParam : null;

  const [version, load] = useReducer((n: number) => n + 1, 0);

  useEffect(() => {
    let active = true;
    getProject(projectId)
      .then((found) => {
        if (!active) return;
        setProject(found);
        setMissing(false);
      })
      .catch(() => {
        if (active) setMissing(true);
      });
    return () => {
      active = false;
    };
  }, [projectId, version]);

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

  const setParam = useCallback(
    (key: string, value: string | null) => {
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (value) next.set(key, value);
          else next.delete(key);
          return next;
        },
        { replace: key === 'tab' },
      );
    },
    [setParams],
  );

  const openChat = useCallback((id: string | null) => setParam('c', id), [setParam]);

  const onChatChanged = useCallback(() => {
    load();
    setMemoryTick((n) => n + 1);
  }, [load]);

  async function toggle(patch: { pinned?: boolean; archived?: boolean }) {
    if (!project) return;
    setError(null);
    try {
      setProject(await patchProject(project.id, patch));
      setError(null);
    } catch (err) {
      setError(projectError(err, t));
    }
  }

  if (missing && phone) {
    return (
      <section className="page">
        <PhoneHead title={t('nav.projects')} back={{ label: t('projects.page.back'), onClick: () => void navigate('/projects') }} noHelp />
        <p className="ph-empty">{t('projects.page.notFound')}</p>
      </section>
    );
  }
  if (missing) {
    return (
      <section className="page">
        <p className="muted">{t('projects.page.notFound')}</p>
        <p>
          <Link to="/projects">{t('projects.page.back')}</Link>
        </p>
      </section>
    );
  }
  if (!project || project.id !== projectId) return <p className="muted">…</p>;

  if (phone) {
    // Chats first; the other parts come from the address, so the phone's Back leaves them again.
    const part: Tab | 'chats' = tabParam && (TABS as readonly string[]).includes(tabParam) ? (tabParam as Tab) : 'chats';
    if (part === 'chats' && activeChat) {
      return (
        <section className="page proj-ph-page">
          {/* The same key as in the list below: a first question opens its chat while the answer comes. */}
          <ProjectChat key="chat" project={project} activeId={activeChat} onOpen={openChat} onChanged={onChatChanged} phone />
        </section>
      );
    }
    if (part === 'settings') {
      return (
        <section className="page proj-ph-page">
          <PhoneHead
            title={t('projects.tabs.settings')}
            sub={project.name}
            back={{ label: t('projects.page.back'), onClick: () => setParam('tab', null) }}
            bell={false}
            partOnly
          />
          <SettingsPanel
            key={project.id}
            project={project}
            meta={meta}
            onSaved={setProject}
            onTrashed={() => void navigate('/projects', { replace: true })}
          />
        </section>
      );
    }
    return (
      <section className={`page proj-ph-page${part === 'chats' ? ' chats' : ''}`}>
        <PhoneHead
          title={project.name}
          sub={project.description || t('projects.phone.one')}
          back={{ label: t('projects.page.back'), onClick: () => void navigate('/projects') }}
          bell={false}
          partOnly
          menu={[
            { icon: Settings, label: t('projects.tabs.settings'), onSelect: () => setParam('tab', 'settings') },
            ...(project.archived
              ? []
              : [
                  {
                    icon: project.pinned ? PinOff : Pin,
                    label: project.pinned ? t('projects.page.unpin') : t('projects.page.pin'),
                    onSelect: () => void toggle({ pinned: !project.pinned }),
                  },
                ]),
            {
              icon: project.archived ? ArchiveRestore : Archive,
              label: project.archived ? t('projects.page.unarchive') : t('projects.page.archive'),
              onSelect: () => void toggle({ archived: !project.archived }),
            },
          ]}
        />
        <PhoneTabs<Tab | 'chats'>
          label={t('projects.page.side')}
          value={part}
          onChange={(id) => setParam('tab', id === 'chats' ? null : id)}
          tabs={(['chats', 'documents', 'instructions', 'memory', 'tasks', 'meetings'] as const).map((id) => ({
            id,
            label: id === 'chats' ? t('projects.phone.chats') : t(`projects.tabs.${id}`),
          }))}
        />
        {project.archived && <PhoneWarn text={t('projects.phone.archived')}>{t('projects.page.archivedNote')}</PhoneWarn>}
        {error && (
          <Said>
            <p className="error" role="alert">
              {error}
            </p>
          </Said>
        )}
        {part === 'chats' && <ProjectChat key="chat" project={project} activeId={null} onOpen={openChat} onChanged={onChatChanged} phone />}
        {part === 'instructions' && <InstructionsPanel project={project} draft={instructions} setDraft={setInstructions} />}
        {part === 'documents' && <DocumentsPanel project={project} meta={meta} onChanged={load} />}
        {part === 'memory' && <MemoryPanel project={project} refresh={memoryTick} />}
        {part === 'tasks' && <TasksPage projectId={project.id} tabKey="sub" compact />}
        {part === 'meetings' && <ProjectMeetings project={project} />}
      </section>
    );
  }

  return (
    <section className="proj-page">
      <header className="proj-head">
        <Link to="/projects" className="secondary proj-back">
          <ArrowLeft aria-hidden="true" />
          {t('projects.page.back')}
        </Link>
        <div className="proj-title">
          <ProjectTile icon={project.icon} color={project.color} size="lg" />
          <div>
            <h2>{project.name}</h2>
            {project.description && <p className="muted">{project.description}</p>}
          </div>
        </div>
        <span className="spacer" />
        {!project.archived && (
          <button type="button" className="secondary" onClick={() => void toggle({ pinned: !project.pinned })}>
            {project.pinned ? <PinOff aria-hidden="true" /> : <Pin aria-hidden="true" />}
            {project.pinned ? t('projects.page.unpin') : t('projects.page.pin')}
          </button>
        )}
        <button type="button" className="secondary" onClick={() => void toggle({ archived: !project.archived })}>
          {project.archived ? <ArchiveRestore aria-hidden="true" /> : <Archive aria-hidden="true" />}
          {project.archived ? t('projects.page.unarchive') : t('projects.page.archive')}
        </button>
      </header>
      {project.archived && <p className="proj-note">{t('projects.page.archivedNote')}</p>}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      <div className="proj-body">
        <ProjectChat project={project} activeId={activeChat} onOpen={openChat} onChanged={onChatChanged} />

        <aside className="proj-side panel" aria-label={t('projects.page.side')}>
          <div className="proj-tabs" role="tablist" aria-label={t('projects.page.side')}>
            {TABS.map((id) => {
              const Icon = TAB_ICONS[id];
              return (
                <button
                  key={id}
                  type="button"
                  role="tab"
                  id={`proj-tab-${id}`}
                  aria-selected={tab === id}
                  aria-controls="proj-tabpanel"
                  className={tab === id ? 'on' : undefined}
                  onClick={() => setParam('tab', id === 'instructions' ? null : id)}
                >
                  <Icon aria-hidden="true" />
                  <span>{t(`projects.tabs.${id}`)}</span>
                </button>
              );
            })}
          </div>
          <div id="proj-tabpanel" className="proj-tabpanel" role="tabpanel" aria-labelledby={`proj-tab-${tab}`}>
            {tab === 'instructions' && <InstructionsPanel project={project} draft={instructions} setDraft={setInstructions} />}
            {tab === 'documents' && <DocumentsPanel project={project} meta={meta} onChanged={load} />}
            {tab === 'memory' && <MemoryPanel project={project} refresh={memoryTick} />}
            {tab === 'tasks' && <TasksPage projectId={project.id} tabKey="sub" compact />}
            {tab === 'meetings' && <ProjectMeetings project={project} />}
            {tab === 'settings' && (
              <SettingsPanel
                key={project.id}
                project={project}
                meta={meta}
                onSaved={setProject}
                onTrashed={() => void navigate('/projects', { replace: true })}
              />
            )}
          </div>
        </aside>
      </div>
    </section>
  );
}
