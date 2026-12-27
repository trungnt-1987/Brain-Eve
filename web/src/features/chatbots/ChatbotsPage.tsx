// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Chatbot page (v0.0.3 Đợt 3, 3A; Q10; since Cổng 3 in "Trợ lý AI"). Tabs Bot and Kênh now;
// Hội thoại and Thống kê come with 3B. A bot is made from a Trợ lý, starts off, and a raised
// level or "every chat" needs the risk tick each time it is newly chosen (as on the server).
import { Bot as BotGlyph, CircleHelp, Pencil, Play, Plus, RefreshCw, Scale, Trash2, UserRoundCheck } from "lucide-react";
import { type ReactNode, useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";

import { BarButton, PageNote, PhoneHead } from "../../shell/phone/PhoneBar";
import { formatDateTime } from "../../ui/datetime";
import {
  FieldError,
  focusFirstInvalid,
  invalidProps,
  RequiredMark,
} from "../../ui/FieldError";
import { PhoneItem, PhoneTabs } from "../../ui/phoneKit";
import { ActionSheet, Sheet, type SheetEntry, useLayer, useLeave } from "../../ui/Sheet";
import { useKept, useKeptNote } from "../../ui/useKept";
import { usePhone } from "../../ui/usePhone";
import { ChannelLogo } from "../channels/ChannelLogo";
import { assignMetaPage, getMeta, type MetaPage } from "../meta/api";
import { type AgentSummary, listAgents } from "../partners/api";
import {
  type Account,
  addMessenger,
  addTelegram,
  messengerWebhook,
  type MessengerWebhook,
  addZalo,
  allowChats,
  type Audience,
  type Bot,
  type BotEvent,
  type BotInput,
  type Chat,
  type ChannelRow,
  checkAccount,
  createBot,
  deleteBot,
  ignoreChats,
  type Level,
  listChannels,
  listChats,
  listChatbots,
  listTags,
  RAISED,
  removeAccount,
  resolveEvent,
  type ReplyWhen,
  setBotEnabled,
  setNoBot,
  stuckEvents,
  type Tag,
  type TryResult,
  tryBot,
  updateBot,
  type ZaloChoice,
  zaloChoices,
  zaloLabelNames,
} from "./api";
import { InboxTab } from "./InboxTab";
import { JudgePanel } from "./JudgePanel";
import { LinksSection } from "./LinksSection";
import { StatsTab } from "./StatsTab";
import { type LabelOption, LabelList, TagManager } from "./TagMenus";
import { channelName, pictureReason, plainError, plainMessage } from "./errors";
import { confirm } from "../../ui/confirm";
import "./i18n";
import "./chatbots.css";

type Tab = "inbox" | "bots" | "channels" | "stats";
const TABS: Tab[] = ["inbox", "bots", "channels", "stats"];
const LEVELS: Level[] = ["suggest", "read_docs", "auto", "full"];
const AUDIENCES: Audience[] = ["nhom", "chon", "all"];
const REPLY: ReplyWhen[] = ["mention", "always", "auto"];

// Said in the owner's language, without the server's internal names (errors.ts).
const errorText = plainError;

// ------------------------------------------------------------------------------------ form
interface FormProps {
  bot: Bot | null;
  agents: AgentSummary[];
  accounts: Account[];
  onSaved: () => void;
  onCancel: () => void;
}

function BotForm({ bot, agents, accounts, onSaved, onCancel }: FormProps) {
  const { t } = useTranslation();
  const kept = `bot.${bot?.id ?? "new"}`;
  const [name, setName] = useKept(`${kept}.name`, bot?.name ?? "");
  const [agent, setAgent] = useKept(`${kept}.agent`, bot?.agent_slug ?? agents[0]?.slug ?? "");
  const [accountIds, setAccountIds] = useKept<string[]>(`${kept}.accountIds`, 
    bot?.account_ids ?? [],
  );
  const [audience, setAudience] = useKept<Audience>(`${kept}.audience`, bot?.audience ?? "nhom");
  const [replyWhen, setReplyWhen] = useKept<ReplyWhen>(`${kept}.replyWhen`, 
    bot?.reply_when ?? "mention",
  );
  const [level, setLevel] = useKept<Level>(`${kept}.level`, bot?.level ?? "suggest");
  const [risk, setRisk] = useState(false);
  const [allDay, setAllDay] = useKept(`${kept}.allDay`, !bot?.hours.from);
  const [from, setFrom] = useKept(`${kept}.from`, bot?.hours.from ?? "08:00");
  const [to, setTo] = useKept(`${kept}.to`, bot?.hours.to ?? "21:00");
  const [days, setDays] = useKept<number[]>(`${kept}.days`, 
    bot?.hours.days ?? [0, 1, 2, 3, 4, 5, 6],
  );
  const [yieldMin, setYieldMin] = useKept(`${kept}.yieldMin`, 
    bot?.yield_minutes == null ? "" : String(bot.yield_minutes),
  );
  const [quiet, setQuiet] = useKept(`${kept}.quiet`, String(bot?.quiet_wait_s ?? 5));
  const [groupTyping, setGroupTyping] = useKept(`${kept}.groupTyping`, bot?.group_typing ?? true);
  const [profile, setProfile] = useKept(`${kept}.profile`, bot?.customer_profile ?? true);
  const [friends, setFriends] = useKept(`${kept}.friends`, bot?.accept_friends ?? false);
  const [useGuide, setUseGuide] = useKept(`${kept}.useGuide`, bot?.use_guide ?? false);
  const [sendLinks, setSendLinks] = useKept(`${kept}.sendLinks`, bot?.send_links ?? false);
  const [labels, setLabels] = useKept<string[]>(`${kept}.labels`, bot?.skip_labels ?? []);
  const [known, setKnown] = useState<string[]>([]);
  const [tags, setTags] = useState<Tag[]>([]);
  const [managing, setManaging] = useState(false);
  const loadLabels = useCallback(() => {
    zaloLabelNames()
      .then(setKnown)
      .catch(() => setKnown([]));
    listTags()
      .then(setTags)
      .catch(() => setTags([]));
  }, []);
  useEffect(loadLabels, [loadLabels]);
  const [aliases, setAliases] = useKept(`${kept}.aliases`, (bot?.judge_aliases ?? []).join(", "));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote(`${kept}.error`, "");
  const [nameError, setNameError] = useKeptNote(`${kept}.nameError`, "");
  const [agentError, setAgentError] = useKeptNote(`${kept}.agentError`, "");
  // On a phone the form is a screen of its own: closing it asks first, and Back closes only the form.
  const filled = JSON.stringify([
    name, agent, accountIds, audience, replyWhen, level, allDay, from, to, days, yieldMin, quiet,
    groupTyping, profile, friends, useGuide, sendLinks, labels, aliases,
  ]);
  const [untouched] = useKeptNote(`${kept}.untouched`, filled);
  const leave = useLeave(!busy && filled !== untouched, onCancel);
  useLayer(leave);

  const needsRisk =
    (RAISED.includes(level) && bot?.level !== level) ||
    (audience === "all" && bot?.audience !== "all");
  // What was saved stays visible even when its label is gone from Zalo and the tags.
  const labelOptions: LabelOption[] = (() => {
    const seen = new Set<string>();
    const out: LabelOption[] = [];
    const add = (name: string, color?: string) => {
      const key = name.toLowerCase();
      if (seen.has(key)) return;
      seen.add(key);
      out.push({ name, color });
    };
    tags.forEach((x) => add(x.name, x.color));
    known.forEach((x) => add(x));
    labels.forEach((x) => add(x));
    return out;
  })();
  const dayNames = t("chatbots.form.days", { returnObjects: true }) as string[];

  async function save(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    // UI-049: the button stays pressable and says what is missing, under the field.
    const noName = name.trim()
      ? ""
      : t("common.form.required", { field: t("chatbots.form.name") });
    const noAgent = agent
      ? ""
      : t("common.form.pick", { field: t("chatbots.agent") });
    setNameError(noName);
    setAgentError(noAgent);
    if (noName || noAgent) {
      focusFirstInvalid(e.currentTarget);
      return;
    }
    if (needsRisk && !risk) {
      setError(t("chatbots.form.riskNeeded"));
      return;
    }
    const body: BotInput = {
      name: name.trim(),
      agent_slug: agent,
      account_ids: accountIds,
      audience,
      reply_when: replyWhen,
      level,
      risk_ack: risk,
      hours: allDay ? {} : { from, to, days },
      quiet_wait_s: Math.max(0, Math.min(60, Number(quiet) || 0)),
      group_typing: groupTyping,
      customer_profile: profile,
      accept_friends: friends,
      use_guide: useGuide,
      send_links: sendLinks,
      skip_labels: labels,
      judge_aliases: aliases
        .split(",")
        .map((x) => x.trim())
        .filter(Boolean)
        .slice(0, 10),
    };
    if (yieldMin.trim() === "") body.clear_yield = true;
    else body.yield_minutes = Math.max(0, Math.min(240, Number(yieldMin) || 0));
    setBusy(true);
    setError("");
    try {
      if (bot) await updateBot(bot.id, body);
      else await createBot(body);
      onSaved();
    } catch (err) {
      setError(t("chatbots.failed", { message: errorText(err) }));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
    <form
      className="cb-form"
      noValidate
      onSubmit={(e) => void save(e)}
      aria-label={
        bot
          ? t("chatbots.form.titleEdit", { name: bot.name })
          : t("chatbots.form.titleNew")
      }
    >
      <PhoneHead
        title={bot ? t("chatbots.form.titleEdit", { name: bot.name }) : t("chatbots.form.titleNew")}
        sub=""
        back={{ label: t("chatbots.form.cancel"), onClick: leave }}
        noHelp
      />
      <h2>
        {bot
          ? t("chatbots.form.titleEdit", { name: bot.name })
          : t("chatbots.form.titleNew")}
      </h2>
      <div className="cb-pair">
      <div>
      <label>
        <span>
          {t("chatbots.form.name")}
          <RequiredMark />
        </span>
        <input
          value={name}
          maxLength={60}
          aria-required="true"
          placeholder={t("chatbots.form.namePlaceholder")}
          {...invalidProps("cb-name-error", nameError)}
          onChange={(e) => {
            setName(e.target.value);
            if (nameError && e.target.value.trim()) setNameError("");
          }}
        />
      </label>
      <FieldError id="cb-name-error" text={nameError} />
      </div>
      <div>
      <label>
        <span>
          {t("chatbots.form.agentPick")}
          <RequiredMark />
        </span>
        <select
          value={agent}
          aria-required="true"
          {...invalidProps("cb-agent-error", agentError)}
          onChange={(e) => {
            setAgent(e.target.value);
            setAgentError("");
          }}
        >
          {agents.map((a) => (
            <option key={a.slug} value={a.slug}>
              {a.name}
            </option>
          ))}
        </select>
      </label>
      <FieldError id="cb-agent-error" text={agentError} />
      </div>
      </div>
      {/* v0.1.16: "Ai được bot trả lời" under "Trả lời trên kênh" on the left; the Zalo labels
          to stay out of moved up beside them as a list of ticks (owner 18/12). v0.1.17: "Trong
          nhóm, bot nói khi" joins the left column right under them, so no empty space opens
          between the two when the label list on the right is tall. */}
      <div className="cb-pair">
      <div className="cb-stack">
      <fieldset>
        <legend>{t("chatbots.form.accounts")}</legend>
        {accounts.length === 0 && (
          <p className="cb-muted">{t("chatbots.form.noAccounts")}</p>
        )}
        {accounts.map((a) => {
          const taken = a.bot_id !== null && a.bot_id !== bot?.id;
          return (
            <label key={a.id} className="cb-check">
              <input
                type="checkbox"
                disabled={taken}
                checked={accountIds.includes(a.id)}
                onChange={(e) =>
                  setAccountIds(
                    e.target.checked
                      ? [...accountIds, a.id]
                      : accountIds.filter((x) => x !== a.id),
                  )
                }
              />
              {channelName(a.channel, a.channel_name)} · {a.label}
              {taken && (
                <span className="cb-muted"> ({t("chatbots.form.usedBy")})</span>
              )}
            </label>
          );
        })}
      </fieldset>
      <fieldset>
        <legend>{t("chatbots.form.audience")}</legend>
        {AUDIENCES.map((v) => (
          <label key={v} className="cb-check">
            <input
              type="radio"
              name="audience"
              checked={audience === v}
              onChange={() => setAudience(v)}
            />
            {t(`chatbots.form.aud.${v}`)}
          </label>
        ))}
      </fieldset>
      <fieldset>
        <legend>{t("chatbots.form.replyWhen")}</legend>
        {REPLY.map((v) => (
          <label key={v} className="cb-check">
            <input
              type="radio"
              name="reply_when"
              checked={replyWhen === v}
              onChange={() => setReplyWhen(v)}
            />
            {t(`chatbots.form.rw.${v}`)}
          </label>
        ))}
        {replyWhen === "auto" && (
          <>
            <p className="cb-muted">{t("chatbots.form.judgeNote")}</p>
            <label>
              {t("chatbots.form.judgeAliases")}
              <input
                value={aliases}
                maxLength={450}
                onChange={(e) => setAliases(e.target.value)}
              />
              <span className="cb-muted">
                {t("chatbots.form.judgeAliasesHint")}
              </span>
            </label>
          </>
        )}
      </fieldset>
      </div>
      <fieldset>
        <legend id="cb-skip-labels">{t("chatbots.form.skipLabels")}</legend>
        <LabelList
          labelledBy="cb-skip-labels"
          options={labelOptions}
          selected={labels}
          onChange={setLabels}
          onManage={() => setManaging(true)}
        />
        <p className="cb-muted">{t("chatbots.form.skipHint")}</p>
      </fieldset>
      </div>
      <fieldset>
        <legend>{t("chatbots.form.level")}</legend>
        {LEVELS.map((v) => (
          <label key={v} className="cb-check">
            <input
              type="radio"
              name="level"
              checked={level === v}
              onChange={() => setLevel(v)}
            />
            {t(`chatbots.form.lv.${v}`)}
          </label>
        ))}
      </fieldset>
      {needsRisk && (
        <label className="cb-check cb-risk">
          <input
            type="checkbox"
            checked={risk}
            onChange={(e) => setRisk(e.target.checked)}
          />
          {t("chatbots.form.risk")}
        </label>
      )}
      <fieldset>
        <legend>{t("chatbots.form.hours")}</legend>
        <label className="cb-check">
          <input
            type="checkbox"
            checked={allDay}
            onChange={(e) => setAllDay(e.target.checked)}
          />
          {t("chatbots.form.allDay")}
        </label>
        {!allDay && (
          <div className="cb-row">
            <label>
              {t("chatbots.form.from")}{" "}
              <input
                type="time"
                value={from}
                onChange={(e) => setFrom(e.target.value)}
              />
            </label>
            <label>
              {t("chatbots.form.to")}{" "}
              <input
                type="time"
                value={to}
                onChange={(e) => setTo(e.target.value)}
              />
            </label>
            {dayNames.map((d, i) => (
              <label key={d} className="cb-check">
                <input
                  type="checkbox"
                  checked={days.includes(i)}
                  onChange={(e) =>
                    setDays(
                      e.target.checked
                        ? [...days, i].sort()
                        : days.filter((x) => x !== i),
                    )
                  }
                />
                {d}
              </label>
            ))}
          </div>
        )}
      </fieldset>
      <div className="cb-pair cb-pair-aligned">
        <label>
          {t("chatbots.form.yield")}
          <input
            type="number"
            min={0}
            max={240}
            value={yieldMin}
            placeholder="10"
            onChange={(e) => setYieldMin(e.target.value)}
          />
          <span className="cb-muted">{t("chatbots.form.yieldHint")}</span>
        </label>
        <label>
          {t("chatbots.form.quiet")}
          <input
            type="number"
            min={0}
            max={60}
            value={quiet}
            onChange={(e) => setQuiet(e.target.value)}
          />
        </label>
      </div>
      <label className="cb-check">
        <input
          type="checkbox"
          checked={groupTyping}
          onChange={(e) => setGroupTyping(e.target.checked)}
        />
        {t("chatbots.form.groupTyping")}
      </label>
      <label className="cb-check">
        <input
          type="checkbox"
          checked={profile}
          onChange={(e) => setProfile(e.target.checked)}
        />
        {t("chatbots.form.customerProfile")}
      </label>
      <label className="cb-check">
        <input
          type="checkbox"
          checked={friends}
          onChange={(e) => setFriends(e.target.checked)}
        />
        {t("chatbots.form.acceptFriends")}{" "}
        <span className="cb-muted">{t("chatbots.form.acceptFriendsHint")}</span>
      </label>
      <label className="cb-check">
        <input
          type="checkbox"
          checked={useGuide}
          onChange={(e) => setUseGuide(e.target.checked)}
        />
        {t("chatbots.form.useGuide")}{" "}
        <span className="cb-muted">{t("chatbots.form.useGuideHint")}</span>
      </label>
      <label className="cb-check">
        <input
          type="checkbox"
          checked={sendLinks}
          onChange={(e) => setSendLinks(e.target.checked)}
        />
        {t("chatbots.form.sendLinks")}{" "}
        <span className="cb-muted">{t("chatbots.form.sendLinksHint")}</span>
      </label>
      {bot && <LinksSection bot={bot} />}
      {error && <p className="cb-error">{error}</p>}
      <div className="cb-actions">
        <button
          type="submit"
          className="primary"
          disabled={busy}
        >
          {bot ? t("chatbots.form.save") : t("chatbots.form.create")}
        </button>
        <button
          type="button"
          className="secondary"
          disabled={busy}
          onClick={leave}
        >
          {t("chatbots.form.cancel")}
        </button>
      </div>
    </form>
    {managing && (
      <TagManager
        tags={tags}
        onClose={() => setManaging(false)}
        onChanged={loadLabels}
      />
    )}
    </>
  );
}

// ------------------------------------------------------------------------------------ one bot
type DetailPart = "pending" | "stuck" | "trial";

/** Waiting customers, questions the bot could not answer and a try-out. ``part``: only that one, in
 * a sheet of the phone layout which already carries its name. */
function BotDetail({ bot, onChanged, part }: { bot: Bot; onChanged: () => void; part?: DetailPart }) {
  const { t } = useTranslation();
  const [chats, setChats] = useState<Chat[]>([]);
  const [stuck, setStuck] = useState<BotEvent[]>([]);
  const [question, setQuestion] = useKept(`bot.${bot.id}.question`, "");
  const [asGroup, setAsGroup] = useKept(`bot.${bot.id}.asGroup`, false);
  const [trial, setTrial] = useState<TryResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote(`bot.${bot.id}.question.error`, "");

  const load = useCallback(() => {
    Promise.all([listChats(bot.id, true), stuckEvents(bot.id)])
      .then(([c, s]) => {
        setChats(c);
        setStuck(s);
      })
      .catch((err: unknown) =>
        setError(t("chatbots.failed", { message: errorText(err) })),
      );
  }, [bot.id, t, setError]);

  useEffect(load, [load]);

  async function act(run: () => Promise<unknown>) {
    setError("");
    try {
      await run();
      load();
      onChanged();
    } catch (err) {
      setError(t("chatbots.failed", { message: errorText(err) }));
    }
  }

  async function runTrial(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setTrial(null);
    try {
      setTrial(
        await tryBot(bot.id, question.trim(), asGroup ? "group" : "private"),
      );
    } catch (err) {
      setError(t("chatbots.failed", { message: errorText(err) }));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={`cb-detail${part ? " cb-part" : ""}`}>
      {(!part || part === "pending") && (
        <section>
          <h3>{t("chatbots.pending.title")}</h3>
          {chats.length === 0 && (
            <p className="cb-muted">{t("chatbots.pending.none")}</p>
          )}
          <ul className="cb-list">
            {chats.map((c) => (
              <li key={`${c.account_id}:${c.chat_id}`}>
                <span>
                  {c.chat_type === "group"
                    ? t("chatbots.pending.group")
                    : t("chatbots.pending.person")}
                  : {c.title || c.chat_id}
                  <span className="cb-muted">
                    {" "}
                    · {t("chatbots.pending.count", { count: c.pending_count })}
                  </span>
                </span>
                <button
                  type="button"
                  className="primary"
                  onClick={() => void act(() => allowChats(bot.id, [c.chat_id]))}
                >
                  {t("chatbots.pending.allow")}
                </button>
                <button
                  type="button"
                  className="secondary"
                  onClick={() => void act(() => ignoreChats(bot.id, [c.chat_id]))}
                >
                  {t("chatbots.pending.ignore")}
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {(!part || part === "stuck") && (
        <section>
          <h3>{t("chatbots.stuck.title")}</h3>
          <p className="cb-muted">{t("chatbots.stuck.hint")}</p>
          {stuck.length === 0 && (
            <p className="cb-muted">{t("chatbots.stuck.none")}</p>
          )}
          <ul className="cb-list">
            {stuck.map((ev) => (
              <li key={ev.id}>
                <span className="cb-quote">{ev.text}</span>
                <span className="cb-muted">{formatDateTime(ev.at)}</span>
                <button
                  type="button"
                  className="secondary"
                  onClick={() => void act(() => resolveEvent(bot.id, ev.id))}
                >
                  {t("chatbots.stuck.done")}
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
      {(!part || part === "trial") && (
        <section>
          <h3>{t("chatbots.trial.title")}</h3>
          <p className="cb-muted">{t("chatbots.trial.hint")}</p>
          <form className="cb-row" onSubmit={(e) => void runTrial(e)}>
            <input
              value={question}
              maxLength={4000}
              placeholder={t("chatbots.trial.placeholder")}
              aria-label={t("chatbots.trial.placeholder")}
              onChange={(e) => setQuestion(e.target.value)}
            />
            <label className="cb-check">
              <input
                type="checkbox"
                checked={asGroup}
                onChange={(e) => setAsGroup(e.target.checked)}
              />
              {t("chatbots.trial.asGroup")}
            </label>
            <button
              type="submit"
              className="primary"
              disabled={busy || !question.trim()}
            >
              {t("chatbots.trial.run")}
            </button>
          </form>
          {trial && (
            <div className="cb-trial">
              {trial.status === "error" && (
                <p className="cb-error">
                  {t("chatbots.trial.error", { reason: trial.reason })}
                </p>
              )}
              {trial.status !== "error" && trial.parts.length === 0 && (
                <p className="cb-muted">{t("chatbots.trial.silent")}</p>
              )}
              {trial.parts.map((p, i) => (
                <p key={i} className="cb-bubble">
                  {p}
                </p>
              ))}
              {trial.docs.length > 0 && (
                <p className="cb-muted">
                  {t("chatbots.trial.docs", { list: trial.docs.join(", ") })}
                </p>
              )}
            </div>
          )}
        </section>
      )}
      {error && <p className="cb-error">{error}</p>}
    </div>
  );
}

// ------------------------------------------------------------------------------------ bots tab
function BotsTab({
  bots,
  accounts,
  onChanged,
  tabs = null,
}: {
  bots: Bot[];
  accounts: Account[];
  onChanged: () => void;
  /** The tabs of the page: on a phone they stand above the list, never above the form of a bot. */
  tabs?: ReactNode;
}) {
  const { t } = useTranslation();
  const [agents, setAgents] = useState<AgentSummary[]>([]);
  const [editing, setEditing] = useKept<Bot | "new" | null>("bot.editing", null);
  const [open, setOpen] = useState<string | null>(null);
  const [judging, setJudging] = useState<string | null>(null);
  const [error, setError] = useKeptNote("bot.editing.error", "");
  const phone = usePhone();
  const [part, setPartNow] = useState<{ bot: string; part: DetailPart } | null>(null);
  // The same bot stays open when the phone is turned: a sheet here, a part of its card there.
  const setPart = (next: { bot: string; part: DetailPart } | null) => {
    setPartNow(next);
    setOpen(next?.bot ?? null);
  };

  useEffect(() => {
    listAgents()
      .then((r) => setAgents(r.agents))
      .catch(() => setAgents([]));
  }, []);

  async function act(run: () => Promise<unknown>) {
    setError("");
    try {
      await run();
      onChanged();
    } catch (err) {
      setError(t("chatbots.failed", { message: errorText(err) }));
    }
  }

  if (editing !== null) {
    return (
      <BotForm
        bot={editing === "new" ? null : editing}
        agents={agents}
        accounts={accounts}
        onCancel={() => setEditing(null)}
        onSaved={() => {
          setEditing(null);
          onChanged();
        }}
      />
    );
  }

  const label = (id: string) => accounts.find((a) => a.id === id);
  const remove = (b: Bot) => {
    void confirm({
      body: t("chatbots.deleteConfirm", { name: b.name }),
      confirmLabel: t("chatbots.delete"),
      tone: "danger",
    }).then((ok) => {
      if (ok) void act(() => deleteBot(b.id));
    });
  };
  if (phone) {
    const shown = part && bots.find((b) => b.id === part.bot);
    const judged = bots.find((b) => b.id === judging);
    const menuOf = (b: Bot): SheetEntry[] => [
      { icon: Play, label: t("chatbots.trial.title"), onSelect: () => setPart({ bot: b.id, part: "trial" }) },
      { icon: Pencil, label: t("chatbots.edit"), onSelect: () => setEditing(b) },
      {
        icon: UserRoundCheck,
        label: b.pending > 0 ? t("chatbots.phone.waiting", { count: b.pending }) : t("chatbots.pending.title"),
        onSelect: () => setPart({ bot: b.id, part: "pending" }),
      },
      {
        icon: CircleHelp,
        label: b.stuck > 0 ? t("chatbots.phone.stuck", { count: b.stuck }) : t("chatbots.stuck.title"),
        onSelect: () => setPart({ bot: b.id, part: "stuck" }),
      },
      { icon: Scale, label: t("chatbots.judge.open"), onSelect: () => setJudging(b.id) },
      "-",
      { icon: Trash2, label: t("chatbots.delete"), danger: true, onSelect: () => remove(b) },
    ];
    return (
      <>
        <PhoneHead>
          <BarButton
            icon={Plus}
            main
            label={t("chatbots.newBot")}
            disabled={agents.length === 0}
            onClick={() => setEditing("new")}
          />
        </PhoneHead>
        <PageNote>{t("chatbots.intro")}</PageNote>
        {tabs}
        {error && <p className="cb-error ph-pad">{error}</p>}
        {bots.length === 0 && (
          <div className="ph-empty">
            {agents.length === 0 ? t("chatbots.noAgents") : t("chatbots.empty")}
            {agents.length > 0 && (
              <button type="button" className="primary" onClick={() => setEditing("new")}>
                <Plus aria-hidden="true" /> {t("chatbots.newBot")}
              </button>
            )}
          </div>
        )}
        {bots.length > 0 && (
          <ul className="ph-list">
            {bots.map((b) => {
              const waiting = [
                b.pending > 0 && t("chatbots.pendingCount", { count: b.pending }),
                b.stuck > 0 && t("chatbots.stuckCount", { count: b.stuck }),
              ].filter(Boolean);
              return (
                <PhoneItem
                  key={b.id}
                  icon={BotGlyph}
                  title={b.name}
                  sub={
                    <>
                      {waiting.length > 0 && <em>{waiting.join(" · ")} · </em>}
                      {b.enabled ? t("chatbots.on") : t("chatbots.off")}
                      {" · "}
                      {agents.find((a) => a.slug === b.agent_slug)?.name ?? b.agent_slug}
                      {" · "}
                      {b.account_ids.length === 0
                        ? t("chatbots.noAccount")
                        : b.account_ids.map((id) => label(id)?.label ?? id).join(", ")}
                    </>
                  }
                  onOpen={() => setEditing(b)}
                  openLabel={t("chatbots.form.titleEdit", { name: b.name })}
                  right={
                    <label className="switch">
                      <input
                        type="checkbox"
                        role="switch"
                        checked={b.enabled}
                        aria-label={t("chatbots.phone.switchBot", { name: b.name })}
                        onChange={() => void act(() => setBotEnabled(b.id, !b.enabled))}
                      />
                      <span aria-hidden="true" />
                    </label>
                  }
                  menu={menuOf(b)}
                  menuName={b.name}
                />
              );
            })}
          </ul>
        )}
        {part && shown && (
          <Sheet
            title={`${t(`chatbots.${part.part}.title`)}: ${shown.name}`}
            className="cb-sheet"
            onClose={() => setPart(null)}
          >
            <BotDetail bot={shown} part={part.part} onChanged={onChanged} />
          </Sheet>
        )}
        {judged && (
          <Sheet
            title={t("chatbots.judge.title", { name: judged.name })}
            tall
            className="cb-sheet"
            onClose={() => setJudging(null)}
          >
            <JudgePanel bot={judged} onClose={() => setJudging(null)} onChanged={onChanged} />
          </Sheet>
        )}
      </>
    );
  }
  return (
    <div className="cb-tab">
      <p className="cb-intro">{t("chatbots.intro")}</p>
      <div className="cb-actions">
        <button
          type="button"
          className="primary"
          disabled={agents.length === 0}
          onClick={() => setEditing("new")}
        >
          {t("chatbots.newBot")}
        </button>
        {agents.length === 0 && (
          <span className="cb-muted">{t("chatbots.noAgents")}</span>
        )}
      </div>
      {bots.length === 0 && <p className="cb-muted">{t("chatbots.empty")}</p>}
      <ul className="cb-bots">
        {bots.map((b) => (
          <li key={b.id} className="cb-card">
            <div className="cb-head">
              <h2>{b.name}</h2>
              <span className={`sbadge ${b.enabled ? "ok" : ""}`}>
                {b.enabled ? t("chatbots.on") : t("chatbots.off")}
              </span>
              <span className="sbadge plain">
                {t(`chatbots.form.lvName.${b.level}`, {
                  defaultValue: b.level_name,
                })}
              </span>
            </div>
            <p className="cb-muted">
              {t("chatbots.agent")}:{" "}
              {agents.find((a) => a.slug === b.agent_slug)?.name ??
                b.agent_slug}{" "}
              · {t("chatbots.folder", { folder: b.folder })}
            </p>
            <p className="cb-muted">
              {b.account_ids.length === 0
                ? t("chatbots.noAccount")
                : t("chatbots.accountsOf", {
                    list: b.account_ids
                      .map(
                        (id) =>
                          `${channelName(label(id)?.channel ?? "", label(id)?.channel_name ?? "")} ${label(id)?.label ?? id}`,
                      )
                      .join(", "),
                  })}
            </p>
            {(b.pending > 0 || b.stuck > 0) && (
              <p className="cb-notice">
                {b.pending > 0 &&
                  t("chatbots.pendingCount", { count: b.pending })}
                {b.pending > 0 && b.stuck > 0 && " · "}
                {b.stuck > 0 && t("chatbots.stuckCount", { count: b.stuck })}
              </p>
            )}
            <div className="cb-actions">
              <button
                type="button"
                className={b.enabled ? "secondary" : "primary"}
                onClick={() => void act(() => setBotEnabled(b.id, !b.enabled))}
              >
                {b.enabled ? t("chatbots.turnOff") : t("chatbots.turnOn")}
              </button>
              <button
                type="button"
                className="secondary"
                onClick={() => setEditing(b)}
              >
                {t("chatbots.edit")}
              </button>
              <button
                type="button"
                className="secondary"
                aria-expanded={open === b.id}
                onClick={() => {
                  setPartNow(null);
                  setOpen(open === b.id ? null : b.id);
                }}
              >
                {t("chatbots.trial.title")} · {t("chatbots.pending.title")} ·{" "}
                {t("chatbots.stuck.title")}
              </button>
              <button
                type="button"
                className="secondary"
                aria-expanded={judging === b.id}
                onClick={() => setJudging(judging === b.id ? null : b.id)}
              >
                {t("chatbots.judge.open")}
              </button>
              <button
                type="button"
                className="secondary danger"
                onClick={() => remove(b)}
              >
                {t("chatbots.delete")}
              </button>
            </div>
            {open === b.id && <BotDetail bot={b} onChanged={onChanged} />}
            {judging === b.id && (
              <JudgePanel
                bot={b}
                onClose={() => setJudging(null)}
                onChanged={onChanged}
              />
            )}
          </li>
        ))}
      </ul>
      {error && <p className="cb-error">{error}</p>}
    </div>
  );
}

// ------------------------------------------------------------------------------------ channels tab
type AddKind = "telegram" | "page" | "messenger" | "zalo";
// What can be added here, one form at a time (the logo tells the channel at a glance).
const KINDS: { id: AddKind; logo: string; label: string }[] = [
  { id: "telegram", logo: "telegram", label: "kindTelegram" },
  { id: "page", logo: "facebook", label: "kindPage" },
  { id: "messenger", logo: "messenger", label: "kindMessenger" },
  { id: "zalo", logo: "zalo_personal", label: "kindZalo" },
];

function ChannelsTab({
  bots,
  accounts,
  onChanged,
  tabs = null,
}: {
  bots: Bot[];
  accounts: Account[];
  onChanged: () => void;
  tabs?: ReactNode;
}) {
  const { t } = useTranslation();
  const [token, setToken] = useKept("bot.account.token", "");
  const [tgLabel, setTgLabel] = useKept("bot.account.name", "");
  const [pageToken, setPageToken] = useKept("bot.account.pageToken", "");
  const [appSecret, setAppSecret] = useKept("bot.account.appSecret", "");
  const [msLabel, setMsLabel] = useKept("bot.account.pageName", "");
  const [hook, setHook] = useState<MessengerWebhook | null>(null);
  const [pages, setPages] = useState<MetaPage[]>([]);
  const [pagePick, setPagePick] = useState("");
  const [zalo, setZalo] = useState<ZaloChoice[]>([]);
  const [zaloPick, setZaloPick] = useState("");
  // UI-049: "Thêm" stays pressable; a missing field says so under itself.
  const [miss, setMiss] = useState<Record<string, string>>({});
  function filled(
    form: HTMLFormElement,
    fields: [key: string, value: string, label: string, pick?: boolean][],
  ): boolean {
    const next: Record<string, string> = {};
    for (const [key, value, label, pick] of fields) {
      if (!value.trim())
        next[key] = t(pick ? "common.form.pick" : "common.form.required", {
          field: label,
        });
    }
    setMiss(next);
    if (Object.keys(next).length === 0) return true;
    focusFirstInvalid(form);
    return false;
  }
  const missProps = (key: string) => invalidProps(`cb-miss-${key}`, miss[key]);
  const missLine = (key: string) => (
    <FieldError id={`cb-miss-${key}`} text={miss[key]} />
  );
  const [rows, setRows] = useState<Record<string, ChannelRow>>({});
  const [kind, setKind] = useState<AddKind>("telegram");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote("bot.account.token.error", "");
  // Phone: "+" asks for the kind of channel, then its form comes up in a sheet.
  const phone = usePhone();
  const [adding, setAdding] = useState<"kind" | "form" | null>(null);

  useEffect(() => {
    zaloChoices()
      .then(setZalo)
      .catch(() => setZalo([]));
    messengerWebhook()
      .then(setHook)
      .catch(() => setHook(null));
  }, []);

  const loadRows = useCallback(
    () =>
      listChannels()
        .then((list) => setRows(Object.fromEntries(list.map((r) => [r.id, r]))))
        .catch(() => setRows({})),
    [],
  );

  useEffect(() => {
    void loadRows();
  }, [loadRows, accounts]);

  // Again after every change: a removed channel gives its Page back.
  useEffect(() => {
    getMeta()
      .then((found) => setPages(found.pages.filter((p) => p.use === "")))
      .catch(() => setPages([]));
  }, [accounts]);

  async function act(run: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await run();
      onChanged();
      void loadRows();
      setAdding(null);
      return true;
    } catch (err) {
      setError(t("chatbots.failed", { message: errorText(err) }));
      return false;
    } finally {
      setBusy(false);
    }
  }

  const added = new Set(
    accounts
      .filter((a) => a.channel === "zalo_personal")
      .map((a) => a.external_id),
  );
  const free = zalo.filter((z) => !added.has(z.id));
  const remove = (a: Account) => {
    void confirm({
      body: t("chatbots.channels.removeConfirm", { name: a.label }),
      confirmLabel: t("chatbots.channels.remove"),
      tone: "danger",
    }).then((ok) => {
      if (ok) void act(() => removeAccount(a.id));
    });
  };
  const forms = (
    <>
      {kind === "telegram" && (
        <form
          className="cb-form"
          aria-label={t("chatbots.channels.addTelegram")}
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            if (
              !filled(e.currentTarget, [
                ["token", token, t("chatbots.channels.token")],
              ])
            )
              return;
            void act(() => addTelegram(token.trim(), tgLabel.trim())).then(
              (ok) => {
                if (ok) {
                  setToken("");
                  setTgLabel("");
                }
              },
            );
          }}
        >
          <label>
            <span>
              {t("chatbots.channels.token")}
              <RequiredMark />
            </span>
            <input
              type="password"
              autoComplete="off"
              value={token}
              maxLength={200}
              aria-required="true"
              {...missProps("token")}
              onChange={(e) => setToken(e.target.value)}
            />
          </label>
          {missLine("token")}
          <label>
            {t("chatbots.channels.label")}
            <input
              value={tgLabel}
              maxLength={60}
              onChange={(e) => setTgLabel(e.target.value)}
            />
          </label>
          <p className="cb-muted">{t("chatbots.channels.groupsNote")}</p>
          <div className="cb-actions">
            <button
              type="submit"
              className="primary"
              disabled={busy}
            >
              {t("chatbots.channels.add")}
            </button>
          </div>
        </form>
      )}
      {kind === "page" && (
        <form
          className="cb-form"
          aria-label={t("chatbots.channels.addPage")}
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            if (
              !filled(e.currentTarget, [
                ["page", pagePick, t("chatbots.channels.pageField"), true],
              ])
            )
              return;
            void act(() => assignMetaPage(pagePick, "chatbot")).then((ok) => {
              if (ok) setPagePick("");
            });
          }}
        >
          <p className="cb-muted">{t("chatbots.channels.pageIntro")}</p>
          {pages.length === 0 ? (
            <p className="cb-muted">
              {t("chatbots.channels.pageNone")}{" "}
              <Link to="/connections/library">{t("chatbots.channels.pageOpen")}</Link>
            </p>
          ) : (
            <>
              <select
                aria-label={t("chatbots.channels.addPage")}
                value={pagePick}
                {...missProps("page")}
                onChange={(e) => setPagePick(e.target.value)}
              >
                <option value="">—</option>
                {pages.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
              {missLine("page")}
              <div className="cb-actions">
                <button
                  type="submit"
                  className="primary"
                  disabled={busy}
                >
                  {t("chatbots.channels.add")}
                </button>
              </div>
            </>
          )}
        </form>
      )}
      {kind === "messenger" && (
        <form
          className="cb-form"
          aria-label={t("chatbots.channels.addMessenger")}
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            if (
              !filled(e.currentTarget, [
                ["pageToken", pageToken, t("chatbots.channels.pageToken")],
                ["appSecret", appSecret, t("chatbots.channels.appSecret")],
              ])
            )
              return;
            void act(() =>
              addMessenger(pageToken.trim(), appSecret.trim(), msLabel.trim()),
            ).then((ok) => {
              if (ok) {
                setPageToken("");
                setAppSecret("");
                setMsLabel("");
              }
            });
          }}
        >
          <p className="cb-muted">{t("chatbots.channels.messengerSteps")}</p>
          <label>
            {t("chatbots.channels.webhookUrl")}
            <input
              readOnly
              value={hook?.url ?? t("chatbots.channels.webhookNone")}
              onFocus={(e) => e.target.select()}
            />
          </label>
          <label>
            {t("chatbots.channels.verifyToken")}
            <input
              readOnly
              value={hook?.verify_token ?? ""}
              onFocus={(e) => e.target.select()}
            />
          </label>
          <label>
            <span>
              {t("chatbots.channels.pageToken")}
              <RequiredMark />
            </span>
            <input
              type="password"
              autoComplete="off"
              value={pageToken}
              maxLength={600}
              aria-required="true"
              {...missProps("pageToken")}
              onChange={(e) => setPageToken(e.target.value)}
            />
          </label>
          {missLine("pageToken")}
          <label>
            <span>
              {t("chatbots.channels.appSecret")}
              <RequiredMark />
            </span>
            <input
              type="password"
              autoComplete="off"
              value={appSecret}
              maxLength={128}
              aria-required="true"
              {...missProps("appSecret")}
              onChange={(e) => setAppSecret(e.target.value)}
            />
          </label>
          {missLine("appSecret")}
          <label>
            {t("chatbots.channels.label")}
            <input
              value={msLabel}
              maxLength={60}
              onChange={(e) => setMsLabel(e.target.value)}
            />
          </label>
          <p className="cb-muted">{t("chatbots.channels.messengerNote")}</p>
          <div className="cb-actions">
            <button
              type="submit"
              className="primary"
              disabled={busy}
            >
              {t("chatbots.channels.add")}
            </button>
          </div>
        </form>
      )}
      {kind === "zalo" && (
        <form
          className="cb-form"
          aria-label={t("chatbots.channels.addZalo")}
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            if (
              !filled(e.currentTarget, [
                ["zalo", zaloPick, t("chatbots.channels.zaloField"), true],
              ])
            )
              return;
            void act(() => addZalo(zaloPick, ""));
          }}
        >
          {free.length === 0 ? (
            <p className="cb-muted">
              {zalo.length > 0
                ? t("chatbots.channels.zaloAllAdded")
                : t("chatbots.channels.zaloNone")}
            </p>
          ) : (
            <select
              value={zaloPick}
              aria-label={t("chatbots.channels.addZalo")}
              {...missProps("zalo")}
              onChange={(e) => setZaloPick(e.target.value)}
            >
              <option value="" />
              {free.map((z) => (
                <option key={z.id} value={z.id}>
                  {z.name} {z.owner_chat ? t("chatbots.channels.zaloOwner") : ""}
                </option>
              ))}
            </select>
          )}
          {free.length > 0 && missLine("zalo")}
          <p className="cb-muted">{t("chatbots.channels.zaloNote")}</p>
          <div className="cb-actions">
            {free.length === 0 ? (
              // Nothing to pick: send the owner to the place where a Zalo account signs in.
              <Link className="btn-primary" to="/channels">
                {t("chatbots.channels.zaloSignIn")}
              </Link>
            ) : (
              <button type="submit" className="primary" disabled={busy}>
                {t("chatbots.channels.add")}
              </button>
            )}
          </div>
        </form>
      )}
    </>
  );
  /** "Bỏ thay đổi": the next form starts empty. */
  function dropForm() {
    setAdding(null);
    for (const clear of [setToken, setTgLabel, setPageToken, setAppSecret, setMsLabel, setPagePick, setZaloPick]) clear("");
  }
  if (phone) {
    return (
      <>
        <PhoneHead>
          <BarButton
            icon={Plus}
            main
            label={t("chatbots.channels.addTitle")}
            aria-haspopup="dialog"
            onClick={() => setAdding("kind")}
          />
        </PhoneHead>
        <PageNote>{t("chatbots.channels.intro")}</PageNote>
        {tabs}
        {error && adding !== "form" && <p className="cb-error ph-pad">{error}</p>}
        {accounts.length === 0 ? (
          <div className="ph-empty">
            {t("chatbots.channels.empty")}
            <button type="button" className="primary" onClick={() => setAdding("kind")}>
              <Plus aria-hidden="true" /> {t("chatbots.channels.addTitle")}
            </button>
          </div>
        ) : (
          <ul className="ph-list">
            {accounts.map((a) => {
              const row = rows[a.id];
              const menu: SheetEntry[] = [
                { icon: RefreshCw, label: t("chatbots.channels.check"), disabled: busy, onSelect: () => void act(() => checkAccount(a.id)) },
              ];
              if (!a.bot_id && row)
                menu.push({
                  icon: BotGlyph,
                  label: t("chatbots.channels.noBot"),
                  checked: row.no_bot,
                  disabled: busy,
                  onSelect: () => void act(() => setNoBot(a.id, !row.no_bot)),
                });
              if (row) menu.push({ note: t("chatbots.channels.counts", { chats: row.chats, you: row.needs_you }) });
              if (a.last_error) menu.push({ note: plainMessage(a.last_error) });
              else if (a.last_ok_at) menu.push({ note: t("chatbots.channels.ok", { when: formatDateTime(a.last_ok_at) }) });
              if (a.note) menu.push({ note: t("chatbots.channels.pictureNote", { why: pictureReason(a.note) }) });
              menu.push("-", {
                icon: Trash2,
                label: t("chatbots.channels.remove"),
                danger: true,
                disabled: busy,
                onSelect: () => remove(a),
              });
              return (
                <PhoneItem
                  key={a.id}
                  mark={<ChannelLogo id={a.channel} className="cb-ph-logo" />}
                  title={a.label}
                  sub={
                    <>
                      {a.last_error && <em>{t("chatbots.channels.stateBad")} · </em>}
                      {channelName(a.channel, a.channel_name)}
                      {" · "}
                      {a.bot_id
                        ? t("chatbots.channels.servesBot", { name: bots.find((b) => b.id === a.bot_id)?.name ?? "" })
                        : t("chatbots.channels.free")}
                    </>
                  }
                  menu={menu}
                  menuName={a.label}
                />
              );
            })}
          </ul>
        )}
        {adding === "kind" && (
          <ActionSheet
            title={t("chatbots.channels.addTitle")}
            onClose={() => setAdding((now) => (now === "kind" ? null : now))}
            items={[
              ...KINDS.map(
                (k): SheetEntry => ({
                  id: k.id,
                  mark: <ChannelLogo id={k.logo} className="cb-ph-logo" />,
                  label: t(`chatbots.channels.${k.label}`),
                  onSelect: () => {
                    setKind(k.id);
                    setMiss({});
                    setError("");
                    setAdding("form");
                  },
                }),
              ),
              { note: t("chatbots.phone.oneBot") },
            ]}
          />
        )}
        {adding === "form" && (
          <Sheet
            title={`${t("chatbots.channels.addTitle")}: ${t(`chatbots.channels.${KINDS.find((k) => k.id === kind)?.label ?? ""}`)}`}
            className="cb-sheet"
            onClose={dropForm}
          >
            {forms}
            {error && <p className="cb-error">{error}</p>}
          </Sheet>
        )}
      </>
    );
  }
  return (
    <div className="cb-tab">
      <p className="cb-intro">{t("chatbots.channels.intro")}</p>
      {accounts.length === 0 && (
        <p className="cb-muted">{t("chatbots.channels.empty")}</p>
      )}
      <ul className="cb-accts">
        {accounts.map((a) => {
          const row = rows[a.id];
          return (
            <li key={a.id} className="cb-acct">
              <span className="cb-acct-logowrap" role="img" aria-label={channelName(a.channel, a.channel_name)} title={channelName(a.channel, a.channel_name)}>
                <ChannelLogo id={a.channel} className="cb-acct-logo" />
              </span>
              <div className="cb-acct-main">
                <div className="cb-acct-name">
                  <h2>{a.label}</h2>
                  {a.channel === "telegram" && (
                    <span className="cb-muted">@{a.external_id}</span>
                  )}
                  <span
                    className={`cb-state ${a.last_error ? "bad" : a.last_ok_at ? "ok" : ""}`}
                    title={
                      plainMessage(a.last_error) ||
                      (a.last_ok_at
                        ? t("chatbots.channels.ok", {
                            when: formatDateTime(a.last_ok_at),
                          })
                        : "")
                    }
                  >
                    {a.last_error
                      ? t("chatbots.channels.stateBad")
                      : a.last_ok_at
                        ? t("chatbots.channels.stateOk")
                        : t("chatbots.channels.stateNone")}
                  </span>
                </div>
                <div className="cb-muted cb-acct-line">
                  <span>
                    {a.bot_id
                      ? t("chatbots.channels.servesBot", {
                          name: bots.find((b) => b.id === a.bot_id)?.name ?? "",
                        })
                      : t("chatbots.channels.free")}
                  </span>
                  {row && (
                    <span>
                      {t("chatbots.channels.counts", {
                        chats: row.chats,
                        you: row.needs_you,
                      })}
                    </span>
                  )}
                  {!a.bot_id && row && (
                    <label className="cb-check">
                      <input
                        type="checkbox"
                        checked={row.no_bot}
                        disabled={busy}
                        onChange={(e) => {
                          const on = e.target.checked;
                          void act(() => setNoBot(a.id, on));
                        }}
                      />
                      {t("chatbots.channels.noBot")}
                    </label>
                  )}
                  {a.last_error && (
                    <span className="cb-acct-err" title={plainMessage(a.last_error)}>
                      {plainMessage(a.last_error)}
                    </span>
                  )}
                  {a.note && (
                    <span className="cb-acct-note" title={pictureReason(a.note)}>
                      {t("chatbots.channels.pictureNote", { why: pictureReason(a.note) })}
                    </span>
                  )}
                </div>
              </div>
              <div className="cb-actions cb-acct-actions">
                <button
                  type="button"
                  className="secondary"
                  disabled={busy}
                  onClick={() => void act(() => checkAccount(a.id))}
                >
                  {t("chatbots.channels.check")}
                </button>
                <button
                  type="button"
                  className="secondary danger"
                  disabled={busy}
                  onClick={() => remove(a)}
                >
                  {t("chatbots.channels.remove")}
                </button>
              </div>
            </li>
          );
        })}
      </ul>
      <section className="cb-add" aria-label={t("chatbots.channels.addTitle")}>
        <h2 className="cb-add-title">{t("chatbots.channels.addTitle")}</h2>
        <div className="cb-kinds">
          {KINDS.map((k) => (
            <button
              key={k.id}
              type="button"
              className={`cb-kind ${kind === k.id ? "on" : ""}`}
              aria-pressed={kind === k.id}
              onClick={() => {
                setKind(k.id);
                setMiss({});
              }}
            >
              <ChannelLogo id={k.logo} className="cb-kind-logo" />
              {t(`chatbots.channels.${k.label}`)}
            </button>
          ))}
        </div>
      {forms}
      </section>
      {error && <p className="cb-error">{error}</p>}
    </div>
  );
}

// ------------------------------------------------------------------------------------ page
export function ChatbotsPage() {
  const { t } = useTranslation();
  const [params, setParams] = useSearchParams();
  const asked = params.get("tab");
  const tab: Tab = TABS.includes(asked as Tab) ? (asked as Tab) : "inbox";
  const [bots, setBots] = useState<Bot[]>([]);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [needsYou, setNeedsYou] = useState(0);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    listChatbots()
      .then((data) => {
        setBots(data.bots);
        setAccounts(data.accounts);
        setError("");
      })
      .catch(() => setError(t("chatbots.loadFailed")));
  }, [t]);

  useEffect(load, [load]);

  // The keys keep the open tab, with what is typed in it, when the phone is turned.
  const phone = usePhone();
  if (phone) {
    const tabs = (
      <PhoneTabs<Tab>
        label={t("chatbots.tabs")}
        value={tab}
        onChange={(id) => setParams(id === "inbox" ? {} : { tab: id })}
        tabs={TABS.map((id) => ({
          id,
          label: t(`chatbots.tab.${id}`),
          ...(id === "inbox" ? { count: needsYou, alert: true } : {}),
        }))}
      />
    );
    return (
      <div className="cb-page">
        {error && <p className="cb-error ph-pad">{error}</p>}
        {tab === "inbox" && <InboxTab key="inbox" accounts={accounts} onNeedsYou={setNeedsYou} tabs={tabs} />}
        {tab === "bots" && <BotsTab key="bots" bots={bots} accounts={accounts} onChanged={load} tabs={tabs} />}
        {tab === "channels" && <ChannelsTab key="channels" bots={bots} accounts={accounts} onChanged={load} tabs={tabs} />}
        {tab === "stats" && (
          <>
            {tabs}
            <StatsTab accounts={accounts} />
          </>
        )}
      </div>
    );
  }
  return (
    <div className="cb-page">
      <div className="cb-tabs" role="tablist" aria-label={t("chatbots.tabs")}>
        {TABS.map((id) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            onClick={() => setParams(id === "inbox" ? {} : { tab: id })}
          >
            {t(`chatbots.tab.${id}`)}
            {id === "inbox" && needsYou > 0 && (
              <span
                className="cb-badge"
                aria-label={t("chatbots.needsYouBadge", { n: needsYou })}
              >
                {needsYou}
              </span>
            )}
          </button>
        ))}
      </div>
      {error && <p className="cb-error">{error}</p>}
      {tab === "inbox" && (
        <InboxTab key="inbox" accounts={accounts} onNeedsYou={setNeedsYou} />
      )}
      {tab === "bots" && (
        <BotsTab key="bots" bots={bots} accounts={accounts} onChanged={load} />
      )}
      {tab === "channels" && (
        <ChannelsTab key="channels" bots={bots} accounts={accounts} onChanged={load} />
      )}
      {tab === "stats" && <StatsTab accounts={accounts} />}
    </div>
  );
}
