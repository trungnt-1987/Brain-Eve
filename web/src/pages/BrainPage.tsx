// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Second Brain screen (mockup v4, M9 PR5, round 9): the big graph of the notes, or the list
// of them; the search box with the group buttons on top; the note panel beside it (over it on a
// phone). Written for Eve: the layout and the ideas follow the mockup and ma_nguon-mau's graph
// screen, no code is copied.
import { Said } from '../ui/Sheet';
import { confirm } from '../ui/confirm';
import {
  ArrowDownAZ,
  ArrowLeft,
  Bot,
  Clock,
  Eye,
  EyeOff,
  FilePlus2,
  FileSearch,
  FileText,
  Globe,
  Link2,
  List,
  Maximize2,
  Minus,
  Network,
  PanelRight,
  Plus,
  Sparkles,
  Square,
  Waypoints,
  Workflow,
} from 'lucide-react';
import { type CSSProperties, type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate, useSearchParams } from 'react-router';

import { ApiError } from '../api';
import { useBrains } from '../brains/BrainsContext';
import {
  deleteNote,
  getGraph,
  getGraphTimeline,
  listNotes,
  readNote,
  revertCommit,
  saveNote,
  searchNotes,
  type GraphData,
  type Note,
  type NoteSummary,
  type SearchHit,
} from '../brainApi';
import type { WikiLinks } from '../chat/Markdown';
import { listAgents, listWorkflows } from '../features/partners/api';
import { listSkills } from '../features/skills/api';
import { DeletedNote } from '../notes/DeletedNote';
import { GraphCanvas, type GraphCanvasHandle, type GraphNodeView } from '../notes/GraphCanvas';
import {
  type CapKind,
  type Caps,
  GraphCaps,
  GraphCategories,
  PROJECT_FOCUS,
  projectLabels,
  topCategories,
  useOverlay,
} from '../notes/GraphOverlay';
import { type GraphProjectLabel, graphProjectLabels } from '../features/projects/api';
import { GraphSphere } from '../notes/GraphSphere';
import { GraphSearch, type GraphSearchHandle, type ResultRow } from '../notes/GraphSearch';
import { categoryColors, categoryOf, defaultShown, groupOf, type GroupId, GROUPS, hasSavedShown, loadShown, saveShown } from '../notes/groups';
import { computeLayout, loadPositions, type Pos, savePositions } from '../notes/layout';
import { type NewNote, NewNoteDialog } from '../notes/NewNoteDialog';
import type { LinkChoice } from '../notes/NoteEditor';
import { type ListRow, NoteList } from '../notes/NoteList';
import { type NoteMode, NotePanel } from '../notes/NotePanel';
import { foldersOf } from '../notes/paths';
import { matches, parseQuery, rank } from '../notes/search';
import { markWebglUnavailable, webglAvailable } from '../notes/sphereGl';
import { LinkResolver } from '../notes/wikilinks';
import { BarButton, PageNote, PhoneHead } from '../shell/phone/PhoneBar';
import { formatDate } from '../ui/datetime';
import { useDisplay } from '../ui/display';
import { PhoneChips, PhoneItem, usePart } from '../ui/phoneKit';
import { usePhone } from '../ui/usePhone';
import { useTurn } from '../ui/useTurn';
import '../notes/notes.css';

type View = 'graph' | 'list';
/** The graph as a turning sphere or flat (27/11/2026: both, with a switch). */
type GraphMode = '3d' | '2d';

const VIEW_KEY = 'eve.brain.view';
const SORT_KEY = 'eve.brain.phoneSort';
const MODE_KEY = 'eve.brain.graphMode';
const PANEL_KEY = 'eve.brain.panel';
const PANEL_MIN = 300;
const PANEL_MAX = 680;
const NARROW = '(max-width: 900px)';
/** The list view does not lay out the graph (never changed: the canvas is not shown then). */
const NO_POSITIONS = new Map<string, Pos>();
/** Phone: how the list of notes can be ordered. */
const SORTS = ['recent', 'title', 'links'] as const;
type NoteSort = (typeof SORTS)[number];
const SORT_ICONS = { recent: Clock, title: ArrowDownAZ, links: Link2 } as const;
/** Timelapse: one more note every 0.16 s, as ma_nguon-mau. */
const TIMELAPSE_MS = 160;

function readStored<T>(key: string, check: (value: unknown) => T | null): T | null {
  try {
    return check(JSON.parse(localStorage.getItem(key) ?? 'null'));
  } catch {
    return null;
  }
}

function store(key: string, value: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // private window or full storage: the choice lasts until the page is reloaded
  }
}

function useNarrow(): boolean {
  const query = typeof window !== 'undefined' && window.matchMedia ? window.matchMedia(NARROW) : null;
  const [narrow, setNarrow] = useState(() => query?.matches ?? false);
  useEffect(() => {
    if (!query) return;
    const change = () => setNarrow(query.matches);
    query.addEventListener?.('change', change);
    return () => query.removeEventListener?.('change', change);
  }, [query]);
  return narrow;
}

/** What goes between [[ ]] for a note: its file name (its path when two share a name) and,
 * when the title reads differently, the title after "|" so the link shows it. */
