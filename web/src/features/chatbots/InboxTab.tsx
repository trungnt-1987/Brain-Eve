// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Hội thoại tab of the Chatbot page (v0.0.3 Đợt 3, 3B): every conversation of the channel
// accounts, who is handling it (worked out by the server, never here), the chat, the A.I.'s
// draft, the Thông tin panel and "Bàn với Trợ lý". The list refreshes every 5 seconds.
import {
  Fragment,
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import {
  ArrowLeft,
  Bot,
  MessageSquareReply,
  MessageSquareText,
  PanelRight,
  Paperclip,
  SendHorizontal,
  Settings2,
  Sparkles,
  Tag as TagGlyph,
  UserRound,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { ApiError } from "../../api";
import i18n from "../../i18n";

import { PhoneHead } from "../../shell/phone/PhoneBar";
import { confirm } from "../../ui/confirm";
import { formatDateTime, formatTime } from "../../ui/datetime";
import { ActionSheet, Sheet, type SheetEntry } from "../../ui/Sheet";
import { useKept, useKeptNote } from "../../ui/useKept";
import { useLongPress } from "../../ui/useLongPress";
import { usePhone } from "../../ui/usePhone";
import { usePoll } from "../../ui/usePoll";
import {
  type Account,
  aiReply,
  type Conversation,
  type ConversationDetail,
  draftAction,
  getConversation,
  type InboxFilter,
  type InboxMessage,
  type InboxPage,
  listConversations,
  listMessages,
  listTags,
  markRead,
  type Mode,
  ownerReply,
  pinMessage,
  resendMessage,
  sendAttachment,
  setAi,
  setChatTag,
  setMode,
  type Tag,
  type Who,
} from "./api";
import { Avatar } from "./Avatar";
import { ChatMenu, chatEntries, useChatActions } from "./ChatMenu";
import { dayLabel, placeMessages } from "./grouping";
import { shortPreview } from "./preview";
import { InfoPanel } from "./InfoPanel";
import { forgetNote, isOvertaken, noteTime, useFailedNotes, useSettledNote } from "./noteDrafts";
import { MessageMedia } from "./MessageMedia";
import { MessageText, messageLine } from "./MessageText";
import { InboxChips, MessageSheet, ModeChip, PhoneRow, useChatInAddress } from "./phone";
import {
  MoreMenu,
  TagFilter,
  TagIcon,
  TagManager,
  TagPicker,
} from "./TagMenus";
import { outcomeUnknown, plainError, plainMessage, SENDING } from "./errors";

// "Chỉ ghi lại" and "Bạn xử lý" have no filter button: those chats stay in "Tất cả".
const WHO: Who[] = ["you", "ai"];
/** What one send may hold: 10 files, 25 MB each (Zalo's limit). */
const FILES_MAX = 10;
/** The tallest the reply box grows (px), the same as max-height in chatbots.css. */
const BOX_H_MAX = 160;
const FILE_BYTES_MAX = 25 * 1024 * 1024;
/** The longest file name the server takes (clean_file_name in inbox_routes.py). */
const FILE_NAME_MAX = 120;
const MODES: Mode[] = ["ai", "draft", "human"];
const STATUSES = ["", "unread", "waiting", "pinned", "hidden"] as const;
const REFRESH_MS = 5000;
/** Rows the list starts with, and how many each "Xem thêm" adds. */
const ROWS_STEP = 50;
/** The most rows the server gives in one request. */
const ROWS_PER_REQUEST = 200;
// The width of the conversation list, set by dragging the bar beside it and kept per browser.
const LIST_W_KEY = "eve.chatbots.listWidth";
const INFO_KEY = "eve.chatbots.info";
// Wide enough for the filter buttons and "Phân loại" on one row.
const LIST_W_DEFAULT = 450;
const LIST_W_MIN = 240;
const LIST_W_MAX = 720;
const LIST_W_STEP = 24;

const clampWidth = (w: number, room = Infinity) =>
  Math.round(
    Math.max(LIST_W_MIN, Math.min(LIST_W_MAX, w, Math.max(LIST_W_MIN, room))),
  );

function savedListWidth(): number {
  try {
    const n = Number(window.localStorage.getItem(LIST_W_KEY));
    return Number.isFinite(n) && n > 0 ? clampWidth(n) : LIST_W_DEFAULT;
  } catch {
    return LIST_W_DEFAULT;
  }
}

function errorText(err: unknown): string {
  if (err instanceof ApiError) {
    const key = ATTACH_ERRORS[err.code];
    if (key) return i18n.t(key);
  }
  return plainError(err);
}

/** Refusals of a file the owner sends: shown in the owner's language, not the server's English. */
const ATTACH_ERRORS: Record<string, string> = {
  bad_file: "chatbots.inbox.errBadFile",
  payload_too_large: "chatbots.inbox.errTooBig",
  too_many_uploads: "chatbots.inbox.errBusy",
};

// ------------------------------------------------------------------------------------ list
/** The newest `want` conversations of a filter, read page by page (the server gives 200 at
 *  most per request). Every refresh reads the whole shown part again from the top, so a chat
 *  that moves up with a new message is neither shown twice nor lost; the counts and the total
 *  come from the server and cover every conversation, shown or not. */
async function readConversations(
  filter: InboxFilter,
  want: number,
  background: boolean,
): Promise<InboxPage> {
  let out: InboxPage | null = null;
  const seen = new Set<number>();
  for (let offset = 0; offset < want; offset += ROWS_PER_REQUEST) {
    const part = await listConversations(
      { ...filter, offset, limit: Math.min(ROWS_PER_REQUEST, want - offset) },
      background,
    );
    out ??= { ...part, items: [] };
    // A chat that changed place between two requests is kept once.
    for (const c of part.items) {
      if (seen.has(c.id)) continue;
      seen.add(c.id);
      out.items.push(c);
    }
    if (part.items.length === 0 || offset + part.items.length >= part.total) break;
  }
  return out ?? { items: [], total: 0, who_counts: { you: 0, ai: 0, owner: 0, log: 0 }, you_total: 0, you_by_account: {} };
}

function ConversationRow({
  c,
  active,
  onPick,
  onChanged,
  onGone,
  onError,
}: {
  c: Conversation;
  active: boolean;
  onPick: (id: number) => void;
  onChanged: () => void;
  onGone: (id: number) => void;
  onError: (message: string) => void;
}) {
  const { t } = useTranslation();
  return (
    <li className="ib-rowwrap">
      <button
        type="button"
        className={`ib-row ib-who-${c.who}${active ? " active" : ""}`}
        aria-current={active ? "true" : undefined}
        onClick={() => onPick(c.id)}
      >
        <Avatar
          name={c.title}
          src={c.avatar}
          group={c.chat_type === "group"}
          size={46}
        />
        <span className="ib-row-body">
          <span className="ib-row-head">
            <strong>
              {c.pinned ? "📌 " : ""}
              {c.title}
            </strong>
          </span>
          {/* The last message and, at the right of the same line, the unread count. */}
          <span className="ib-preview-row">
            <span className="ib-preview">
              {c.tags.slice(0, 3).map((tag) => (
                <span key={tag.id} className="ib-rowtag" title={tag.name}>
                  <TagIcon color={tag.color} size={14} />
                </span>
              ))}
              {c.last_direction === "owner"
                ? `${t("chatbots.inbox.you")}: `
                : c.last_direction === "out"
                  ? `${t("chatbots.inbox.bot")}: `
                  : ""}
              {shortPreview(c.preview)}
            </span>
            {c.unread > 0 && <span className="ib-unread">{c.unread}</span>}
          </span>
          <span className="ib-meta">
            <span className="ib-meta-l">
              <span className={`ib-dot ib-who-${c.who}`} />
              {t(`chatbots.inbox.who.${c.who}`)}
              {c.chat_type === "group" ? ` · ${t("chatbots.inbox.group")}` : ""}
              {c.chat_type === "comment"
                ? ` · ${t("chatbots.inbox.comment")}`
                : ""}
              {" · "}
              {c.account_label}
            </span>
            {c.last_at && (
              <time className="ib-time" dateTime={c.last_at}>
                {formatDateTime(c.last_at)}
              </time>
            )}
          </span>
        </span>
      </button>
      {/* Beside the row, not inside its button; shown when the pointer is over the row. */}
      <div className="ib-row-more">
        <ChatMenu chat={c} onChanged={onChanged} onGone={onGone} onError={onError} />
      </div>
    </li>
  );
}

// ----------------------------------------------------------------------------------- pinned
/** Pinned messages the way Zalo shows them: a card with a message icon, "Tin nhắn" in bold, the
 *  sender and the text, and a "⋯" menu to unpin. The newest pin shows; the others open with
 *  "Xem thêm". */
function PinnedList({
  pins,
  customer,
  busy,
  onUnpin,
}: {
  pins: ConversationDetail["pins"];
  customer: string;
  busy: boolean;
  onUnpin: (messageId: number) => void;
}) {
  const { t } = useTranslation();
  const [all, setAll] = useState(false);
  const shown = all ? pins : pins.slice(0, 1);
  const sender = (p: ConversationDetail["pins"][number]) =>
    p.direction === "owner"
      ? t("chatbots.inbox.you")
      : p.direction === "out"
        ? t("chatbots.inbox.bot")
        : p.sender_name || customer;
  return (
    <div className="ib-pinned">
      {shown.map((p) => (
        <div key={p.id} className="ib-pincard">
          <MessageSquareText
            className="ib-pincard-icon"
            size={20}
            aria-hidden="true"
          />
          <div className="ib-pincard-body">
            <strong>{t("chatbots.inbox.info.pinTitle")}</strong>
            <span>
              {sender(p)}: {p.text}
            </span>
          </div>
          <MoreMenu label={t("chatbots.inbox.info.pinActions")}>
            <button
              type="button"
              role="menuitem"
              className="ib-pop-item"
              disabled={busy}
              onClick={() => onUnpin(p.id)}
            >
              {t("chatbots.inbox.menu.unpinMessage")}
            </button>
          </MoreMenu>
        </div>
      ))}
      {pins.length > 1 && (
        <button
          type="button"
          className="link ib-pinned-more"
          aria-expanded={all}
          onClick={() => setAll((v) => !v)}
        >
          {all
            ? t("chatbots.inbox.info.pinLess")
            : t("chatbots.inbox.info.pinMore", { count: pins.length - 1 })}
        </button>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------------ one chat
function ChatPane({
  id,
  tags,
  refreshKey,
  onBack,
  onGone,
  onListChanged,
  onManageTags,
}: {
  id: number;
  tags: Tag[];
  refreshKey: number;
  onBack: () => void;
  /** Deleted, left or marked unread from the phone's "⋯". */
  onGone: (id: number) => void;
  onListChanged: () => void;
  onManageTags: () => void;
}) {
  const { t } = useTranslation();
  const [detail, setDetail] = useState<ConversationDetail | null>(null);
  /** When it was asked for (``noteTime``): an answer overtaken by a newer one is not shown. */
  const [asked, setAsked] = useState(0);
  const newestAsked = useRef(0);
  const [messages, setMessages] = useState<InboxMessage[]>([]);
  const [older, setOlder] = useState<InboxMessage[]>([]);
  const [text, setText] = useKept(`inbox.${id}.text`, "");
  const [files, setFiles] = useKept<File[]>(`inbox.${id}.files`, []);
  const fileInput = useRef<HTMLInputElement>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  // The draft of the AI as the owner changed it; a newer one replaces it.
  const [draft, setDraft] = useKept(`inbox.${id}.draft`, { at: "", text: "" });
  const [learn, setLearn] = useState(true);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useKeptNote(`inbox.${id}.text.msg`, "");
  // The phone layout: the panels beside the chat are sheets; turned on its side, the open one stays open.
  const [sheet, setSheet] = useKept<"info" | "advisor" | "tags" | null>(`inbox.${id}.sheet`, null);
  // The Thông tin panel is open on a wide screen unless it was hidden; the choice is remembered.
  const [showInfo, setShowInfo] = useState(() => {
    if (sheet === "info" || sheet === "advisor") return true;
    try {
      const saved = window.localStorage.getItem(INFO_KEY);
      if (saved === "1" || saved === "0") return saved === "1";
    } catch {
      /* no storage: the default below */
    }
    return window.innerWidth > 1100;
  });
  const toggleInfo = () => {
    setSheet(null);
    setShowInfo((open) => {
      try {
        window.localStorage.setItem(INFO_KEY, open ? "0" : "1");
      } catch {
        /* the choice lasts until the page closes */
      }
      return !open;
    });
  };
  const phone = usePhone();
  const press = useLongPress();
  const [picked, setPicked] = useState<InboxMessage | null>(null);

  // `background`: the timed refresh (it must not count as the owner being active).
  const load = useCallback(
    (background = false) => {
      const time = noteTime();
      return Promise.all([
        getConversation(id, background),
        listMessages(id, 0, background),
      ])
        .then(([d, m]) => {
          if (time < newestAsked.current) return;
          newestAsked.current = time;
          setAsked(time);
          setDetail(d);
          setMessages(m);
          const { draft: written } = d;
          if (written) setDraft((old) => (old.at === written.at ? old : { at: written.at, text: written.text }));
          if (d.unread > 0)
            void markRead(id, true, background).then(() => onListChanged());
        })
        .catch((err: unknown) => setMsg(errorText(err)));
    },
    [id, onListChanged, setDraft, setMsg],
  );

  usePoll(load, REFRESH_MS, { again: refreshKey });

  // The reply box grows with its text from one line up to about six, then scrolls.
  const ready = detail !== null;
  const fitBox = useCallback(() => {
    const el = box.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, BOX_H_MAX)}px`;
  }, []);
  useLayoutEffect(fitBox, [fitBox, text, ready]);
  // Another width wraps the text differently (window resized, a side column dragged or hidden).
  useEffect(() => {
    const el = box.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    let width = el.clientWidth;
    let frame = 0;
    const watch = new ResizeObserver(() => {
      if (el.clientWidth === width) return;
      width = el.clientWidth;
      // The next frame: changing the height inside the observer makes the browser report a loop.
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(fitBox);
    });
    watch.observe(el);
    return () => {
      cancelAnimationFrame(frame);
      watch.disconnect();
    };
  }, [fitBox, ready]);

  // The newest message is shown: the thread opens at its end and follows a new message.
  const listEnd = useRef<HTMLOListElement>(null);
  const atEnd = useRef(true);
  const newest = messages.at(-1)?.id ?? 0;
  const opened = detail !== null;
  const toEnd = () => {
    const el = listEnd.current;
    if (el) el.scrollTop = el.scrollHeight;
    atEnd.current = true;
  };
  useEffect(toEnd, [newest, opened]);
  // A picture or a video gets its height when it arrives, and what stands around the list changes
  // too: the list stays at its end, unless the person scrolled up to read.
  useEffect(() => {
    const el = listEnd.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(() => {
      if (atEnd.current) toEnd();
    });
    watch.observe(el);
    for (const row of el.children) watch.observe(row);
    return () => watch.disconnect();
  }, [messages, older, opened]);

  useSettledNote(id, detail?.note, asked);
  // The note was not saved and its box is closed: said here.
  const unsaved = useFailedNotes().find(([chat]) => chat === id)?.[1];

  const chatActions = useChatActions({
    onChanged: () => {
      load();
      onListChanged();
    },
    onGone,
    onError: setMsg,
  });

  // A run may return the line to show when it is done (it wins over `done`).
  async function act(run: () => Promise<unknown>, done = "") {
    setBusy(true);
    setMsg("");
    try {
      const note = await run();
      setMsg(typeof note === "string" && note ? note : done);
      load();
      onListChanged();
      return true;
    } catch (err) {
      setMsg(t("chatbots.failed", { message: errorText(err) }));
      return false;
    } finally {
      setBusy(false);
    }
  }

  /** An answer of the bot that did not go out is sent again (QA4-06). */
  async function resend({ id: messageId, error }: InboxMessage) {
    if (
      outcomeUnknown(error) &&
      !(await confirm({
        body: t("chatbots.inbox.resendUnknown"),
        confirmLabel: t("chatbots.inbox.resend"),
      }))
    )
      return;
    const sent = await act(() => resendMessage(id, messageId), t("chatbots.inbox.resent"));
    // The older pages are not read again by themselves.
    if (sent)
      setOlder((prev) => prev.map((m) => (m.id === messageId ? { ...m, error: "" } : m)));
  }

  /** Pictures and files the owner picked or pasted: at most 10 at a time, 25 MB each. */
  function addFiles(picked: File[]) {
    const room = FILES_MAX - files.length;
    const named = (f: File) => /^[^.].*\.[A-Za-z0-9]{1,10}$/.test(f.name);
    const sendable = (f: File) => f.size > 0 && named(f) && f.name.length <= FILE_NAME_MAX;
    const fit = picked.filter((f) => f.size <= FILE_BYTES_MAX && sendable(f));
    const big = picked.find((f) => f.size > FILE_BYTES_MAX);
    // A good file whose only fault is its long name is told so, by name.
    const long = picked.find(
      (f) => f.size > 0 && f.size <= FILE_BYTES_MAX && named(f) && f.name.length > FILE_NAME_MAX,
    );
    const odd = picked.find((f) => f.size <= FILE_BYTES_MAX && !sendable(f));
    setMsg(
      big
        ? t("chatbots.inbox.tooBig", { name: big.name })
        : long
          ? t("chatbots.inbox.nameTooLong", {
              name: `${long.name.slice(0, 40)}…`,
              max: FILE_NAME_MAX,
            })
        : odd
          ? t("chatbots.inbox.errBadFile")
          : fit.length > room
            ? t("chatbots.inbox.tooMany")
            : "",
    );
    if (fit.length > 0 && room > 0) setFiles((prev) => [...prev, ...fit.slice(0, room)]);
  }

  /** Send the chosen files one after the other, the words go with the first. A file that is
   * sent leaves the list at once, so a failure halfway keeps only what is still to send. */
  async function sendFiles(id: number, words: string) {
    const queue = [...files];
    let taken = false;
    await act(async () => {
      for (const [index, file] of queue.entries()) {
        setMsg(t("chatbots.inbox.sending", { n: index + 1, total: queue.length }));
        const out = await sendAttachment(id, file, index === 0 ? words : "");
        taken = taken || out.taken_over;
        setFiles((prev) => prev.slice(1));
        if (index === 0) setText("");
      }
      return taken ? t("chatbots.inbox.takenOver") : "";
    });
  }

  const back = { label: t("chatbots.inbox.back"), onClick: onBack };
  if (!detail) {
    return (
      <section className={`ib-chat${phone ? " ib-phone" : ""}`}>
        <PhoneHead title="" sub="" back={back} bell={false} full noHelp />
        <p className="cb-muted">{msg}</p>
      </section>
    );
  }
  const all = [...older, ...messages];
  // Pictures and files can be sent on Zalo cá nhân only for now.
  const canAttach = detail.channel === "zalo_personal";
  const lastIn = [...all].reverse().find((m) => m.direction === "in");
  /** The customer wrote last and a bot serves the chat: the A.I. can be asked to answer. */
  const canAskAi = (m: InboxMessage | undefined) =>
    Boolean(detail.bot_id) && m !== undefined && m.id === lastIn?.id && all[all.length - 1]?.id === m.id;
  const askAi = () =>
    void act(async () => {
      const out = await aiReply(id, true);
      return out.silent ? t("chatbots.inbox.silentResult") : "";
    });
  // A private chat on a phone names the sender once, beside the time (the customer is the title).
  const named = !phone || detail.chat_type !== "private";
  const thread = (
    <div className="ib-thread">
      {detail.pins.length > 0 && (
        <div className="ib-pinbar">
          <PinnedList
            pins={detail.pins}
            customer={detail.title}
            busy={busy}
            onUnpin={(messageId) =>
              void act(() => pinMessage(id, messageId, false))
            }
          />
        </div>
      )}
      <ol
        className={`ib-messages${named ? "" : " ib-alone"}`}
        ref={listEnd}
        onScroll={({ currentTarget: el }) => {
          atEnd.current = el.scrollHeight - el.clientHeight - el.scrollTop < 24;
        }}
      >
        {messages.length >= 50 && (
          <li className="ib-older">
            <button
              type="button"
              className="link"
              onClick={() =>
                void listMessages(id, all[0]?.id ?? 0).then((rows) =>
                  setOlder((prev) => [...rows, ...prev]),
                )
              }
            >
              {t("chatbots.inbox.more")}
            </button>
          </li>
        )}
        {placeMessages(all).map(({ message: m, newDay, runStart, runEnd }) => (
          <Fragment key={m.id}>
          {newDay && (
            <li className="ib-day" role="separator">
              <span>
                {dayLabel(m.at, {
                  today: t("chatbots.inbox.today"),
                  yesterday: t("chatbots.inbox.yesterday"),
                  english: i18n.language === "en",
                })}
              </span>
            </li>
          )}
          <li
            className={`ib-msg ib-${m.direction}${runStart ? " ib-run-start" : ""}${runEnd ? " ib-run-end" : ""}`}
            {...(phone ? press(() => setPicked(m)) : {})}
          >
            {m.direction === "in" && runStart && named && (
              <Avatar
                name={m.sender_name}
                src={
                  detail.chat_type === "private"
                    ? detail.avatar
                    : (m.sender_avatar ?? "")
                }
                size={32}
                className="ib-msg-avatar"
              />
            )}
            {runStart && named && (
              <span className="ib-sender">
                {m.direction === "in"
                  ? m.sender_name
                  : m.direction === "owner"
                    ? t("chatbots.inbox.you")
                    : t("chatbots.inbox.bot")}
              </span>
            )}
            {m.media ? (
              [m.media, ...(m.more ?? [])].map((one, index) => (
                <MessageMedia key={one.src || index} media={one} />
              ))
            ) : (
              <MessageText message={m} channel={detail.channel} />
            )}
            {m.error === SENDING ? (
              <span className="muted">{t("chatbots.inbox.waitsTurn")}</span>
            ) : (
              m.error && (
                <span className="cb-error">
                  {outcomeUnknown(m.error)
                    ? plainMessage(m.error)
                    : t("chatbots.inbox.failed", { error: plainMessage(m.error) })}
                </span>
              )
            )}
            {m.error && m.error !== SENDING && m.direction === "out" && m.can_resend !== false && (
              <span className="ib-msg-ask">
                <button
                  type="button"
                  className="link"
                  disabled={busy}
                  onClick={() => void resend(m)}
                >
                  {t("chatbots.inbox.resend")}
                </button>
              </span>
            )}
            {(runEnd || m.pinned) && (
              <span className="ib-msg-time">
                {m.pinned ? "📌 " : ""}
                {!named && runEnd && m.direction !== "in" && (
                  <>
                    {m.direction === "owner" ? t("chatbots.inbox.you") : t("chatbots.inbox.bot")}
                    {" · "}
                  </>
                )}
                {runEnd && (
                  <time dateTime={m.at} title={formatDateTime(m.at)}>
                    {formatTime(m.at)}
                  </time>
                )}
              </span>
            )}
            {phone ? (
              // Holding the bubble does the same; this one is for a screen reader and a keyboard.
              <button
                type="button"
                className="ib-msg-more"
                aria-haspopup="dialog"
                aria-label={t("chatbots.phone.messageMenu", {
                  text: shortPreview(messageLine(m, t)).slice(0, 60),
                })}
                onClick={() => setPicked(m)}
              />
            ) : (
              <span className="ib-msg-actions">
                <button
                  type="button"
                  className="link"
                  onClick={() => void act(() => pinMessage(id, m.id, !m.pinned))}
                >
                  {m.pinned
                    ? t("chatbots.inbox.menu.unpinMessage")
                    : t("chatbots.inbox.menu.pinMessage")}
                </button>
              </span>
            )}
            {!phone && canAskAi(m) && (
              <span className="ib-msg-ask">
                <button type="button" className="link" disabled={busy} onClick={askAi}>
                  {t("chatbots.inbox.askAi")}
                </button>
              </span>
            )}
          </li>
          </Fragment>
        ))}
      </ol>
      <div className="ib-foot">
        {detail.draft && (
          <div
            className="ib-draft"
            role="region"
            aria-label={t("chatbots.inbox.draft.title")}
          >
            <h3>{t("chatbots.inbox.draft.title")}</h3>
            {detail.draft.instruction && (
              <p className="cb-muted">
                {t("chatbots.inbox.draft.order", {
                  order: detail.draft.instruction,
                })}
              </p>
            )}
            <textarea
              value={draft.text}
              rows={4}
              maxLength={8000}
              aria-label={t("chatbots.inbox.draft.title")}
              onChange={(e) => setDraft((old) => ({ ...old, text: e.target.value }))}
            />
            <label className="cb-check">
              <input
                type="checkbox"
                checked={learn}
                onChange={(e) => setLearn(e.target.checked)}
              />
              {t("chatbots.inbox.draft.learn")}
            </label>
            <div className="cb-actions">
              <button
                type="button"
                className="primary"
                disabled={busy || !draft.text.trim()}
                onClick={() =>
                  void act(async () => {
                    const out = await draftAction(
                      id,
                      "send",
                      draft.text,
                      learn,
                    );
                    return out.learned
                      ? t("chatbots.inbox.draft.learned")
                      : "";
                  })
                }
              >
                {t("chatbots.inbox.draft.send")}
              </button>
              <button
                type="button"
                className="secondary"
                disabled={busy}
                onClick={() => {
                  const order = window.prompt(
                    t("chatbots.inbox.draft.rewritePrompt"),
                  );
                  if (order?.trim())
                    void act(() => aiReply(id, false, order.trim()));
                }}
              >
                {t("chatbots.inbox.draft.rewrite")}
              </button>
              <button
                type="button"
                className="secondary"
                disabled={busy}
                onClick={() => void act(() => draftAction(id, "discard"))}
              >
                {t("chatbots.inbox.draft.discard")}
              </button>
            </div>
          </div>
        )}
        <form
          className="ib-composer"
          onSubmit={(e) => {
            e.preventDefault();
            const body = text.trim();
            if (files.length > 0) {
              void sendFiles(id, body);
              return;
            }
            if (!body) return;
            void act(async () => {
              const out = await ownerReply(id, body);
              setText("");
              return out.taken_over ? t("chatbots.inbox.takenOver") : "";
            });
          }}
        >
          <div className="ib-box">
            {files.length > 0 && (
              <ul className="ib-files">
                {files.map((f, i) => (
                  <li key={`${f.name}-${i}`}>
                    <Paperclip aria-hidden="true" />
                    <span className="ib-file-name">{f.name}</span>
                    <button
                      type="button"
                      className="link"
                      disabled={busy}
                      aria-label={t("chatbots.inbox.removeFile", { name: f.name })}
                      onClick={() => setFiles((prev) => prev.filter((_, j) => j !== i))}
                    >
                      <X aria-hidden="true" />
                    </button>
                  </li>
                ))}
              </ul>
            )}
            <div className="ib-box-row">
              {canAttach && (
                <>
                  <input
                    ref={fileInput}
                    type="file"
                    multiple
                    hidden
                    data-testid="ib-file-input"
                    onChange={(e) => {
                      addFiles([...(e.target.files ?? [])]);
                      e.target.value = "";
                    }}
                  />
                  <button
                    type="button"
                    className="ib-tool"
                    disabled={busy}
                    title={t("chatbots.inbox.attachHint")}
                    aria-label={t("chatbots.inbox.attach")}
                    onClick={() => fileInput.current?.click()}
                  >
                    <Paperclip aria-hidden="true" />
                  </button>
                </>
              )}
              <textarea
                ref={box}
                value={text}
                rows={1}
                maxLength={8000}
                placeholder={t("chatbots.inbox.composer")}
                aria-label={t("chatbots.inbox.composer")}
                onChange={(e) => setText(e.target.value)}
                onPaste={(e) => {
                  // A picture copied from anywhere goes into the list instead of the box.
                  const pictures = [...e.clipboardData.files].filter((f) =>
                    f.type.startsWith("image/"),
                  );
                  if (canAttach && pictures.length > 0) {
                    e.preventDefault();
                    addFiles(pictures);
                  }
                }}
              />
              {detail.bot_id && (
                <button
                  type="button"
                  className="ib-tool ib-tool-ai"
                  disabled={busy || !text.trim()}
                  title={t("chatbots.inbox.draftHint")}
                  aria-label={t("chatbots.inbox.draftFromOrder")}
                  onClick={() =>
                    void act(async () => {
                      await aiReply(id, false, text.trim());
                      setText("");
                    })
                  }
                >
                  <Sparkles aria-hidden="true" />
                  <span>{t("chatbots.inbox.draftFromOrder")}</span>
                </button>
              )}
              <button
                type="submit"
                className="ib-send"
                disabled={busy || (!text.trim() && files.length === 0)}
                title={t("chatbots.inbox.send")}
                aria-label={t("chatbots.inbox.send")}
              >
                <SendHorizontal aria-hidden="true" />
              </button>
            </div>
          </div>
          {!phone && detail.bot_id && detail.mode === "ai" && (
            <p className="cb-muted">{t("chatbots.inbox.sendHint")}</p>
          )}
        </form>
        {msg && <p className="cb-muted">{msg}</p>}
        {unsaved && (
          <p className="cb-error" role="alert">
            {isOvertaken(unsaved, detail.note)
              ? t("chatbots.inbox.info.noteWaits")
              : t("chatbots.inbox.info.noteFailed", { message: unsaved.error })}
          </p>
        )}
      </div>
    </div>
  );

  if (phone) {
    const menu: SheetEntry[] = [
      { icon: UserRound, label: t("chatbots.phone.customer"), onSelect: () => setSheet("info") },
      ...(detail.bot_id
        ? [{ icon: Sparkles, label: t("chatbots.inbox.info.tab.advisor"), onSelect: () => setSheet("advisor") }]
        : []),
      ...(canAskAi(lastIn)
        ? [{ icon: MessageSquareReply, label: t("chatbots.phone.askLast"), disabled: busy, onSelect: askAi }]
        : []),
      {
        icon: TagGlyph,
        label: detail.tags.length
          ? t("chatbots.phone.tagsOf", { names: detail.tags.map((x) => x.name).join(", ") })
          : t("chatbots.inbox.tag.filter"),
        onSelect: () => setSheet("tags"),
      },
      ...(detail.bot_id
        ? [
            {
              icon: Bot,
              label: t("chatbots.inbox.aiHere"),
              checked: detail.ai_allowed,
              disabled: busy,
              onSelect: () => void act(() => setAi(id, !detail.ai_allowed)),
            },
          ]
        : []),
      ...chatEntries(chatActions.list(detail), chatActions.busy),
    ];
    return (
      <section className="ib-chat ib-phone" aria-label={detail.title}>
        <PhoneHead
          title={detail.title}
          sub={detail.account_label}
          back={back}
          bell={false}
          full
          noHelp
          menu={menu}
          menuTitle={detail.title}
        >
          {detail.bot_id && (
            <ModeChip detail={detail} busy={busy} onPick={(m) => void act(() => setMode(id, m))} />
          )}
        </PhoneHead>
        {!detail.bot_id && <p className="ib-ph-line">{t("chatbots.inbox.noBot")}</p>}
        {thread}
        {(sheet === "info" || sheet === "advisor") && (
          <Sheet title={detail.title} tall className="ib-ph-info" onClose={() => setSheet(null)}>
            <InfoPanel
              key={detail.id}
              detail={detail}
              asked={asked}
              start={sheet}
              onChanged={load}
              onUseMessage={(m) => {
                setText(m);
                setSheet(null);
              }}
            />
          </Sheet>
        )}
        {sheet === "tags" && (
          <ActionSheet
            title={t("chatbots.inbox.tag.filter")}
            onClose={() => setSheet(null)}
            items={[
              ...(tags.length === 0 ? [{ note: t("chatbots.inbox.tag.none") }] : []),
              ...tags.map((tag): SheetEntry => {
                const on = detail.tags.some((x) => x.id === tag.id);
                return {
                  id: String(tag.id),
                  mark: <TagIcon color={tag.color} size={19} />,
                  label: tag.name,
                  checked: on,
                  stay: true,
                  disabled: busy,
                  onSelect: () => void act(() => setChatTag(id, tag.id, !on)),
                };
              }),
              "-",
              { icon: Settings2, label: t("chatbots.inbox.tag.manage"), onSelect: onManageTags },
            ]}
          />
        )}
        {picked && (
          <MessageSheet
            message={picked}
            onClose={() => setPicked(null)}
            onPin={() => void act(() => pinMessage(id, picked.id, !picked.pinned))}
            onAsk={canAskAi(picked) ? askAi : undefined}
          />
        )}
      </section>
    );
  }
  return (
    <section
      className={`ib-chat${showInfo ? " ib-with-info" : ""}`}
      aria-label={detail.title}
    >
      <button
        type="button"
        className="secondary ib-info-toggle"
        aria-pressed={showInfo}
        aria-label={t("chatbots.inbox.info.toggle")}
        title={t("chatbots.inbox.info.toggle")}
        onClick={toggleInfo}
      >
        <PanelRight size={18} aria-hidden="true" />
      </button>
      <div className="ib-main">
        <header className="ib-chat-head">
          <button
            type="button"
            className="secondary ib-back"
            onClick={onBack}
            aria-label={t("chatbots.inbox.back")}
            title={t("chatbots.inbox.back")}
          >
            <ArrowLeft size={18} aria-hidden="true" />
            <span className="ib-back-text">{t("chatbots.inbox.back")}</span>
          </button>
          <Avatar
            name={detail.title}
            src={detail.avatar}
            group={detail.chat_type === "group"}
            size={44}
            className="ib-head-avatar"
          />
          <div className="ib-chat-title">
            <h2>{detail.title}</h2>
            {detail.bot_id && (
              <div className="ib-controls">
                <div
                  className="ib-modes"
                  role="radiogroup"
                  aria-label={t("chatbots.inbox.mode.label")}
                >
                  {MODES.map((m) => (
                    <button
                      key={m}
                      type="button"
                      role="radio"
                      aria-checked={detail.mode === m}
                      disabled={busy}
                      onClick={() => void act(() => setMode(id, m))}
                    >
                      {t(`chatbots.inbox.mode.${m}`)}
                    </button>
                  ))}
                </div>
              </div>
            )}
            <div className="ib-chat-sub">
              <TagPicker
                tags={tags}
                chosen={detail.tags}
                busy={busy}
                onToggle={(tagId, on) =>
                  void act(() => setChatTag(id, tagId, on))
                }
                onManage={onManageTags}
              />
              <p
                className="cb-muted"
                title={`${detail.account_label}${detail.bot_name ? ` · ${detail.bot_name}` : ""} · ${t(`chatbots.inbox.code.${detail.who_code}`)}`}
              >
                {detail.account_label}
                {detail.bot_name ? ` · ${detail.bot_name}` : ""}
                {" · "}
                <span className={`ib-dot ib-who-${detail.who}`} />
                {t(`chatbots.inbox.code.${detail.who_code}`)}
              </p>
              {detail.bot_id && (
                <label className="ib-switch">
                  <span className="switch">
                    <input
                      type="checkbox"
                      role="switch"
                      checked={detail.ai_allowed}
                      disabled={busy}
                      onChange={(e) =>
                        void act(() => setAi(id, e.target.checked))
                      }
                    />
                    <span aria-hidden="true" />
                  </span>
                  {t("chatbots.inbox.aiHere")}
                </label>
              )}
            </div>
          </div>
        </header>
        {!detail.bot_id && (
          <p className="cb-muted">{t("chatbots.inbox.noBot")}</p>
        )}
        <div className="ib-body">
          {thread}
        </div>
      </div>
      {showInfo && (
        <InfoPanel
          key={detail.id}
          detail={detail}
          asked={asked}
          start={sheet === "advisor" ? sheet : undefined}
          onChanged={load}
          onUseMessage={(m) => setText(m)}
        />
      )}
    </section>
  );
}

// ------------------------------------------------------------------------------------ tab
export function InboxTab({
  accounts,
  onNeedsYou,
  tabs = null,
}: {
  accounts: Account[];
  onNeedsYou: (n: number) => void;
  /** The tabs of the page: on a phone they stand above the list, never above an open chat. */
  tabs?: ReactNode;
}) {
  const { t } = useTranslation();
  const [filter, setFilterNow] = useState<InboxFilter>({});
  // How many conversations the list shows: "Xem thêm" adds a step, a new filter starts over.
  const [want, setWant] = useState(ROWS_STEP);
  const [growing, setGrowing] = useState(false);
  const setFilter = (next: InboxFilter) => {
    setWant(ROWS_STEP);
    setFilterNow(next);
  };
  // Only the answer to the newest request is shown (a slow older one must not overwrite it).
  const loadSeq = useRef(0);
  const [page, setPage] = useState<InboxPage | null>(null);
  const [chatTags, setTags] = useState<Tag[]>([]);
  const [managing, setManaging] = useState(false);
  const phone = usePhone();
  const press = useLongPress();
  // The open chat is in the address: a reload keeps it, and on a phone Back returns to the list.
  const [open, setOpen] = useChatInAddress(phone);
  const [held, setHeld] = useState<Conversation | null>(null);
  // Counts changes made from the list's "⋯" menu: the open chat reads itself again.
  const [refreshKey, setRefreshKey] = useState(0);
  const [error, setError] = useState("");
  const [listW, setListW] = useState(savedListWidth);
  const pageRef = useRef<HTMLDivElement>(null);

  // On a wide screen the whole page fits the window: the list, the thread and the Thông tin
  // panel scroll inside it, so the composer never falls below the fold.
  useLayoutEffect(() => {
    const fit = () => {
      const el = pageRef.current;
      if (!el) return;
      const top = el.getBoundingClientRect().top + window.scrollY;
      // What the screen leaves below the page (its bottom padding, the phone bar) is kept free,
      // so the browser's own scroll bar is not needed.
      const main = el.closest("main");
      const below = main
        ? parseFloat(window.getComputedStyle(main).paddingBottom) || 0
        : 0;
      el.style.setProperty(
        "--ib-h",
        `${Math.max(window.innerHeight <= 480 ? 200 : 440, Math.floor(window.innerHeight - top - below - 2))}px`,
      );
    };
    fit();
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
    // A phone turned on its side shows this page anew; an open chat hides what stands above it.
  }, [open, phone]);

  // The chat keeps at least 360px beside the list.
  const room = () => {
    const width = pageRef.current?.clientWidth ?? 0;
    return width > 0 ? width - 360 : Infinity;
  };
  const setWidth = (w: number, save: boolean) => {
    const next = clampWidth(w, room());
    setListW(next);
    if (save) {
      try {
        window.localStorage.setItem(LIST_W_KEY, String(next));
      } catch {
        /* a browser that keeps nothing: the width lasts until the page closes */
      }
    }
  };
  const startDrag = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return;
    e.preventDefault();
    const bar = e.currentTarget;
    bar.setPointerCapture?.(e.pointerId);
    const left = pageRef.current?.getBoundingClientRect().left ?? 0;
    const move = (ev: globalThis.PointerEvent) =>
      setWidth(ev.clientX - left, false);
    const stop = (ev: globalThis.PointerEvent) => {
      bar.removeEventListener("pointermove", move);
      bar.removeEventListener("pointerup", stop);
      bar.removeEventListener("pointercancel", stop);
      setWidth(ev.clientX - left, true);
    };
    bar.addEventListener("pointermove", move);
    bar.addEventListener("pointerup", stop);
    bar.addEventListener("pointercancel", stop);
  };
  const keyResize = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "ArrowLeft") setWidth(listW - LIST_W_STEP, true);
    else if (e.key === "ArrowRight") setWidth(listW + LIST_W_STEP, true);
    else if (e.key === "Home") setWidth(LIST_W_MIN, true);
    else if (e.key === "End") setWidth(LIST_W_MAX, true);
    else return;
    e.preventDefault();
  };

  const load = useCallback(
    (background = false) => {
      const seq = ++loadSeq.current;
      return readConversations(filter, want, background)
        .then((p) => {
          if (seq !== loadSeq.current) return;
          setPage(p);
          onNeedsYou(p.you_total);
          setError("");
          setGrowing(false);
        })
        .catch((err: unknown) => {
          if (seq !== loadSeq.current) return;
          setError(errorText(err));
          setGrowing(false);
        });
    },
    [filter, want, onNeedsYou],
  );
  const reload = useCallback(() => void load(), [load]);

  const loadTags = useCallback(() => {
    listTags()
      .then(setTags)
      .catch(() => setTags([]));
  }, []);

  usePoll(load, REFRESH_MS);
  useEffect(loadTags, [loadTags]);

  const counts = page?.who_counts;
  const gone = (id: number) => {
    forgetNote(id);
    if (open === id) setOpen(null);
  };
  const changed = () => {
    reload();
    setRefreshKey((n) => n + 1);
  };
  const rowActions = useChatActions({ onChanged: changed, onGone: gone, onError: setError });
  const unsavedNotes = useFailedNotes()
    .filter(([id]) => id !== open)
    .map(([id, note]) => (
      <div key={id} className="cb-error ib-unsaved" role="alert">
        <p>{t("chatbots.inbox.info.noteFailedOf", { who: note.who, message: note.error })}</p>
        <button type="button" className="link" onClick={() => setOpen(id)}>
          {t("chatbots.inbox.info.noteOpen")}
        </button>
        <button type="button" className="link" onClick={() => forgetNote(id)}>
          {t("chatbots.inbox.info.noteDrop")}
        </button>
      </div>
    ));
  const manager = managing && (
    <TagManager
      tags={chatTags}
      onClose={() => setManaging(false)}
      onChanged={() => {
        loadTags();
        reload();
      }}
    />
  );
  const loadMore = page && page.items.length < page.total && (
    <li className="ib-loadmore">
      <span className="cb-muted" role="status">
        {t("chatbots.inbox.shown", {
          n: page.items.length,
          total: page.total,
        })}
      </span>
      <button
        type="button"
        className="ib-loadmore-btn"
        disabled={growing}
        onClick={() => {
          setGrowing(true);
          setWant(page.items.length + ROWS_STEP);
        }}
      >
        {t("chatbots.inbox.loadMore")}
      </button>
    </li>
  );
  if (phone && open !== null) {
    return (
      <>
        <ChatPane
          key={open}
          id={open}
          tags={chatTags}
          refreshKey={refreshKey}
          onBack={() => setOpen(null)}
          onGone={gone}
          onListChanged={reload}
          onManageTags={() => setManaging(true)}
        />
        {manager}
      </>
    );
  }
  if (phone) {
    return (
      <section aria-label={t("chatbots.tab.inbox")}>
        <PhoneHead
          search={{
            value: filter.q ?? "",
            label: t("chatbots.inbox.search"),
            onChange: (q) => setFilter({ ...filter, q }),
          }}
          menu={[
            { icon: Settings2, label: t("chatbots.inbox.tag.manage"), onSelect: () => setManaging(true) },
          ]}
        />
        {tabs}
        <InboxChips
          filter={filter}
          onChange={setFilter}
          counts={counts}
          tags={chatTags}
          accounts={accounts}
          waiting={page?.you_by_account ?? {}}
          onManage={() => setManaging(true)}
        />
        {error && <p className="cb-error ph-pad">{error}</p>}
        {unsavedNotes.length > 0 && <div className="ph-pad">{unsavedNotes}</div>}
        {page && page.items.length === 0 && <p className="ph-empty">{t("chatbots.inbox.empty")}</p>}
        <ul className="ph-list ib-ph-list">
          {page?.items.map((c) => (
            <PhoneRow key={c.id} c={c} onOpen={() => setOpen(c.id)} press={press(() => setHeld(c))} />
          ))}
          {loadMore}
        </ul>
        {held && (
          <ActionSheet
            title={held.title}
            items={chatEntries(rowActions.list(held), rowActions.busy)}
            onClose={() => setHeld(null)}
          />
        )}
        {manager}
      </section>
    );
  }
  return (
    <div
      ref={pageRef}
      className={`ib-page${open ? " ib-open" : ""}`}
      style={{ "--ib-list-w": `${listW}px` } as React.CSSProperties}
    >
      <section className="ib-list" aria-label={t("chatbots.tab.inbox")}>
        <div className="ib-whorow">
          <div className="ib-who" role="tablist">
            <button
              type="button"
              role="tab"
              aria-selected={!filter.who}
              onClick={() => setFilter({ ...filter, who: "" })}
            >
              {t("chatbots.inbox.all")}
            </button>
            {WHO.map((w) => (
              <button
                key={w}
                type="button"
                role="tab"
                aria-selected={filter.who === w}
                className={`ib-who-${w}`}
                onClick={() => setFilter({ ...filter, who: w })}
              >
                {t(`chatbots.inbox.who.${w}`)}
                {counts ? ` (${counts[w]})` : ""}
              </button>
            ))}
          </div>
          <TagFilter
            tags={chatTags}
            selected={filter.tags ?? []}
            onChange={(ids) => setFilter({ ...filter, tags: ids })}
            onManage={() => setManaging(true)}
          />
        </div>
        <div className="ib-filters">
          {accounts.length > 1 && (
            <select
              value={filter.accounts?.[0] ?? ""}
              aria-label={t("chatbots.inbox.allAccounts")}
              onChange={(e) =>
                setFilter({
                  ...filter,
                  accounts: e.target.value ? [e.target.value] : [],
                })
              }
            >
              <option value="">{t("chatbots.inbox.allAccounts")}</option>
              {accounts.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.label}
                  {page?.you_by_account[a.id]
                    ? ` (${page.you_by_account[a.id]})`
                    : ""}
                </option>
              ))}
            </select>
          )}
          <select
            value={filter.status ?? ""}
            aria-label={t("chatbots.inbox.status.")}
            onChange={(e) =>
              setFilter({
                ...filter,
                status: e.target.value as InboxFilter["status"],
              })
            }
          >
            {STATUSES.map((s) => (
              <option key={s} value={s}>
                {t(`chatbots.inbox.status.${s}`)}
              </option>
            ))}
          </select>
          <input
            type="search"
            value={filter.q ?? ""}
            maxLength={100}
            placeholder={t("chatbots.inbox.search")}
            aria-label={t("chatbots.inbox.search")}
            onChange={(e) => setFilter({ ...filter, q: e.target.value })}
          />
        </div>
        {error && <p className="cb-error">{error}</p>}
        {unsavedNotes}
        {page && page.items.length === 0 && (
          <p className="cb-muted">{t("chatbots.inbox.empty")}</p>
        )}
        <ul className="ib-rows">
          {page?.items.map((c) => (
            <ConversationRow
              key={c.id}
              c={c}
              active={c.id === open}
              onPick={setOpen}
              onChanged={changed}
              onGone={gone}
              onError={setError}
            />
          ))}
          {loadMore}
        </ul>
      </section>
      <div
        className="ib-resize"
        role="separator"
        aria-orientation="vertical"
        aria-label={t("chatbots.inbox.resize")}
        aria-valuemin={LIST_W_MIN}
        aria-valuemax={LIST_W_MAX}
        aria-valuenow={listW}
        tabIndex={0}
        title={t("chatbots.inbox.resize")}
        onPointerDown={startDrag}
        onKeyDown={keyResize}
        onDoubleClick={() => setWidth(LIST_W_DEFAULT, true)}
      />
      {open ? (
        <ChatPane
          key={open}
          id={open}
          tags={chatTags}
          refreshKey={refreshKey}
          onBack={() => setOpen(null)}
          onGone={gone}
          onListChanged={reload}
          onManageTags={() => setManaging(true)}
        />
      ) : (
        <section className="ib-chat ib-empty">
          <p className="cb-muted">{t("chatbots.inbox.pick")}</p>
        </section>
      )}
      {manager}
    </div>
  );
}
