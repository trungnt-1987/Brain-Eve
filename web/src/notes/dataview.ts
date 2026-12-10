// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Dataview "lite" and the Tasks plugin's query lines (v0.0.3 C7, as ma_nguon-mau's doc 19,
// rewritten): TASK / LIST / TABLE with FROM, WHERE, SORT and LIMIT, run in the browser over
// the notes index the server keeps (/api/brain/mdindex). No code is ever evaluated: the query
// is parsed into a small tree and only the fields below can be read.

export interface IndexTask {
  line: number;
  raw: string;
  text: string;
  checked: boolean;
  tags: string[];
  priority: number;
  due?: string;
  scheduled?: string;
  start?: string;
  done?: string;
  created?: string;
}

export interface IndexNote {
  path: string;
  name: string;
  folder: string;
  mtime: number;
  fm: Record<string, unknown>;
  tags: string[];
  tasks: IndexTask[];
}

export type Kind = 'TASK' | 'LIST' | 'TABLE';

export interface Column {
  expr: Expr;
  label: string;
}

export interface Query {
  kind: Kind;
  withoutId: boolean;
  columns: Column[];
  from: From | null;
  where: Expr | null;
  sort: { expr: Expr; desc: boolean }[];
  limit: number | null;
  /** Lines of a ```tasks block that were not understood (shown as a warning). */
  skipped: string[];
}

/** FROM: folders and tags joined by AND / OR, "-" or "!" to leave out. */
export type From =
  | { op: 'folder'; path: string }
  | { op: 'tag'; tag: string }
  | { op: 'not'; a: From }
  | { op: 'and' | 'or'; a: From; b: From };

export type Expr =
  | { op: 'lit'; value: Value }
  | { op: 'field'; name: string }
  | { op: 'not'; a: Expr }
  | { op: 'and' | 'or'; a: Expr; b: Expr }
  | { op: 'cmp'; cmp: '=' | '!=' | '<' | '>' | '<=' | '>='; a: Expr; b: Expr }
  | { op: 'call'; name: string; args: Expr[] };

export type Value = string | number | boolean | null | Value[];

export class QueryError extends Error {}

/** A query longer than this is refused: the tree is walked by recursion, and a note (maybe from
 * a third party) must not be able to break the page with a chain of thousands of ANDs. */
export const MAX_TOKENS = 400;
/** Lines of a ```tasks block that are read. */
export const MAX_TASK_LINES = 60;

