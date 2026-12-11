// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The "/" menu of the chat box (v0.0.3 A8, as in ma_nguon-mau): typing "/" at the start of the
// box or after a space opens a list above the box: session commands, system commands, the
// Cộng sự (assistants and workflows) and the skills of the open Brain. Session and system
// commands are offered, and run, only at the very start of the box, so a half-written sentence
// never resets the chat by mistake; a skill can be called in the middle of a sentence.
import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { listAgents, listWorkflows } from '../features/partners/api';
import { listSkills } from '../features/skills/api';

export const SESSION_COMMANDS = ['new', 'reset', 'stop'] as const;
export const SYSTEM_COMMANDS = [
  'help',
  'status',
  'model',
  'brain',
  'retry',
  'usage',
  'tasks',
  'compact',
  'memory',
  'export',
  'plan',
  'goal',
] as const;
/** Commands that need words after them: picking one from the menu only types "/plan ". */
export const ARG_COMMANDS: readonly string[] = ['plan', 'goal'];
export type CommandName = (typeof SESSION_COMMANDS)[number] | (typeof SYSTEM_COMMANDS)[number];

const COMMANDS: readonly string[] = [...SESSION_COMMANDS, ...SYSTEM_COMMANDS];

export type SlashKind = 'session' | 'system' | 'agent' | 'workflow' | 'skill';

export interface SlashItem {
  kind: SlashKind;
  slug: string;
  name: string;
  description: string;
}

export interface SlashToken {
  /** Where the "/" is and where the word after it ends (the caret). */
  start: number;
  end: number;
  query: string;
  /** The "/" is the first thing in the box. */
  atStart: boolean;
}

/** The "/word" being typed just before the caret, or null. The "/" must open the box or follow
 * a space, so "https://a.vn/notes" and "3/4" never open the menu. */
export function slashToken(text: string, caret: number): SlashToken | null {
  const before = text.slice(0, caret);
  const match = /(^|\s)\/([\p{L}\p{N}-]*)$/u.exec(before);
  if (!match) return null;
  const start = match.index + (match[1] ?? '').length;
  return { start, end: caret, query: match[2] ?? '', atStart: before.slice(0, start).trim() === '' };
}

/** A session or system command at the very start of the box: its name and the rest. A
 * command wins over a skill of the same name there, as in ma_nguon-mau. */
export function leadingCommand(text: string): { name: CommandName; rest: string } | null {
  const match = /^\s*\/([a-z]+)(?:\s+([\s\S]*))?$/.exec(text);
  const name = match?.[1];
  if (!match || !name || !COMMANDS.includes(name)) return null;
  return { name: name as CommandName, rest: (match[2] ?? '').trim() };
}

const fold = (value: string) =>
  value
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .replace(/đ/g, 'd')
    .replace(/Đ/g, 'D')
    .toLowerCase();

/** Items for the word typed: slug matches first, then name or description; commands only at
 * the start of the box. */
export function filterSlash(items: SlashItem[], token: SlashToken): SlashItem[] {
  const q = fold(token.query);
  const allowed = items.filter((item) => token.atStart || (item.kind !== 'session' && item.kind !== 'system'));
  if (!q) return allowed;
  const bySlug = allowed.filter((item) => fold(item.slug).startsWith(q));
  const rest = allowed.filter(
    (item) => !bySlug.includes(item) && (fold(item.name).includes(q) || fold(item.slug).includes(q)),
  );
  return [...bySlug, ...rest];
}

/** The assistants, workflows and skills of the open Brain, read the first time "/" is typed. */
export function useSlashItems(wanted: boolean, includePartners: boolean): SlashItem[] {
  const { t } = useTranslation();
  const [loaded, setLoaded] = useState<SlashItem[] | null>(null);
  const asked = useRef(false);

  useEffect(() => {
    if (!wanted || asked.current) return;
    asked.current = true;
    void Promise.all([
      listSkills().catch(() => []),
      includePartners ? listAgents().catch(() => null) : Promise.resolve(null),
      includePartners ? listWorkflows().catch(() => []) : Promise.resolve([]),
    ]).then(([skills, agents, workflows]) => {
      setLoaded([
        ...(agents?.agents ?? []).map((a) => ({ kind: 'agent' as const, slug: a.slug, name: a.name, description: a.role })),
        ...workflows
          .filter((w) => w.active)
          .map((w) => ({ kind: 'workflow' as const, slug: w.slug, name: w.name, description: w.description })),
        ...skills
          .filter((s) => s.enabled)
          .map((s) => ({ kind: 'skill' as const, slug: s.slug, name: s.name, description: s.description })),
      ]);
    });
  }, [wanted, includePartners]);

  const commands: SlashItem[] = [
    ...SESSION_COMMANDS.map((slug) => ({ kind: 'session' as const, slug, name: t(`chat.slash.cmd.${slug}`), description: '' })),
    ...SYSTEM_COMMANDS.map((slug) => ({
      kind: 'system' as const,
      slug,
      name: t(`chat.slash.cmd.${slug}`),
      description: '',
    })),
  ];
  return [...commands, ...(loaded ?? [])];
}

interface Props {
  items: SlashItem[];
  index: number;
  /** Group titles only while nothing is typed after "/"; then the group shows at the end. */
  grouped: boolean;
  onHover: (index: number) => void;
  onPick: (item: SlashItem) => void;
}

const GROUP: Record<SlashKind, string> = {
  session: 'commands',
  system: 'commands',
  agent: 'agents',
  workflow: 'workflows',
  skill: 'skills',
};

export function SlashMenu({ items, index, grouped, onHover, onPick }: Props) {
  const { t } = useTranslation();
  const list = useRef<HTMLUListElement | null>(null);

  useEffect(() => {
    list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView?.({ block: 'nearest' });
  }, [index]);

  const pick = useCallback((item: SlashItem) => onPick(item), [onPick]);

  return (
    <ul id="chat-slash-menu" className="cx-slash" role="listbox" aria-label={t('chat.slash.title')} ref={list}>
      {items.map((item, i) => {
        const group = GROUP[item.kind];
        const prev = items[i - 1];
        const head = grouped && (!prev || GROUP[prev.kind] !== group);
        return (
          <li key={`${item.kind}:${item.slug}`} role="presentation">
            {head && <p className="cx-slash-group">{t(`chat.slash.group.${group}`)}</p>}
            <button
              type="button"
              role="option"
              aria-selected={i === index ? 'true' : 'false'}
              className="cx-slash-item"
              onMouseEnter={() => onHover(i)}
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => pick(item)}
            >
              <code>/{item.slug}</code>
              <span className="cx-slash-name">{item.name}</span>
              {item.description && <span className="cx-slash-desc">{item.description}</span>}
              {!grouped && <small className="cx-slash-kind">{t(`chat.slash.group.${group}`)}</small>}
            </button>
          </li>
        );
      })}
    </ul>
  );
}
