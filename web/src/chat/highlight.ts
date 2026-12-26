// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Colours of the code blocks in Markdown: lowlight (highlight.js as a syntax tree) with only the
// languages given. The ready-made rehype plugin brought 37 more that were never used.
import type { Element, ElementContent, Root } from 'hast';
import { createLowlight, type LanguageFn } from 'lowlight';

interface Options {
  languages: Readonly<Record<string, LanguageFn>>;
  aliases: Readonly<Record<string, readonly string[]>>;
}

/** The code of a block; raw HTML never becomes elements, so it is all in one level. */
const codeOf = (code: Element): string => code.children.map((part) => (part.type === 'text' ? part.value : '')).join('');

/** Every ``<pre><code class="language-…">`` in a known language gets the classes of highlight.js. */
export function rehypeCode({ languages, aliases }: Options) {
  const colours = createLowlight(languages);
  colours.registerAlias(aliases);
  const look = (node: Root | Element) => {
    for (const child of node.children) {
      if (child.type !== 'element') continue;
      const names = child.properties.className;
      if (node.type !== 'element' || node.tagName !== 'pre' || child.tagName !== 'code' || !Array.isArray(names)) {
        look(child);
        continue;
      }
      const language = names.map((name) => /^language-(.+)$/.exec(String(name))?.[1]).find(Boolean);
      if (!language) continue;
      names.unshift('hljs');
      if (!colours.registered(language)) continue; // shown as plain code
      const { children } = colours.highlight(language, codeOf(child));
      if (children.length > 0) child.children = children as ElementContent[];
    }
  };
  return look;
}
