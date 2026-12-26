// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Eve's answers as safe Markdown (round 1 of the UI questions): headings, lists, tables, code
// with highlighting and a copy button. Raw HTML in the text is shown as plain text, never as
// markup (react-markdown without rehype-raw), and images are
// never loaded: an answer can repeat text from a web page or a forwarded message, and a
// remote image would tell that site the chat was opened (and could carry data in its address).
import bash from 'highlight.js/lib/languages/bash';
import css from 'highlight.js/lib/languages/css';
import diff from 'highlight.js/lib/languages/diff';
import dockerfile from 'highlight.js/lib/languages/dockerfile';
import ini from 'highlight.js/lib/languages/ini';
import javascript from 'highlight.js/lib/languages/javascript';
import json from 'highlight.js/lib/languages/json';
import markdown from 'highlight.js/lib/languages/markdown';
import nginx from 'highlight.js/lib/languages/nginx';
import plaintext from 'highlight.js/lib/languages/plaintext';
import powershell from 'highlight.js/lib/languages/powershell';
import python from 'highlight.js/lib/languages/python';
import shell from 'highlight.js/lib/languages/shell';
import sql from 'highlight.js/lib/languages/sql';
import typescript from 'highlight.js/lib/languages/typescript';
import xml from 'highlight.js/lib/languages/xml';
import yaml from 'highlight.js/lib/languages/yaml';
import { Check, Copy, ImageOff } from 'lucide-react';
import { Children, type ComponentPropsWithoutRef, isValidElement, memo, type ReactNode, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import ReactMarkdown, { type Components } from 'react-markdown';
import rehypeHighlight from 'rehype-highlight';
import remarkGfm from 'remark-gfm';

import { DataviewBlock } from '../notes/DataviewBlock';
import { VaultEmbed } from '../notes/VaultEmbed';
import { EMBED_HREF, remarkWikiLinks, WIKI_HREF } from '../notes/wikilinks';
import { copyOrSay } from '../ui/copy';
import './markdown.css';

/** Languages an IT admin asks about most; anything else is shown as plain code. */
const LANGUAGES = {
  bash,
  css,
  diff,
  dockerfile,
  ini,
  javascript,
  json,
  markdown,
  nginx,
  plaintext,
  powershell,
  python,
  shell,
  sql,
  typescript,
  xml,
  yaml,
};

const ALIASES = {
  bash: ['sh', 'zsh'],
  powershell: ['ps', 'ps1', 'pwsh'],
  javascript: ['js'],
  typescript: ['ts', 'tsx'],
  python: ['py'],
  yaml: ['yml'],
  xml: ['html'],
  ini: ['toml', 'conf'],
  plaintext: ['text', 'txt'],
};

const REHYPE = [[rehypeHighlight, { languages: LANGUAGES, aliases: ALIASES, detect: false }]] as const;
const REMARK = [remarkGfm];

/** Plain text of a rendered node tree (the code inside a block, for the copy button). */
function textOf(node: ReactNode): string {
  if (typeof node === 'string' || typeof node === 'number') return String(node);
  if (Array.isArray(node)) return node.map(textOf).join('');
  if (node && typeof node === 'object' && 'props' in node) {
    return textOf((node.props as { children?: ReactNode }).children);
  }
  return '';
}

/** react-markdown hands every component the syntax-tree ``node``: it must not reach the DOM
 * (it showed as ``node="[object Object]"``, QA2-017). */
type FromMarkdown<T extends 'pre' | 'table'> = ComponentPropsWithoutRef<T> & { node?: unknown };

function domProps<P extends { node?: unknown }>(props: P): Omit<P, 'node'> {
  const rest = { ...props };
  delete rest.node;
  return rest;
}

function CodeBlock(props: FromMarkdown<'pre'>) {
  const { children, ...rest } = domProps(props);
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  const child = Array.isArray(children) ? children[0] : children;
  const className =
    child && typeof child === 'object' && 'props' in child
      ? String((child.props as { className?: string }).className ?? '')
      : '';
  const language = /language-([\w-]+)/.exec(className)?.[1] ?? '';

  async function copy() {
    if (await copyOrSay(textOf(children).replace(/\n$/, ''))) {
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    }
  }

  return (
    <div className="md-code">
      <div className="md-code-bar">
        <span>{language || t('chat.code')}</span>
        <button type="button" onClick={() => void copy()} aria-label={t('chat.copyCode')}>
          {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
          {copied ? t('chat.copied') : t('chat.copy')}
        </button>
      </div>
      <pre {...rest} tabIndex={0}>
        {children}
      </pre>
    </div>
  );
}

/** The site a link goes to, when the link text does not already show it. */
function hiddenHost(href: string, children: ReactNode): string | null {
  let host: string;
  try {
    // Read against Eve's own address, so "//other.site/x" is seen as the other site it is.
    const url = new URL(href, window.location.origin);
    if (url.protocol !== 'http:' && url.protocol !== 'https:') return null;
    if (url.origin === window.location.origin) return null; // a link inside Eve
    host = url.host;
  } catch {
    return null;
  }
  return textOf(children).toLowerCase().includes(host.toLowerCase()) ? null : host;
}

/** The note a ``#wiki:`` link points at, or null when the address is not valid (a note may
 * hold any text, e.g. ``[x](#wiki:%zz)``, and must not break the screen). */
function decodeWiki(value: string): string | null {
  try {
    return decodeURIComponent(value);
  } catch {
    return null;
  }
}

function SafeLink({ href, children }: ComponentPropsWithoutRef<'a'>) {
  // react-markdown already drops javascript:, data: and other unsafe schemes (href is then
  // empty). Links leave the app in a new tab without telling the site where they came from,
  // and show the site's name so a misleading link text (from a page Eve read) is easy to spot.
  if (!href) return <span>{children}</span>;
  const host = hiddenHost(href, children);
  return (
    <a href={href} target="_blank" rel="noopener noreferrer nofollow" title={href}>
      {children}
      {host && (
        <>
          {' '}
          <span className="md-host">({host})</span>
        </>
      )}
    </a>
  );
}

function NoImage({ alt }: ComponentPropsWithoutRef<'img'>) {
  const { t } = useTranslation();
  return (
    <span className="md-noimg" title={t('chat.imageBlocked')}>
      <ImageOff aria-hidden="true" />
      {alt || t('chat.image')}
    </span>
  );
}

function Table(props: FromMarkdown<'table'>) {
  return (
    <div className="md-table">
      <table {...domProps(props)} />
    </div>
  );
}

const COMPONENTS: Components = {
  pre: CodeBlock,
  a: SafeLink,
  img: NoImage,
  table: Table,
};

/** How a Second Brain note shows its [[wiki links]] (only notes pass this). */
export interface WikiLinks {
  /** Open (or offer to create) the note a link points to. */
  open: (target: string) => void;
  /** True when no note has that name: the link is drawn dashed, like its node in the graph. */
  missing: (target: string) => boolean;
}

const WIKI_REMARK = [remarkGfm, remarkWikiLinks];

/** A note shown in its panel: its task boxes save into it and its query blocks run (C7). */
export interface NoteTasks {
  path: string;
  /** Tick or untick the task on ``line`` (1-based, in ``text``); ``raw`` is that line. */
  onToggle: (line: number, checked: boolean, raw: string) => void;
  onOpenNote?: (path: string) => void;
}

interface HastNode {
  position?: { start?: { line?: number } };
}

/** One answer rendered as Markdown. Raw HTML stays visible as text (an answer about an HTML or
 * XML config must not lose its tags) but is never turned into elements. */
export const Markdown = memo(function Markdown({ text, wiki, tasks }: { text: string; wiki?: WikiLinks; tasks?: NoteTasks }) {
  const components = useMemo<Components>(() => {
    let base: Components = COMPONENTS;
    if (wiki) {
      function NoteLink(props: ComponentPropsWithoutRef<'a'>) {
        const href = props.href ?? '';
        if (href.startsWith(EMBED_HREF)) {
          const file = decodeWiki(href.slice(EMBED_HREF.length));
          return file === null ? <span>{props.children}</span> : <VaultEmbed key={file} target={file} label={textOf(props.children)} />;
        }
        if (!href.startsWith(WIKI_HREF)) return <SafeLink {...props} />;
        const target = decodeWiki(href.slice(WIKI_HREF.length));
        if (target === null) return <span>{props.children}</span>;
        const missing = wiki?.missing(target) ?? false;
        return (
          <button type="button" className={missing ? 'md-wiki missing' : 'md-wiki'} onClick={() => wiki?.open(target)}>
            {props.children}
          </button>
        );
      }
      base = { ...base, a: NoteLink };
    }
    if (!tasks) return base;
    const lines = text.split('\n');
    function TaskItem({ node, children, ...rest }: ComponentPropsWithoutRef<'li'> & { node?: HastNode }) {
      const line = node?.position?.start?.line;
      const isTask = String(rest.className ?? '').includes('task-list-item') && typeof line === 'number';
      if (!isTask) return <li {...rest}>{children}</li>;
      const raw = lines[(line as number) - 1] ?? '';
      const boxed = Children.map(children, (child) => {
        if (isValidElement<{ type?: string; checked?: boolean }>(child) && child.props.type === 'checkbox') {
          const checked = Boolean(child.props.checked);
          return (
            <input
              type="checkbox"
              checked={checked}
              aria-label={raw.replace(/^\s*([-*+]|\d+[.)])\s+\[.\]\s+/, '')}
              onChange={() => tasks?.onToggle(line as number, !checked, raw)}
            />
          );
        }
        return child;
      });
      return <li {...rest}>{boxed}</li>;
    }
    function QueryOrCode(props: ComponentPropsWithoutRef<'pre'>) {
      const child = Array.isArray(props.children) ? props.children[0] : props.children;
      const className =
        child && typeof child === 'object' && 'props' in child ? String((child.props as { className?: string }).className ?? '') : '';
      const lang = /language-([\w-]+)/.exec(className)?.[1] ?? '';
      if (lang === 'dataview' || lang === 'tasks' || lang === 'dataviewjs')
        return <DataviewBlock source={textOf(props.children).replace(/\n$/, '')} lang={lang} onOpenNote={tasks?.onOpenNote} />;
      return <CodeBlock {...props} />;
    }
    return { ...base, li: TaskItem as Components['li'], pre: QueryOrCode };
  }, [wiki, tasks, text]);
  return (
    <div className="md">
      <ReactMarkdown remarkPlugins={wiki ? WIKI_REMARK : REMARK} rehypePlugins={REHYPE as never} components={components}>
        {text}
      </ReactMarkdown>
    </div>
  );
});
