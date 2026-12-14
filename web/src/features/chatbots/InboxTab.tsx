// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Hội thoại tab of the Chatbot page (v0.0.3 Đợt 3, 3B): every conversation of the channel
// accounts, who is handling it (worked out by the server, never here), the chat, the A.I.'s
// draft, the Thông tin panel and "Bàn với Cộng sự". The list refreshes every 5 seconds.
import {
  type KeyboardEvent,
  type PointerEvent,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { MessageSquareText, PanelRight, Pencil } from "lucide-react";
import { useTranslation } from "react-i18next";

import { formatDateTime } from "../../ui/datetime";
import {
  type Account,
  type AgentNote,
  agentNotes,
  aiReply,
  askAgent,
  blockChat,
  clearAgent,
  type Conversation,
  type ConversationDetail,
  deleteConversation,
  draftAction,
  eraseCustomer,
  exportConversation,
  getConversation,
  type InboxFilter,
  type InboxMessage,
  type InboxPage,
  leaveGroup,
  listConversations,
  listMessages,
  listTags,
  markRead,
  type Mode,
  ownerReply,
  pinMessage,
  saveContact,
  saveLesson,
  saveNote,
  saveRules,
  setAi,
  setChatTag,
  setFlags,
  setMode,
  type Tag,
  type Who,
} from "./api";
import { Avatar } from "./Avatar";
import { ProfileEditor } from "./ProfileEditor";
import {
  MoreMenu,
  TagFilter,
  TagIcon,
  TagManager,
  TagPicker,
} from "./TagMenus";

// The "Chỉ ghi lại" filter button is gone: those chats stay in "Tất cả".
const WHO: Who[] = ["you", "ai", "owner"];
const MODES: Mode[] = ["ai", "draft", "human"];
const STATUSES = ["", "unread", "waiting", "pinned", "hidden"] as const;
const REFRESH_MS = 5000;
// The width of the conversation list, set by dragging the bar beside it and kept per browser.
const LIST_W_KEY = "eve.chatbots.listWidth";
const INFO_KEY = "eve.chatbots.info";
// Wide enough for the four filter buttons on one row.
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
  return err instanceof Error ? err.message : String(err);
}

