// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Markdown editor of a Second Brain note (round 9, N2 and N3): a plain text area with a small
// toolbar and shortcuts, and suggestions of note names after "[[". What is on disk is exactly
// what the owner typed; nothing is converted on save.
import {
  Bold,
  Code2,
  Heading2,
  Italic,
  Link2,
  List,
  ListChecks,
  Table2,
} from 'lucide-react';
import { useId, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { fold } from './search';
import './i18n-tasks';

export interface LinkChoice {
  /** What goes between [[ ]]: the file name, or the path when two notes share a name. */
  target: string;
  title: string;
  path: string;
}

interface Props {
  value: string;
  onChange: (value: string) => void;
  /** Ctrl+S: save now instead of waiting for the autosave. */
  onSaveNow: () => void;
  choices: readonly LinkChoice[];
  label: string;
}

/** Insert text at the caret so the browser's undo (Ctrl+Z) still works. */
function insert(area: HTMLTextAreaElement, text: string, selectFrom?: number, selectTo?: number) {
  area.focus();
  const start = area.selectionStart;
  const done = typeof document.execCommand === 'function' && document.execCommand('insertText', false, text);
  if (!done) {
    area.setRangeText(text, area.selectionStart, area.selectionEnd, 'end');
    area.dispatchEvent(new Event('input', { bubbles: true }));
  }
  if (selectFrom !== undefined) area.setSelectionRange(start + selectFrom, start + (selectTo ?? selectFrom));
}

function wrap(area: HTMLTextAreaElement, before: string, after: string, placeholder: string) {
  const { selectionStart: s, selectionEnd: e, value } = area;
  const inner = value.slice(s, e) || placeholder;
  insert(area, before + inner + after, before.length, before.length + inner.length);
}

/** Put a prefix at the start of every selected line (headings, lists). */
function prefixLines(area: HTMLTextAreaElement, prefix: string) {
  const { selectionStart: s, selectionEnd: e, value } = area;
  const from = value.lastIndexOf('\n', s - 1) + 1;
  const toBreak = value.indexOf('\n', e);
  const to = toBreak === -1 ? value.length : toBreak;
  const lines = value.slice(from, to).split('\n');
  const all = lines.every((l) => l.startsWith(prefix));
  const next = lines.map((l) => (all ? l.slice(prefix.length) : prefix + l)).join('\n');
  area.setSelectionRange(from, to);
  insert(area, next, 0, next.length);
}

const TABLE = '\n| Cột 1 | Cột 2 |\n|---|---|\n|  |  |\n';

/** A task line with text after its box: "- [ ] Gọi khách". */
const TASK_LINE = /^\s*([-*+]|\d+[.)])\s+\[[ xX]\]\s+\S/;

type TaskItem = 'due' | 'scheduled' | 'start' | 'high' | 'medium' | 'low';
type DayItem = 'today' | 'tomorrow' | 'weekend' | 'nextWeek' | 'pick';
const TASK_ITEMS: TaskItem[] = ['due', 'scheduled', 'start', 'high', 'medium', 'low'];
const DAY_ITEMS: DayItem[] = ['today', 'tomorrow', 'weekend', 'nextWeek', 'pick'];
const MARK: Record<TaskItem, string> = { due: '📅', scheduled: '⏳', start: '🛫', high: '⏫', medium: '🔼', low: '🔽' };