function linkChoices(notes: readonly NoteSummary[]): LinkChoice[] {
  const stemOf = (path: string) => (path.split('/').pop() ?? path).replace(/\.md$/i, '');
  const count = new Map<string, number>();
  for (const n of notes) count.set(stemOf(n.path).toLowerCase(), (count.get(stemOf(n.path).toLowerCase()) ?? 0) + 1);
  return notes.map((n) => {
    const stem = stemOf(n.path);
    const target = (count.get(stem.toLowerCase()) ?? 0) > 1 ? n.path.replace(/\.md$/i, '') : stem;
    const title = n.title.replace(/[[\]|#^\n]/g, ' ').trim();
    return {
      target: title && title.toLowerCase() !== target.toLowerCase() ? `${target}|${title}` : target,
      title: n.title,
      path: n.path,
    };
  });
}

export function BrainPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const brain = useBrains().current.id;
  const narrow = useNarrow();
  const phone = usePhone();

  const [graph, setGraph] = useState<GraphData | null>(null);
  const topBar = useRef<HTMLDivElement>(null);
  const [topHeight, setTopHeight] = useState(0);
  const [notes, setNotes] = useState<NoteSummary[]>([]);
  const [loadError, setLoadError] = useState(false);
  const [chosenView, setView] = useState<View>(
    () => readStored<View>(VIEW_KEY, (v) => (v === 'graph' || v === 'list' ? v : null)) ?? (narrow ? 'list' : 'graph'),
  );
  // Phone: the order of the list, from "⋯" (a computer sorts by the heads of the columns).
  const [sort, setSort] = useState<NoteSort>(() => readStored(SORT_KEY, (v) => SORTS.find((s) => s === v) ?? null) ?? 'recent');
  // Settings > Display can turn the graph off for every device: then only the list shows.
  const graphOff = useDisplay().prefs.graph === false;
  const view: View = graphOff ? 'list' : chosenView;
  const [overlay, setOverlay] = useOverlay();
  const [focusPick, setFocus] = useState<string | null>(null);
  const [caps, setCaps] = useState<Caps | null>(null);
  const [projects, setProjects] = useState<GraphProjectLabel[]>([]);
  const [timelapse, setTimelapse] = useState<{ order: string[]; shown: number } | null>(null);
  const [graphMode, setGraphMode] = useState<GraphMode>(
    () => readStored<GraphMode>(MODE_KEY, (v) => (v === '3d' || v === '2d' ? v : null)) ?? '3d',
  );
  // No WebGL (or it stopped): the flat graph, and the 3D button says why it is off.
  const [can3d, setCan3d] = useState(webglAvailable);
  const sphere = graphMode === '3d' && can3d;
  const [picked, setPicked] = useState<Set<GroupId>>(loadShown);
  // False until the owner picks groups (now or on an earlier visit): the defaults then follow
  // what this Brain holds (QA3-005).
  const [chose, setChose] = useState(hasSavedShown);
  /** The note asked for is not there any more; ``open``: its history is shown (QA2-14). */
  const [gone, setGone] = useState<{ path: string; open: boolean } | null>(null);
  // "Hoàn tác" for the note just deleted: the commit to undo and the note to open again.
  const [undoDelete, setUndoDelete] = useState<{ sha: string; path: string; text: string } | null>(null);
  const [query, setQuery] = useState('');
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  /** Phone: the search box of the top bar is open. */
  const [finding, setFinding] = useState(false);
  const [note, setNote] = useState<Note | null>(null);
  const [mode, setMode] = useState<NoteMode>('view');
  const [panel, setPanel] = useState(() =>
    readStored(PANEL_KEY, (v) => {
      const raw = v as { open?: unknown; width?: unknown } | null;
      return raw && typeof raw.width === 'number'
        ? { open: raw.open !== false, width: Math.min(PANEL_MAX, Math.max(PANEL_MIN, raw.width)) }
        : null;
    }) ?? { open: true, width: 420 },
  );
  const [creating, setCreating] = useState<{ fromLink?: string } | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const canvas = useRef<GraphCanvasHandle>(null);
  const search = useRef<GraphSearchHandle>(null);
  const flushRef = useRef<(() => Promise<void>) | null>(null);
  const searchSeq = useRef(0);
  const reloadTimer = useRef<number | null>(null);

  const reload = useCallback(async () => {
    try {
      const [g, list] = await Promise.all([getGraph(), listNotes()]);
      setGraph(g);
      setNotes(list);
      setLoadError(false);
    } catch {
      setLoadError(true);
    }
  }, []);

  useEffect(() => {
    let live = true;
    Promise.all([getGraph(), listNotes()]).then(
      ([g, list]) => {
        if (!live) return;
        setGraph(g);
        setNotes(list);
      },
      () => {
        if (live) setLoadError(true);
      },
    );
    return () => {
      live = false;
      if (reloadTimer.current !== null) window.clearTimeout(reloadTimer.current);
    };
  }, []);

  // How many Trợ lý, Kỹ năng and Quy trình the brain has (the strip over the graph).
  useEffect(() => {
    if (view !== 'graph') return;
    let live = true;
    Promise.all([listAgents(), listSkills(), listWorkflows()]).then(
      ([a, sk, wf]) => live && setCaps({ agents: a.agents.length, skills: sk.length, workflows: wf.length }),
      () => live && setCaps(null),
    );
    // The projects' labels (Trung 06/12, 2E): their linked notes light up on a click.
    graphProjectLabels().then(
      (rows) => live && setProjects(rows),
      () => live && setProjects([]),
    );
    return () => {
      live = false;
    };
  }, [view, brain]);

  /** After a save the links may have changed: refresh the graph once the typing settles. */
  const reloadSoon = useCallback(() => {
    if (reloadTimer.current !== null) window.clearTimeout(reloadTimer.current);
    reloadTimer.current = window.setTimeout(() => {
      reloadTimer.current = null;
      void reload();
    }, 1500);
  }, [reload]);

  // ---- derived data ------------------------------------------------------------------------
  const paths = useMemo(() => notes.map((n) => n.path), [notes]);
  const byPath = useMemo(() => new Map(notes.map((n) => [n.path, n])), [notes]);
  const colors = useMemo(() => categoryColors(paths), [paths]);
  const colorOf = useCallback((path: string) => colors.get(categoryOf(path)) ?? 0, [colors]);
  const resolver = useMemo(() => new LinkResolver(paths, new Map(notes.map((n) => [n.path, n.title]))), [paths, notes]);
  const degree = useMemo(() => {
    const out = new Map<string, number>();
    for (const e of graph?.edges ?? []) {
      out.set(e.source, (out.get(e.source) ?? 0) + 1);
      out.set(e.target, (out.get(e.target) ?? 0) + 1);
    }
    return out;
  }, [graph]);

  const counts = useMemo(() => {
    const out = new Map<GroupId, number>();
    for (const n of graph?.nodes ?? []) if (!n.missing) out.set(groupOf(n.id), (out.get(groupOf(n.id)) ?? 0) + 1);
    return out;
  }, [graph]);

  const shown = useMemo(() => (chose ? picked : defaultShown(counts)), [chose, picked, counts]);

  // The graph shows the chosen groups; a missing note is drawn when a shown note links to it.
  const { nodes, links } = useMemo(() => {
    const all = graph?.nodes ?? [];
    const visible = new Set(all.filter((n) => !n.missing && shown.has(groupOf(n.id))).map((n) => n.id));
    for (const e of graph?.edges ?? []) {
      if (visible.has(e.source) && e.target.startsWith('missing:')) visible.add(e.target);
    }
    const list: GraphNodeView[] = all
      .filter((n) => visible.has(n.id))
      .map((n) => ({
        id: n.id,
        title: n.title,
        group: groupOf(n.id, n.missing),
        color: n.missing ? 0 : colorOf(n.id),
        missing: n.missing,
        degree: degree.get(n.id) ?? 0,
      }));
    const index = new Map(list.map((n, i) => [n.id, i]));
    const pairs: [number, number][] = [];
    for (const e of graph?.edges ?? []) {
      const a = index.get(e.source);
      const b = index.get(e.target);
      if (a !== undefined && b !== undefined) pairs.push([a, b]);
    }
    return { nodes: list, links: pairs };
  }, [graph, shown, colorOf, degree]);

  // Positions: remembered in this browser (round 9, G4); new notes are placed by the layout.
  const stored = useRef<{ brain: string; map: Map<string, Pos> } | null>(null);
  if (stored.current?.brain !== brain) stored.current = { brain, map: loadPositions(brain) };
  // Only the graph view needs positions; the list never runs the layout.
  const graphView = view === 'graph';
  const positions = useMemo(
    () => (graphView ? computeLayout({ ids: nodes.map((n) => n.id), links }, stored.current?.map) : NO_POSITIONS),
    [graphView, nodes, links],
  );
  const remember = useCallback(() => {
    const known = stored.current;
    if (!known) return;
    for (const [id, p] of positions) known.map.set(id, p);
    savePositions(brain, known.map);
  }, [brain, positions]);
  useEffect(() => {
    if (nodes.length) remember();
  }, [nodes.length, remember]);

  const parsed = useMemo(() => parseQuery(query), [query]);
  const searching = parsed.words.length > 0 || parsed.tags.length > 0;
  const searchable = useMemo(
    () => notes.map((n) => ({ id: n.path, title: n.title, tags: n.tags })),
    [notes],
  );
  // A folder or project label picked to light up its notes; once they are gone it lights nothing.
  const inFocus = useMemo(() => {
    if (focusPick === null) return null;
    if (focusPick.startsWith(PROJECT_FOCUS)) {
      const project = projects.find((p) => `${PROJECT_FOCUS}${p.id}` === focusPick);
      if (!project) return () => false;
      const linked = new Set(project.notes);
      return (path: string) => linked.has(path) || path.startsWith(project.folder);
    }
    return (path: string) => categoryOf(path) === focusPick;
  }, [focusPick, projects]);
  const focus = useMemo(
    () => (inFocus !== null && nodes.some((n) => !n.missing && inFocus(n.id)) ? focusPick : null),
    [inFocus, focusPick, nodes],
  );
  const lit = useMemo(() => {
    if (!searching && focus === null) return null;
    const tagsOf = new Map((graph?.nodes ?? []).map((n) => [n.id, n.tags]));
    return new Set(
      nodes
        .filter((n) => focus === null || (!n.missing && inFocus !== null && inFocus(n.id)))
        .filter((n) => !searching || matches({ id: n.id, title: n.title, tags: tagsOf.get(n.id) ?? [] }, parsed))
        .map((n) => n.id),
    );
  }, [searching, focus, inFocus, nodes, graph, parsed]);

  // ---- over the graph: folder labels, capability strip, timelapse ---------------------------
  const categories = useMemo(
    () =>
      topCategories(
        nodes.filter((n) => !n.missing).map((n) => n.id),
        (key) => colors.get(key) ?? 0,
        t('sb.graph.root'),
      ),
    [nodes, colors, t],
  );
  const projectItems = useMemo(
    () =>
      projectLabels(
        projects,
        nodes.filter((n) => !n.missing).map((n) => n.id),
      ),
    [projects, nodes],
  );
  const playing = timelapse !== null;
  useEffect(() => {
    if (!playing) return;
    const timer = window.setInterval(() => {
      setTimelapse((tl) => (tl === null || tl.shown >= tl.order.length ? null : { ...tl, shown: tl.shown + 1 }));
    }, TIMELAPSE_MS);
    return () => window.clearInterval(timer);
  }, [playing]);
  const startTimelapse = useCallback(async () => {
    try {
      const made = await getGraphTimeline();
      const order = nodes
        .filter((n) => !n.missing)
        .map((n) => n.id)
        .sort((a, b) => (made[a] ?? 0) - (made[b] ?? 0) || a.localeCompare(b));
      setTimelapse({ order, shown: 0 });
    } catch {
      setMessage(t('sb.graph.timelapseFail'));
    }
  }, [nodes, t]);
  /** While the timelapse plays: only the notes made so far, and links whose two ends are there. */
  const drawn = useMemo(() => {
    if (!timelapse) return { nodes, links };
    const keep = new Set(timelapse.order.slice(0, timelapse.shown));
    const index = new Map<number, number>();
    const list = nodes.filter((n, i) => {
      if (!keep.has(n.id)) return false;
      index.set(i, index.size);
      return true;
    });
    const pairs: [number, number][] = [];
    for (const [a, b] of links) {
      const x = index.get(a);
      const y = index.get(b);
      if (x !== undefined && y !== undefined) pairs.push([x, y]);
    }
    return { nodes: list, links: pairs };
  }, [timelapse, nodes, links]);
  const openCaps = (kind: CapKind) => void navigate(kind === 'skills' ? '/skills' : kind === 'workflows' ? '/partners?tab=workflows' : '/partners');
  const results: ResultRow[] = useMemo(
    () => rank(searchable, query).map((r) => ({ id: r.id, title: r.title, path: r.id, color: colorOf(r.id) })),
    [searchable, query, colorOf],
  );

  const rowOf = useCallback(
    (n: NoteSummary): ListRow => ({
      path: n.path,
      title: n.title,
      group: groupOf(n.path),
      color: colorOf(n.path),
      tags: n.tags,
      modifiedAt: n.modified_at,
      links: degree.get(n.path) ?? 0,
    }),
    [colorOf, degree],
  );
  const rows: ListRow[] = useMemo(
    () =>
      notes
        .filter((n) => shown.has(groupOf(n.path)))
        .filter((n) => !searching || matches({ id: n.path, title: n.title, tags: n.tags }, parsed))
        .map(rowOf),
    [notes, shown, searching, parsed, rowOf],
  );

  const choices = useMemo(() => linkChoices(notes), [notes]);
  const knownTags = useMemo(() => [...new Set(notes.flatMap((n) => n.tags))].sort((a, b) => a.localeCompare(b, 'vi')), [notes]);
  const folders = useMemo(() => foldersOf(paths), [paths]);
  const taken = useMemo(() => new Set(paths), [paths]);
  const titleOf = useCallback((path: string) => byPath.get(path)?.title ?? path, [byPath]);

  // ---- opening notes -----------------------------------------------------------------------
  const inAddress = useRef<string | null>(null);
  useEffect(() => {
    inAddress.current = params.get('note');
  }, [params]);
  /** Put a note that was just read in the panel, and its path in the address. */
  const show = useCallback(
    (next: Note) => {
      setNote(next);
      setMessage(null);
      setPanel((p) => {
        const value = { ...p, open: true };
        store(PANEL_KEY, value);
        return value;
      });
      // On a phone the note is a screen of its own: the phone's Back returns to the list.
      // A link to the note already has it there: a second entry would make that Back do nothing.
      if (inAddress.current !== next.path) setParams(new URLSearchParams({ note: next.path }), { replace: !phone });
      canvas.current?.reveal(next.path);
    },
    [setParams, phone],
  );
  const failed = useCallback(
    (error: unknown, path: string) => {
      const missing = error instanceof ApiError && error.status === 404;
      setGone(missing ? { path, open: false } : null);
      setMessage(missing ? t('sb.error.gone') : t('sb.error.open'));
    },
    [t],
  );
  /** Which note was asked for last: an older answer does not replace it (DEV4-05). */
  const noteTurn = useTurn();
  const open = useCallback(
    async (path: string) => {
      const mine = noteTurn();
      await flushRef.current?.();
      try {
        const next = await readNote(path);
        if (mine()) show(next);
      } catch (error) {
        if (mine()) failed(error, path);
      }
    },
    [noteTurn, show, failed],
  );

  // Deep link: /brain?note=<path> (Overview, the chat's right column, a reload).
  const linked = params.get('note');
  useEffect(() => {
    if (!linked || linked === note?.path) return;
    let live = true;
    const mine = noteTurn();
    readNote(linked).then(
      (next) => {
        if (live && mine()) show(next);
      },
      (error: unknown) => {
        if (live && mine()) failed(error, linked);
      },
    );
    return () => {
      live = false;
    };
    // Only when the address names another note.
  }, [linked]); // eslint-disable-line react-hooks/exhaustive-deps

  function select(id: string) {
    if (id.startsWith('missing:')) {
      const target = nodes.find((n) => n.id === id)?.title ?? id.slice('missing:'.length);
      setCreating({ fromLink: target });
      return;
    }
    void open(id);
  }

  const wiki: WikiLinks = useMemo(
    () => ({
      open: (target: string) => {
        const path = resolver.resolve(target);
        if (path) void open(path);
        else setCreating({ fromLink: target });
      },
      missing: (target: string) => resolver.resolve(target) === null,
    }),
    [resolver, open],
  );

  async function create(made: NewNote) {
    try {
      await saveNote(made.path, '', { title: made.title }, null, { create: true });
    } catch (err) {
      // Made a moment ago elsewhere: refresh the names so the dialog offers a free one.
      if (err instanceof ApiError && err.status === 409) void reload();
      throw err;
    }
    setCreating(null);
    await reload();
    setMode('edit');
    await open(made.path);
  }

  async function daily(made: NewNote) {
    try {
      if (!taken.has(made.path)) await saveNote(made.path, '', { title: made.title }, null, { create: true });
    } catch (err) {
      // Today's journal exists already (made on another device): open it.
      if (!(err instanceof ApiError && err.status === 409)) throw err;
    }
    setCreating(null);
    await reload();
    setMode('edit');
    await open(made.path);
  }

  async function remove(target: Note) {
    if (!(await confirm({ body: t('sb.note.confirmDelete', { title: target.title }), tone: 'danger' }))) return;
    try {
      const done = await deleteNote(target.path);
      setNote(null);
      setParams(new URLSearchParams(), { replace: true });
      const text = t('sb.note.deleted', { title: target.title });
      setMessage(text);
      setUndoDelete(done?.commit ? { sha: done.commit, path: target.path, text } : null);
      await reload();
    } catch {
      setMessage(t('sb.error.delete'));
    }
  }

  /** "Hoàn tác" after a delete: undo that commit and open the note again (QA3-004). */
  async function restoreDeleted() {
    const last = undoDelete;
    if (!last) return;
    setUndoDelete(null);
    try {
      await revertCommit(last.sha);
      await reload();
      await open(last.path);
      setMessage(t('sb.note.restored'));
    } catch {
      setMessage(t('sb.error.restore'));
    }
  }

  /** Brought back from its history: list it and open it again. */
  async function restoredGone(path: string) {
    setGone(null);
    await reload();
    await open(path);
    setMessage(t('sb.note.restored'));
  }

  async function askEve(target: Note) {
    await flushRef.current?.();
    void navigate(`/chat?note=${encodeURIComponent(target.path)}`);
  }

  function togglePanel(open?: boolean) {
    setPanel((p) => {
      const value = { ...p, open: open ?? !p.open };
      store(PANEL_KEY, value);
      return value;
    });
  }

  /** Phone: back from a note to the list. */
  async function leaveNote() {
    noteTurn(); // a note still being read does not open after all
    await flushRef.current?.();
    setParams(new URLSearchParams(), { replace: true });
  }

  function changeView(next: View) {
    setView(next);
    store(VIEW_KEY, next);
  }

  function changeMode(next: GraphMode) {
    setGraphMode(next);
    store(MODE_KEY, next);
  }

  const lose3d = useCallback(() => {
    markWebglUnavailable();
    setCan3d(false);
  }, []);

  function toggleGroup(group: GroupId) {
    // From what is on screen now (the defaults may have added "Khác").
    const next = new Set(shown);
    if (next.has(group)) next.delete(group);
    else next.add(group);
    saveShown(next);
    setPicked(next);
    setChose(true);
  }

  async function searchContent() {
    const q = query.trim();
    if (!q) return;
    const seq = ++searchSeq.current;
    try {
      const found = await searchNotes(q);
      if (seq === searchSeq.current) setHits(found);
    } catch {
      if (seq === searchSeq.current) setMessage(t('sb.error.search'));
    }
  }

  // "/" anywhere on the page goes to the search box (not while typing somewhere else).
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey) return;
      const target = event.target as HTMLElement | null;
      if (target?.closest('input, textarea, select, [contenteditable="true"]')) return;
      event.preventDefault();
      search.current?.focus();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  // Resizing the note panel: drag the gutter, or arrow keys on it.
  function resize(width: number) {
    setPanel((p) => {
      const value = { ...p, width: Math.min(PANEL_MAX, Math.max(PANEL_MIN, width)) };
      store(PANEL_KEY, value);
      return value;
    });
  }
  const gutter = {
    onPointerDown(event: React.PointerEvent<HTMLDivElement>) {
      event.preventDefault();
      const startX = event.clientX;
      const start = panel.width;
      const move = (e: PointerEvent) => resize(start - (e.clientX - startX));
      const up = () => {
        window.removeEventListener('pointermove', move);
        window.removeEventListener('pointerup', up);
      };
      window.addEventListener('pointermove', move);
      window.addEventListener('pointerup', up);
    },
    onKeyDown(event: React.KeyboardEvent<HTMLDivElement>) {
      const step = event.key === 'ArrowLeft' ? 16 : event.key === 'ArrowRight' ? -16 : 0;
      if (!step) return;
      event.preventDefault();
      resize(panel.width + step);
    },
  };

  // The folder labels sit under the search bar, whose height changes with the chips and the
  // width (they were hidden under it when the bar wrapped).
  useEffect(() => {
    const bar = topBar.current;
    if (!bar || typeof ResizeObserver === 'undefined') return;
    const watch = new ResizeObserver(() => setTopHeight(Math.ceil(bar.getBoundingClientRect().height)));
    watch.observe(bar);
    return () => watch.disconnect();
  }, [view]);

  const panelOpen = panel.open;
  const noteShown = panelOpen && note !== null;
  const realNodes = nodes.filter((n) => !n.missing).length;

  function changeQuery(q: string) {
    setQuery(q);
    setHits(null);
    searchSeq.current++;
  }

  const head = (
    <div className="sb-top" ref={topBar}>
      <GraphSearch
        ref={search}
        query={query}
        onQuery={changeQuery}
        results={results}
        hits={hits}
        onSearchContent={() => void searchContent()}
        onOpen={(path) => void open(path)}
        shown={shown}
        onToggleGroup={toggleGroup}
        counts={counts}
      />
      <div className="sb-top-tools">
        {!graphOff && (
          <span className="pill-seg sb-seg" role="group" aria-label={t('sb.view.label')}>
            <button type="button" aria-pressed={view === 'graph'} onClick={() => changeView('graph')}>
              <Waypoints aria-hidden="true" />
              {t('sb.view.graph')}
            </button>
            <button type="button" aria-pressed={view === 'list'} onClick={() => changeView('list')}>
              <List aria-hidden="true" />
              {t('sb.view.list')}
            </button>
          </span>
        )}
        <button
          type="button"
          className="ibtn sb-panel-btn"
          aria-pressed={panelOpen}
          aria-label={panelOpen ? t('sb.panel.close') : t('sb.panel.open')}
          title={panelOpen ? t('sb.panel.close') : t('sb.panel.open')}
          onClick={() => togglePanel()}
        >
          <PanelRight aria-hidden="true" />
        </button>
      </div>
    </div>
  );

  const drawing = sphere ? (
      <GraphSphere
        ref={canvas}
        nodes={drawn.nodes}
        links={drawn.links}
        positions={positions}
        selected={note?.path ?? null}
        matches={lit}
        label={t('sb.graph.label', { notes: realNodes, links: links.length })}
        onSelect={select}
        onMoved={remember}
        onUnavailable={lose3d}
      />
    ) : (
      <GraphCanvas
        ref={canvas}
        nodes={drawn.nodes}
        links={drawn.links}
        positions={positions}
        selected={note?.path ?? null}
        matches={lit}
        label={t('sb.graph.label', { notes: realNodes, links: links.length })}
        onSelect={select}
        onMoved={remember}
      />
    );
  const messages = (
    <>
      {loadError && (
        <Said>
          <p className="sb-problem sb-float" role="alert">
            {t('sb.error.load')}{' '}
            <button type="button" className="secondary" onClick={() => void reload()}>
              {t('sb.error.retry')}
            </button>
          </p>
        </Said>
      )}
      {message && (
        <Said>
          <p className="sb-message sb-float" role="status">
            {message}
            {undoDelete && message === undoDelete.text && (
              <>
                {' '}
                <button type="button" className="secondary btn-sm" onClick={() => void restoreDeleted()}>
                  {t('sb.note.undo')}
                </button>
              </>
            )}
            {gone && message === t('sb.error.gone') && (
              <>
                {' '}
                <button type="button" className="secondary btn-sm" onClick={() => setGone({ ...gone, open: true })}>
                  {t('sb.history.see')}
                </button>
              </>
            )}
          </p>
        </Said>
      )}
      {gone?.open && (
        <DeletedNote path={gone.path} onRestored={() => void restoredGone(gone.path)} onClose={() => setGone({ ...gone, open: false })} />
      )}
    </>
  );
  const notePanel = note && (
    <NotePanel
      brain={brain}
      note={note}
      modifiedAt={byPath.get(note.path)?.modified_at}
      folder={categoryOf(note.path)}
      color={colorOf(note.path)}
      mode={mode}
      onMode={setMode}
      wiki={wiki}
      choices={choices}
      knownTags={knownTags}
      titleOf={titleOf}
      onOpen={(path) => void open(path)}
      onSaved={(saved) => {
        setNote(saved);
        reloadSoon();
      }}
      onDelete={(target) => void remove(target)}
      onAskEve={(target) => void askEve(target)}
      onClose={() => (phone ? void leaveNote() : togglePanel(false))}
      flushRef={flushRef}
    />
  );
  const dialog = creating && (
    <NewNoteDialog
      fromLink={creating.fromLink}
      folders={folders}
      taken={taken}
      onCreate={create}
      onDaily={daily}
      onClose={() => setCreating(null)}
    />
  );

  if (phone) {
    if (linked && note && linked === note.path) {
      return (
        <section className="page sb-ph" aria-label={t('sb.title')}>
          {messages}
          {notePanel}
          {dialog}
        </section>
      );
    }
    const typed = query.trim();
    return (
      <section className={`page sb-ph${view === 'graph' ? ' is-graph' : ''}`} aria-label={t('sb.title')}>
        <PhoneHead
          search={{
            value: query,
            onChange: changeQuery,
            label: t('sb.search.label'),
            // On the graph what is found lights up while typing; the text of the notes is searched in the list.
            onSubmit: view === 'list' ? () => void searchContent() : undefined,
            onOpen: setFinding,
          }}
          menu={
            view === 'graph'
              ? [
                  {
                    icon: Globe,
                    label: t('sb.graph.mode3d'),
                    sub: can3d ? undefined : t('sb.graph.no3d'),
                    checked: sphere,
                    disabled: !can3d,
                    onSelect: () => changeMode('3d'),
                  },
                  { icon: Network, label: t('sb.graph.mode2d'), checked: !sphere, onSelect: () => changeMode('2d') },
                  '-',
                  playing
                    ? { icon: Square, label: t('sb.graph.timelapseStop'), onSelect: () => setTimelapse(null) }
                    : { icon: Clock, label: t('sb.graph.timelapse'), onSelect: () => void startTimelapse() },
                  // What the strip over the graph shows on a computer.
                  ...(caps
                    ? [
                        { heading: t('sb.graph.caps') },
                        { icon: Bot, label: t('sb.phone.cap', { name: t('sb.graph.agents'), count: caps.agents }), onSelect: () => openCaps('agents') },
                        { icon: Sparkles, label: t('sb.phone.cap', { name: t('sb.graph.skills'), count: caps.skills }), onSelect: () => openCaps('skills') },
                        { icon: Workflow, label: t('sb.phone.cap', { name: t('sb.graph.workflows'), count: caps.workflows }), onSelect: () => openCaps('workflows') },
                      ]
                    : []),
                ]
              : [
                  { heading: t('sb.phone.sort') },
                  ...SORTS.map((id) => ({
                    id,
                    icon: SORT_ICONS[id],
                    label: t(`sb.phone.sorts.${id}`),
                    checked: sort === id,
                    onSelect: () => {
                      setSort(id);
                      store(SORT_KEY, id);
                    },
                  })),
                ]
          }
        >
          <BarButton icon={Plus} main label={t('sb.create.title')} aria-haspopup="dialog" onClick={() => setCreating({})} />
        </PhoneHead>
        <PageNote>{t('sb.phone.note')}</PageNote>
        {!finding && !query && (
          <PhoneChips<GroupId>
            label={t('sb.groups.label')}
            value={[...shown]}
            onChange={toggleGroup}
            chips={GROUPS.filter((g) => (counts.get(g) ?? 0) > 0).map((g) => ({ id: g, label: t(`sb.groups.${g}`), count: counts.get(g) }))}
            end={
              graphOff ? undefined : (
                <BarButton
                  icon={view === 'graph' ? List : Waypoints}
                  className="quiet"
                  label={view === 'graph' ? t('sb.phone.list') : t('sb.phone.graph')}
                  onClick={() => changeView(view === 'graph' ? 'list' : 'graph')}
                />
              )
            }
          />
        )}
        {view === 'graph' && typed && (
          <button type="button" className="ph-more top" onClick={() => changeView('list')}>
            <List aria-hidden="true" />
            {t('sb.phone.lit', { count: results.length })}
          </button>
        )}
        {messages}
        {view === 'graph' ? (
          <div className="sb-graph">
            {drawing}
            <div className="sb-controls">
              <button type="button" className="sb-ctl" aria-label={t('sb.graph.zoomIn')} onClick={() => canvas.current?.zoom(1.25)}>
                <Plus aria-hidden="true" />
              </button>
              <button type="button" className="sb-ctl" aria-label={t('sb.graph.zoomOut')} onClick={() => canvas.current?.zoom(0.8)}>
                <Minus aria-hidden="true" />
              </button>
              <button type="button" className="sb-ctl" aria-label={t('sb.graph.fit')} onClick={() => canvas.current?.fit()}>
                <Maximize2 aria-hidden="true" />
              </button>
            </div>
            <p className="sb-stats">
              {playing
                ? t('sb.graph.stats', { notes: drawn.nodes.length, links: drawn.links.length })
                : t('sb.graph.stats', { notes: realNodes, links: links.length })}
            </p>
          </div>
        ) : (
          <PhoneNotes
            rows={typed ? results.flatMap((r) => byPath.get(r.id) ?? []).map(rowOf) : rows}
            sort={typed ? null : sort}
            onOpen={(path) => void open(path)}
            empty={
              !graph && !loadError ? (
                t('common.loading')
              ) : notes.length === 0 ? (
                <>
                  {t('sb.empty')}
                  <button type="button" onClick={() => setCreating({})}>
                    {t('sb.create.first')}
                  </button>
                </>
              ) : typed ? (
                t('sb.search.noneByName')
              ) : (
                t('sb.list.empty')
              )
            }
          />
        )}
        {view === 'list' && typed && !hits && (
          <button type="button" className="ph-more" onClick={() => void searchContent()}>
            <FileSearch aria-hidden="true" />
            {t('sb.search.inContent', { query: typed })}
          </button>
        )}
        {view === 'list' && typed && hits && (
          <>
            <h2 className="ph-h">{t('sb.phone.inContent')}</h2>
            {hits.length === 0 ? (
              <p className="ph-empty">{t('sb.search.noneInContent')}</p>
            ) : (
              <ul className="ph-list">
                {hits.map((hit) => (
                  <PhoneItem
                    key={hit.path}
                    mark={<FileText aria-hidden="true" className="quiet" />}
                    title={hit.title || hit.path}
                    sub={hit.snippet || hit.path}
                    onOpen={() => void open(hit.path)}
                  />
                ))}
              </ul>
            )}
          </>
        )}
        {dialog}
      </section>
    );
  }

  return (
    <div
      className="sb"
      data-view={view}
      data-panel={panelOpen ? 'open' : 'closed'}
      data-note={noteShown ? 'open' : undefined}
      style={
        {
          '--sb-panel': `${panel.width}px`,
          ...(topHeight > 0 ? { '--sb-top-h': `${topHeight}px` } : {}),
        } as CSSProperties
      }
    >
      <section className="sb-main" aria-label={t('sb.title')}>
        {head}
        {messages}
        {graph && notes.length === 0 && !loadError && (
          <div className="sb-empty">
            <p>{t('sb.empty')}</p>
            <button type="button" onClick={() => setCreating({})}>
              <FilePlus2 aria-hidden="true" />
              {t('sb.create.first')}
            </button>
          </div>
        )}
        {view === 'graph' ? (
          <div className="sb-graph">
            {drawing}
            {overlay && !playing && (
              <>
                <GraphCategories items={categories} projects={projectItems} focus={focus} onFocus={setFocus} />
                <GraphCaps caps={caps} onOpen={openCaps} />
              </>
            )}
            <div className="sb-controls">
              <button
                type="button"
                className="sb-ctl"
                aria-pressed={!overlay}
                aria-label={overlay ? t('sb.graph.overlayHide') : t('sb.graph.overlayShow')}
                title={overlay ? t('sb.graph.overlayHide') : t('sb.graph.overlayShow')}
                onClick={() => setOverlay(!overlay)}
              >
                {overlay ? <Eye aria-hidden="true" /> : <EyeOff aria-hidden="true" />}
              </button>
              <button
                type="button"
                className="sb-ctl"
                aria-pressed={playing}
                aria-label={playing ? t('sb.graph.timelapseStop') : t('sb.graph.timelapse')}
                title={playing ? t('sb.graph.timelapseStop') : t('sb.graph.timelapse')}
                onClick={() => (playing ? setTimelapse(null) : void startTimelapse())}
              >
                {playing ? <Square aria-hidden="true" /> : <Clock aria-hidden="true" />}
              </button>
              <span className="sb-mode" role="group" aria-label={t('sb.graph.mode')}>
                <button
                  type="button"
                  className="sb-ctl"
                  aria-pressed={sphere}
                  aria-label={t('sb.graph.mode3d')}
                  title={can3d ? t('sb.graph.mode3d') : t('sb.graph.no3d')}
                  disabled={!can3d}
                  onClick={() => changeMode('3d')}
                >
                  3D
                </button>
                <button
                  type="button"
                  className="sb-ctl"
                  aria-pressed={!sphere}
                  aria-label={t('sb.graph.mode2d')}
                  title={t('sb.graph.mode2d')}
                  onClick={() => changeMode('2d')}
                >
                  2D
                </button>
              </span>
              <button type="button" className="sb-ctl" aria-label={t('sb.graph.zoomIn')} title={t('sb.graph.zoomIn')} onClick={() => canvas.current?.zoom(1.25)}>
                <Plus aria-hidden="true" />
              </button>
              <button type="button" className="sb-ctl" aria-label={t('sb.graph.zoomOut')} title={t('sb.graph.zoomOut')} onClick={() => canvas.current?.zoom(0.8)}>
                <Minus aria-hidden="true" />
              </button>
              <button type="button" className="sb-ctl" aria-label={t('sb.graph.fit')} title={t('sb.graph.fit')} onClick={() => canvas.current?.fit()}>
                <Maximize2 aria-hidden="true" />
              </button>
              <button type="button" className="sb-ctl" aria-label={t('sb.create.title')} title={t('sb.create.title')} onClick={() => setCreating({})}>
                <FilePlus2 aria-hidden="true" />
              </button>
            </div>
            <p className="sb-stats">
              {playing
                ? t('sb.graph.stats', { notes: drawn.nodes.length, links: drawn.links.length })
                : t('sb.graph.stats', { notes: realNodes, links: links.length })}
            </p>
          </div>
        ) : (
          <div className="sb-listview">
            <div className="sb-list-bar">
              <span className="sb-meta">{t('sb.list.count', { count: rows.length })}</span>
              {graphOff && <span className="sb-meta">{t('sb.graph.off')}</span>}
              <button type="button" className="secondary btn-sm" onClick={() => setCreating({})}>
                <FilePlus2 aria-hidden="true" />
                {t('sb.create.title')}
              </button>
            </div>
            <NoteList rows={rows} selected={note?.path ?? null} onOpen={(path) => void open(path)} />
          </div>
        )}
      </section>

      {panelOpen && (
        <div
          className="sb-gutter"
          role="separator"
          aria-orientation="vertical"
          aria-label={t('sb.panel.resize')}
          aria-valuemin={PANEL_MIN}
          aria-valuemax={PANEL_MAX}
          aria-valuenow={panel.width}
          tabIndex={0}
          {...gutter}
        />
      )}
      {panelOpen && (
        <div className="sb-side">
          {narrow && note && (
            <button type="button" className="secondary sb-back" onClick={() => togglePanel(false)}>
              <ArrowLeft aria-hidden="true" />
              {view === 'list' ? t('sb.panel.backList') : t('sb.panel.backGraph')}
            </button>
          )}
          {note ? (
            notePanel
          ) : (
            <p className="sb-pick">{t('sb.panel.pick')}</p>
          )}
        </div>
      )}

      {dialog}
    </div>
  );
}

