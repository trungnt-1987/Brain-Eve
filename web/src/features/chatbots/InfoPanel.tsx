// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The right panel of one conversation in Hội thoại (v0.1.16): two tabs. "Thông tin" holds three
// cards: the customer's facts (each row edited in place behind its pencil), the customer profile
// the bot reads (saved by itself while typing) and the owner's own note with the rules for this
// customer. "Bàn với Trợ lý" is a private talk with the bot's assistant: the talk on top, four
// starters and the box at the bottom.
import { Check, FileUser, Info, Pencil, Send, X } from "lucide-react";
import { type FormEvent, type KeyboardEvent, useCallback, useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  type AgentNote,
  agentNotes,
  askAgent,
  clearAgent,
  type ConversationDetail,
  type NameState,
  refreshContactName,
  saveContact,
  saveContactName,
  saveLesson,
  saveNote,
  saveRules,
} from "./api";
import { plainError } from "./errors";
import { Toggletip } from "../../ui/Toggletip";
import { useKept } from "../../ui/useKept";

/** Notes on their way to the server or refused by it, by conversation: the panel opened again shows them. */
const unsent = new Map<number, string>();

/** How long the profile waits after the last key before it saves itself. */
export const AUTOSAVE_MS = 1000;

/** The four starters of "Bàn với Trợ lý": a click puts the words in the box, it never sends. */
export const STARTERS = ["handle", "why", "close", "teach"] as const;

/** The line under the name: where it lives, whether it reached Zalo. */
export function nameNote(name: Partial<NameState>, t: (key: string) => string): string | undefined {
  const sync = name.name_sync;
  if (!name.name_owner && sync !== "pending" && sync !== "failed") return undefined;
  // A name that reached Zalo needs no caption: only what is pending or not synced is worth a line.
  if (sync === "zalo") return undefined;
  if (sync === "pending") return t("chatbots.inbox.info.nameSync.pending");
  if (sync === "failed") return t("chatbots.inbox.info.nameSync.failed");
  const reason = name.name_sync_reason;
  if (reason === "not_friend") return t("chatbots.inbox.info.nameSync.notFriend");
  if (reason === "zalo_refused") return t("chatbots.inbox.info.nameSync.refused");
  return t("chatbots.inbox.info.nameSync.local");
}

// Said in the owner's language, without the server's internal names (errors.ts).
const errorText = plainError;

type FactKey = "xungHo" | "phone" | "email";
const FACT_FIELDS: Record<FactKey, { field: "xung_ho" | "phone" | "email"; max: number }> = {
  xungHo: { field: "xung_ho", max: 40 },
  phone: { field: "phone", max: 40 },
  email: { field: "email", max: 200 },
};

/** One fact with its pencil always shown: Enter or ✓ saves, Esc or ✕ puts the old value back. */
export function FactRow({
  name,
  label,
  value,
  maxLength,
  placeholder,
  note,
  onSave,
}: {
  /** The chat and the field, to keep what is typed when the phone is turned. */
  name: string;
  label: string;
  value: string;
  maxLength: number;
  placeholder?: string;
  /** A line under the value (where the name comes from, whether it reached Zalo). */
  note?: string;
  onSave: (value: string) => Promise<void>;
}) {
  const { t } = useTranslation();
  const [draft, setDraft] = useKept<string | null>(`inbox.${name}`, null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pen = useRef<HTMLButtonElement>(null);
  // After an edit the focus goes back to the pencil, not to the page.
  const close = () => {
    setDraft(null);
    window.setTimeout(() => pen.current?.focus(), 0);
  };

  function save(event?: FormEvent) {
    event?.preventDefault();
    if (draft === null) return;
    const next = draft.trim();
    if (next === value) {
      close();
      return;
    }
    setBusy(true);
    setError("");
    onSave(next)
      .then(close)
      .catch((err: unknown) => setError(errorText(err)))
      .finally(() => setBusy(false));
  }

  return (
    <div className="ib-fact">
      <dt>{label}</dt>
      <dd>
        {draft === null ? (
          <div className="ib-fact-view">
            <span className={value ? "" : "ib-fact-empty"}>
              {value || t("chatbots.inbox.info.empty")}
            </span>
            <button
              ref={pen}
              type="button"
              className="ib-pen"
              aria-label={t("chatbots.inbox.info.editField", { field: label })}
              title={t("chatbots.inbox.info.editField", { field: label })}
              onClick={() => {
                setError("");
                setDraft(value);
              }}
            >
              <Pencil size={14} aria-hidden="true" />
            </button>
          </div>
        ) : (
          <form className="ib-fact-edit" onSubmit={save}>
            <input
              value={draft}
              maxLength={maxLength}
              placeholder={placeholder}
              aria-label={label}
              autoFocus
              disabled={busy}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Escape") {
                  e.preventDefault();
                  setError("");
                  close();
                }
              }}
            />
            <button
              type="submit"
              className="ib-pen ib-pen-ok"
              disabled={busy}
              aria-label={t("chatbots.inbox.info.save")}
              title={t("chatbots.inbox.info.save")}
            >
              <Check size={14} aria-hidden="true" />
            </button>
            <button
              type="button"
              className="ib-pen"
              disabled={busy}
              aria-label={t("chatbots.inbox.info.cancel")}
              title={t("chatbots.inbox.info.cancel")}
              onClick={() => {
                setError("");
                close();
              }}
            >
              <X size={14} aria-hidden="true" />
            </button>
          </form>
        )}
        {note && draft === null && <small className="ib-fact-note">{note}</small>}
        {error && (
          <small className="cb-error" role="alert">
            {error}
          </small>
        )}
      </dd>
    </div>
  );
}

