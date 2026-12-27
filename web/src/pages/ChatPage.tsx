// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The chat screen (M9 PR4, mockup v4): chats on the left in groups, the conversation in the
// middle with Markdown answers and message actions, and on the right what Eve is using. Both
// side columns can be resized or hidden; on a phone they open over the conversation.
import {
  Archive,
  Check,
  FileText,
  Folder,
  GitBranch,
  PanelLeft,
  PanelRight,
  Pencil,
  Pin,
  PinOff,
  Send,
  Square,
  X,
} from 'lucide-react';
import {
  type CSSProperties,
  type FormEvent,
  type KeyboardEvent,
  type ReactNode,
  createContext,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import { useTranslation } from 'react-i18next';
import { useLocation, useNavigate } from 'react-router';

import {
  ApiError,
  type ChatAttachment,
  type ChatMessage,
  type ChatReceipt,
  CHATS_PAGE,
  chatUsage,
  compactConversation,
  type ContextNote,
  type Conversation,
  currentCsrfToken,
  deleteConversation,
  type ProviderInfo,
  type Reroute,
  getConversation,
  listConversations,
  type PersonaProjectCount,
  personaProjectCounts,
  listProviders,
  listMessages,
  searchMessages,
  type SearchHit,
  undoReceipt,
  updateConversation,
  uploadAttachment,
} from '../api';
import { readNote, saveNote } from '../brainApi';
import { ChatList } from '../chat/ChatList';
import { ComposerPlus, isImageName } from '../chat/ComposerPlus';
import { DrawDialog } from '../chat/DrawDialog';
import { ChangesDialog, WorkFolderDialog } from '../chat/WorkDialogs';
import { attachChatRepo, type ChatRepo, detachChatRepo, listChatRepos } from '../features/github/api';
import { RepoDialog } from '../features/github/RepoDialog';
import { createEmptyChat, getWorkFolder, pinWorkFolder, unpinWorkFolder, type WorkFolder } from '../chat/workApi';
import { MicButton } from '../features/voice/MicButton';
import { autoRead } from '../features/voice/speaker';
import { ComposerTools, contextTokens, type Effort, isEffort } from '../chat/ComposerTools';
import { ContextPanel } from '../chat/ContextPanel';
import { LocalAsk, LocalBack } from '../chat/LocalSwitch';
import { errorReason, errorText } from '../chat/MessageFooter';
import { exportChat } from '../chat/export';
import { ChatPhoneBar, type PersonaBar, type PersonaTab } from '../chat/ChatPhoneBar';
import { type ChatScope, ProjectScope } from '../chat/ProjectScope';
import { latestContext, latestHelp, notePathFor, toolsUsed } from '../chat/groups';
import { type LiveTool, type MessageLook, MessageView } from '../chat/MessageView';
import type { PlanItem } from '../chat/PlanCard';
import type { RowAction } from '../chat/RowMenu';
import { type Asked, keepUnsent, takeUnsent, useAsked } from '../chat/lost';
import { ChatSocket, type ConnectionState, type ServerEvent, type ToolMode } from '../chat/socket';
import { useColumns } from '../chat/useColumns';
import { useSuggest, useSuggestSwitch } from '../chat/useSuggest';
import { createProject, listProjects, moveChat, type Project } from '../features/projects/api';
import {
  type ChatResonance,
  chatResonance,
  GOALS_CHANGED,
  pursueMessage,
  react,
  sendFeedback,
} from '../features/resonance/api';
import type { MessageResonanceProps } from '../features/resonance/MessageResonance';
import type { PursueMessageProps } from '../features/resonance/PursueMessage';
import { createCard } from '../features/tasks/api';
import { EveSymbol } from '../shell/Logo';
import { Said } from '../ui/Sheet';
import { onSeenAgain } from '../ui/seen';
import { usePhone } from '../ui/usePhone';
import { useTurn } from '../ui/useTurn';
import { openBrain, withoutBrain } from '../brains/api';
import { useBrainsOptional } from '../brains/BrainsContext';
import { setShownChat } from '../pwa/presence';
import {
  type CommandName,
  ARG_COMMANDS,
  filterSlash,
  SESSION_COMMANDS,
  SYSTEM_COMMANDS,
  leadingCommand,
  type SlashItem,
  SlashMenu,
  slashToken,
  useSlashItems,
} from '../chat/SlashMenu';
import '../chat/chat.css';

interface Pending {
  text: string;
  compacting: boolean;
  tools: LiveTool[];
  context: ContextNote[];
  /** Another card answers than the chat's first one, and why (EVE-100). */
  reroute: Reroute[];
  /** Changes tools made so far; "Hoàn tác" shows once the answer is stored (v0.0.3 B3). */
  receipts: ChatReceipt[];
  startedAt: string;
  /** More words may go into this answer while it runs (ChatGPT through Codex, 5C). */
  steerable?: boolean;
  /** The chat this answer belongs to (from ``start``); words are added only from that chat. */
  conversationId?: string;
  /** A passing note about the connection (``reconnecting``, ``https``). */
  notice?: string | null;
  /** Pictures tools drew so far (5D). */
  images: ChatAttachment[];
  /** The checklist of "Kế hoạch việc dài" so far (v0.1.0). */
  plan?: PlanItem[];
  /** Guide files used for this answer (v0.1.0). */
  help?: { file: string; title: string; headings: string[] }[];
  /** The connection it came over is gone; the server is asked what became of it. */
  lost?: boolean;
}

/** A chat's id in a link. */
const LINKED_CHAT = /^[0-9a-f]{16,32}$/;

/** A question on its way, with what goes back in the box if it never reached Eve. */
interface Sent extends Asked {
  /** The Trợ lý it was asked of. */
  persona: string | undefined;
  draft: string;
  files: StagedFile[];
}

/** A workflow run as it goes, in a workflow chat of the Trợ lý page (v0.0.3 A8). */
export interface WorkflowLive {
  number: number;
  steps: {
    i: number;
    name: string;
    status: 'waiting' | 'running' | 'done' | 'error';
    error?: string;
    verified?: boolean | null;
    attempts?: number;
  }[];
  finished: boolean;
}

/** What the Trợ lý page's own columns need from the chat in the middle. */
export interface PersonaView {
  chats: Conversation[];
  activeId: string | null;
  busy: boolean;
  open: (chat: Conversation | null) => void;
  /** Delete one chat for good (the Trợ lý list asks first; v0.1.15). */
  remove: (chat: Conversation) => void;
  /** The "..." menu of a row (v0.1.16 #18): the same actions as the main chat list. */
  act: (chat: Conversation, action: Exclude<RowAction, { type: 'rename' }>) => void;
  rename: (chat: Conversation, title: string) => Promise<boolean>;
  /** The active projects of the Brain, for "Chuyển vào dự án". */
  projects: Project[];
  /** The archived chats of this Trợ lý (loaded with the list). */
  archived: Conversation[];
  /** The project filter of an assistant's history (#15): null for every chat, 'none' for the
   * chats outside projects, else a project id. A new chat started meanwhile joins that project. */
  scopeProject: string | null;
  setScopeProject: (scope: string | null) => void;
  /** Load the chats, archived chats and projects again (after a change made on the side). */
  reload: () => Promise<void>;
  /** ``agent:<slug>`` and the like: whose history this is. */
  persona?: string;
  /** Per-project chat counts of this assistant over ALL its chats, from the server (QA W4);
   * null until loaded (or when the server cannot say): the page counts what it has. */
  counts: PersonaProjectCount[] | null;
  run: WorkflowLive | null;
  toolMode: ToolMode;
  onToolMode: (mode: ToolMode) => void;
  toolsEnabled: boolean;
  /** Close the list or the side panel where they lie over the chat (a phone, a narrow window). */
  close: () => void;
  /** The part of the side column a phone asked for ("Lịch sử", "Cài đặt trợ lý"). */
  sideTab: PersonaTab;
}

const PersonaViewContext = createContext<PersonaView | null>(null);

/** The chat's state for the columns a page puts around it (``list``, ``side``). */
export function usePersonaView(): PersonaView | null {
  return useContext(PersonaViewContext);
}

interface ChatPageProps {
  /** ``agent:<slug>``, ``workflow:<slug>`` or ``core``: the chats of one Trợ lý only. */
  persona?: string;
  /** An assistant's own tool use: a chat with it starts from this (v0.1.16 #14). */
  personaToolMode?: ToolMode;
  /** An assistant's own Model, shown under the chat box while the chat picked none (QA5-005). */
  personaModel?: { provider: string; model: string };
  /** The left column in place of the chat list (the Trợ lý list); reads usePersonaView(). */
  list?: ReactNode;
  /** The right column in place of "what Eve is using" (settings, chats, runs). */
  side?: ReactNode;
  /** Each new number opens the right column (on a phone, the sheet over the conversation). */
  sideRequest?: number;
  /** Shown in an empty chat instead of the usual welcome line. */
  welcome?: ReactNode;
  /** Bubbles with a picture beside each and the assistant's name (Trợ lý chats, v0.1.4). */
  look?: MessageLook;
  /** An answer finished: the page around may refresh its list (last activity, unread). */
  onActivity?: () => void;
  /** The Trợ lý page on a phone: whose chat it is, in the top bar, and the names of its two
   * columns, which open as sheets. */
  phone?: PersonaBar;
}

/** A file picked for the next question: uploading (att null, no error), ready, or refused. */
interface StagedFile {
  key: string;
  name: string;
  att: ChatAttachment | null;
  error: string | null;
  /** A picture (5D): shown as a small image from this tab's copy until it is sent. */
  image: boolean;
  preview: string | null;
}

/** As many files and pictures as one question takes on the server (MAX_FILES_PER_MESSAGE,
 * MAX_IMAGES_PER_MESSAGE). */
const MAX_FILES = 5;
const MAX_IMAGES = 4;

type ConfirmEvent = Extract<ServerEvent, { type: 'tool_confirm' }>;
type Panel = 'list' | 'side' | null;


/** How long the search box waits after the last key. */
const SEARCH_PAUSE_MS = 350;

const SCOPE_KEY = 'eve.chat.scope';
/** The project filter of one assistant's history (#15), per assistant. */
const PERSONA_SCOPE_KEY = 'eve.partners.projectFilter.';

function savedPersonaScope(persona: string | undefined): string | null {
  if (!persona?.startsWith('agent:')) return null;
  try {
    return localStorage.getItem(PERSONA_SCOPE_KEY + persona.slice(6)) || null;
  } catch {
    return null;
  }
}

/** The project menu's last choice in this browser; every chat when nothing is stored. */
function savedScope(): ChatScope {
  try {
    return localStorage.getItem(SCOPE_KEY) || 'all';
  } catch {
    return 'all';
  }
}

// v0.1.10: tablets too (≤ 1199 px, doc 06 breakpoints): three columns left the chat about 120 px wide at 1024 px.
const narrow = () => window.matchMedia?.('(max-width: 1199px)').matches ?? false;

const PASTE_TYPES: Record<string, string> = {
  'image/png': 'png',
  'image/jpeg': 'jpg',
  'image/webp': 'webp',
  'image/gif': 'gif',
};

/** A pasted screenshot often has no useful name: give it one with the right extension. */
function namedPaste(file: File, index: number): File {
  if (/\.[a-z0-9]{2,5}$/i.test(file.name)) return file;
  const ext = PASTE_TYPES[file.type];
  if (!ext) return file;
  return new File([file], `anh-dan-${Date.now()}-${index + 1}.${ext}`, { type: file.type });
}

/** The newest ``want`` chats, a page at a time; one that moved between two reads is listed once. */
async function readChats(
  want: number,
  read: (offset: number) => Promise<Conversation[]>,
): Promise<{ rows: Conversation[]; more: boolean }> {
  const pages = await Promise.all(Array.from({ length: want / CHATS_PAGE }, (_, i) => read(i * CHATS_PAGE)));
  const byId = new Map(pages.flat().map((c) => [c.id, c]));
  return { rows: [...byId.values()], more: (pages.at(-1)?.length ?? 0) >= CHATS_PAGE };
}

function newPending(): Pending {
  return {
    text: '',
    compacting: false,
    tools: [],
    context: [],
    reroute: [],
    receipts: [],
    startedAt: new Date().toISOString(),
    images: [],
  };
}

export function ChatPage({ persona, personaToolMode, personaModel, list, side, sideRequest = 0, welcome, look, onActivity, phone: bar }: ChatPageProps = {}) {
  const { t, i18n } = useTranslation();
  const phone = usePhone();
  const locale = i18n.language === 'vi' ? 'vi-VN' : 'en-US';
  const navigate = useNavigate();
  const location = useLocation();
  const [providers, setProviders] = useState<ProviderInfo[]>([]);
  /** The card picked in the chat box; '' picks the order of the Models page (EVE-100, D2).
   * null: nothing picked, so a new chat takes its project's card if it has one (D1). */
  const [provider, setProvider] = useState<string | null>(null);
  /** MAIN, the first card of the order of use, from the server. */
  const [defaultProvider, setDefaultProvider] = useState('');
  /** Connected cards, MAIN first, then the fallbacks (the Models page's order of use). */
  const [order, setOrder] = useState<string[]>([]);
  /** The failed answer whose "move to the cloud?" question got "Không" (B2). */
  const [askDismissed, setAskDismissed] = useState<number | null>(null);
  /** Chats whose "back to the local Model" offer got "Để sau" on this visit (B2). */
  const [backLater, setBackLater] = useState<string[]>([]);
  const [toolsEnabled, setToolsEnabled] = useState(false);
  /** Model picked in the model menu; '' means the provider's default model. */
  const [model, setModel] = useState('');
  /** Effort picked for this chat; null: the card's own level (round 14 C3, as in 0.661.1). */
  const [effort, setEffort] = useState<Effort | null>(null);
  const [chats, setChats] = useState<Conversation[]>([]);
  /** Archived chats of the chosen scope, listed in their own view. */
  const [archivedChats, setArchivedChats] = useState<Conversation[]>([]);
  const [archivedView, setArchivedView] = useState(false);
  /** Older chats than the ones listed are on the server (QA2-04). */
  const [moreChats, setMoreChats] = useState(false);
  const [moreArchived, setMoreArchived] = useState(false);
  /** How many of the newest chats each list holds; a refresh reads as many again. */
  const chatsWant = useRef(CHATS_PAGE);
  const archivedWant = useRef(CHATS_PAGE);
  const chatsTurn = useTurn();
  const archivedTurn = useTurn();
  /** The open chat the owner marked unread keeps its dot until it is opened again. */
  const [heldUnread, setHeldUnread] = useState<string | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [scope, setScope] = useState<ChatScope>(savedScope);
  const [personaScope, setPersonaScope] = useState<string | null>(() => savedPersonaScope(persona));
  /** The open chat, kept when it is not in the list (another project, or a search hit). */
  const [opened, setOpened] = useState<Conversation | null>(null);
  const [now, setNow] = useState(() => new Date());
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  // A question typed on the Overview arrives as the draft; the owner still presses Send.
  const [draft, setDraft] = useState(() => {
    const state = location.state as { draft?: unknown } | null;
    return typeof state?.draft === 'string' ? state.draft.slice(0, 4000) : '';
  });
  const [pending, setPending] = useState<Pending | null>(null);
  // "Gợi ý câu tiếp theo" (v0.1.0): grey guess of the next message, shown in the empty box.
  const [suggestOn, setSuggestOn] = useSuggestSwitch();
  const lastMessage = messages[messages.length - 1];
  const [suggestion, clearSuggestion] = useSuggest({
    conversationId: activeId,
    lastAnswerId:
      lastMessage && lastMessage.role === 'assistant' && lastMessage.status === 'complete' && lastMessage.id > 0
        ? lastMessage.id
        : null,
    quiet: pending === null && draft.trim() === '',
    enabled: suggestOn,
  });
  // An assistant's own chat: emoji, "Nên im" and "Tin này thế nào?" (v0.0.3 Q4).
  const [feel, setFeel] = useState<{ id: string; data: ChatResonance } | null>(null);
  /** A note attached from the Second Brain ("Hỏi Eve về ghi chú này", round 9 N7): it goes
   * with the first question of a new chat and shows in the right column until then. */
  const [attached, setAttached] = useState<ContextNote | null>(() => {
    const path = new URLSearchParams(location.search).get('note');
    return path && path.toLowerCase().endsWith('.md') && path.length <= 400 ? { kind: 'note', path, title: path } : null;
  });
  /** Files for the next question ("+" > Đính kèm file, v0.0.3). */
  const [files, setFiles] = useState<StagedFile[]>([]);
  /** The "Tạo ảnh" box of the "+" menu is open (5D). */
  const [drawing, setDrawing] = useState(false);
  /** The working folder of the open chat (v0.1.0), and which of its two boxes is open. */
  const [workFolder, setWorkFolder] = useState<WorkFolder | null>(null);
  const [workBox, setWorkBox] = useState<'folder' | 'changes' | 'repo' | null>(null);
  const [repos, setRepos] = useState<ChatRepo[]>([]);
  const [repoBusy, setRepoBusy] = useState(false);
  const [repoFailed, setRepoFailed] = useState(false);
  /** A file is dragged over the chat box. */
  const [dragOver, setDragOver] = useState(false);
  /** This tab's copies of picked pictures, freed when the page closes. */
  const previews = useRef<string[]>([]);
  const [connection, setConnection] = useState<ConnectionState>('connecting');
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  /** The words last searched for. */
  const searched = useRef('');
  const searchTurn = useTurn();
  // Picked for the open chat only: opening another chat starts from its own default again, so
  // "Toàn quyền" (never asks) does not follow the owner around.
  const [pickedMode, setPickedMode] = useState<ToolMode | null>(null);
  const [confirming, setConfirming] = useState<ConfirmEvent | null>(null);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [panel, setPanel] = useState<Panel>(null);
  const [sideTab, setSideTab] = useState<PersonaTab>('history');
  const { columns, change, handle } = useColumns();
  const socket = useRef<ChatSocket | null>(null);
  const activeRef = useRef<string | null>(null);
  const scopeRef = useRef<ChatScope>(scope);
  const heldRef = useRef<string | null>(null);
  const bottom = useRef<HTMLDivElement | null>(null);
  const focusRef = useRef<number | null>(null);
  /** Whose messages were asked for last: an older answer does not replace them (DEV4-05). */
  const messagesTurn = useTurn();
  const composer = useRef<HTMLTextAreaElement | null>(null);

  useEffect(
    () => () => {
      for (const url of previews.current) URL.revokeObjectURL(url);
      previews.current = [];
    },
    [],
  );

  /** A copy of a picked picture to show before the server has it (empty without a browser URL API). */
  function previewOf(file: File): string | null {
    try {
      const url = URL.createObjectURL(file);
      previews.current.push(url);
      return url;
    } catch {
      return null;
    }
  }

  function dropStaged(key: string) {
    setFiles((rows) => {
      const gone = rows.find((r) => r.key === key);
      if (gone?.preview) {
        URL.revokeObjectURL(gone.preview);
        previews.current = previews.current.filter((u) => u !== gone.preview);
      }
      return rows.filter((r) => r.key !== key);
    });
  }
  /** Where the caret goes once the new text is in the box (a skill picked from the "/" menu).
   * Set before paint, so keys typed right after the pick land after the skill. */
  const pendingCaret = useRef<number | null>(null);
  useLayoutEffect(() => {
    const at = pendingCaret.current;
    if (at === null) return;
    pendingCaret.current = null;
    composer.current?.setSelectionRange(at, at);
  }, [draft]);
  const personaRef = useRef<string | undefined>(persona);
  /** The filter of an assistant's history the server lists by (QA W4); see personaFilter. */
  const personaFilterRef = useRef<string | null>(null);
  /** The assistant and filter the list was last loaded for (QA re-check of W4). */
  const filterKeyRef = useRef('');
  const [personaCounts, setPersonaCounts] = useState<PersonaProjectCount[] | null>(null);
  const brains = useBrainsOptional();
  /** Where the caret is in the box: the "/" menu looks at the word just before it. */
  const [caret, setCaret] = useState(0);
  /** The row picked with the arrows, for the word it was picked on. */
  const [slashPick, setSlashPick] = useState({ key: '', index: 0 });
  /** Esc closes the "/" menu for the "/" it was open on. */
  const [slashClosed, setSlashClosed] = useState<number | null>(null);
  /** The answer of a "/" command: on this screen only, never sent nor saved (as in ma_nguon-mau). */
  const [notice, setNotice] = useState<{ command: string; lines: string[] } | null>(null);
  const activityRef = useRef(onActivity);
  /** The question whose answer is awaited (RQA1-04). */
  const asked = useAsked<Sent>();
  /** The chats of this Trợ lý have come at least once. */
  const listed = useRef(false);
  /** Words added mid-answer that the answer could not take (5C): sent next. */
  const steerLeft = useRef<string[]>([]);
  const autoReadId = useRef<number | null>(null);
  const sendLater = useRef<((text: string) => void) | null>(null);
  /** The goal being worked on ("/goal"): the page sends each next round, the server decides. */
  const goalRef = useRef<{ text: string; round: number; conversationId: string | null; missing: string } | null>(null);
  const [goalBar, setGoalBar] = useState<{ text: string; round: number } | null>(null);
  const goalNext = useRef<(() => void) | null>(null);
  /** The last workflow run of this chat on screen, kept after it ends (right column). */
  const [run, setRun] = useState<WorkflowLive | null>(null);

  useEffect(() => {
    activityRef.current = onActivity;
  }, [onActivity]);

  // The box grows with the text from one line up to about ten, then scrolls (M12).
  useLayoutEffect(() => {
    const box = composer.current;
    if (!box) return;
    box.style.height = 'auto';
    box.style.height = `${Math.min(box.scrollHeight, 260)}px`;
  }, [draft]);

  // A draft handed over from the Overview: put the cursor at its end and forget the hand-over,
  // so a reload does not fill the box again.
  useEffect(() => {
    if (!(location.state as { draft?: unknown } | null)?.draft) return;
    const box = composer.current;
    if (box) {
      box.focus();
      box.setSelectionRange(box.value.length, box.value.length);
    }
    void navigate(location.pathname, { replace: true, state: null });
  }, [location.pathname, location.state, navigate]);

  // "?note=<path>" from the Second Brain: a new chat with that note attached, the box empty.
  // The note's title replaces the path once it is read; the address forgets the note, so a
  // reload does not attach it again.
  const attachedPath = attached?.title === attached?.path ? attached?.path : undefined;
  useEffect(() => {
    if (new URLSearchParams(location.search).has('note')) {
      void navigate(location.pathname, { replace: true, state: location.state });
    }
  }, [location.pathname, location.search, location.state, navigate]);
  useEffect(() => {
    if (!attachedPath) return;
    composer.current?.focus();
    readNote(attachedPath).then(
      (note) => setAttached((a) => (a?.path === attachedPath ? { ...a, title: note.title || attachedPath } : a)),
      () => {
        setAttached((a) => (a?.path === attachedPath ? null : a));
        setError(t('chat.note.missing'));
      },
    );
  }, [attachedPath, t]);

  useEffect(() => {
    activeRef.current = activeId;
  }, [activeId]);

  useEffect(() => {
    heldRef.current = heldUnread;
  }, [heldUnread]);

  const refreshChats = useCallback(async () => {
    const mine = chatsTurn();
    try {
      const who = personaRef.current;
      const filter = personaFilterRef.current;
      const { rows, more } = await readChats(chatsWant.current, (offset) =>
        listConversations(scopeRef.current, false, who, filter, offset),
      );
      // Another Trợ lý, filter or project was picked meanwhile: a newer load is on its way.
      if (!mine() || who !== personaRef.current || filter !== personaFilterRef.current) return;
      setChats(rows);
      listed.current = true;
      setMoreChats(more);
      setNow(new Date());
    } catch {
      // keep the old list; the next action will show an error if the server is down
    }
    const who = personaRef.current;
    if (who?.startsWith('agent:')) {
      // The menu's counts over every chat of the assistant, not only the ones listed (QA W4).
      personaProjectCounts(who).then(
        (rows) => who === personaRef.current && setPersonaCounts(rows),
        () => who === personaRef.current && setPersonaCounts(null),
      );
    }
  }, [chatsTurn]);

  const refreshArchived = useCallback(async () => {
    const mine = archivedTurn();
    try {
      const who = personaRef.current;
      const filter = personaFilterRef.current;
      const { rows, more } = await readChats(archivedWant.current, (offset) =>
        listConversations(scopeRef.current, true, who, filter, offset),
      );
      if (!mine() || who !== personaRef.current || filter !== personaFilterRef.current) return;
      setArchivedChats(rows);
      setMoreArchived(more);
    } catch {
      // keep the old list
    }
  }, [archivedTurn]);

  /** Another scope, filter or Trợ lý: its list starts from the newest again. */
  const refreshLists = useCallback(() => {
    chatsWant.current = CHATS_PAGE;
    archivedWant.current = CHATS_PAGE;
    void refreshChats();
    void refreshArchived();
  }, [refreshArchived, refreshChats]);

  /** "Xem cuộc trò chuyện cũ hơn" under the list. */
  function loadOlder() {
    if (archivedView) {
      archivedWant.current += CHATS_PAGE;
      void refreshArchived();
    } else {
      chatsWant.current += CHATS_PAGE;
      void refreshChats();
    }
  }

  /** The cards again: whether a local card is down or back (B2) shows on the next look. */
  const refreshProviders = useCallback(async () => {
    try {
      const list = await listProviders();
      setProviders(list.providers);
      setDefaultProvider(list.default);
      setOrder(list.order ?? []);
      setToolsEnabled(list.tools_enabled ?? true);
    } catch {
      // keep the last list
    }
  }, []);

  /** An answer that finished in the chat on screen is read at once (its dot never shows). */
  const seen = useCallback(
    (conversationId: string) => {
      if (conversationId !== activeRef.current || heldRef.current === conversationId) {
        void refreshChats();
        return;
      }
      void updateConversation(conversationId, { unread: false })
        .catch(() => undefined)
        .finally(() => void refreshChats());
    },
    [refreshChats],
  );

  const refreshProjects = useCallback(async (): Promise<Project[] | null> => {
    try {
      const rows = await listProjects('active');
      setProjects(rows);
      return rows;
    } catch {
      return null;
    }
  }, []);

  // The chat on screen, so an answer in it never buzzes a phone (2E table N4).
  useEffect(() => {
    setShownChat(activeId);
    return () => setShownChat(null);
  }, [activeId]);

  const openChat = useCallback(async (chat: Conversation | null) => {
    const mine = messagesTurn();
    if (chat) setAttached(null);
    setPickedMode(null);
    setActiveId(chat?.id ?? null);
    setOpened(chat);
    setError(null);
    setHits(null);
    setQuery('');
    setRenaming(null);
    setPanel(null);
    setWorkFolder(null);
    setWorkBox(null);
    setHeldUnread(null);
    setEffort(null);
    setRun(null);
    setNotice(null);
    if (!chat) {
      // Nothing picked yet: the project's card (D1), else the order of use (D2).
      setProvider(null);
      setModel('');
      setMessages([]);
      composer.current?.focus();
      return;
    }
    if (chat.unread) {
      // Opening a chat reads it; the dot goes at once, the server follows.
      setChats((rows) => rows.map((c) => (c.id === chat.id ? { ...c, unread: false } : c)));
      void updateConversation(chat.id, { unread: false }).catch(() => undefined);
    }
    setProvider(chat.provider ?? '');
    setModel(chat.model ?? '');
    // A chat that left its local card: whether that card is back shows at once (B2).
    if (chat.left_local) void refreshProviders();
    try {
      const rows = await listMessages(chat.id);
      if (mine()) setMessages(rows);
    } catch {
      if (!mine()) return;
      setMessages([]); // not the words of the chat that was open before
      setError(t('chat.actionFailed'));
    }
  }, [messagesTurn, refreshProviders, t]);

  const reload = useCallback((conversationId: string) => {
    // An answer in a chat that is not on screen does not hold back the one being opened.
    const mine = activeRef.current === conversationId ? messagesTurn() : () => true;
    listMessages(conversationId).then(
      (rows) => {
        if (!mine() || activeRef.current !== conversationId) return;
        // Nothing new: the same rows, so the page neither draws nor scrolls.
        setMessages((old) => (JSON.stringify(old) === JSON.stringify(rows) ? old : rows));
      },
      () => undefined, // the messages on screen stay
    );
  }, [messagesTurn]);

  const handleEvent = useCallback(
    (event: ServerEvent) => {
      switch (event.type) {
        case 'start':
          // a new chat may have joined a project: its count in the project menu changes
          if (!activeRef.current) void refreshProjects();
          setActiveId(event.conversation_id);
          asked.started(event.conversation_id, event.user_message_id);
          // The question sent a moment ago gets its real id, so it can be edited at once.
          setMessages((rows) =>
            rows.map((m) => (m.id < 0 && m.role === 'user' ? { ...m, id: event.user_message_id } : m)),
          );
          setPending((p) => ({ ...(p ?? newPending()), conversationId: event.conversation_id }));
          void refreshChats();
          break;
        case 'context':
          setPending((p) => (p ? { ...p, context: event.items } : p));
          break;
        case 'help':
          setPending((p) => (p ? { ...p, help: event.items } : p));
          break;
        case 'reroute': {
          const line: Reroute = { from: event.from, to: event.to, model: event.model, reason: event.reason };
          setPending((p) => (p ? { ...p, reroute: [...p.reroute, line] } : p));
          break;
        }
        case 'workflow':
          if (event.event === 'start') {
            setRun({
              number: event.number,
              finished: false,
              steps: event.steps.map((s) => ({ i: s.i, name: s.agent_name || s.agent, status: 'waiting' })),
            });
          } else {
            const step = event;
            setRun((r) =>
              r
                ? {
                    ...r,
                    steps: r.steps.map((s) =>
                      s.i === step.i
                        ? { ...s, status: step.status, error: step.error, verified: step.verified, attempts: step.attempts }
                        : s,
                    ),
                  }
                : r,
            );
          }
          break;
        case 'receipt':
          setPending((p) => (p ? { ...p, receipts: [...p.receipts, { tool: event.tool, label: event.label, link: event.link ?? null }] } : p));
          break;
        case 'image':
          setPending((p) => (p ? { ...p, images: [...p.images, event.image] } : p));
          break;
        case 'compacting':
          setPending((p) => (p ? { ...p, compacting: true } : p));
          break;
        case 'notice':
          if (event.code === 'steer_open') setPending((p) => (p ? { ...p, steerable: true } : p));
          else setPending((p) => (p ? { ...p, notice: event.code } : p));
          break;
        case 'steered': {
          const at = new Date().toISOString();
          setMessages((rows) => [
            ...rows,
            {
              id: event.message_id,
              role: 'user',
              content: event.text,
              provider: null,
              model: null,
              input_tokens: 0,
              output_tokens: 0,
              tokens_estimated: false,
              status: 'complete',
              created_at: at,
              meta: { steered: true },
            },
          ]);
          break;
        }
        case 'steer_refused':
          // The answer could not take them now: they go as the next message.
          if (event.text) steerLeft.current.push(event.text);
          setPending((p) => (p ? { ...p, steerable: false } : p));
          break;
        case 'steer_left':
          steerLeft.current.push(...event.texts);
          break;
        case 'delta':
          setPending((p) => (p ? { ...p, compacting: false, text: p.text + event.text } : p));
          break;
        case 'tool_call':
          setPending((p) =>
            p
              ? {
                  ...p,
                  plan: event.plan ?? p.plan,
                  tools: [
                    ...p.tools,
                    { id: event.id ?? String(p.tools.length), name: event.name, status: null, preview: '' },
                  ],
                }
              : p,
          );
          break;
        case 'tool_confirm':
          setConfirming(event);
          break;
        case 'tool_result':
          setConfirming((c) => (c && c.tool === event.name ? null : c));
          setPending((p) =>
            p
              ? {
                  ...p,
                  tools: p.tools.map((tool) =>
                    tool.id === event.id ? { ...tool, status: event.status, preview: event.preview } : tool,
                  ),
                }
              : p,
          );
          break;
        case 'done':
          asked.ended();
          // "Tự đọc câu trả lời mới" (5E): read once the stored answer is back.
          if (event.status === 'complete') autoReadId.current = event.message_id;
          if (goalRef.current) {
            const g = goalRef.current;
            const verdict = event.goal;
            if (verdict?.next) {
              goalRef.current = { ...g, round: verdict.round + 1, conversationId: event.conversation_id, missing: verdict.note };
              setGoalBar({ text: g.text, round: verdict.round + 1 });
              setTimeout(() => goalNext.current?.(), 0);
            } else {
              goalRef.current = null;
              setGoalBar(null);
              if (verdict) {
                setNotice({
                  command: 'goal',
                  lines: [t(`chat.goal.stop.${verdict.reason ?? 'unclear'}`), verdict.note].filter(Boolean),
                });
              }
            }
          }
          setPending(null);
          setConfirming(null);
          setRun((r) => (r ? { ...r, finished: true } : r));
          reload(event.conversation_id);
          seen(event.conversation_id);
          activityRef.current?.();
          if (steerLeft.current.length) {
            // Words added too late for this answer go as the next question.
            const left = steerLeft.current.join('\n\n');
            steerLeft.current = [];
            setTimeout(() => sendLater.current?.(left), 0);
          }
          break;
        case 'error':
          asked.ended();
          goalRef.current = null;
          setGoalBar(null);
          setPending(null);
          setConfirming(null);
          if (steerLeft.current.length) {
            // Not lost: back in the box to send again.
            const left = steerLeft.current.join('\n\n');
            steerLeft.current = [];
            setDraft((d) => (d ? `${left}\n\n${d}` : left));
          }
          setError(
            [errorText(t, event.code, event.kind, event.message), errorReason(t, event.detail, event.status)]
              .filter(Boolean)
              .join(' '),
          );
          // The local card is now marked down: the chat asks before going to the cloud (B2).
          if (event.local) void refreshProviders();
          if (activeRef.current) {
            reload(activeRef.current);
            seen(activeRef.current);
          } else void refreshChats();
          break;
        default:
          break;
      }
    },
    [asked, refreshChats, refreshProjects, refreshProviders, reload, seen, t],
  );

  /** The connection dropped mid-answer: nothing more comes over it (RQA1-04). */
  const lose = useCallback(() => {
    if (!asked.drop()) return;
    goalRef.current = null;
    setGoalBar(null);
    setConfirming(null);
    setPending((p) => (p ? { ...p, lost: true, steerable: false, notice: null } : p));
    if (steerLeft.current.length) {
      const left = steerLeft.current.join('\n\n');
      steerLeft.current = [];
      setDraft((d) => (d ? `${left}\n\n${d}` : left));
    }
  }, [asked]);

  /** Nothing is being answered here any more. */
  const release = useCallback(() => {
    setPending(null);
    setConfirming(null);
    setRun((r) => (r ? { ...r, finished: true } : r));
  }, []);

  /** A question that never reached Eve, back in the box it was written in. */
  const putBack = useCallback(
    (sent: Sent) => {
      if (sent.draft) setDraft((d) => (d ? `${sent.draft}\n\n${d}` : sent.draft));
      // The small pictures of a page that was left are gone; the files themselves are not.
      const files = sent.files.map((f) => (f.preview && !previews.current.includes(f.preview) ? { ...f, preview: null } : f));
      setFiles((rows) => [...files, ...rows]);
      setError(t('chat.lost.missing'));
    },
    [t],
  );

  /** The page opens on a link to a chat (``/chat?c=``) that is still being read: the empty chat
   * shown meanwhile is not where the owner is (R5-01). */
  const [linking, setLinking] = useState(() => LINKED_CHAT.test(new URLSearchParams(location.search).get('c') ?? ''));
  useEffect(() => {
    if (!linking) takeUnsent<Sent>(persona ?? '', activeId).forEach(putBack);
  }, [activeId, linking, persona, putBack]);

  /** Connected again after a drop mid-answer: show what the server has of it. */
  const recover = useCallback(
    () =>
      asked.follow((sent) => {
        const fresh = sent.conversationId === null;
        const waiting = t('chat.lost.waiting');
        const shown = () => activeRef.current === sent.conversationId && personaRef.current === sent.persona;
        return {
          listChats: () => listConversations(scopeRef.current, false, personaRef.current, personaFilterRef.current),
          background: personaRef.current?.startsWith('workflow:'),
          onRows: (id, rows) => {
            if (fresh && activeRef.current === null && personaRef.current === sent.persona) {
              activeRef.current = id;
              setActiveId(id);
            }
            if (!shown()) return;
            setMessages((old) => (JSON.stringify(old) === JSON.stringify(rows) ? old : rows));
          },
          onFree: (lost) => {
            release();
            if (sent.conversationId && lost.state === 'answered') seen(sent.conversationId);
            else void refreshChats();
            activityRef.current?.();
            if (lost.state === 'missing') {
              if (shown()) {
                setMessages((rows) => rows.filter((m) => m.id > 0));
                putBack(sent);
              } else if (sent.draft || sent.files.length) {
                keepUnsent(sent.persona ?? '', sent);
                setError(t('chat.lost.elsewhere'));
              } else setError(t('chat.lost.missing'));
            } else if (!shown()) return;
            else if (lost.state !== 'answered') setError(waiting);
            else if (lost.answer.status === 'cancelled') setError(t('chat.lost.cut'));
            else {
              if (lost.answer.status === 'complete') autoReadId.current = lost.answer.id;
              setError((e) => (e === waiting ? null : e));
            }
          },
        };
      }),
    [asked, putBack, refreshChats, release, seen, t],
  );

  /** "Dừng": an answer whose connection is gone has nobody to tell, the box is freed at once. */
  function stopAnswer() {
    if (pending?.lost) release();
    else socket.current?.cancel();
  }

  // The same chat may go on in another tab or on the phone: read again when this page is looked
  // at again, unless an answer is being written here (QA2-07).
  const answering = pending !== null;
  useEffect(() => {
    if (answering) return undefined;
    return onSeenAgain(() => {
      if (activeRef.current) reload(activeRef.current);
      void refreshChats();
    });
  }, [answering, refreshChats, reload]);

  // Read the new answer aloud when Cài đặt > Giọng nói says so (5E), once it is stored.
  useEffect(() => {
    const id = autoReadId.current;
    if (id === null) return;
    const answer = messages.find((m) => m.id === id);
    if (!answer) return;
    autoReadId.current = null;
    if (answer.role === 'assistant' && answer.status === 'complete' && answer.content) {
      void autoRead(`msg-${answer.id}`, answer.content);
    }
  }, [messages]);

  useEffect(() => {
    let active = true;
    listProviders()
      .then((list) => {
        if (!active) return;
        setProviders(list.providers);
        setDefaultProvider(list.default);
        setOrder(list.order ?? []);
        setToolsEnabled(list.tools_enabled ?? true);
      })
      .catch(() => undefined);
    void refreshChats();
    void refreshArchived();
    const client = new ChatSocket(currentCsrfToken, handleEvent, (state, code) => {
      if (!active) return;
      setConnection(state);
      if (state === 'closed') lose();
      // 1008: this page is not let in again by itself, but it can still read the chat.
      if (state === 'open' || code === 1008) recover();
    });
    socket.current = client;
    client.connect();
    return () => {
      active = false;
      client.close();
      lose(); // the same page may connect anew (another language)
    };
  }, [handleEvent, lose, recover, refreshArchived, refreshChats]);

  // Another Trợ lý picked on the same page: its chats, and a new chat with it.
  useEffect(() => {
    if (personaRef.current === persona) return;
    personaRef.current = persona;
    setChats([]);
    listed.current = false;
    setArchivedChats([]);
    setPersonaCounts(null);
    personaFilterRef.current = null;
    setPersonaScope(savedPersonaScope(persona));
    void openChat(null);
    refreshLists();
  }, [persona, openChat, refreshLists]);

  // Projects for the menu; a remembered project that is gone (trash, archive) falls back to all.
  useEffect(() => {
    let active = true;
    listProjects('active')
      .then((rows) => {
        if (!active) return;
        setProjects(rows);
        const current = scopeRef.current;
        if (current !== 'all' && current !== 'none' && !rows.some((p) => p.id === current)) {
          scopeRef.current = 'all';
          setScope('all');
          refreshLists();
        }
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [refreshLists]);

  useEffect(() => {
    // A link to one message (?m=<id>) scrolls to it once it is on screen, not to the end.
    const target = focusRef.current;
    const element = target === null ? null : document.getElementById(`msg-${target}`);
    if (element) {
      focusRef.current = null;
      element.scrollIntoView?.({ block: 'center' });
      // Marked for a few seconds so the eye finds it.
      element.classList.add('cx-msg-focus');
      window.setTimeout(() => element.classList.remove('cx-msg-focus'), 4000);
      return;
    }
    bottom.current?.scrollIntoView?.({ block: 'end' });
  }, [messages, pending, confirming]);

  // A link to one chat, from a card on Nhiệm vụ (round 10, C4): /chat?c=<id>, and to one of its
  // messages, from "Học từ" on Tự học (round 11, H2): /chat?c=<id>&m=<message id>.
  const address = new URLSearchParams(location.search);
  const linked = address.get('c');
  const linkedMessage = address.get('m');
  useEffect(() => {
    if (!linked || !LINKED_CHAT.test(linked)) return undefined;
    focusRef.current = linkedMessage && /^\d{1,12}$/.test(linkedMessage) ? Number(linkedMessage) : null;
    let active = true;
    getConversation(linked)
      .then((chat) => {
        if (active) void openChat(chat);
      })
      .catch(() => {
        if (active) setError(t('chat.linkGone'));
      })
      .finally(() => {
        if (active) setLinking(false);
      });
    return () => {
      active = false;
    };
  }, [linked, linkedMessage, openChat, t]);

  // Alt+N starts a new chat (Ctrl+N belongs to the browser and cannot be taken over).
  useEffect(() => {
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (event.altKey && !event.ctrlKey && !event.metaKey && event.code === 'KeyN') {
        event.preventDefault();
        void openChat(null);
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [openChat]);

  /** The open chat, from the list or as it was opened. */
  function currentChat(): Conversation | null {
    return (
      chats.find((c) => c.id === activeId) ??
      archivedChats.find((c) => c.id === activeId) ??
      (opened && opened.id === activeId ? opened : null)
    );
  }

  /** The project a new chat joins: the one chosen in the project menu. */
  const scopeProject = persona ? null : (projects.find((p) => p.id === scope) ?? null);
  /** An assistant's filter (#15); a project that is gone (trash, archive) reads as every chat. */
  const personaFilter =
    personaScope === 'none' || projects.some((p) => p.id === personaScope) ? personaScope : null;
  const personaProject = persona?.startsWith('agent:') && personaFilter !== 'none' ? personaFilter : null;
  // The server lists an assistant's history by its filter (QA W4): all of a project's chats,
  // not the part of them that is among the newest 100.
  const serverFilter = persona?.startsWith('agent:') ? personaFilter : null;
  useEffect(() => {
    // Keyed on the assistant too: two assistants with the same saved filter still load it.
    const key = `${persona ?? ''}|${serverFilter ?? ''}`;
    if (filterKeyRef.current === key) return;
    filterKeyRef.current = key;
    if (personaFilterRef.current === serverFilter && personaRef.current === persona) return;
    personaFilterRef.current = serverFilter;
    refreshLists();
  }, [persona, serverFilter, refreshLists]);

  // The tool level the next question runs at: the pick, else the project's setting.
  const openProjectId = persona ? undefined : activeId ? currentChat()?.project_id : scopeProject?.id;
  const projectMode = projects.find((p) => p.id === openProjectId)?.tool_mode;
  // Every chat starts at "Toàn quyền" (the owner's choice: Trợ lý v0.1.4, all chats v0.1.13).
  // An assistant's old chat keeps the mode it was started with; only a new chat takes the
  // assistant's current default (v0.1.16 #14, QA W3).
  const storedMode = persona && activeId ? (currentChat()?.tool_mode ?? undefined) : undefined;
  const toolMode: ToolMode = pickedMode ?? (persona ? (storedMode ?? personaToolMode) : projectMode) ?? 'full';

  // The working folder of the open chat (v0.1.0). A new chat is made empty first, so the folder
  // is already pinned when the first question goes out.
  useEffect(() => {
    if (!activeId) return;
    let live = true;
    getWorkFolder(activeId).then(
      (answer) => live && setWorkFolder(answer.folder),
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, [activeId]);

  useEffect(() => {
    if (!activeId) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setRepos([]);
      return;
    }
    let live = true;
    listChatRepos(activeId)
      .then((answer) => live && setRepos(answer.repos))
      .catch(() => live && setRepos([]));
    return () => {
      live = false;
    };
  }, [activeId]);

  async function pickRepo(owner: string, name: string, ref: string) {
    setRepoBusy(true);
    setRepoFailed(false);
    try {
      let id = activeId;
      if (!id) {
        const made = await createEmptyChat(provider, model, scopeProject?.id);
        const kept = pickedMode; // the same new chat: its picked level stays
        await openChat(made);
        setPickedMode(kept);
        id = made.id;
        void refreshChats();
      }
      const added = await attachChatRepo(id, owner, name, ref);
      setRepos((rows) => [...rows, added]);
      setWorkBox(null);
    } catch {
      setRepoFailed(true);
    } finally {
      setRepoBusy(false);
    }
  }

  async function dropRepo(row: ChatRepo) {
    if (!activeId) return;
    try {
      await detachChatRepo(activeId, row.id);
      setRepos((rows) => rows.filter((r) => r.id !== row.id));
    } catch {
      setError(t('chat.repo.failed'));
    }
  }

  async function pickWorkFolder(root: number, path: string) {
    setWorkBox(null);
    try {
      let id = activeId;
      if (!id) {
        const made = await createEmptyChat(provider, model, scopeProject?.id);
        const kept = pickedMode; // the same new chat: its picked level stays
        await openChat(made);
        setPickedMode(kept);
        id = made.id;
        void refreshChats();
      }
      const pinned = await pinWorkFolder(id, root, path);
      setWorkFolder(pinned.folder);
      setError(null);
    } catch {
      setError(t('chat.folder.failed'));
    }
  }

  async function dropWorkFolder() {
    setWorkBox(null);
    if (!activeId) return;
    try {
      await unpinWorkFolder(activeId);
      setWorkFolder(null);
    } catch {
      setError(t('chat.folder.failed'));
    }
  }
  const agentChat = Boolean(persona?.startsWith('agent:') && activeId);
  const lastMessageId = messages.at(-1)?.id ?? 0;
  useEffect(() => {
    if (!agentChat || !activeId) return;
    let live = true;
    chatResonance(activeId)
      .then((data) => live && setFeel({ id: activeId, data }))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [agentChat, activeId, lastMessageId]);

  /** What a chat with an assistant adds to each message: kept while a question is typed, or
   * every message would be drawn again at each key (RDEV-03). */
  const felt = useMemo(() => {
    function resonanceFor(m: ChatMessage): MessageResonanceProps | undefined {
      if (!agentChat || m.role !== 'assistant' || !feel || feel.id !== activeId) return undefined;
      const key = String(m.id);
      const data = feel.data;
      const patch = (change: (d: ChatResonance) => ChatResonance) =>
        setFeel((f) => (f ? { id: f.id, data: change(f.data) } : f));
      return {
        choices: data.choices,
        reaction: data.reactions[key],
        report: m.meta?.goal?.report === 'succeeded' || m.meta?.goal?.report === 'update',
        feedback: data.feedback[key],
        onReact: (emoji, speak = null) => {
          const before = data.reactions[key];
          void react(m.id, emoji, speak)
            .then((r) =>
              patch((d) => ({
                ...d,
                reactions: {
                  ...d.reactions,
                  [key]: { ...before, emoji: r.emoji, speak: (r.speak as 'speak' | 'silent' | null) ?? null },
                },
              })),
            )
            .catch(() => undefined);
        },
        onFeedback: (verdict, reason = null) => {
          void sendFeedback(m.id, verdict, reason)
            .then((r) => patch((d) => ({ ...d, feedback: { ...d.feedback, [key]: { verdict: r.verdict, reason: r.reason } } })))
            .catch(() => undefined);
        },
      };
    }

    function pursueFor(m: ChatMessage): PursueMessageProps | undefined {
      if (!agentChat || !activeId || m.role !== 'user' || m.id <= 0 || !feel || feel.id !== activeId) return undefined;
      const conversationId = activeId;
      return {
        goalId: feel.data.pursued?.[String(m.id)],
        onPursue: () =>
          pursueMessage(conversationId, m.id).then(({ goal }) => {
            setFeel((f) =>
              f && f.id === conversationId
                ? { id: f.id, data: { ...f.data, pursued: { ...f.data.pursued, [String(m.id)]: goal.id } } }
                : f,
            );
            window.dispatchEvent(new Event(GOALS_CHANGED));
            return goal;
          }),
      };
    }

    return new Map(messages.map((m) => [m.id, { resonance: resonanceFor(m), pursue: pursueFor(m) }]));
  }, [agentChat, activeId, feel, messages]);

  /** The card and model the next question goes to: a pick in the chat box, else the chat's
   * own card, else for a new chat its project's card (D1); '' is the order of use. */
  function chosen(): { provider: string; model: string } {
    if (provider !== null) return { provider, model };
    if (activeId) {
      const open = currentChat();
      return { provider: open?.provider ?? '', model: open?.model ?? '' };
    }
    return { provider: scopeProject?.provider ?? '', model: scopeProject?.model ?? '' };
  }

  /** Send a question; with ``replaceFrom`` it replaces that question and what came after.
   * ``pin`` sends it to that card and model instead of the one picked in the chat box. */
  function sendText(
    raw: string,
    replaceFrom?: number,
    pin?: { provider: string; model: string },
    mode?: { plan?: boolean; goal?: { text: string; round: number } },
  ): boolean {
    const text = raw.trim();
    if (!text || pending) return false;
    // A question with files waits until every file is read (or removed).
    const withFiles = replaceFrom === undefined ? files : [];
    if (withFiles.some((f) => !f.att && !f.error)) {
      setError(t('chat.files.wait'));
      return false;
    }
    // An edited question keeps the files it had (the server still holds them for 3 days).
    const ready =
      replaceFrom === undefined
        ? withFiles.flatMap((f) => (f.att ? [f.att] : []))
        : (messages.find((m) => m.id === replaceFrom)?.meta?.attachments ?? []);
    const picked = pin ? pin.provider : provider;
    const pickedModel = pin ? pin.model : model;
    const current = providers.find((e) => e.id === (picked || defaultProvider));
    // Nothing picked: no provider goes out, so the server keeps the chat's card or, for a
    // new chat, uses its project's card (D1). Only a pick sends one; '' is the order (D2).
    const shown = currentChat();
    const projectId = activeId ? shown?.project_id : scopeProject?.id;
    const ok = socket.current?.send({
      text,
      conversation_id: activeId ?? undefined,
      // A Trợ lý chat's first question names whose chat it is; an assistant's new chat joins
      // the project its history is filtered on (#15).
      project_id: activeId ? undefined : persona ? (personaProject ?? undefined) : (scopeProject?.id ?? undefined),
      persona: !activeId && persona ? persona : undefined,
      provider: picked ?? undefined,
      // Only a non-default choice is stored; '' resets a chat that had one back to default.
      model: !picked
        ? undefined
        : pickedModel && pickedModel !== current?.default_model
          ? pickedModel
          : shown?.model
            ? ''
            : undefined,
      // In a project the project's tool setting applies on the server (EVE-096) unless one
      // was picked for this chat.
      tool_mode: projectId && !persona ? (pickedMode ?? undefined) : toolMode,
      replace_from: replaceFrom,
      // A level picked for this chat; without one the card runs its own (round 14 C3).
      effort: current?.effort && effort ? effort : undefined,
      note: !activeId && attached ? attached.path : undefined,
      attachments: ready.length ? ready.map((f) => f.id) : undefined,
      plan: mode?.plan ? true : undefined,
      goal: mode?.goal,
    });
    if (!ok) {
      setError(t('chat.error.offline'));
      return false;
    }
    setError(null);
    if (!activeId) setAttached(null);
    if (replaceFrom === undefined) setFiles([]);
    if (pin) {
      // The chat box shows the card the question went to.
      setProvider(pin.provider);
      setModel(pin.model);
    }
    const sentAt = new Date();
    setMessages((rows) => [
      ...(replaceFrom ? rows.filter((m) => m.id > 0 && m.id < replaceFrom) : rows),
      {
        id: -sentAt.getTime(),
        role: 'user',
        content: text,
        provider: null,
        model: null,
        input_tokens: 0,
        output_tokens: 0,
        tokens_estimated: false,
        status: 'complete',
        created_at: sentAt.toISOString(),
        meta: ready.length
          ? {
              attachments: ready.map((a) => {
                const shown = withFiles.find((f) => f.att?.id === a.id)?.preview;
                return shown ? { ...a, preview: shown } : a;
              }),
            }
          : null,
      },
    ]);
    asked.sent({
      text,
      conversationId: activeId,
      replaceFrom,
      before: new Map(messages.map((m) => [m.id, m.created_at])),
      chats: listed.current ? new Set([...chats, ...archivedChats].map((c) => c.id)) : null,
      sentAt: sentAt.getTime(),
      persona,
      // Asked again as it was: the question is still in the chat.
      draft:
        replaceFrom !== undefined && messages.find((m) => m.id === replaceFrom)?.content === text
          ? ''
          : mode?.goal
            ? `/goal ${mode.goal.text}`
            : mode?.plan
              ? `/plan ${text}`
              : text,
      files: withFiles.filter((f) => f.att),
    });
    setPending(newPending());
    return true;
  }

  useEffect(() => {
    sendLater.current = (text: string) => {
      sendText(text);
    };
    goalNext.current = () => {
      const g = goalRef.current;
      if (!g) return;
      // The goal runs only while its chat is open; leaving it ends the goal.
      if (g.conversationId && activeRef.current !== g.conversationId) {
        goalRef.current = null;
        setGoalBar(null);
        return;
      }
      const sent = sendText(t('chat.goal.again', { n: g.round, max: 5, missing: g.missing }), undefined, undefined, {
        goal: { text: g.text, round: g.round },
      });
      if (!sent) {
        goalRef.current = null;
        setGoalBar(null);
      }
    };
  });

  /** Upload picked files at once, so the question can go as soon as they are read. */
  function attachFiles(picked: File[]) {
    // Pictures and other files are counted apart, as on the server (5D).
    // One that was refused is not sent, so it takes no room (QA2-05).
    const kept = files.filter((f) => !f.error);
    let roomFiles = MAX_FILES - kept.filter((f) => !f.image).length;
    let roomImages = MAX_IMAGES - kept.filter((f) => f.image).length;
    const taken: File[] = [];
    let refused: string | null = null;
    for (const file of picked) {
      if (isImageName(file.name)) {
        if (roomImages > 0) {
          roomImages -= 1;
          taken.push(file);
        } else refused = t('chat.files.tooManyImages', { count: MAX_IMAGES });
      } else if (roomFiles > 0) {
        roomFiles -= 1;
        taken.push(file);
      } else refused = t('chat.files.tooMany', { count: MAX_FILES });
    }
    if (refused) setError(refused);
    for (const file of taken) {
      const key = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
      const image = isImageName(file.name);
      const preview = image ? previewOf(file) : null;
      setFiles((rows) => [...rows, { key, name: file.name, att: null, error: null, image, preview }]);
      uploadAttachment(file)
        .then((att) => setFiles((rows) => rows.map((f) => (f.key === key ? { ...f, att } : f))))
        .catch((err: unknown) => {
          const reason = err instanceof ApiError ? String(err.details.reason ?? '') : '';
          // 413 comes from the proxy in front of Eve (no JSON reason): the file is too big.
          const tooBig = reason === 'too_large' || (err instanceof ApiError && err.status === 413);
          const why =
            tooBig
              ? t('chat.files.tooLarge')
              : reason === 'unsupported_type'
                ? t('chat.files.badType')
                : image
                  ? t('chat.files.badImage')
                  : t('chat.files.unreadable');
          setFiles((rows) => rows.map((f) => (f.key === key ? { ...f, error: why } : f)));
        });
    }
    composer.current?.focus();
  }

  /** A picture drawn with "Tạo ảnh": show the chat it went to with the picture in it. */
  async function drawn(conversationId: string, used: string[]): Promise<void> {
    setDrawing(false);
    setDraft('');
    for (const f of files) if (f.att && used.includes(f.att.id)) dropStaged(f.key);
    await refreshChats();
    if (conversationId === activeId) {
      reload(conversationId);
      return;
    }
    try {
      await openChat(await getConversation(conversationId));
    } catch {
      setError(t('chat.draw.errors.open'));
    }
  }

  /** "Hoàn tác" under an answer: the server takes the change back, the line says so. */
  async function undo(message: ChatMessage, index: number): Promise<void> {
    if (!activeId) return;
    try {
      await undoReceipt(activeId, message.id, index);
      setError(null);
    } catch (err) {
      setError(err instanceof ApiError && err.status === 409 ? t('chat.receipts.undoConflict') : t('chat.receipts.undoFailed'));
    }
    reload(activeId);
  }

  // Words go into the running answer only while it is the chat on screen.
  const canSteer = Boolean(
    pending?.steerable && pending.conversationId && pending.conversationId === activeId,
  );

  function send(event?: FormEvent) {
    event?.preventDefault();
    // The button stays on while the box is empty; pressing it only brings the cursor back to the box
    // (Cổng 3, UI-022). Nothing is sent.
    if (!draft.trim()) {
      composer.current?.focus();
      return;
    }
    if (canSteer && pending?.conversationId && draft.trim()) {
      // Added to the answer that is running (ChatGPT through Codex, 5C).
      if (socket.current?.steer(draft.trim(), pending.conversationId)) setDraft('');
      else setError(t('chat.error.offline'));
      return;
    }
    // A session or system command at the start of the box runs here; nothing is sent.
    const command = leadingCommand(draft);
    if (command) {
      setDraft('');
      setCaret(0);
      runCommand(command.name, command.rest);
      return;
    }
    setNotice(null);
    // A message of the owner's ends a goal that was running: the owner took the wheel.
    goalRef.current = null;
    setGoalBar(null);
    if (sendText(draft)) setDraft('');
  }

  /** "/" commands, answered on this screen (ma_nguon-mau: a bubble that is not saved). */
  function runCommand(name: CommandName, rest: string) {
    const say = (lines: string[]) => setNotice({ command: rest ? `${name} ${rest}` : name, lines });
    const fold = (v: string) =>
      v
        .normalize('NFD')
        .replace(/\p{M}/gu, '')
        .replace(/đ/g, 'd')
        .toLowerCase()
        .trim();
    switch (name) {
      case 'new':
      case 'reset':
        void openChat(null);
        return;
      case 'stop':
        stopAnswer();
        goalRef.current = null;
        setGoalBar(null);
        setNotice(null);
        return;
      case 'plan':
        if (!rest) say([t('chat.goal.planUsage')]);
        else if (!sendText(rest, undefined, undefined, { plan: true })) setDraft(`/plan ${rest}`);
        return;
      case 'goal': {
        if (['clear', 'off', 'tat', 'tắt'].includes(rest.toLowerCase())) {
          goalRef.current = null;
          setGoalBar(null);
          say([t('chat.goal.cleared')]);
        } else if (!rest) say([t('chat.goal.usage', { max: 5 })]);
        else {
          goalRef.current = { text: rest, round: 1, conversationId: activeId, missing: '' };
          setGoalBar({ text: rest, round: 1 });
          if (!sendText(rest, undefined, undefined, { goal: { text: rest, round: 1 } })) {
            goalRef.current = null;
            setGoalBar(null);
            setDraft(`/goal ${rest}`);
          }
        }
        return;
      }
      case 'help':
        say([
          ...[...SESSION_COMMANDS, ...SYSTEM_COMMANDS].map((c) => `/${c}: ${t(`chat.slash.cmd.${c}`)}`),
          t('chat.slash.help'),
        ]);
        return;
      case 'status': {
        const open = currentChat();
        const card = providers.find((e) => e.id === (pick.provider || defaultProvider));
        const mainLabel = providers.find((e) => e.id === defaultProvider)?.label ?? defaultProvider;
        const value =
          pick.provider && card
            ? `${card.label} · ${pick.model || card.default_model}`
            : t('chat.slash.statusFollow', { main: mainLabel });
        say([
          t('chat.slash.statusModel', { value }),
          ...(brains ? [t('chat.slash.statusBrain', { name: brains.current.label })] : []),
          t('chat.slash.statusMessages', { count: open ? messages.filter((m) => m.id > 0).length : 0 }),
          t('chat.slash.statusBusy', { value: t(busy ? 'chat.slash.yes' : 'chat.slash.no') }),
        ]);
        return;
      }
      case 'model': {
        const cards = providers.filter((e) => e.configured);
        const all = cards.flatMap((e) => (e.models?.length ? e.models : [e.default_model]).map((m) => ({ e, m })));
        if (!rest) {
          say([t('chat.slash.modelList'), ...cards.map((e) => `${e.label}: ${(e.models ?? [e.default_model]).join(', ')}`)]);
          return;
        }
        const q = fold(rest);
        const exact = all.filter(({ e, m }) => fold(m) === q || fold(e.label) === q || e.id === q);
        const found = exact.length ? exact : all.filter(({ e, m }) => fold(m).includes(q) || fold(e.label).includes(q));
        // A card's name picks its default model; a model's name picks that model.
        const cardsFound = [...new Set(found.map(({ e }) => e))];
        const only = found.length === 1 ? found[0] : undefined;
        const card = cardsFound.length === 1 && cardsFound[0] && fold(cardsFound[0].label) === q ? cardsFound[0] : undefined;
        const chosenOne = only ?? (card ? { e: card, m: card.default_model } : undefined);
        if (chosenOne) {
          setProvider(chosenOne.e.id);
          setModel(chosenOne.m === chosenOne.e.default_model ? '' : chosenOne.m);
          say([t('chat.slash.modelPicked', { label: chosenOne.e.label, model: chosenOne.m })]);
        } else if (found.length === 0) {
          say([t('chat.slash.modelNone', { q: rest })]);
        } else {
          say([t('chat.slash.modelMany', { q: rest }), ...found.slice(0, 20).map(({ e, m }) => `${e.label}: ${m}`)]);
        }
        return;
      }
      case 'brain': {
        const list = brains?.brains ?? [];
        const mark = (id: string) => (id === brains?.current.id ? ` (${t('chat.slash.current')})` : '');
        if (!rest) {
          say([t('chat.slash.brainList'), ...list.map((b) => `${b.label}${mark(b.id)}`)]);
          return;
        }
        const q = fold(rest);
        const exact = list.filter((b) => fold(b.label) === q);
        const found = exact.length ? exact : list.filter((b) => fold(b.label).includes(q));
        const target = found.length === 1 ? found[0] : undefined;
        if (target) {
          if (target.id !== brains?.current.id) openBrain(target.id, withoutBrain(location.pathname));
          else say([`${target.label}${mark(target.id)}`]);
        } else if (found.length === 0) say([t('chat.slash.brainNone', { q: rest })]);
        else say([t('chat.slash.brainMany', { q: rest }), ...found.map((b) => `${b.label}${mark(b.id)}`)]);
        return;
      }
      case 'retry': {
        const lastQuestion = [...messages].reverse().find((m) => m.role === 'user' && m.id > 0);
        if (!lastQuestion) say([t('chat.slash.retryNone')]);
        else {
          setNotice(null);
          sendText(lastQuestion.content);
        }
        return;
      }
      case 'export': {
        const open = currentChat();
        if (open) {
          setNotice(null);
          void exportOne(open);
        } else say([t('chat.slash.exportNone')]);
        return;
      }
      case 'usage': {
        const start = new Date();
        start.setHours(0, 0, 0, 0);
        const n = (v: number) => v.toLocaleString(locale);
        chatUsage(start)
          .then((u) => {
            const row = (key: string, v: typeof u.today) =>
              t(key, { input: n(v.input), output: n(v.output), turns: n(v.turns) });
            say([
              row('chat.slash.usageToday', u.today),
              row('chat.slash.usageTotal', u.total),
              ...(u.models.length
                ? [t('chat.slash.usageModels'), ...u.models.map((m) => `${m.model}: ${n(m.input + m.output)}`)]
                : []),
              ...(u.total.estimated ? [t('chat.slash.usageEstimated')] : []),
              t('chat.slash.usageNoCost'),
            ]);
          })
          .catch((err: unknown) => say([t('chat.slash.failed', { error: err instanceof Error ? err.message : '' })]));
        return;
      }
      case 'compact': {
        const open = currentChat();
        if (!open) {
          say([t('chat.slash.compactNone')]);
          return;
        }
        if (busy) {
          say([t('chat.slash.compactBusy')]);
          return;
        }
        say([t('chat.slash.compactRunning')]);
        compactConversation(open.id)
          .then((r) =>
            say([
              r.summarized
                ? t('chat.slash.compactDone', { count: r.summarized, kept: r.kept, model: r.model ?? '' })
                : t('chat.slash.compactSmall'),
            ]),
          )
          .catch((err: unknown) =>
            say([t('chat.slash.compactFailed', { error: err instanceof Error ? err.message : '' })]),
          );
        return;
      }
      case 'tasks':
        void navigate('/tasks');
        return;
      case 'memory':
        void navigate('/learning');
        return;
    }
  }

  /** A row of the "/" menu: commands run at once, a skill goes in at the caret, a Trợ lý
   * opens on its page. */
  function pickSlash(item: SlashItem) {
    const token = slashToken(draft, caret);
    if (!token) return;
    if (item.kind === 'session' || item.kind === 'system') {
      if (ARG_COMMANDS.includes(item.slug)) {
        const text = `/${item.slug} `;
        pendingCaret.current = text.length;
        setDraft(text);
        setCaret(text.length);
        return;
      }
      setDraft('');
      setCaret(0);
      runCommand(item.slug as CommandName, '');
      return;
    }
    if (item.kind === 'agent' || item.kind === 'workflow') {
      void navigate(`/partners?p=${encodeURIComponent(`${item.kind}:${item.slug}`)}`);
      return;
    }
    const text = `${draft.slice(0, token.start)}/${item.slug} ${draft.slice(token.end).replace(/^ /, '')}`;
    const at = token.start + item.slug.length + 2;
    pendingCaret.current = at;
    setDraft(text);
    setCaret(at);
  }

  function onKey(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Tab' && !event.shiftKey && !draft && suggestion && !slashOpen) {
      event.preventDefault();
      takeSuggestion();
      return;
    }
    if (slashOpen && !event.nativeEvent.isComposing) {
      if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        event.preventDefault();
        const step = event.key === 'ArrowDown' ? 1 : -1;
        setSlashIndex((slashIndex + step + slashItems.length) % slashItems.length);
        return;
      }
      if (event.key === 'Enter' || event.key === 'Tab') {
        event.preventDefault();
        const item = slashItems[slashIndex];
        if (item) pickSlash(item);
        return;
      }
      if (event.key === 'Escape') {
        event.preventDefault();
        setSlashClosed(slash?.start ?? null);
        return;
      }
    }
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      send();
    }
  }

  /** Tab (or the button): the grey guess becomes the draft; the owner still presses Send. */
  function takeSuggestion() {
    setDraft(suggestion);
    clearSuggestion();
    composer.current?.focus();
  }

  const search = useCallback(
    async (words: string) => {
      searched.current = words;
      const mine = searchTurn();
      if (!words) {
        setHits(null);
        return;
      }
      try {
        const found = await searchMessages(words);
        if (mine()) setHits(found);
      } catch {
        if (!mine()) return;
        searched.current = '';
        setError(t('chat.actionFailed'));
      }
    },
    [searchTurn, t],
  );

  /** Enter searches at once; typing searches after a short pause (QA2-03). */
  function runSearch(event: FormEvent) {
    event.preventDefault();
    void search(query.trim());
  }
  useEffect(() => {
    const words = query.trim();
    if (words === searched.current) return undefined;
    const timer = window.setTimeout(() => void search(words), words ? SEARCH_PAUSE_MS : 0);
    return () => window.clearTimeout(timer);
  }, [query, search]);

  /** Project chats open here too, since the project menu lists them (feedback 26/11). */
  async function openHit(hit: SearchHit) {
    const found =
      chats.find((c) => c.id === hit.conversation_id) ??
      (await getConversation(hit.conversation_id).catch(() => null));
    if (found) await openChat(found);
    else setError(t('chat.actionFailed'));
  }

  function chooseScope(next: ChatScope) {
    scopeRef.current = next;
    setScope(next);
    try {
      localStorage.setItem(SCOPE_KEY, next);
    } catch {
      // the choice then lasts until the page closes
    }
    refreshLists();
    if (!activeId) {
      // a new chat takes the new project's card, unless one is picked again (D1)
      setProvider(null);
      setModel('');
    }
  }

  /** An assistant's project filter, kept per assistant in this browser (#15). */
  function choosePersonaScope(next: string | null) {
    setPersonaScope(next);
    if (!persona?.startsWith('agent:')) return;
    try {
      if (next) localStorage.setItem(PERSONA_SCOPE_KEY + persona.slice(6), next);
      else localStorage.removeItem(PERSONA_SCOPE_KEY + persona.slice(6));
    } catch {
      // the choice then lasts until the page closes
    }
  }

  async function addProject(name: string): Promise<boolean> {
    try {
      const project = await createProject({ name });
      if (!(await refreshProjects())) setProjects((rows) => [...rows, project]);
      chooseScope(project.id);
      return true;
    } catch {
      setError(t('chat.scope.createFailed'));
      return false;
    }
  }

  async function move(target: Conversation, projectId: string | null) {
    try {
      const moved = await moveChat(target.id, projectId);
      if (moved.id === activeId) setOpened(moved);
      await Promise.all([refreshChats(), refreshProjects()]);
    } catch {
      setError(t('chat.actionFailed'));
    }
  }

  /** Change a chat from its row menu or the header, then refresh both lists. */
  async function patchChat(chat: Conversation, patch: Parameters<typeof updateConversation>[1]): Promise<boolean> {
    setError(null);
    try {
      const updated = await updateConversation(chat.id, patch);
      if (updated.id === activeId) setOpened(updated);
      await Promise.all([refreshChats(), refreshArchived()]);
      return true;
    } catch {
      setError(t('chat.actionFailed'));
      return false;
    }
  }

  /** "Chuyển về Ollama" (B2): the chat goes back to the local card it left. */
  async function backToLocal(target: Conversation, card: ProviderInfo) {
    try {
      const updated = await updateConversation(target.id, { provider: card.id });
      if (updated.id === activeId) setOpened(updated);
      setProvider(card.id);
      setModel('');
      await refreshChats();
    } catch {
      setError(t('chat.actionFailed'));
    }
  }

  async function togglePin(chat: Conversation) {
    await patchChat(chat, { pinned: !chat.pinned });
  }

  async function remove(chat: Conversation) {
    try {
      await deleteConversation(chat.id);
      if (activeId === chat.id) await openChat(null);
      await Promise.all([refreshChats(), refreshArchived()]);
    } catch {
      setError(t('chat.actionFailed'));
    }
  }

  async function moveToNewProject(chat: Conversation, name: string) {
    try {
      const project = await createProject({ name });
      await refreshProjects();
      await move(chat, project.id);
    } catch {
      setError(t('chat.scope.createFailed'));
    }
  }

  async function exportOne(chat: Conversation) {
    try {
      const done = await exportChat(
        chat,
        {
          untitled: t('chat.untitled'),
          you: t('chat.you'),
          exported: (when) => t('chat.menu.exportedAt', { when }),
        },
        locale,
      );
      if (!done) setError(t('chat.menu.exportEmpty'));
    } catch {
      setError(t('chat.menu.exportFailed'));
    }
  }

  function rowAction(chat: Conversation, action: Exclude<RowAction, { type: 'rename' }>) {
    switch (action.type) {
      case 'pin':
        void togglePin(chat);
        break;
      case 'move':
        void move(chat, action.projectId);
        break;
      case 'newProject':
        void moveToNewProject(chat, action.name);
        break;
      case 'export':
        void exportOne(chat);
        break;
      case 'unread':
        // Marking the chat on screen unread keeps its dot until it is opened again.
        if (chat.id === activeId) setHeldUnread(chat.id);
        void patchChat(chat, { unread: true });
        break;
      case 'read':
        if (heldUnread === chat.id) setHeldUnread(null);
        void patchChat(chat, { unread: false });
        break;
      case 'archive':
        void patchChat(chat, { archived: true });
        break;
      case 'restore':
        void patchChat(chat, { archived: false });
        break;
      case 'delete':
        void remove(chat);
        break;
    }
  }

  function openArchived(open: boolean) {
    setArchivedView(open);
    setHits(null);
    setQuery('');
    if (open) void refreshArchived();
  }

  async function rename(event: FormEvent) {
    event.preventDefault();
    const title = renaming?.trim();
    setRenaming(null);
    if (!activeId || !title) return;
    try {
      await updateConversation(activeId, { title });
      await Promise.all([refreshChats(), refreshArchived()]);
    } catch {
      setError(t('chat.actionFailed'));
      setRenaming((now) => now ?? title);
    }
  }

  async function saveAsNote(message: ChatMessage): Promise<string | null> {
    const title = currentChat()?.title || t('chat.untitled');
    const path = notePathFor(title, new Date());
    try {
      await saveNote(
        path,
        `${message.content.trim()}\n`,
        { title, source: 'chat', conversation: activeId ?? '' },
        null,
      );
      return path;
    } catch {
      setError(t('chat.saveNoteFailed'));
      return null;
    }
  }

  /** "Tạo việc" (round 10, G2): the message becomes a card, its first line the title, with a
   * link back to this chat; a chat of a project gives the card that project. */
  async function createTask(message: ChatMessage): Promise<string | null> {
    const chat = currentChat();
    const text = message.content.trim();
    const first = text
      .split('\n')
      .map((line) => line.replace(/^[#>*\-\s]+/, '').trim())
      .find(Boolean);
    const title = (first || chat?.title || t('chat.untitled')).slice(0, 120);
    try {
      const card = await createCard({
        title,
        description: text.slice(0, 20000),
        source: 'chat',
        ...(chat?.project_id ? { project_id: chat.project_id } : {}),
        ...(activeId ? { links: [{ kind: 'chat' as const, target: activeId }] } : {}),
      });
      return card.id;
    } catch {
      setError(t('chat.makeTaskFailed'));
      return null;
    }
  }

  function answer(approve: boolean, minutes = 0) {
    if (!confirming) return;
    socket.current?.confirm(confirming.id, approve, minutes);
    setConfirming(null);
  }

  function togglePanel(which: 'list' | 'side') {
    if (narrow()) {
      setPanel((p) => (p === which ? null : which));
      return;
    }
    change(which === 'list' ? { listOpen: !columns.listOpen } : { sideOpen: !columns.sideOpen });
  }

  // A new request opens the right column. On a phone that is state of this component, set
  // while rendering; on a wide screen it is the saved column layout, changed after.
  const [seenSideRequest, setSeenSideRequest] = useState(0);
  if (sideRequest !== seenSideRequest) {
    setSeenSideRequest(sideRequest);
    if (sideRequest && narrow()) setPanel('side');
  }
  useEffect(() => {
    if (sideRequest && !narrow()) change({ sideOpen: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per request
  }, [sideRequest]);

  // What the buttons under a message do, always as this page is now, in functions that stay the same:
  // a key typed in the box does not draw every message again.
  const deeds = useRef({ sendText, saveAsNote, createTask, undo });
  useEffect(() => {
    deeds.current = { sendText, saveAsNote, createTask, undo };
  });
  const editSent = useCallback((message: ChatMessage, text: string) => void deeds.current.sendText(text, message.id), []);
  const keepAsNote = useCallback((message: ChatMessage) => deeds.current.saveAsNote(message), []);
  const makeTask = useCallback((message: ChatMessage) => deeds.current.createTask(message), []);
  const takeBack = useCallback((message: ChatMessage, index: number) => deeds.current.undo(message, index), []);

  const chat = currentChat();
  const pick = chosen();
  // Connected again: the "not connected yet" line has nothing left to say (QA2-013).
  const shownError = connection === 'open' && error === t('chat.error.offline') ? null : error;
  // The chat on screen counts as read, unless the owner marked it unread.
  const readOnScreen = (rows: Conversation[]) =>
    rows.map((c) => (c.unread && c.id === activeId && c.id !== heldUnread ? { ...c, unread: false } : c));
  const chatProject = chat?.project_id ? projects.find((p) => p.id === chat.project_id) : undefined;
  // A project's own Effort applies to its chats on the project's own card (round 14 D1).
  const effortProject = chatProject ?? (activeId ? undefined : (scopeProject ?? undefined));
  const projectEffort =
    effortProject?.provider && effortProject.provider === pick.provider && isEffort(effortProject.effort)
      ? effortProject.effort
      : undefined;
  const context = pending ? pending.context : attached && !activeId ? [attached] : latestContext(messages);
  const tools = useMemo(() => toolsUsed(messages), [messages]);
  const labels = useMemo(() => Object.fromEntries(providers.map((e) => [e.id, e.label])), [providers]);
  const busy = pending !== null;
  // B2: the chat's local card did not answer its last question, so the chat asks before it
  // goes to the cloud; the question is asked again on the card the owner picks.
  const last = messages.at(-1);
  const failedOn = !pending && last?.role === 'assistant' && last.status === 'error' ? last.meta?.local : undefined;
  const failedLocal =
    last && failedOn && chat?.provider === failedOn && askDismissed !== last.id
      ? providers.find((e) => e.id === failedOn)
      : undefined;
  const failedQuestion = failedLocal ? [...messages].reverse().find((m) => m.role === 'user' && m.id > 0) : undefined;
  // B2: the local card this chat left answers again: the way back is offered.
  const leftLocal = chat?.left_local ?? null;
  const leftCard = leftLocal ? providers.find((e) => e.id === leftLocal) : undefined;
  const leftDown = Boolean(leftCard?.down);
  const backCard =
    chat && leftCard?.configured && !leftDown && !busy && !backLater.includes(chat.id) ? leftCard : undefined;
  useEffect(() => {
    if (!leftLocal || !leftDown) return undefined;
    // Eve tries the card every 2 minutes on the server (table (b) K2); the page looks as often.
    const timer = window.setInterval(() => void refreshProviders(), 120_000);
    return () => window.clearInterval(timer);
  }, [leftLocal, leftDown, refreshProviders]);
  const slash = slashToken(draft, caret);
  const slashAll = useSlashItems(slash !== null, !persona);
  const slashItems = slash ? filterSlash(slashAll, slash).slice(0, 60) : [];
  const slashOpen = slash !== null && slash.start !== slashClosed && slashItems.length > 0;
  const slashKey = slash ? `${slash.start}:${slash.query}` : '';
  const slashIndex = slashPick.key === slashKey ? Math.min(slashPick.index, slashItems.length - 1) : 0;
  const setSlashIndex = (index: number) => setSlashPick({ key: slashKey, index });

  const view: PersonaView = {
    chats: readOnScreen(chats),
    activeId,
    busy,
    open: (c) => void openChat(c),
    remove: (c) => void remove(c),
    act: rowAction,
    rename: (c, title) => patchChat(c, { title }),
    projects,
    archived: archivedChats,
    scopeProject: personaFilter,
    setScopeProject: choosePersonaScope,
    reload: async () => {
      await Promise.all([refreshChats(), refreshArchived(), refreshProjects()]);
    },
    persona,
    counts: personaCounts,
    run,
    toolMode,
    onToolMode: setPickedMode,
    toolsEnabled,
    close: () => setPanel(null),
    sideTab,
  };
  const template = `${columns.listOpen ? `${columns.list}px 6px ` : ''}minmax(0, 1fr)${
    columns.sideOpen ? ` 6px ${columns.side}px` : ''
  }`;

  const listColumn = list ? (
    list
  ) : (
    <ChatList
      chats={readOnScreen(archivedView ? archivedChats : chats)}
      activeId={activeId}
      hits={hits}
      query={query}
      now={now}
      busy={busy}
      onQuery={setQuery}
      onSearch={(e) => void runSearch(e)}
      onClearSearch={() => {
        setHits(null);
        setQuery('');
      }}
      onOpen={(c) => {
        void openChat(c);
      }}
      onOpenHit={(hit) => void openHit(hit)}
      onAction={rowAction}
      onRename={(c, title) => patchChat(c, { title })}
      scopeMenu={
        <ProjectScope
          projects={projects}
          scope={scope}
          disabled={busy}
          onScope={(next) => chooseScope(next)}
          onCreate={addProject}
          onOpenProject={(id) => void navigate(`/projects/${id}`)}
        />
      }
      projects={projects}
      showProject={scope === 'all'}
      emptyText={scope === 'all' ? undefined : t('chat.noChatsHere')}
      archivedView={archivedView}
      archivedCount={moreArchived ? `${archivedChats.length}+` : archivedChats.length}
      onOlder={(archivedView ? moreArchived : moreChats) ? loadOlder : undefined}
      onArchivedView={openArchived}
    />
  );
  const sideColumn = side ? (
    side
  ) : (
    <ContextPanel
      chat={chat}
      context={context}
      guides={pending ? (pending.help ?? []) : latestHelp(messages)}
      tools={tools}
      toolMode={toolMode}
      onToolMode={setPickedMode}
      toolsEnabled={toolsEnabled}
      provider={providers.find((e) => e.id === ((chat ? chat.provider : pick.provider) || defaultProvider))}
      messageCount={messages.filter((m) => m.id > 0).length}
      busy={busy}
      locale={locale}
    />
  );
  /** A workflow chat runs its steps on each assistant's own Model: nothing to pick. */
  const picksModel = !persona?.startsWith('workflow:');
  const modelProps = {
    providers,
    defaultProvider,
    provider: pick.provider,
    model: pick.model,
    own: personaModel,
    onPick: (id: string, chosen: string) => {
      setProvider(id);
      setModel(chosen);
    },
    effort,
    baseEffort: projectEffort,
    onEffort: setEffort,
    used: contextTokens(messages),
    disabled: busy,
    locale,
  };
  return (
    <PersonaViewContext.Provider value={view}>
      {phone && (
        <ChatPhoneBar
          persona={bar}
          chat={chat}
          project={chatProject}
          projects={projects}
          busy={busy}
          list={listColumn}
          side={sideColumn}
          panel={panel}
          onPanel={(next, tab) => {
            if (tab) setSideTab(tab);
            setPanel(next);
          }}
          onNew={() => void openChat(null)}
          onAction={rowAction}
          onRename={(c, title) => patchChat(c, { title })}
          model={picksModel ? modelProps : null}
        />
      )}
      <div
        className="cx"
        data-list={columns.listOpen ? 'open' : 'closed'}
        data-side={columns.sideOpen ? 'open' : 'closed'}
        data-panel={panel ?? undefined}
        style={{ '--cx-cols': template } as CSSProperties}
      >
        {!phone && listColumn}
        <div
          className="cx-resize cx-resize-list"
          role="separator"
          aria-orientation="vertical"
          aria-label={t('chat.resizeList')}
          aria-valuemin={200}
          aria-valuemax={420}
          aria-valuenow={columns.list}
          tabIndex={0}
          {...handle('list')}
        />

        <section className="cx-main" aria-label={t('chat.title')}>
          {phone ? (
            <>
              {bar && chat?.title && <p className="cx-ph-line one">{chat.title}</p>}
              {chat?.archived && (
                <p className="cx-ph-line">
                  <Archive aria-hidden="true" />
                  <span>{t('chat.archived.chip')}</span>
                  <button type="button" className="link" onClick={() => void patchChat(chat, { archived: false })}>
                    {t('chat.menu.restore')}
                  </button>
                </p>
              )}
              <p className={connection === 'open' ? 'visually-hidden' : 'cx-ph-line'} role="status">
                {t(`chat.connection.${connection}`)}
              </p>
            </>
          ) : (
            <div className="cx-head">
              <button
                type="button"
                className="cx-icon"
                onClick={() => togglePanel('list')}
                aria-label={t('chat.toggleList')}
                title={t('chat.toggleList')}
              >
                <PanelLeft aria-hidden="true" />
              </button>
              {renaming !== null ? (
                <form className="cx-rename" onSubmit={(e) => void rename(e)}>
                  <label className="visually-hidden" htmlFor="cx-rename">
                    {t('chat.renameLabel')}
                  </label>
                  <input
                    id="cx-rename"
                    value={renaming}
                    maxLength={200}
                    autoFocus
                    onChange={(e) => setRenaming(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Escape') setRenaming(null);
                    }}
                  />
                  <button type="submit" className="cx-icon" aria-label={t('chat.renameSave')}>
                    <Check aria-hidden="true" />
                  </button>
                  <button type="button" className="cx-icon" onClick={() => setRenaming(null)} aria-label={t('common.cancel')}>
                    <X aria-hidden="true" />
                  </button>
                </form>
              ) : (
                <h2 className="cx-title">{chat ? chat.title || t('chat.untitled') : t('chat.new')}</h2>
              )}
              {chatProject && renaming === null && (
                <button
                  type="button"
                  className="cx-proj-chip"
                  onClick={() => void navigate(`/projects/${chatProject.id}`)}
                  title={t('chat.projectOf', { name: chatProject.name })}
                >
                  <Folder aria-hidden="true" />
                  <span>{chatProject.name}</span>
                </button>
              )}
              {chat?.archived && renaming === null && (
                <span className="cx-arch-chip">
                  <Archive aria-hidden="true" />
                  <span>{t('chat.archived.chip')}</span>
                  <button type="button" onClick={() => void patchChat(chat, { archived: false })}>
                    {t('chat.menu.restore')}
                  </button>
                </span>
              )}
              {chat && renaming === null && (
                <>
                  <button
                    type="button"
                    className="cx-icon"
                    onClick={() => setRenaming(chat.title)}
                    aria-label={t('chat.rename')}
                    title={t('chat.rename')}
                  >
                    <Pencil aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    className="cx-icon"
                    onClick={() => void togglePin(chat)}
                    aria-pressed={chat.pinned ? 'true' : 'false'}
                    aria-label={t(chat.pinned ? 'chat.unpin' : 'chat.pin')}
                    title={t(chat.pinned ? 'chat.unpin' : 'chat.pin')}
                  >
                    {chat.pinned ? <PinOff aria-hidden="true" /> : <Pin aria-hidden="true" />}
                  </button>
                </>
              )}
              {/* Shown only while the link to Eve is down, as in ma_nguon-mau (review C4, 26/11);
                  when connected it stays for screen readers only. */}
              <span
                className={`cx-conn cx-conn-${connection}${connection === 'open' ? ' visually-hidden' : ''}`}
                role="status"
              >
                {t(`chat.connection.${connection}`)}
              </span>
              <button
                type="button"
                className="cx-icon"
                onClick={() => togglePanel('side')}
                aria-label={t('chat.toggleSide')}
                title={t('chat.toggleSide')}
              >
                <PanelRight aria-hidden="true" />
              </button>
            </div>
          )}

          <div className={`cx-messages${look ? ' cx-messages-z' : ''}`} aria-live="polite" aria-busy={busy ? 'true' : undefined}>
            {messages.length === 0 && !pending && (
              <div className="cx-welcome">
                <EveSymbol size={48} />
                {welcome ?? <p>{t('chat.empty')}</p>}
                {!activeId && scopeProject && (
                  <p className="cx-in-project">
                    <Folder aria-hidden="true" />
                    {t('chat.inProject', { name: scopeProject.name })}
                  </p>
                )}
              </div>
            )}
            {messages.map((m) => (
              <MessageView
                key={m.id}
                message={m}
                conversationId={activeId}
                locale={locale}
                busy={busy}
                onEdit={m.role === 'user' ? editSent : undefined}
                onSaveNote={m.role === 'assistant' ? keepAsNote : undefined}
                onCreateTask={makeTask}
                onUndo={m.role === 'assistant' ? takeBack : undefined}
                labels={labels}
                resonance={felt.get(m.id)?.resonance}
                pursue={felt.get(m.id)?.pursue}
                look={look}
                newest={m === last && m.role === 'assistant' && !pending}
              />
            ))}
            {pending && (
              <MessageView
                message={{
                  id: 0,
                  role: 'assistant',
                  content: pending.text.replace(/\s*EVE_GOAL:[\s\S]*$/, ''),
                  provider: pick.provider || null,
                  model: null,
                  input_tokens: 0,
                  output_tokens: 0,
                  tokens_estimated: false,
                  status: 'complete',
                  created_at: pending.startedAt,
                  meta: { reroute: pending.reroute, images: pending.images },
                }}
                conversationId={pending.conversationId ?? activeId}
                live={{
                  tools: pending.tools,
                  compacting: pending.compacting,
                  context: pending.context,
                  receipts: pending.receipts,
                  plan: pending.plan,
                  help: pending.help,
                  notice: pending.notice ?? null,
                }}
                locale={locale}
                busy
                labels={labels}
                look={look}
              />
            )}
            {notice && (
              <div className="cx-notice" role="status">
                <p className="cx-notice-head">
                  <code>/{notice.command}</code>
                  <button
                    type="button"
                    className="cx-icon"
                    onClick={() => setNotice(null)}
                    aria-label={t('chat.slash.close')}
                    title={t('chat.slash.close')}
                  >
                    <X aria-hidden="true" />
                  </button>
                </p>
                <ul>
                  {notice.lines.map((line, i) => (
                    <li key={i}>{line}</li>
                  ))}
                </ul>
              </div>
            )}
            {goalBar && (
              <div className="cx-goal" role="status">
                <span title={goalBar.text}>{t('chat.goal.bar', { n: goalBar.round, max: 5, text: goalBar.text })}</span>
                <button
                  type="button"
                  className="cx-ghost"
                  onClick={() => {
                    socket.current?.cancel();
                    goalRef.current = null;
                    setGoalBar(null);
                  }}
                >
                  {t('chat.goal.off')}
                </button>
              </div>
            )}
            {confirming && (
              <div className="cx-confirm" role="alertdialog" aria-labelledby="confirm-title">
                <h3 id="confirm-title">
                  {confirming.service
                    ? t('chat.confirm.serviceTitle', { service: confirming.service })
                    : t('chat.confirm.title', { name: confirming.tool })}
                </h3>
                {confirming.untrusted && <p>{t('chat.confirm.untrusted')}</p>}
                <p>{confirming.service ? t('chat.confirm.serviceHelp') : confirming.description}</p>
                <p className="muted">
                  {confirming.source} · {t(`tools.levels.${confirming.level}`)}
                </p>
                <pre>{confirming.arguments}</pre>
                <div className="cx-confirm-actions">
                  <button type="button" className="cx-primary" onClick={() => answer(true)}>
                    {t('chat.confirm.once')}
                  </button>
                  {confirming.max_minutes > 0 && (
                    <button type="button" className="cx-ghost" onClick={() => answer(true, confirming.max_minutes)}>
                      {t('chat.confirm.minutes', { count: confirming.max_minutes })}
                    </button>
                  )}
                  <button type="button" className="cx-ghost" onClick={() => answer(false)}>
                    {t('chat.confirm.deny')}
                  </button>
                </div>
              </div>
            )}
            {failedLocal && failedQuestion && (
              <LocalAsk
                key={last?.id}
                card={failedLocal}
                providers={providers}
                order={order}
                disabled={busy || connection !== 'open'}
                onPick={(id, chosenModel) =>
                  void sendText(failedQuestion.content, failedQuestion.id, { provider: id, model: chosenModel })
                }
                onDismiss={() => setAskDismissed(last?.id ?? null)}
              />
            )}
            <div ref={bottom} />
          </div>

          {workBox === 'folder' && (
            <WorkFolderDialog
              current={workFolder}
              onClose={() => setWorkBox(null)}
              onPick={(root, path) => void pickWorkFolder(root, path)}
              onUnpin={() => void dropWorkFolder()}
            />
          )}
          {workBox === 'repo' && (
            <RepoDialog
              busy={repoBusy}
              failed={repoFailed}
              onClose={() => setWorkBox(null)}
              onPick={(repo, ref) => {
                const [owner = '', name = ''] = repo.full_name.split('/');
                void pickRepo(owner, name, ref || '');
              }}
            />
          )}
          {workBox === 'changes' && activeId && <ChangesDialog chatId={activeId} onClose={() => setWorkBox(null)} />}
          {drawing && (
            <DrawDialog
              conversationId={activeId}
              pictures={files.flatMap((f) => (f.image && f.att ? [{ att: f.att, preview: f.preview }] : []))}
              initial={draft}
              onClose={() => setDrawing(false)}
              onDone={(cid, used) => void drawn(cid, used)}
            />
          )}

          {backCard && chat && (
            <LocalBack
              card={backCard}
              disabled={busy}
              onBack={() => void backToLocal(chat, backCard)}
              onLater={() => setBackLater((ids) => [...ids, chat.id])}
            />
          )}

          {shownError && (
            <Said>
              <p className="error cx-error" role="alert">
                {shownError}
              </p>
            </Said>
          )}

          <form
            className={dragOver ? 'cx-composer drag' : 'cx-composer'}
            onSubmit={send}
            onDragOver={(e) => {
              if (busy || !e.dataTransfer.types.includes('Files')) return;
              e.preventDefault();
              e.dataTransfer.dropEffect = 'copy';
              setDragOver(true);
            }}
            onDragLeave={(e) => {
              if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragOver(false);
            }}
            onDrop={(e) => {
              if (!e.dataTransfer.types.includes('Files')) return;
              e.preventDefault();
              setDragOver(false);
              const dropped = Array.from(e.dataTransfer.files);
              if (!busy && dropped.length) attachFiles(dropped);
            }}
          >
            {workFolder && (
              <p className={workFolder.exists ? 'cx-work-chip' : 'cx-work-chip gone'} title={workFolder.exists ? undefined : t('chat.folder.gone')}>
                <Folder aria-hidden="true" />
                <span>{t('chat.folder.chip', { name: workFolder.name })}</span>
                <button type="button" onClick={() => void dropWorkFolder()} aria-label={t('chat.folder.unpin')} title={t('chat.folder.unpin')}>
                  <X aria-hidden="true" />
                </button>
              </p>
            )}
            {repos.map((row) => (
              <p key={row.id} className="cx-work-chip">
                <GitBranch aria-hidden="true" />
                <span>{t('chat.repo.chip', { name: row.repo, ref: row.ref })}</span>
                <button type="button" onClick={() => void dropRepo(row)} aria-label={t('chat.repo.remove')} title={t('chat.repo.remove')}>
                  <X aria-hidden="true" />
                </button>
              </p>
            ))}
            {attached && !activeId && (
              <p className="cx-attached">
                <FileText aria-hidden="true" />
                <span>{t('chat.note.attached', { title: attached.title })}</span>
                <button
                  type="button"
                  className="cx-icon"
                  onClick={() => setAttached(null)}
                  aria-label={t('chat.note.remove')}
                  title={t('chat.note.remove')}
                >
                  <X aria-hidden="true" />
                </button>
              </p>
            )}
            {files.length > 0 && (
              <ul className="cx-files" aria-label={t('chat.files.list')}>
                {files.map((f) => (
                  <li key={f.key} className={`cx-file${f.image ? ' pic' : ''}${f.error ? ' bad' : ''}`}>
                    {f.preview ? <img className="cx-file-thumb" src={f.preview} alt="" /> : <FileText aria-hidden="true" />}
                    <span className="cx-file-name">{f.name}</span>
                    <small role={f.error ? 'alert' : undefined}>
                      {f.error ??
                        (f.att
                          ? f.image
                            ? t('chat.files.imageReady')
                            : f.att.truncated
                              ? t('chat.files.cut')
                              : t('chat.files.ready')
                          : t('chat.files.reading'))}
                    </small>
                    <button
                      type="button"
                      className="cx-icon"
                      onClick={() => dropStaged(f.key)}
                      aria-label={t('chat.files.remove', { name: f.name })}
                      title={t('chat.files.remove', { name: f.name })}
                    >
                      <X aria-hidden="true" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
            {/* As in ma_nguon-mau (owner, M12 03/12): "+", the text and Send on one row inside the
                rounded box; Model, Effort and the context ring on a row under it, on the right. */}
            {slashOpen && slash && (
              <SlashMenu
                items={slashItems}
                index={slashIndex}
                grouped={slash.query === ''}
                onHover={setSlashIndex}
                onPick={pickSlash}
              />
            )}
            <div className="cx-composer-box">
              <ComposerPlus
                started={Boolean(activeId)}
                disabled={busy}
                onAttachNote={(note) => {
                  setAttached({ kind: 'note', path: note.path, title: note.title });
                  composer.current?.focus();
                }}
                onAttachFiles={attachFiles}
                onDraw={persona ? undefined : () => setDrawing(true)}
                suggestOn={suggestOn}
                onSuggest={setSuggestOn}
                onFolder={persona ? undefined : () => setWorkBox('folder')}
                onChanges={persona ? undefined : () => setWorkBox('changes')}
                onRepo={persona ? undefined : () => setWorkBox('repo')}
              />
              <label className="visually-hidden" htmlFor="chat-input">
                {t('chat.input')}
              </label>
              <textarea
                ref={composer}
                id="chat-input"
                rows={1}
                value={draft}
                maxLength={32000}
                placeholder={suggestion && !draft ? suggestion : phone && bar ? t('chat.phone.input', { name: bar.title }) : t('chat.input')}
                onChange={(e) => {
                  setDraft(e.target.value);
                  setCaret(e.target.selectionStart ?? e.target.value.length);
                  setSlashClosed(null);
                }}
                onSelect={(e) => setCaret(e.currentTarget.selectionStart ?? 0)}
                onPaste={(e) => {
                  // A picture or file pasted into the box is attached, as with "Đính kèm file" (5D).
                  const pasted = Array.from(e.clipboardData.files);
                  if (!pasted.length) return;
                  e.preventDefault();
                  if (!busy) attachFiles(pasted.map((f, i) => namedPaste(f, i)));
                }}
                onKeyDown={onKey}
                aria-autocomplete="list"
                aria-controls={slashOpen ? 'chat-slash-menu' : undefined}
              />
              {suggestion && !draft && (
                <button
                  type="button"
                  className="cx-suggest-use"
                  onClick={takeSuggestion}
                  aria-label={t('chat.suggest.use', { text: suggestion })}
                  title={t('chat.suggest.use', { text: suggestion })}
                >
                  {phone ? t('chat.phone.use') : 'Tab'}
                </button>
              )}
              <MicButton
                disabled={connection !== 'open'}
                onText={(heard) => {
                  setDraft((d) => (d.trim() ? `${d.replace(/\s+$/, '')} ${heard}` : heard));
                  composer.current?.focus();
                }}
              />
              {canSteer && draft.trim() && (
                <button
                  type="submit"
                  className="cx-send"
                  disabled={connection !== 'open'}
                  aria-label={t('chat.steer')}
                  title={t('chat.steer')}
                >
                  <Send aria-hidden="true" />
                </button>
              )}
              {pending ? (
                <button
                  type="button"
                  className="cx-send cx-send-stop"
                  onClick={stopAnswer}
                  aria-label={t('chat.stop')}
                  title={t('chat.stop')}
                >
                  <Square aria-hidden="true" />
                </button>
              ) : (
                <button
                  type="submit"
                  className="cx-send"
                  disabled={connection !== 'open'}
                  aria-label={t('chat.send')}
                  title={`${t('chat.send')} (Enter)`}
                >
                  <Send aria-hidden="true" />
                </button>
              )}
            </div>
            {picksModel && !phone && (
              <div className="cx-composer-bar">
                <ComposerTools {...modelProps} />
              </div>
            )}
          </form>
        </section>

        <div
          className="cx-resize cx-resize-side"
          role="separator"
          aria-orientation="vertical"
          aria-label={t('chat.resizeSide')}
          aria-valuemin={220}
          aria-valuemax={420}
          aria-valuenow={columns.side}
          tabIndex={0}
          {...handle('side')}
        />
        {!phone && sideColumn}
        {panel && <button type="button" className="cx-scrim" aria-label={t('chat.closePanel')} onClick={() => setPanel(null)} />}
      </div>
    </PersonaViewContext.Provider>
  );
}
