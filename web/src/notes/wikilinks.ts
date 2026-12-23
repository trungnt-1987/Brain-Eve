// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// [[Wiki links]] in Second Brain notes: the same rules as the server (eve/brain/notes.py and
// LinkResolver in eve/brain/graph.py), so a link the page shows as working is one the graph
// draws, and one it shows as missing is a dashed node there.

/** [[target]], [[target#heading]], [[target|text]] and ![[embed]]; never inside code. */
const WIKILINK = /(!?)\[\[([^\]|#^\n]+)([#^][^\]|\n]*)?(?:\|([^\]\n]*))?\]\]/g;

/** Fragment prefix of the links the Markdown view turns into buttons (never leaves the app). */
export const WIKI_HREF = '#wiki:';

/** Lower case, forward slashes, no ".md": how a target is compared with a path. */
const key = (value: string) => value.trim().toLowerCase().replace(/\\/g, '/');
const stem = (value: string) => (value.split('/').pop() ?? value).replace(/\.md$/i, '');

/** Maps a link target to a note path, the way the server does: by path, by file name, then by
 * the title the note shows ("Ghi chú mới" names the file "du-an-alpha.md" and keeps "Dự án
 * Alpha" as the title, so [[Dự án Alpha]] must find it, QA3-003). */
export class LinkResolver {
  private readonly exact = new Map<string, string>();
  private readonly byName = new Map<string, string>();
  private readonly byTitle = new Map<string, string>();

  constructor(paths: readonly string[], titles?: ReadonlyMap<string, string>) {
    for (const path of paths) this.exact.set(path.toLowerCase(), path);
    // Shallow paths win a name clash, then alphabetical order (as on the server).
    const sorted = [...paths].sort((a, b) => depth(a) - depth(b) || (a < b ? -1 : a > b ? 1 : 0));
    for (const path of sorted) {
      const name = stem(path).toLowerCase();
      if (!this.byName.has(name)) this.byName.set(name, path);
      const title = (titles?.get(path) ?? '').trim().toLowerCase();
      if (title && !this.byTitle.has(title)) this.byTitle.set(title, path);
    }
  }

  resolve(target: string): string | null {
    const k = key(target);
    if (!k.endsWith('.md') && this.exact.has(`${k}.md`)) return this.exact.get(`${k}.md`) ?? null;
    if (this.exact.has(k)) return this.exact.get(k) ?? null;
    return this.byName.get(stem(k)) ?? this.byTitle.get(k) ?? null;
  }
}

/** What Obsidian embeds as a file, not as a note (the server's ATTACHMENT_EXTS). */
const IMAGE_EXTS = ['png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp', 'svg', 'avif', 'ico'];
const ATTACHMENT_EXTS = [...IMAGE_EXTS, 'pdf', 'mp3', 'wav', 'm4a', 'ogg', 'flac', 'mp4', 'webm', 'mov', 'mkv'];
const extOf = (target: string) => (/\.([^./\\]+)$/.exec(target.trim())?.[1] ?? '').toLowerCase();

/** True for the target of ``![[...]]`` that names a picture or another attached file. */
export const isAttachment = (target: string) => ATTACHMENT_EXTS.includes(extOf(target));
export const isImage = (target: string) => IMAGE_EXTS.includes(extOf(target));

/** Fragment prefix of an embedded file: the note view shows the picture (QA3-006). */
export const EMBED_HREF = '#embed:';

const depth = (path: string) => path.split('/').length - 1;

/** The link targets in a Markdown text (code spans and fenced blocks are skipped). */
export function linkTargets(markdown: string): string[] {
  const text = markdown.replace(/```[\s\S]*?```|~~~[\s\S]*?~~~|`[^`\n]*`/g, ' ');
  return [...text.matchAll(WIKILINK)]
    .filter((m) => !(m[1] === '!' && isAttachment(m[2] ?? '')))
    .map((m) => (m[2] ?? '').trim())
    .filter(Boolean);
}

// ---- remark plugin ----------------------------------------------------------------------
// A minimal shape of the Markdown syntax tree (mdast): enough to find text and add links.
interface MdNode {
  type: string;
  value?: string;
  url?: string;
  title?: string | null;
  children?: MdNode[];
}

/** Text nodes become text + link nodes; code, links and their contents are left alone. */
function splitText(value: string): MdNode[] {
  const out: MdNode[] = [];
  let last = 0;
  for (const match of value.matchAll(WIKILINK)) {
    const target = (match[2] ?? '').trim();
    if (!target) continue;
    const at = match.index;
    if (at > last) out.push({ type: 'text', value: value.slice(last, at) });
    const label = (match[4] ?? '').trim() || `${target}${match[3] ?? ''}`;
    out.push({
      type: 'link',
      url: (match[1] === '!' && isAttachment(target) ? EMBED_HREF : WIKI_HREF) + encodeURIComponent(target),
      title: null,
      children: [{ type: 'text', value: label }],
    });
    last = at + match[0].length;
  }
  if (last < value.length) out.push({ type: 'text', value: value.slice(last) });
  return out;
}

function walk(node: MdNode): void {
  if (!node.children || node.type === 'link' || node.type === 'linkReference') return;
  const merged: MdNode[] = [];
  // The parser can split one run of text in two around a "[": join them before matching.
  for (const child of node.children) {
    const prev = merged[merged.length - 1];
    if (child.type === 'text' && prev?.type === 'text') prev.value = (prev.value ?? '') + (child.value ?? '');
    else merged.push(child.type === 'text' ? { ...child } : child);
  }
  const out: MdNode[] = [];
  for (const child of merged) {
    if (child.type === 'text' && child.value?.includes('[[')) out.push(...splitText(child.value));
    else {
      walk(child);
      out.push(child);
    }
  }
  node.children = out;
}

/** remark plugin: [[target]] becomes a link to `#wiki:<target>` that the view handles. */
export function remarkWikiLinks() {
  return (tree: MdNode) => walk(tree);
}