/** "Hồ sơ khách hàng": saves itself a second after the last key, and when the box is left. */
function ProfileCard({ detail }: { detail: ConversationDetail }) {
  const { t } = useTranslation();
  const [text, setText] = useKept(`inbox.${detail.id}.profile`, detail.profile.notes ?? "");
  const [state, setState] = useState<"idle" | "saving" | "saved" | "failed">("idle");
  const [error, setError] = useState("");
  const saved = useRef(detail.profile.notes ?? "");
  const timer = useRef<number | null>(null);
  const typing = useRef(false);

  // The bot updates the profile after a conversation: the box follows unless the owner is in it.
  const incoming = detail.profile.notes ?? "";
  useEffect(() => {
    if (typing.current || incoming === saved.current) return;
    saved.current = incoming;
    setText(incoming);
  }, [incoming, setText]);

  const flush = useCallback(
    (value: string) => {
      if (timer.current !== null) window.clearTimeout(timer.current);
      timer.current = null;
      if (value === saved.current) {
        typing.current = false;
        return;
      }
      setState("saving");
      saveContact(detail.id, { notes: value })
        .then(() => {
          saved.current = value;
          setState("saved");
          setError("");
        })
        .catch((err: unknown) => {
          setState("failed");
          setError(errorText(err));
        })
        .finally(() => {
          typing.current = false;
        });
    },
    [detail.id],
  );

  // The panel can go without a blur (the chat left the list, another page): what was typed in
  // the last second is still saved.
  const latest = useRef(text);
  useEffect(() => {
    latest.current = text;
  }, [text]);
  const chatId = detail.id;
  useEffect(
    () => () => {
      if (timer.current === null) return;
      window.clearTimeout(timer.current);
      timer.current = null;
      if (latest.current !== saved.current)
        void saveContact(chatId, { notes: latest.current }).catch(() => undefined);
    },
    [chatId],
  );

  return (
    <section className="ib-card ib-profile" aria-labelledby="ib-profile-title">
      <div className="ib-card-head">
        <FileUser size={16} aria-hidden="true" />
        <h4 id="ib-profile-title">{t("chatbots.inbox.info.profile")}</h4>
        <Toggletip
          label={t("chatbots.inbox.info.profileHintLabel")}
          text={t("chatbots.inbox.info.profileHint")}
        >
          <Info size={14} aria-hidden="true" />
        </Toggletip>
        <span className="ib-autosave" role="status">
          {state === "saving"
            ? t("chatbots.inbox.info.autosaving")
            : state === "saved"
              ? t("chatbots.inbox.info.autosaved")
              : ""}
        </span>
      </div>
      <textarea
        className="ib-profile-text"
        value={text}
        rows={6}
        maxLength={1500}
        aria-labelledby="ib-profile-title"
        placeholder={t("chatbots.inbox.info.profilePlaceholder")}
        onChange={(e) => {
          const value = e.target.value;
          typing.current = true;
          setText(value);
          setState("idle");
          if (timer.current !== null) window.clearTimeout(timer.current);
          timer.current = window.setTimeout(() => flush(value), AUTOSAVE_MS);
        }}
        onBlur={() => flush(text)}
      />
      {state === "failed" && (
        <p className="cb-error" role="alert">
          {t("chatbots.failed", { message: error })}
        </p>
      )}
    </section>
  );
}