/** Phone: the notes one under the other, in the chosen order (null: a search keeps its own). */
function PhoneNotes({
  rows,
  sort,
  empty,
  onOpen,
}: {
  rows: readonly ListRow[];
  sort: NoteSort | null;
  empty: ReactNode;
  onOpen: (path: string) => void;
}) {
  const { t } = useTranslation();
  const ordered = useMemo(() => {
    if (!sort) return rows;
    const first = {
      recent: (a: ListRow, b: ListRow) => (b.modifiedAt ?? '').localeCompare(a.modifiedAt ?? ''),
      links: (a: ListRow, b: ListRow) => b.links - a.links,
      title: () => 0,
    }[sort];
    return [...rows].sort((a, b) => first(a, b) || a.title.localeCompare(b.title, 'vi', { numeric: true, sensitivity: 'base' }));
  }, [rows, sort]);
  const { part, more } = usePart(ordered);
  if (part.length === 0) return <div className="ph-empty">{empty}</div>;
  return (
    <>
      <ul className="ph-list" aria-label={t('sb.list.caption', { count: rows.length })}>
        {part.map((row) => (
          <PhoneItem
            key={row.path}
            mark={<FileText aria-hidden="true" className="quiet" />}
            title={row.title}
            sub={[categoryOf(row.path) || t('sb.note.root'), row.modifiedAt ? formatDate(row.modifiedAt) : ''].filter(Boolean).join(' · ')}
            right={
              row.links > 0 ? (
                <span className="ph-val sb-ph-links">
                  <Link2 aria-hidden="true" />
                  <span className="visually-hidden">{t('sb.note.links', { count: row.links })}</span>
                  <span aria-hidden="true">{row.links}</span>
                </span>
              ) : undefined
            }
            onOpen={() => onOpen(row.path)}
          />
        ))}
      </ul>
      {more}
    </>
  );
}