function download(name: string, data: unknown) {
  const blob = new Blob([JSON.stringify(data, null, 2)], {
    type: "application/json",
  });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

// ------------------------------------------------------------------------------------ list
function ConversationRow({
  c,
  active,
  onPick,
}: {
  c: Conversation;
  active: boolean;
  onPick: (id: number) => void;
}) {
  const { t } = useTranslation();
  return (
    <li>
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
            {c.unread > 0 && <span className="ib-unread">{c.unread}</span>}
          </span>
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
            {c.preview}
          </span>
          <span className="ib-meta">
            <span className={`ib-dot ib-who-${c.who}`} />
            {t(`chatbots.inbox.who.${c.who}`)}
            {c.chat_type === "group" ? ` · ${t("chatbots.inbox.group")}` : ""}
            {c.chat_type === "comment"
              ? ` · ${t("chatbots.inbox.comment")}`
              : ""}
            {" · "}
            {c.account_label}
            {c.last_at ? ` · ${formatDateTime(c.last_at)}` : ""}
          </span>
        </span>
      </button>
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

// ------------------------------------------------------------------------------------ info panel
function InfoPanel({
  detail,
  onChanged,
  onUseMessage,
}: {
  detail: ConversationDetail;
  onChanged: () => void;
  onUseMessage: (text: string) => void;
}) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  const [note, setNote] = useState(detail.note);
  const [notes, setNotes] = useState<AgentNote[]>([]);
  const [ask, setAsk] = useState("");
  const [answer, setAnswer] = useState<{
    message: string;
    lesson: string;
  } | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  // Two tabs: "Ghi chú" (note, pins, rules, Bàn với Cộng sự; the one shown first) and "Thông tin"
  // (contact, profile).
  const [tab, setTab] = useState<"info" | "notes">("notes");
  const isPrivate = detail.chat_type === "private";

  const loadNotes = useCallback(() => {
    agentNotes(detail.id)
      .then(setNotes)
      .catch(() => setNotes([]));
  }, [detail.id]);
  useEffect(loadNotes, [loadNotes]);

  async function act(run: () => Promise<unknown>, done = "") {
    setBusy(true);
    setMsg("");
    try {
      await run();
      setMsg(done);
      onChanged();
    } catch (err) {
      setMsg(t("chatbots.failed", { message: errorText(err) }));
    } finally {
      setBusy(false);
    }
  }

  const rules = detail.profile.rules ?? [];
  return (
    <aside className="ib-info" aria-label={t("chatbots.inbox.info.title")}>
      <div
        className="ib-info-tabs"
        role="tablist"
        aria-label={t("chatbots.inbox.info.title")}
      >
        {(["notes", "info"] as const).map((id) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            onClick={() => setTab(id)}
          >
            {t(`chatbots.inbox.info.tab.${id}`)}
          </button>
        ))}
      </div>
      {tab === "info" && (
        <>
          {isPrivate && (
            <div className="ib-facts">
              <div className="ib-contact-row">
                <span>{t("chatbots.inbox.info.name")}</span>
                <span
                  className="ib-contact-name"
                  title={t("chatbots.inbox.info.nameHint")}
                >
                  {detail.profile.name || detail.title}
                </span>
              </div>
              <div className="ib-editable">
                <button
                  type="button"
                  className="ib-edit"
                  aria-label={t("chatbots.inbox.info.edit")}
                  title={t("chatbots.inbox.info.edit")}
                  onClick={() => setEditing(true)}
                >
                  <Pencil size={15} aria-hidden="true" />
                </button>
                <dl className="ib-facts-list">
                  {(
                    [
                      ["xungHo", detail.profile.xung_ho],
                      ["phone", detail.profile.phone],
                      ["email", detail.profile.email],
                    ] as const
                  ).map(([key, value]) => (
                    <div key={key} className="ib-fact">
                      <dt>{t(`chatbots.inbox.info.${key}`)}</dt>
                      <dd className={value ? "" : "ib-fact-empty"}>
                        {value || t("chatbots.inbox.info.empty")}
                      </dd>
                    </div>
                  ))}
                  <div className="ib-fact ib-fact-wide">
                    <dt>{t("chatbots.inbox.info.profile")}</dt>
                    <dd className={detail.profile.notes ? "" : "ib-fact-empty"}>
                      {detail.profile.notes || t("chatbots.inbox.info.empty")}
                    </dd>
                  </div>
                </dl>
              </div>
              {editing && (
                <ProfileEditor
                  name={detail.profile.name || detail.title}
                  profile={detail.profile}
                  onClose={() => setEditing(false)}
                  onSave={async (values) => {
                    await saveContact(detail.id, values);
                    setMsg(t("chatbots.inbox.info.saved"));
                    onChanged();
                  }}
                />
              )}
            </div>
          )}
        </>
      )}
      {tab === "notes" && (
        <>
          <label>
            {t("chatbots.inbox.info.note")}
            <textarea
              value={note}
              rows={3}
              maxLength={4000}
              onChange={(e) => setNote(e.target.value)}
              onBlur={() => {
                if (note !== detail.note)
                  void act(() => saveNote(detail.id, note));
              }}
            />
          </label>
          {isPrivate && rules.length > 0 && (
            <section>
              <h4>{t("chatbots.inbox.info.rules")}</h4>
              <ul className="ib-rules">
                {rules.map((r, i) => (
                  <li key={`${i}-${r}`}>
                    {r}{" "}
                    <button
                      type="button"
                      className="link"
                      disabled={busy}
                      onClick={() =>
                        void act(() =>
                          saveRules(
                            detail.id,
                            rules.filter((_, j) => j !== i),
                          ),
                        )
                      }
                    >
                      {t("chatbots.inbox.info.removeRule")}
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}
          {detail.bot_id && (
            <section className="ib-agent">
              <h4>{t("chatbots.inbox.agent.title")}</h4>
              <p className="cb-muted">{t("chatbots.inbox.agent.intro")}</p>
              <ul className="ib-agent-notes">
                {notes.map((n) => (
                  <li key={n.id} className={`ib-note-${n.role}`}>
                    {n.text}
                  </li>
                ))}
              </ul>
              {answer?.message && (
                <p>
                  {t("chatbots.inbox.agent.suggested", {
                    text: answer.message,
                  })}{" "}
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => onUseMessage(answer.message)}
                  >
                    {t("chatbots.inbox.agent.useMessage")}
                  </button>
                </p>
              )}
              {answer?.lesson && (
                <p>
                  {t("chatbots.inbox.agent.lesson", { text: answer.lesson })}{" "}
                  <button
                    type="button"
                    className="secondary"
                    disabled={busy}
                    onClick={() =>
                      void act(
                        () => saveLesson(detail.id, answer.lesson, "customers"),
                        t("chatbots.inbox.agent.lessonSaved"),
                      )
                    }
                  >
                    {t("chatbots.inbox.agent.lessonAll")}
                  </button>{" "}
                  {isPrivate && (
                    <button
                      type="button"
                      className="secondary"
                      disabled={busy}
                      onClick={() =>
                        void act(
                          () =>
                            saveLesson(detail.id, answer.lesson, "customer"),
                          t("chatbots.inbox.agent.lessonSaved"),
                        )
                      }
                    >
                      {t("chatbots.inbox.agent.lessonOne")}
                    </button>
                  )}
                </p>
              )}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const text = ask.trim();
                  if (!text) return;
                  void act(async () => {
                    const out = await askAgent(detail.id, text);
                    setAnswer({ message: out.message, lesson: out.lesson });
                    setAsk("");
                    loadNotes();
                  });
                }}
              >
                <textarea
                  value={ask}
                  rows={2}
                  maxLength={2000}
                  placeholder={t("chatbots.inbox.agent.placeholder")}
                  aria-label={t("chatbots.inbox.agent.ask")}
                  onChange={(e) => setAsk(e.target.value)}
                />
                <div className="cb-actions">
                  <button
                    type="submit"
                    className="primary"
                    disabled={busy || !ask.trim()}
                  >
                    {t("chatbots.inbox.agent.ask")}
                  </button>
                  {notes.length > 0 && (
                    <button
                      type="button"
                      className="secondary"
                      disabled={busy}
                      onClick={() =>
                        void act(async () => {
                          await clearAgent(detail.id);
                          setAnswer(null);
                          loadNotes();
                        })
                      }
                    >
                      {t("chatbots.inbox.agent.clear")}
                    </button>
                  )}
                </div>
              </form>
            </section>
          )}
        </>
      )}
      {msg && <p className="cb-muted">{msg}</p>}
    </aside>
  );
}

// ------------------------------------------------------------------------------------ one chat
function ChatPane({
  id,
  tags,
  onBack,
  onListChanged,
  onManageTags,
}: {
  id: number;
  tags: Tag[];
  onBack: () => void;
  onListChanged: () => void;
  onManageTags: () => void;
}) {
  const { t } = useTranslation();
  const [detail, setDetail] = useState<ConversationDetail | null>(null);
  const [messages, setMessages] = useState<InboxMessage[]>([]);
  const [older, setOlder] = useState<InboxMessage[]>([]);
  const [text, setText] = useState("");
  const [draftText, setDraftText] = useState("");
  const [learn, setLearn] = useState(true);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  // The Thông tin panel is open on a wide screen unless it was hidden; the choice is remembered.
  const [showInfo, setShowInfo] = useState(() => {
    try {
      const saved = window.localStorage.getItem(INFO_KEY);
      if (saved === "1" || saved === "0") return saved === "1";
    } catch {
      /* no storage: the default below */
    }
    return window.innerWidth > 1100;
  });
  const toggleInfo = () =>
    setShowInfo((open) => {
      try {
        window.localStorage.setItem(INFO_KEY, open ? "0" : "1");
      } catch {
        /* the choice lasts until the page closes */
      }
      return !open;
    });
  const draftAt = useRef("");

  // `background`: the timed refresh (it must not count as the owner being active).
  const load = useCallback(
    (background = false) => {
      Promise.all([
        getConversation(id, background),
        listMessages(id, 0, background),
      ])
        .then(([d, m]) => {
          setDetail(d);
          setMessages(m);
          if (d.draft && d.draft.at !== draftAt.current) {
            draftAt.current = d.draft.at;
            setDraftText(d.draft.text);
          }
          if (d.unread > 0)
            void markRead(id, true, background).then(() => onListChanged());
        })
        .catch((err: unknown) => setMsg(errorText(err)));
    },
    [id, onListChanged],
  );

  useEffect(() => {
    load();
    const timer = window.setInterval(() => load(true), REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [load]);

  // The newest message is shown: the thread opens at its end and follows a new message.
  const listEnd = useRef<HTMLOListElement>(null);
  const newest = messages.at(-1)?.id ?? 0;
  const opened = detail !== null;
  useEffect(() => {
    const el = listEnd.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [newest, opened]);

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

  if (!detail) {
    return (
      <section className="ib-chat">
        <p className="cb-muted">{msg}</p>
      </section>
    );
  }
  const all = [...older, ...messages];
  const lastIn = [...all].reverse().find((m) => m.direction === "in");
  const zaloGroup =
    detail.channel === "zalo_personal" && detail.chat_type === "group";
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
          <button type="button" className="secondary ib-back" onClick={onBack}>
            ← {t("chatbots.inbox.back")}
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
              <MoreMenu>
                <button
                  type="button"
                  role="menuitem"
                  className="ib-pop-item"
                  disabled={busy}
                  onClick={() =>
                    void act(() => setFlags(id, { pinned: !detail.pinned }))
                  }
                >
                  {detail.pinned
                    ? t("chatbots.inbox.menu.unpin")
                    : t("chatbots.inbox.menu.pin")}
                </button>
                <button
                  type="button"
                  role="menuitem"
                  className="ib-pop-item"
                  disabled={busy}
                  onClick={() =>
                    void act(() => setFlags(id, { hidden: !detail.hidden }))
                  }
                >
                  {detail.hidden
                    ? t("chatbots.inbox.menu.unhide")
                    : t("chatbots.inbox.menu.hide")}
                </button>
                <button
                  type="button"
                  role="menuitem"
                  className="ib-pop-item"
                  disabled={busy}
                  onClick={() =>
                    void act(() => markRead(id, false)).then(onBack)
                  }
                >
                  {t("chatbots.inbox.menu.unread")}
                </button>
                <button
                  type="button"
                  role="menuitem"
                  className="ib-pop-item"
                  disabled={busy}
                  onClick={() => {
                    if (
                      !detail.blocked &&
                      !window.confirm(t("chatbots.inbox.menu.blockConfirm"))
                    )
                      return;
                    void act(() => blockChat(id, !detail.blocked));
                  }}
                >
                  {detail.blocked
                    ? t("chatbots.inbox.menu.unblock")
                    : t("chatbots.inbox.menu.block")}
                </button>
                {zaloGroup && (
                  <button
                    type="button"
                    role="menuitem"
                    className="ib-pop-item"
                    disabled={busy}
                    onClick={() => {
                      if (
                        !window.confirm(t("chatbots.inbox.menu.leaveConfirm"))
                      )
                        return;
                      void act(() => leaveGroup(id)).then(
                        (ok) => ok && onBack(),
                      );
                    }}
                  >
                    {t("chatbots.inbox.menu.leave")}
                  </button>
                )}
                <button
                  type="button"
                  role="menuitem"
                  className="ib-pop-item"
                  disabled={busy}
                  onClick={() =>
                    void act(async () =>
                      download(
                        `hoi-thoai-${id}.json`,
                        await exportConversation(id),
                      ),
                    )
                  }
                >
                  {t("chatbots.inbox.menu.export")}
                </button>
                <button
                  type="button"
                  role="menuitem"
                  className="ib-pop-item danger"
                  disabled={busy}
                  onClick={() => {
                    if (!window.confirm(t("chatbots.inbox.menu.deleteConfirm")))
                      return;
                    void act(() => deleteConversation(id)).then(
                      (ok) => ok && onBack(),
                    );
                  }}
                >
                  {t("chatbots.inbox.menu.delete")}
                </button>
                {detail.chat_type === "private" && (
                  <button
                    type="button"
                    role="menuitem"
                    className="ib-pop-item danger"
                    disabled={busy}
                    onClick={() => {
                      if (
                        !window.confirm(t("chatbots.inbox.menu.eraseConfirm"))
                      )
                        return;
                      void act(() => eraseCustomer(id)).then(
                        (ok) => ok && onBack(),
                      );
                    }}
                  >
                    {t("chatbots.inbox.menu.erase")}
                  </button>
                )}
              </MoreMenu>
            </div>
          </div>
        </header>
        {!detail.bot_id && (
          <p className="cb-muted">{t("chatbots.inbox.noBot")}</p>
        )}
        <div className="ib-body">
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
            <ol className="ib-messages" ref={listEnd}>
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
              {all.map((m) => (
                <li key={m.id} className={`ib-msg ib-${m.direction}`}>
                  {m.direction === "in" && (
                    <Avatar
                      name={m.sender_name}
                      src={detail.chat_type === "private" ? detail.avatar : ""}
                      size={32}
                      className="ib-msg-avatar"
                    />
                  )}
                  <span className="ib-sender">
                    {m.direction === "in"
                      ? m.sender_name
                      : m.direction === "owner"
                        ? t("chatbots.inbox.you")
                        : t("chatbots.inbox.bot")}
                    {" · "}
                    {formatDateTime(m.at)}
                    {m.pinned ? " 📌" : ""}
                  </span>
                  <span className="ib-text">{m.text || `[${m.kind}]`}</span>
                  {m.error && (
                    <span className="cb-error">
                      {t("chatbots.inbox.failed", { error: m.error })}
                    </span>
                  )}
                  {m.skip_label && (
                    <span className="ib-skip">
                      {t("chatbots.inbox.silent", { reason: m.skip_label })}
                    </span>
                  )}
                  <span className="ib-msg-actions">
                    <button
                      type="button"
                      className="link"
                      onClick={() =>
                        void act(() => pinMessage(id, m.id, !m.pinned))
                      }
                    >
                      {m.pinned
                        ? t("chatbots.inbox.menu.unpinMessage")
                        : t("chatbots.inbox.menu.pinMessage")}
                    </button>
                  </span>
                  {detail.bot_id &&
                    m.id === lastIn?.id &&
                    all[all.length - 1]?.id === m.id && (
                      <span className="ib-msg-ask">
                        <button
                          type="button"
                          className="link"
                          disabled={busy}
                          onClick={() =>
                            void act(async () => {
                              const out = await aiReply(id, true);
                              return out.silent
                                ? t("chatbots.inbox.silentResult")
                                : "";
                            })
                          }
                        >
                          {t("chatbots.inbox.askAi")}
                        </button>
                      </span>
                    )}
                </li>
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
                    value={draftText}
                    rows={4}
                    maxLength={8000}
                    aria-label={t("chatbots.inbox.draft.title")}
                    onChange={(e) => setDraftText(e.target.value)}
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
                      disabled={busy || !draftText.trim()}
                      onClick={() =>
                        void act(async () => {
                          const out = await draftAction(
                            id,
                            "send",
                            draftText,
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
                  if (!body) return;
                  void act(async () => {
                    const out = await ownerReply(id, body);
                    setText("");
                    return out.taken_over ? t("chatbots.inbox.takenOver") : "";
                  });
                }}
              >
                <textarea
                  value={text}
                  rows={2}
                  maxLength={8000}
                  placeholder={t("chatbots.inbox.composer")}
                  aria-label={t("chatbots.inbox.composer")}
                  onChange={(e) => setText(e.target.value)}
                />
                <div className="cb-actions ib-send-row">
                  {detail.bot_id && (
                    <button
                      type="button"
                      className="secondary"
                      disabled={busy || !text.trim()}
                      onClick={() =>
                        void act(async () => {
                          await aiReply(id, false, text.trim());
                          setText("");
                        })
                      }
                    >
                      {t("chatbots.inbox.draftFromOrder")}
                    </button>
                  )}
                  <button
                    type="submit"
                    className="primary"
                    disabled={busy || !text.trim()}
                  >
                    {t("chatbots.inbox.send")}
                  </button>
                </div>
                {detail.bot_id && detail.mode === "ai" && (
                  <p className="cb-muted">{t("chatbots.inbox.sendHint")}</p>
                )}
              </form>
              {msg && <p className="cb-muted">{msg}</p>}
            </div>
          </div>
        </div>
      </div>
      {showInfo && (
        <InfoPanel
          key={detail.id}
          detail={detail}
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
}: {
  accounts: Account[];
  onNeedsYou: (n: number) => void;
}) {
  const { t } = useTranslation();
  const [filter, setFilter] = useState<InboxFilter>({});
  const [page, setPage] = useState<InboxPage | null>(null);
  const [tags, setTags] = useState<Tag[]>([]);
  const [managing, setManaging] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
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
        `${Math.max(440, Math.floor(window.innerHeight - top - below - 2))}px`,
      );
    };
    fit();
    window.addEventListener("resize", fit);
    return () => window.removeEventListener("resize", fit);
  }, []);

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
      listConversations(filter, background)
        .then((p) => {
          setPage(p);
          onNeedsYou(p.you_total);
          setError("");
        })
        .catch((err: unknown) => setError(errorText(err)));
    },
    [filter, onNeedsYou],
  );
  const reload = useCallback(() => load(), [load]);

  const loadTags = useCallback(() => {
    listTags()
      .then(setTags)
      .catch(() => setTags([]));
  }, []);

  useEffect(() => {
    load();
    const timer = window.setInterval(() => load(true), REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [load]);
  useEffect(loadTags, [loadTags]);

  const counts = page?.who_counts;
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
            tags={tags}
            selected={filter.tags ?? []}
            onChange={(ids) => setFilter({ ...filter, tags: ids })}
            onManage={() => setManaging(true)}
          />
        </div>
        <div className="ib-filters">
          <input
            type="search"
            value={filter.q ?? ""}
            maxLength={100}
            placeholder={t("chatbots.inbox.search")}
            aria-label={t("chatbots.inbox.search")}
            onChange={(e) => setFilter({ ...filter, q: e.target.value })}
          />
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
        </div>
        {error && <p className="cb-error">{error}</p>}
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
            />
          ))}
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
          tags={tags}
          onBack={() => setOpen(null)}
          onListChanged={reload}
          onManageTags={() => setManaging(true)}
        />
      ) : (
        <section className="ib-chat ib-empty">
          <p className="cb-muted">{t("chatbots.inbox.pick")}</p>
        </section>
      )}
      {managing && (
        <TagManager
          tags={tags}
          onClose={() => setManaging(false)}
          onChanged={() => {
            loadTags();
            reload();
          }}
        />
      )}
    </div>
  );
}