// ------------------------------------------------------------------ dates
function iso(d: Date): string {
  const p = (n: number) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

export function dateWord(word: string, today: Date): string | null {
  const w = word.trim().toLowerCase().replace(/^"|"$/g, '');
  const day = new Date(today.getFullYear(), today.getMonth(), today.getDate());
  if (w === 'today') return iso(day);
  if (w === 'tomorrow') return iso(new Date(day.getTime() + 86400000));
  if (w === 'yesterday') return iso(new Date(day.getTime() - 86400000));
  return /^\d{4}-\d{2}-\d{2}$/.test(w) ? w : null;
}

// ------------------------------------------------------------------ tokenizer
type Tok = { t: 'str' | 'num' | 'word' | 'op' | 'tag'; v: string };

function tokenize(src: string): Tok[] {
  const out: Tok[] = [];
  let i = 0;
  while (i < src.length) {
    const c = src[i] ?? '';
    if (/\s/.test(c)) {
      i += 1;
      continue;
    }
    if (c === '"' || c === "'") {
      const end = src.indexOf(c, i + 1);
      if (end < 0) throw new QueryError('unclosed quote');
      out.push({ t: 'str', v: src.slice(i + 1, end) });
      i = end + 1;
      continue;
    }
    const two = src.slice(i, i + 2);
    if (['!=', '<=', '>=', '&&', '||'].includes(two)) {
      out.push({ t: 'op', v: two === '&&' ? 'AND' : two === '||' ? 'OR' : two });
      i += 2;
      continue;
    }
    if ('=<>!(),-'.includes(c)) {
      out.push({ t: 'op', v: c });
      i += 1;
      continue;
    }
    if (c === '#') {
      const m = /^#[^\s,()"']+/u.exec(src.slice(i));
      if (m) {
        out.push({ t: 'tag', v: m[0] });
        i += m[0].length;
        continue;
      }
    }
    const num = /^\d+(\.\d+)?(?![\w-])/.exec(src.slice(i));
    if (num) {
      out.push({ t: 'num', v: num[0] });
      i += num[0].length;
      continue;
    }
    const word = /^[\p{L}_][\p{L}\p{N}_.-]*/u.exec(src.slice(i));
    if (word) {
      out.push({ t: 'word', v: word[0] });
      i += word[0].length;
      continue;
    }
    throw new QueryError(`unexpected "${c}"`);
  }
  return out;
}

class Parser {
  i = 0;
  constructor(readonly toks: Tok[]) {}
  peek(): Tok | undefined {
    return this.toks[this.i];
  }
  isWord(...words: string[]): boolean {
    const p = this.peek();
    return p?.t === 'word' && words.includes(p.v.toUpperCase());
  }
  isOp(v: string): boolean {
    const p = this.peek();
    return p?.t === 'op' && p.v === v;
  }
  next(): Tok {
    const t = this.toks[this.i];
    if (!t) throw new QueryError('the query ends too early');
    this.i += 1;
    return t;
  }
  expectOp(v: string) {
    if (!this.isOp(v)) throw new QueryError(`expected "${v}"`);
    this.i += 1;
  }

  // FROM
  from(): From {
    let left = this.fromAnd();
    while (this.isWord('OR')) {
      this.i += 1;
      left = { op: 'or', a: left, b: this.fromAnd() };
    }
    return left;
  }
  fromAnd(): From {
    let left = this.fromAtom();
    while (this.isWord('AND')) {
      this.i += 1;
      left = { op: 'and', a: left, b: this.fromAtom() };
    }
    return left;
  }
  fromAtom(): From {
    if (this.isOp('-') || this.isOp('!')) {
      this.i += 1;
      return { op: 'not', a: this.fromAtom() };
    }
    if (this.isOp('(')) {
      this.i += 1;
      const inner = this.from();
      this.expectOp(')');
      return inner;
    }
    const t = this.next();
    if (t.t === 'str') return { op: 'folder', path: t.v.replace(/^\/+|\/+$/g, '') };
    if (t.t === 'tag') return { op: 'tag', tag: t.v.toLowerCase() };
    throw new QueryError('FROM takes "folder" or #tag');
  }

  // WHERE expressions
  expr(): Expr {
    let left = this.and();
    while (this.isWord('OR')) {
      this.i += 1;
      left = { op: 'or', a: left, b: this.and() };
    }
    return left;
  }
  and(): Expr {
    let left = this.unary();
    while (this.isWord('AND')) {
      this.i += 1;
      left = { op: 'and', a: left, b: this.unary() };
    }
    return left;
  }
  unary(): Expr {
    if (this.isOp('!') || this.isWord('NOT')) {
      this.i += 1;
      return { op: 'not', a: this.unary() };
    }
    return this.compare();
  }
  compare(): Expr {
    const a = this.atom();
    const p = this.peek();
    if (p?.t === 'op' && ['=', '!=', '<', '>', '<=', '>='].includes(p.v)) {
      this.i += 1;
      return { op: 'cmp', cmp: p.v as '=', a, b: this.atom() };
    }
    return a;
  }
  atom(): Expr {
    if (this.isOp('(')) {
      this.i += 1;
      const inner = this.expr();
      this.expectOp(')');
      return inner;
    }
    const t = this.next();
    if (t.t === 'str') return { op: 'lit', value: t.v };
    if (t.t === 'num') return { op: 'lit', value: Number(t.v) };
    if (t.t === 'tag') return { op: 'lit', value: t.v.toLowerCase() };
    if (t.t === 'word') {
      const low = t.v.toLowerCase();
      if (low === 'true' || low === 'false') return { op: 'lit', value: low === 'true' };
      if (low === 'null') return { op: 'lit', value: null };
      if (this.isOp('(')) {
        this.i += 1;
        const args: Expr[] = [];
        if (!this.isOp(')')) {
          args.push(this.expr());
          while (this.isOp(',')) {
            this.i += 1;
            args.push(this.expr());
          }
        }
        this.expectOp(')');
        if (!['date', 'contains', 'lower', 'length'].includes(low)) throw new QueryError(`unknown function ${t.v}`);
        return { op: 'call', name: low, args };
      }
      return { op: 'field', name: t.v };
    }
    throw new QueryError(`unexpected "${t.v}"`);
  }
}

/** Parse a ```dataview block. */
export function parseDataview(src: string): Query {
  const text = src.replace(/\/\/[^\n]*/g, '').trim();
  const toks = tokenize(text);
  if (toks.length > MAX_TOKENS) throw new QueryError('the query is too long');
  const p = new Parser(toks);
  const head = p.next();
  const kind = head.v.toUpperCase();
  if (head.t !== 'word' || !['TASK', 'LIST', 'TABLE'].includes(kind)) throw new QueryError('start with TASK, LIST or TABLE');
  const q: Query = { kind: kind as Kind, withoutId: false, columns: [], from: null, where: null, sort: [], limit: null, skipped: [] };
  if (q.kind === 'TABLE') {
    if (p.isWord('WITHOUT')) {
      p.i += 1;
      if (!p.isWord('ID')) throw new QueryError('WITHOUT ID');
      p.i += 1;
      q.withoutId = true;
    }
    while (p.peek() && !p.isWord('FROM', 'WHERE', 'SORT', 'LIMIT')) {
      const start = p.i;
      const expr = p.expr();
      let label = p.toks
        .slice(start, p.i)
        .map((t) => t.v)
        .join(' ');
      if (p.isWord('AS')) {
        p.i += 1;
        label = p.next().v;
      }
      q.columns.push({ expr, label });
      if (p.isOp(',')) p.i += 1;
      else break;
    }
  }
  while (p.peek()) {
    if (p.isWord('FROM')) {
      p.i += 1;
      q.from = p.from();
    } else if (p.isWord('WHERE')) {
      p.i += 1;
      const w = p.expr();
      q.where = q.where ? { op: 'and', a: q.where, b: w } : w;
    } else if (p.isWord('SORT')) {
      p.i += 1;
      do {
        if (p.isOp(',')) p.i += 1;
        const expr = p.expr();
        let desc = false;
        if (p.isWord('ASC', 'DESC')) desc = p.next().v.toUpperCase() === 'DESC';
        q.sort.push({ expr, desc });
      } while (p.isOp(','));
    } else if (p.isWord('LIMIT')) {
      p.i += 1;
      const n = p.next();
      if (n.t !== 'num') throw new QueryError('LIMIT takes a number');
      q.limit = Math.max(0, Math.floor(Number(n.v)));
    } else if (p.isWord('GROUP', 'FLATTEN')) {
      throw new QueryError(`${p.next().v.toUpperCase()} is not supported`);
    } else {
      throw new QueryError(`unexpected "${p.next().v}"`);
    }
  }
  return q;
}

// ------------------------------------------------------------------ ```tasks blocks
const T_FIELDS: Record<string, string> = { due: 'due', scheduled: 'scheduled', starts: 'start', start: 'start', done: 'done', created: 'created', happens: 'due' };
const PRIO_WORD: Record<string, number> = { highest: 0, high: 1, medium: 2, none: 3, normal: 3, low: 4, lowest: 5 };

function field(name: string): Expr {
  return { op: 'field', name };
}

function lit(value: Value): Expr {
  return { op: 'lit', value };
}

function and(a: Expr | null, b: Expr): Expr {
  return a ? { op: 'and', a, b } : b;
}

/** Parse a ```tasks block: one filter per line, the lines joined with AND. */
export function parseTasks(src: string, today: Date): Query {
  const q: Query = { kind: 'TASK', withoutId: false, columns: [], from: null, where: null, sort: [], limit: null, skipped: [] };
  const all = src.split('\n');
  if (all.filter((l) => l.trim()).length > MAX_TASK_LINES) throw new QueryError('the query is too long');
  for (const rawLine of all) {
    const line = rawLine.trim();
    const low = line.toLowerCase();
    if (!line) continue;
    let m: RegExpExecArray | null;
    if (low === 'done') q.where = and(q.where, field('completed'));
    else if (low === 'not done') q.where = and(q.where, { op: 'not', a: field('completed') });
    else if ((m = /^(due|scheduled|starts?|done|created|happens)\s+(before|after|on)?\s*(.+)$/.exec(low))) {
      const name = T_FIELDS[m[1] ?? ''] ?? 'due';
      const day = dateWord(m[3] ?? '', today);
      if (!day) {
        q.skipped.push(line);
        continue;
      }
      const cmp = m[2] === 'before' ? '<' : m[2] === 'after' ? '>' : '=';
      q.where = and(q.where, { op: 'and', a: field(name), b: { op: 'cmp', cmp, a: field(name), b: lit(day) } });
    } else if ((m = /^(has|no)\s+(due|scheduled|start|done|created)\s+date$/.exec(low))) {
      const f = field(T_FIELDS[m[2] ?? ''] ?? 'due');
      q.where = and(q.where, m[1] === 'has' ? f : { op: 'not', a: f });
    } else if ((m = /^(description|path)\s+(includes|does not include)\s+(.+)$/.exec(line.replace(/\s+/g, ' ')))) {
      const target = m[1]?.toLowerCase() === 'path' ? 'file.path' : 'text';
      const has: Expr = { op: 'call', name: 'contains', args: [{ op: 'call', name: 'lower', args: [field(target)] }, lit((m[3] ?? '').toLowerCase())] };
      q.where = and(q.where, m[2]?.toLowerCase() === 'includes' ? has : { op: 'not', a: has });
    } else if ((m = /^(tag|tags)\s+(includes?|do not include|does not include)\s+(#?\S+)$/.exec(low))) {
      const tag = (m[3] ?? '').startsWith('#') ? (m[3] ?? '') : `#${m[3] ?? ''}`;
      const has: Expr = { op: 'call', name: 'contains', args: [field('tags'), lit(tag)] };
      q.where = and(q.where, (m[2] ?? '').startsWith('include') ? has : { op: 'not', a: has });
    } else if ((m = /^priority\s+is\s+(above\s+|below\s+)?(highest|high|medium|none|normal|low|lowest)$/.exec(low))) {
      const level = PRIO_WORD[m[2] ?? 'none'] ?? 3;
      const cmp = m[1]?.trim() === 'above' ? '<' : m[1]?.trim() === 'below' ? '>' : '=';
      q.where = and(q.where, { op: 'cmp', cmp, a: field('priority'), b: lit(level) });
    } else if ((m = /^sort by\s+(\w+)(\s+reverse)?$/.exec(low))) {
      const key = m[1] === 'description' ? 'text' : m[1] === 'path' ? 'file.path' : (T_FIELDS[m[1] ?? ''] ?? m[1] ?? 'due');
      q.sort.push({ expr: field(key), desc: Boolean(m[2]) });
    } else if ((m = /^limit(?:\s+to)?\s+(\d+)(?:\s+tasks?)?$/.exec(low))) {
      q.limit = Number(m[1]);
    } else if (/^(group by|hide|show|short mode|explain)\b/.test(low)) {
      continue; // shown the same way, as in ma_nguon-mau
    } else {
      q.skipped.push(line);
    }
  }
  return q;
}

// ------------------------------------------------------------------ evaluation
export interface Row {
  note: IndexNote;
  task?: IndexTask;
}

function inFolder(note: IndexNote, folder: string): boolean {
  if (!folder) return true;
  return note.path === folder || note.path.startsWith(`${folder}/`) || note.path === `${folder}.md`;
}

function matchFrom(note: IndexNote, from: From): boolean {
  switch (from.op) {
    case 'folder':
      return inFolder(note, from.path);
    case 'tag':
      return note.tags.some((t) => t.toLowerCase() === from.tag || t.toLowerCase().startsWith(`${from.tag}/`));
    case 'not':
      return !matchFrom(note, from.a);
    case 'and':
      return matchFrom(note, from.a) && matchFrom(note, from.b);
    case 'or':
      return matchFrom(note, from.a) || matchFrom(note, from.b);
  }
}

/** Folders a FROM is limited to (the server then walks only those), or [] for the whole Brain. */
export function fromFolders(from: From | null): string[] {
  if (!from) return [];
  if (from.op === 'folder') return [from.path];
  if (from.op === 'or') {
    const a = fromFolders(from.a);
    const b = fromFolders(from.b);
    return a.length && b.length ? [...a, ...b] : [];
  }
  if (from.op === 'and') {
    const a = fromFolders(from.a);
    return a.length ? a : fromFolders(from.b);
  }
  return [];
}

function fieldOf(row: Row, name: string): Value {
  const { note, task } = row;
  const key = name.toLowerCase();
  if (key === 'file.name') return note.name.replace(/\.md$/i, '');
  if (key === 'file.folder') return note.folder;
  if (key === 'file.path') return note.path;
  if (key === 'file.mtime') return new Date(note.mtime * 1000).toISOString().slice(0, 16).replace('T', ' ');
  if (key === 'file.tags' || (key === 'tags' && !task)) return note.tags.map((t) => t.toLowerCase());
  if (task) {
    if (key === 'completed' || key === 'checked') return task.checked;
    if (key === 'text') return task.text;
    if (key === 'tags') return task.tags.map((t) => t.toLowerCase());
    if (key === 'priority') return task.priority;
    if (['due', 'scheduled', 'start', 'done', 'created'].includes(key)) return task[key as 'due'] ?? null;
  }
  const raw = note.fm[name] ?? note.fm[key];
  if (raw === undefined || raw === null) return null;
  if (Array.isArray(raw)) return raw.map((x) => (typeof x === 'object' ? JSON.stringify(x) : (x as Value)));
  if (typeof raw === 'object') return JSON.stringify(raw);
  return raw as Value;
}

function truthy(v: Value): boolean {
  if (Array.isArray(v)) return v.length > 0;
  return v !== null && v !== false && v !== '' && v !== 0;
}

function compare(a: Value, b: Value): number {
  if (a === null && b === null) return 0;
  if (a === null) return 1;
  if (b === null) return -1;
  if (typeof a === 'number' && typeof b === 'number') return a - b;
  return String(a).localeCompare(String(b), undefined, { numeric: true });
}

export function evaluate(expr: Expr, row: Row, today: Date): Value {
  switch (expr.op) {
    case 'lit':
      return expr.value;
    case 'field':
      return fieldOf(row, expr.name);
    case 'not':
      return !truthy(evaluate(expr.a, row, today));
    case 'and':
      return truthy(evaluate(expr.a, row, today)) && truthy(evaluate(expr.b, row, today));
    case 'or':
      return truthy(evaluate(expr.a, row, today)) || truthy(evaluate(expr.b, row, today));
    case 'cmp': {
      const a = evaluate(expr.a, row, today);
      const b = evaluate(expr.b, row, today);
      if (expr.cmp === '=') return a === b || (a !== null && b !== null && String(a) === String(b));
      if (expr.cmp === '!=') return !(a === b || (a !== null && b !== null && String(a) === String(b)));
      if (a === null || b === null) return false;
      const c = compare(a, b);
      return expr.cmp === '<' ? c < 0 : expr.cmp === '>' ? c > 0 : expr.cmp === '<=' ? c <= 0 : c >= 0;
    }
    case 'call': {
      const first = expr.args[0];
      // date(today) as in Dataview: the bare words today / tomorrow / yesterday are dates.
      if (expr.name === 'date' && first?.op === 'field' && dateWord(first.name, today)) return dateWord(first.name, today);
      const args = expr.args.map((x) => evaluate(x, row, today));
      if (expr.name === 'date') return dateWord(String(args[0] ?? ''), today);
      if (expr.name === 'lower') return typeof args[0] === 'string' ? args[0].toLowerCase() : args[0] ?? null;
      if (expr.name === 'length') return Array.isArray(args[0]) ? args[0].length : String(args[0] ?? '').length;
      const [hay, needle] = args;
      if (Array.isArray(hay)) return hay.some((x) => String(x).toLowerCase() === String(needle).toLowerCase());
      return hay !== null && needle !== null && String(hay).toLowerCase().includes(String(needle).toLowerCase());
    }
  }
}

/** Run a query: TASK gives task rows, LIST and TABLE give one row per note. */
export function run(q: Query, notes: IndexNote[], today: Date): Row[] {
  const picked = q.from ? notes.filter((n) => matchFrom(n, q.from as From)) : notes;
  let rows: Row[] = q.kind === 'TASK' ? picked.flatMap((note) => note.tasks.map((task) => ({ note, task }))) : picked.map((note) => ({ note }));
  if (q.where) rows = rows.filter((r) => truthy(evaluate(q.where as Expr, r, today)));
  if (q.sort.length) {
    rows = [...rows].sort((x, y) => {
      for (const s of q.sort) {
        const c = compare(evaluate(s.expr, x, today), evaluate(s.expr, y, today));
        if (c !== 0) return s.desc ? -c : c;
      }
      return 0;
    });
  }
  return q.limit !== null ? rows.slice(0, q.limit) : rows;
}

export function show(v: Value): string {
  if (v === null) return '';
  if (Array.isArray(v)) return v.map(show).join(', ');
  return String(v);
}