function InfoTab({
  detail,
  onChanged,
  onNote,
  onError,
}: {
  detail: ConversationDetail;
  onChanged: () => void;
  onNote: (text: string) => void;
  onError: (message: string) => void;
}) {
  const { t } = useTranslation();
  // What the owner typed and the server does not have yet; null: the box follows the server.
  const [typed, setTyped] = useKept<string | null>(`inbox.${detail.id}.note`, () => unsent.get(detail.id) ?? null);
  const [sending, setSending] = useState<string | null>(null);
  const [noteError, setNoteError] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const isPrivate = detail.chat_type === "private";
  const rules = detail.profile.rules ?? [];
  // A save or a refresh answers with the name at once; a newer detail from the server wins.
  const [fresh, setFresh] = useState<{ base: unknown; state: NameState } | null>(null);
  const name: Partial<NameState> =
    fresh && fresh.base === detail.profile ? { ...detail.profile, ...fresh.state } : detail.profile;
  const setName = (state: NameState) => setFresh({ base: detail.profile, state });

  // Opening a personal Zalo chat reads the friend's alias there (the server asks at most once a
  // minute): a name changed in Zalo shows here, and the list follows.
  const refreshable = isPrivate && detail.channel === "zalo_personal";
  useEffect(() => {
    if (!refreshable) return;
    let live = true;
    refreshContactName(detail.id)
      .then((out) => {
        if (!live) return;
        setName(out);
        if (out.name !== detail.profile.name) onChanged();
      })
      .catch(() => undefined); // the name on screen stays
    return () => {
      live = false;
    };
    // onChanged is a new function on each render of the page: once per opened chat is enough.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [detail.id, refreshable]);

  async function act(run: () => Promise<unknown>) {
    setBusy(true);
    setMsg("");
    try {
      await run();
      onChanged();
    } catch (err) {
      setMsg(t("chatbots.failed", { message: errorText(err) }));
    } finally {
      setBusy(false);
    }
  }

  // Back to what the server has: nothing is left to save, the box follows it again.
  useEffect(() => {
    if (typed !== null && typed === detail.note && sending === null) {
      unsent.delete(detail.id);
      setTyped(null);
    }
  }, [detail.id, detail.note, typed, sending, setTyped]);
  const noted = useRef({ typed, sending, open: true, onNote, onError, t });
  useEffect(() => {
    noted.current = { ...noted.current, typed, sending, onNote, onError, t };
  });
  const keepNote = useCallback(() => {
    const text = noted.current.typed;
    // Only what the owner typed is sent: the text on screen can be older than the server's.
    if (text === null || text === noted.current.sending) return;
    noted.current.sending = text;
    unsent.set(detail.id, text);
    setSending(text);
    setNoteError("");
    saveNote(detail.id, text)
      .then(() => {
        if (unsent.get(detail.id) === text) unsent.delete(detail.id);
        setTyped((old) => (old === text ? null : old));
        noted.current.onNote(text);
      })
      .catch((err: unknown) => {
        const { open, onError: tell, t: say } = noted.current;
        const message = say("chatbots.inbox.info.noteFailed", { message: errorText(err) });
        if (open) setNoteError(message);
        else tell(message);
      })
      .finally(() => {
        if (noted.current.sending === text) noted.current.sending = null;
        setSending((old) => (old === text ? null : old));
      });
  }, [detail.id, setTyped]);
  // Closed without leaving the box (Back, Esc, the sheet pulled down): the note is still saved.
  useEffect(() => {
    noted.current.open = true;
    return () => {
      noted.current.open = false;
      keepNote();
    };
  }, [keepNote]);

  async function saveFact(key: FactKey, value: string) {
    await saveContact(detail.id, { [FACT_FIELDS[key].field]: value });
    onChanged();
  }

  return (
    <div className="ib-cards">
      {isPrivate && (
        <section className="ib-card" aria-labelledby="ib-facts-title">
          <div className="ib-card-head">
            <h4 id="ib-facts-title">{t("chatbots.inbox.info.facts")}</h4>
          </div>
          <dl className="ib-facts-list">
            <FactRow
              name={`${detail.id}.name`}
              label={t("chatbots.inbox.info.name")}
              value={name.name_owner || name.name || detail.title}
              maxLength={60}
              placeholder={name.name_platform || detail.title}
              note={nameNote(name, t)}
              onSave={async (value) => {
                const out = await saveContactName(detail.id, value);
                if (out.name_sync) setName(out as NameState);
                onChanged();
              }}
            />
            {(Object.keys(FACT_FIELDS) as FactKey[]).map((key) => (
              <FactRow
                key={key}
                name={`${detail.id}.${key}`}
                label={t(`chatbots.inbox.info.${key}`)}
                value={detail.profile[FACT_FIELDS[key].field] ?? ""}
                maxLength={FACT_FIELDS[key].max}
                placeholder={key === "xungHo" ? t("chatbots.inbox.info.xungHoHint") : undefined}
                onSave={(value) => saveFact(key, value)}
              />
            ))}
          </dl>
        </section>
      )}
      {isPrivate && <ProfileCard detail={detail} />}
      <section className="ib-card" aria-labelledby="ib-note-title">
        <div className="ib-card-head">
          <h4 id="ib-note-title">{t("chatbots.inbox.info.noteTitle")}</h4>
        </div>
        <textarea
          className="ib-note-text"
          value={typed ?? detail.note}
          rows={6}
          maxLength={4000}
          aria-label={t("chatbots.inbox.info.note")}
          placeholder={t("chatbots.inbox.info.note")}
          onChange={(e) => setTyped(e.target.value)}
          onBlur={keepNote}
        />
        {noteError && (
          <p className="cb-error" role="alert">
            {noteError}
          </p>
        )}
        {isPrivate && rules.length > 0 && (
          <div className="ib-rules-box">
            <h5>{t("chatbots.inbox.info.rules")}</h5>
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
          </div>
        )}
      </section>
      {msg && <p className="cb-muted">{msg}</p>}
    </div>
  );
}

function AdvisorTab({
  detail,
  onChanged,
  onUseMessage,
}: {
  detail: ConversationDetail;
  onChanged: () => void;
  onUseMessage: (text: string) => void;
}) {
  const { t } = useTranslation();
  const [notes, setNotes] = useState<AgentNote[]>([]);
  const [ask, setAsk] = useKept(`inbox.${detail.id}.ask`, "");
  const [answer, setAnswer] = useState<{ message: string; lesson: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");
  const box = useRef<HTMLTextAreaElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const isPrivate = detail.chat_type === "private";

  const loadNotes = useCallback(() => {
    agentNotes(detail.id)
      .then(setNotes)
      .catch(() => setNotes([]));
  }, [detail.id]);
  useEffect(loadNotes, [loadNotes]);
  useEffect(() => {
    end.current?.scrollIntoView?.({ block: "end" });
  }, [notes, answer]);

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

  function send(event?: FormEvent) {
    event?.preventDefault();
    const text = ask.trim();
    if (!text || busy) return;
    void act(async () => {
      const out = await askAgent(detail.id, text);
      setAnswer({ message: out.message, lesson: out.lesson });
      setAsk("");
      loadNotes();
    });
  }

  return (
    <div className="ib-advisor">
      <div className="ib-advisor-log">
        {notes.length === 0 && !answer ? (
          <div className="ib-advisor-intro">
            <p>{t("chatbots.inbox.agent.intro")}</p>
            <p className="cb-muted">{t("chatbots.inbox.agent.introHow")}</p>
          </div>
        ) : (
          <ul className="ib-agent-notes">
            {notes.map((n) => (
              <li key={n.id} className={`ib-note-${n.role}`}>
                {n.text}
              </li>
            ))}
          </ul>
        )}
        {answer?.message && (
          <div className="ib-advisor-card">
            <p>{t("chatbots.inbox.agent.suggested", { text: answer.message })}</p>
            <button type="button" className="secondary" onClick={() => onUseMessage(answer.message)}>
              {t("chatbots.inbox.agent.useMessage")}
            </button>
          </div>
        )}
        {answer?.lesson && (
          <div className="ib-advisor-card">
            <p>{t("chatbots.inbox.agent.lesson", { text: answer.lesson })}</p>
            <div className="cb-actions">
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
              </button>
              {isPrivate && (
                <button
                  type="button"
                  className="secondary"
                  disabled={busy}
                  onClick={() =>
                    void act(
                      () => saveLesson(detail.id, answer.lesson, "customer"),
                      t("chatbots.inbox.agent.lessonSaved"),
                    )
                  }
                >
                  {t("chatbots.inbox.agent.lessonOne")}
                </button>
              )}
            </div>
          </div>
        )}
        {msg && <p className="cb-muted">{msg}</p>}
        <div ref={end} />
      </div>
      <div className="ib-advisor-foot">
        <div className="ib-starters" role="group" aria-label={t("chatbots.inbox.agent.starters")}>
          {STARTERS.map((id) => (
            <button
              key={id}
              type="button"
              className="ib-starter"
              onClick={() => {
                setAsk(t(`chatbots.inbox.agent.starter.${id}.text`));
                box.current?.focus();
              }}
            >
              {t(`chatbots.inbox.agent.starter.${id}.label`)}
            </button>
          ))}
        </div>
        <form className="ib-advisor-form" onSubmit={send}>
          <textarea
            ref={box}
            value={ask}
            rows={2}
            maxLength={2000}
            placeholder={t("chatbots.inbox.agent.placeholder")}
            aria-label={t("chatbots.inbox.agent.ask")}
            onChange={(e) => setAsk(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) send(e);
            }}
          />
          <button
            type="submit"
            className="primary ib-advisor-send"
            disabled={busy || !ask.trim()}
            aria-label={t("chatbots.inbox.agent.ask")}
            title={t("chatbots.inbox.agent.ask")}
          >
            <Send size={16} aria-hidden="true" />
          </button>
        </form>
        {notes.length > 0 && (
          <button
            type="button"
            className="link ib-advisor-clear"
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
    </div>
  );
}

export function InfoPanel({
  detail,
  onChanged,
  onNote,
  onError,
  onUseMessage,
  start = "info",
}: {
  detail: ConversationDetail;
  /** The tab to open on. */
  start?: "info" | "advisor";
  onChanged: () => void;
  /** The note is saved: this is what the server has now. */
  onNote: (text: string) => void;
  /** Something was not saved after the panel closed. */
  onError: (message: string) => void;
  onUseMessage: (text: string) => void;
}) {
  const { t } = useTranslation();
  const [tab, setTab] = useState<"info" | "advisor">(start);
  const base = useId();
  // "Bàn với Trợ lý" needs a bot on the chat.
  const tabs: readonly ("info" | "advisor")[] = detail.bot_id ? ["info", "advisor"] : ["info"];
  const shown = detail.bot_id ? tab : "info";
  return (
    <aside
      className={`ib-info${shown === "advisor" ? " ib-info-advisor" : ""}`}
      aria-label={t("chatbots.inbox.info.title")}
    >
      <div
        className="ib-info-tabs"
        role="tablist"
        aria-label={t("chatbots.inbox.info.title")}
        onKeyDown={(e: KeyboardEvent<HTMLDivElement>) => {
          const at = tabs.indexOf(shown);
          const next =
            e.key === "ArrowRight" ? at + 1 : e.key === "ArrowLeft" ? at - 1 : e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1 : null;
          if (next === null) return;
          e.preventDefault();
          const id = tabs[(next + tabs.length) % tabs.length] ?? "info";
          setTab(id);
          document.getElementById(`${base}-${id}`)?.focus();
        }}
      >
        {tabs.map((id) => (
          <button
            key={id}
            id={`${base}-${id}`}
            type="button"
            role="tab"
            aria-selected={shown === id}
            aria-controls={`${base}-panel`}
            tabIndex={shown === id ? 0 : -1}
            onClick={() => setTab(id)}
          >
            {t(`chatbots.inbox.info.tab.${id}`)}
          </button>
        ))}
      </div>
      <div
        role="tabpanel"
        id={`${base}-panel`}
        aria-labelledby={`${base}-${shown}`}
        className="ib-info-panel"
      >
        {shown === "info" ? (
          <InfoTab detail={detail} onChanged={onChanged} onNote={onNote} onError={onError} />
        ) : (
          <AdvisorTab detail={detail} onChanged={onChanged} onUseMessage={onUseMessage} />
        )}
      </div>
    </aside>
  );
}