function isoDay(d: Date): string {
  const p = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

/** The date a quick choice means, counted from ``now``. */
export function dayOf(item: Exclude<DayItem, 'pick'>, now: Date): string {
  const d = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  if (item === 'tomorrow') d.setDate(d.getDate() + 1);
  if (item === 'weekend') d.setDate(d.getDate() + ((6 - d.getDay() + 7) % 7));
  if (item === 'nextWeek') d.setDate(d.getDate() + ((8 - d.getDay()) % 7 || 7));
  return isoDay(d);
}

/** Pixel position of the caret inside a textarea (for the suggestion list). */
function caretPoint(area: HTMLTextAreaElement): { left: number; top: number } {
  const mirror = document.createElement('div');
  const style = getComputedStyle(area);
  for (const prop of ['font', 'letterSpacing', 'lineHeight', 'padding', 'border', 'boxSizing', 'whiteSpace', 'wordWrap', 'tabSize'] as const) {
    mirror.style[prop] = style[prop];
  }
  mirror.style.position = 'absolute';
  mirror.style.visibility = 'hidden';
  mirror.style.whiteSpace = 'pre-wrap';
  mirror.style.overflowWrap = 'break-word';
  mirror.style.width = `${area.clientWidth}px`;
  mirror.textContent = area.value.slice(0, area.selectionStart);
  const mark = document.createElement('span');
  mark.textContent = '​';
  mirror.appendChild(mark);
  document.body.appendChild(mirror);
  const point = { left: mark.offsetLeft, top: mark.offsetTop + mark.offsetHeight - area.scrollTop };
  mirror.remove();
  return point;
}

export function NoteEditor({ value, onChange, onSaveNow, choices, label }: Props) {
  const { t } = useTranslation();
  const areaRef = useRef<HTMLTextAreaElement>(null);
  const listId = useId();
  const [query, setQuery] = useState<string | null>(null);
  const [active, setActive] = useState(0);
  const [point, setPoint] = useState({ left: 0, top: 0 });
  // The task menu (C7): after a space at the end of a task line, dates and priorities.
  const [taskMenu, setTaskMenu] = useState<{ stage: 'main' } | { stage: 'day'; field: TaskItem } | null>(null);
  const [picking, setPicking] = useState<TaskItem | null>(null);
  const menuItems: string[] = taskMenu === null ? [] : taskMenu.stage === 'main' ? TASK_ITEMS : DAY_ITEMS;

  const found = useMemo(() => {
    if (query === null) return [];
    const q = fold(query.trim());
    return choices
      .filter((c) => !q || fold(`${c.title} ${c.path}`).includes(q))
      .slice(0, 8);
  }, [choices, query]);

  /** Open, move or close the [[ suggestions after each change of text or caret. */
  function track() {
    const area = areaRef.current;
    if (!area || area.selectionStart !== area.selectionEnd) {
      setTaskMenu(null);
      return setQuery(null);
    }
    const caret = area.selectionStart;
    const lineStart = area.value.lastIndexOf('\n', caret - 1) + 1;
    const lineEnd = area.value.indexOf('\n', caret);
    const line = area.value.slice(lineStart, lineEnd === -1 ? area.value.length : lineEnd);
    const atEnd = caret === (lineEnd === -1 ? area.value.length : lineEnd);
    if (atEnd && line.endsWith(' ') && !line.endsWith('  ') && TASK_LINE.test(line)) {
      if (taskMenu === null) setActive(0);
      setTaskMenu((m) => m ?? { stage: 'main' });
      setPoint(caretPoint(area));
    } else setTaskMenu(null);
    const before = area.value.slice(Math.max(0, area.selectionStart - 120), area.selectionStart);
    const m = /\[\[([^\]\n|#[]*)$/.exec(before);
    if (!m) return setQuery(null);
    if (query === null) setActive(0);
    setQuery(m[1] ?? '');
    setPoint(caretPoint(area));
  }

  function pick(choice: LinkChoice) {
    const area = areaRef.current;
    if (!area || query === null) return;
    const end = area.selectionStart;
    area.setSelectionRange(end - query.length, end);
    // Close the brackets unless they are already there.
    const closing = area.value.slice(end, end + 2) === ']]' ? '' : ']]';
    insert(area, choice.target + closing);
    if (!closing) area.setSelectionRange(end - query.length + choice.target.length + 2, end - query.length + choice.target.length + 2);
    setQuery(null);
  }

  function chooseTask(index: number) {
    const area = areaRef.current;
    if (!area || taskMenu === null) return;
    if (taskMenu.stage === 'main') {
      const item = TASK_ITEMS[index];
      if (!item) return;
      if (item === 'high' || item === 'medium' || item === 'low') {
        insert(area, `${MARK[item]} `);
        setTaskMenu(null);
        return;
      }
      setActive(0);
      setTaskMenu({ stage: 'day', field: item });
      return;
    }
    const day = DAY_ITEMS[index];
    if (!day) return;
    if (day === 'pick') {
      setPicking(taskMenu.field);
      setTaskMenu(null);
      return;
    }
    insert(area, `${MARK[taskMenu.field]} ${dayOf(day, new Date())} `);
    setTaskMenu(null);
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    const area = e.currentTarget;
    if (taskMenu !== null) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        const step = e.key === 'ArrowDown' ? 1 : -1;
        setActive((a) => (a + step + menuItems.length) % menuItems.length);
        return;
      }
      if (e.key === 'Enter' || e.key === 'Tab') {
        e.preventDefault();
        chooseTask(active);
        return;
      }
      if (e.key === 'Escape') {
        e.preventDefault();
        setTaskMenu(null);
        return;
      }
    }
    if (query !== null && found.length) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        const step = e.key === 'ArrowDown' ? 1 : -1;
        setActive((a) => (a + step + found.length) % found.length);
        return;
      }
      if (e.key === 'Enter' || e.key === 'Tab') {
        e.preventDefault();
        const choice = found[active];
        if (choice) pick(choice);
        return;
      }
    }
    if (e.key === 'Escape' && query !== null) {
      e.preventDefault();
      setQuery(null);
      return;
    }
    const mod = e.ctrlKey || e.metaKey;
    if (!mod || e.altKey) return;
    const k = e.key.toLowerCase();
    if (k === 's') {
      e.preventDefault();
      onSaveNow();
    } else if (k === 'b') {
      e.preventDefault();
      wrap(area, '**', '**', t('sb.edit.sample'));
    } else if (k === 'i') {
      e.preventDefault();
      wrap(area, '_', '_', t('sb.edit.sample'));
    } else if (k === 'k') {
      e.preventDefault();
      wrap(area, '[[', ']]', '');
      track();
    }
  }

  type Tool = 'bold' | 'italic' | 'heading' | 'list' | 'task' | 'link' | 'table' | 'code';
  const tools: { id: Tool; icon: typeof Bold }[] = [
    { id: 'bold', icon: Bold },
    { id: 'italic', icon: Italic },
    { id: 'heading', icon: Heading2 },
    { id: 'list', icon: List },
    { id: 'task', icon: ListChecks },
    { id: 'link', icon: Link2 },
    { id: 'table', icon: Table2 },
    { id: 'code', icon: Code2 },
  ];

  function apply(tool: Tool) {
    const a = areaRef.current;
    if (!a) return;
    switch (tool) {
      case 'bold':
        return wrap(a, '**', '**', t('sb.edit.sample'));
      case 'italic':
        return wrap(a, '_', '_', t('sb.edit.sample'));
      case 'heading':
        return prefixLines(a, '## ');
      case 'list':
        return prefixLines(a, '- ');
      case 'task':
        return prefixLines(a, '- [ ] ');
      case 'link':
        wrap(a, '[[', ']]', '');
        return track();
      case 'table':
        return insert(a, TABLE);
      case 'code':
        return wrap(a, '\n```\n', '\n```\n', '');
    }
  }

  const open = query !== null && found.length > 0;
  return (
    <div className="sb-editor">
      <div className="sb-tools" role="toolbar" aria-label={t('sb.edit.toolbar')}>
        {tools.map(({ id, icon: Icon }) => (
          <button
            key={id}
            type="button"
            className="sb-tool"
            aria-label={t(`sb.edit.${id}`)}
            title={t(`sb.edit.${id}`)}
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => apply(id)}
          >
            <Icon aria-hidden="true" />
          </button>
        ))}
      </div>
      <div className="sb-area-wrap">
        <textarea
          ref={areaRef}
          className="sb-area"
          aria-label={label}
          value={value}
          spellCheck
          // A multi-line box stays a textbox: it may suggest notes after [[ without
          // becoming a combobox, so screen readers do not re-announce it.
          aria-autocomplete="list"
          aria-controls={open ? listId : undefined}
          aria-activedescendant={open ? `${listId}-${active}` : undefined}
          onChange={(e) => {
            onChange(e.target.value);
            track();
          }}
          onKeyDown={onKeyDown}
          onClick={track}
          onBlur={() => {
            setQuery(null);
            setTaskMenu(null);
          }}
        />
        {open && (
          <ul
            id={listId}
            className="sb-suggest"
            role="listbox"
            aria-label={t('sb.edit.suggest')}
            style={{ left: Math.min(point.left, 240), top: point.top + 4 }}
          >
            {found.map((c, i) => (
              <li
                key={c.path}
                id={`${listId}-${i}`}
                role="option"
                aria-selected={i === active}
                onMouseDown={(e) => {
                  e.preventDefault();
                  pick(c);
                }}
              >
                <span>{c.title}</span>
                <small>{c.path}</small>
              </li>
            ))}
          </ul>
        )}
        {taskMenu !== null && (
          <ul
            className="sb-suggest"
            role="listbox"
            aria-label={t('tasks.suggest.label')}
            style={{ left: Math.min(point.left, 240), top: point.top + 4 }}
          >
            {menuItems.map((item, i) => (
              <li
                key={item}
                role="option"
                aria-selected={i === active}
                onMouseDown={(e) => {
                  e.preventDefault();
                  chooseTask(i);
                }}
              >
                <span>{t(`tasks.suggest.${item}`)}</span>
              </li>
            ))}
          </ul>
        )}
        {picking !== null && (
          <input
            type="date"
            autoFocus
            className="sb-datepick"
            aria-label={t('tasks.suggest.pick')}
            style={{ left: Math.min(point.left, 240), top: point.top + 4 }}
            onChange={(e) => {
              const area = areaRef.current;
              const field = picking;
              setPicking(null);
              if (area && e.target.value) insert(area, `${MARK[field]} ${e.target.value} `);
            }}
            onBlur={() => setPicking(null)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') {
                setPicking(null);
                areaRef.current?.focus();
              }
            }}
          />
        )}
      </div>
    </div>
  );
}
