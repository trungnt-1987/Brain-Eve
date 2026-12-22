// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Right column of the chat screen (mockup v4): the Second Brain notes Eve is using, the tool
// permission for the next message and the tools used in this chat (only while tool calls in chat
// are on), facts about the chat and what Eve learned from it (round 11, H7).
import { BookOpen, Brain, FileText, Settings2, Sparkles, Wrench } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import type { ContextNote, Conversation, ProviderInfo } from '../api';
import { ChatMemories } from '../features/learning/ChatMemories';
import type { ToolUse } from './groups';
import { useGuideSource } from './useGuideSource';
import type { ToolMode } from './socket';
import { formatDateTime } from '../ui/datetime';

const TOOL_MODES: ToolMode[] = ['off', 'readonly', 'safe', 'full'];

interface Props {
  chat: Conversation | null;
  context: ContextNote[];
  /** Guide files used by the answer (v0.1.0). */
  guides?: { file: string; title: string; headings: string[] }[];
  tools: ToolUse[];
  toolMode: ToolMode;
  onToolMode: (mode: ToolMode) => void;
  /** False when the server switched tool calls in chat off (EVE_CHAT_TOOLS_ENABLED). */
  toolsEnabled: boolean;
  provider: ProviderInfo | undefined;
  messageCount: number;
  busy: boolean;
  locale: string;
}

export function ContextPanel({
  chat,
  context,
  guides = [],
  tools,
  toolMode,
  onToolMode,
  toolsEnabled,
  provider,
  messageCount,
  busy,
}: Props) {
  const { t } = useTranslation();
  const [guideOn, setGuideOn] = useGuideSource();
  const attached = context.filter((c) => c.kind === 'note');
  const memories = context.filter((c) => c.kind === 'memory');
  const skills = context.filter((c) => c.kind === 'skill');

  const noteList = (items: ContextNote[]) => (
    <ul className="cx-notes">
      {items.map((item) => (
        <li key={item.path}>
          <Link to={`/brain?note=${encodeURIComponent(item.path)}`}>{item.title || item.path}</Link>
          {item.learned && <span className="pill">{t('chat.side.learned')}</span>}
        </li>
      ))}
    </ul>
  );

  return (
    <aside className="cx-side" aria-label={t('chat.side.title')}>
      {attached.length > 0 && (
        <section aria-labelledby="cx-side-note">
          <h3 id="cx-side-note">
            <FileText aria-hidden="true" />
            {t('chat.side.note')}
          </h3>
          {noteList(attached)}
        </section>
      )}

      <section aria-labelledby="cx-side-memory">
        <h3 id="cx-side-memory">
          <Brain aria-hidden="true" />
          {t('chat.side.memory')}
        </h3>
        {memories.length > 0 ? noteList(memories) : <p className="muted">{t('chat.side.noMemory')}</p>}
      </section>

      {guides.length > 0 && (
        <section aria-labelledby="cx-side-guide">
          <h3 id="cx-side-guide">
            <BookOpen aria-hidden="true" />
            {t('chat.side.guide')}
          </h3>
          <label className="cx-switch-line">
            <input type="checkbox" checked={guideOn} onChange={(e) => setGuideOn(e.target.checked)} />
            <span>{t('chat.side.guideShow')}</span>
          </label>
          <ul className="cx-notes">
            {guides.map((g) => (
              <li key={g.file} title={g.headings.join(' · ')}>
                {g.title}
              </li>
            ))}
          </ul>
        </section>
      )}

      {skills.length > 0 && (
        <section aria-labelledby="cx-side-skills">
          <h3 id="cx-side-skills">
            <Sparkles aria-hidden="true" />
            {t('chat.side.skills')}
          </h3>
          {noteList(skills)}
        </section>
      )}

      {/* Hidden while the server keeps tool calls in chat off (review C6, 26/11). */}
      {toolsEnabled && (
        <section aria-labelledby="cx-side-tools">
          <h3 id="cx-side-tools">
            <Wrench aria-hidden="true" />
            {t('chat.side.tools')}
          </h3>
          <label className="cx-field" htmlFor="cx-tool-mode">
            {t('chat.toolMode')}
          </label>
          <select
            id="cx-tool-mode"
            value={toolMode}
            onChange={(e) => onToolMode(e.target.value as ToolMode)}
            disabled={busy}
          >
            {TOOL_MODES.map((mode) => (
              <option key={mode} value={mode}>
                {t(`chat.toolModes.${mode}`)}
              </option>
            ))}
          </select>
          <p className="muted">{t(`chat.side.modeHelp.${toolMode}`)}</p>
          {tools.length > 0 ? (
            <>
              <p className="cx-field">{t('chat.side.usedHere')}</p>
              <ul className="cx-tool-uses">
                {tools.map((tool) => (
                  <li key={tool.name}>
                    {tool.name === 'eve_help' ? <span>{t('chat.side.helpTool')}</span> : <code>{tool.name}</code>}
                    <span className="muted">
                      {t('chat.side.times', { count: tool.count })}
                      {tool.failed > 0 && ` · ${t('chat.side.failed', { count: tool.failed })}`}
                    </span>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <p className="muted">{t('chat.side.noTools')}</p>
          )}
          <Link to="/settings/tools" className="cx-side-link">
            <Settings2 aria-hidden="true" />
            {t('tools.manage')}
          </Link>
        </section>
      )}

      {chat && (
        <section aria-labelledby="cx-side-chat">
          <h3 id="cx-side-chat">
            <BookOpen aria-hidden="true" />
            {t('chat.side.about')}
          </h3>
          <dl className="cx-facts">
            <div>
              <dt>{t('chat.provider')}</dt>
              <dd>
                {chat.provider === null
                  ? `${t('chat.model.followOrder')}${provider?.configured ? ` (MAIN: ${provider.label})` : ''}`
                  : provider
                    ? `${provider.label} · ${chat.model ?? provider.default_model}`
                    : chat.provider}
              </dd>
            </div>
            <div>
              <dt>{t('chat.side.messages')}</dt>
              <dd>{messageCount}</dd>
            </div>
            <div>
              <dt>{t('chat.side.started')}</dt>
              <dd>
                {formatDateTime(chat.created_at)}
              </dd>
            </div>
          </dl>
          {chat.has_summary && <p className="muted">{t('chat.side.summarized')}</p>}
        </section>
      )}

      {chat && <ChatMemories key={chat.id} chat={chat} busy={busy} />}
    </aside>
  );
}
