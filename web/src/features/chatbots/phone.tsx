// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The parts of Hội thoại that only the phone layout has (v0.1.29): the two-line rows, the strip of
// filters with everything else behind one icon, who answers a chat behind one chip, and the actions
// of a message that is held. What they do is the same as on a computer (InboxTab.tsx).
import { Bot, ChevronDown, Copy, ListFilter, MessageSquareReply, PencilLine, Pin, PinOff, Settings2, UserRound } from "lucide-react";
import { type HTMLAttributes, useCallback, useLayoutEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate, useSearchParams } from "react-router";

import { BarButton } from "../../shell/phone/PhoneBar";
import { formatDate, formatDateTime, formatDayMonth, sameDay } from "../../ui/datetime";
import { PhoneChips } from "../../ui/phoneKit";
import { copyText } from "../../chat/copy";
import { ActionSheet, Sheet, type SheetEntry, type SheetItem, SheetRows } from "../../ui/Sheet";
import { ChannelLogo } from "../channels/ChannelLogo";
import type { Account, Conversation, ConversationDetail, InboxFilter, InboxMessage, Mode, Tag, Who } from "./api";
import { Avatar } from "./Avatar";
import { shortPreview } from "./preview";
import { TagIcon } from "./TagMenus";

/** Which chat is open. On a phone it is a screen of its own, so it goes into the address: the Back
 * of the phone returns to the list, at the place where the list was. */
export function useChatInAddress(phone: boolean): [number | null, (id: number | null) => void] {
  // Turned on its side, the phone shows the same chat beside the list, then back again.
  const [beside, setBeside] = useState<number | null>(null);
  const wasPhone = useRef(phone);
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const pushed = useRef(false);
  const listAt = useRef(0);
  const asked = Number(params.get("chat"));
  const open = phone ? (Number.isInteger(asked) && asked > 0 ? asked : null) : beside;

  useLayoutEffect(() => {
    const turned = phone && !wasPhone.current;
    wasPhone.current = phone;
    if (!phone) return;
    if (turned && open !== beside) setParams(beside === null ? {} : { chat: String(beside) }, { replace: true });
    else setBeside(open);
  }, [phone, open, beside, setParams]);
  useLayoutEffect(() => {
    if (!phone) return;
    window.scrollTo(0, open === null ? listAt.current : 0);
  }, [phone, open]);

  const setOpen = useCallback(
    (id: number | null) => {
      if (!phone) {
        setBeside(id);
        return;
      }
      if (id !== null) {
        listAt.current = window.scrollY;
        pushed.current = true;
        setParams({ chat: String(id) });
      } else if (pushed.current) {
        pushed.current = false;
        void navigate(-1);
      } else {
        setParams({}, { replace: true });
      }
    },
    [phone, setParams, navigate],
  );
  return [open, setOpen];
}

/** "2 phút", "3 giờ", "Hôm qua", then the day: short enough for the corner of a row. */
function useShortTime() {
  const { t } = useTranslation();
  return (iso: string) => {
    const now = new Date();
    const at = new Date(iso);
    const minutes = Math.floor((now.getTime() - at.getTime()) / 60_000);
    if (minutes < 1) return t("notify.bell.justNow");
    if (minutes < 60) return t("chatbots.phone.minutes", { count: minutes });
    if (sameDay(iso, now)) return t("chatbots.phone.hours", { count: Math.floor(minutes / 60) });
    if (sameDay(iso, new Date(now.getTime() - 86_400_000))) return t("chatbots.inbox.yesterday");
    return at.getFullYear() === now.getFullYear() ? formatDayMonth(iso) : formatDate(iso);
  };
}

export function PhoneRow({
  c,
  onOpen,
  press,
}: {
  c: Conversation;
  onOpen: () => void;
  press: HTMLAttributes<HTMLLIElement>;
}) {
  const { t } = useTranslation();
  const when = useShortTime();
  const from =
    c.last_direction === "owner"
      ? `${t("chatbots.inbox.you")}: `
      : c.last_direction === "out"
        ? `${t("chatbots.inbox.bot")}: `
        : "";
  return (
    <li className="ph-li two tall ib-ph-row" {...press}>
      <span className="ib-ph-av">
        <Avatar name={c.title} src={c.avatar} group={c.chat_type === "group"} size={40} />
        {c.channel && <ChannelLogo id={c.channel} className="ib-ph-ch" />}
      </span>
      <button type="button" className="ph-main" onClick={onOpen}>
        <span className="ib-ph-top">
          <b>{c.title}</b>
          {c.pinned && <Pin role="img" aria-label={t("chatbots.inbox.status.pinned")} />}
          {c.last_at && (
            <time dateTime={c.last_at} title={formatDateTime(c.last_at)}>
              {when(c.last_at)}
            </time>
          )}
        </span>
        <span className="ib-ph-bottom">
          <small>
            {c.who === "you" && <em>{t("chatbots.inbox.who.you")} · </em>}
            {c.tags.slice(0, 3).map((tag) => (
              <span key={tag.id} title={tag.name}>
                <TagIcon color={tag.color} size={12} />
              </span>
            ))}
            {from}
            {shortPreview(c.preview)}
          </small>
          {c.unread > 0 && (
            <i className="ph-n" aria-label={t("chatbots.phone.unread", { count: c.unread })}>
              {c.unread}
            </i>
          )}
          <span className="visually-hidden">{c.account_label}</span>
        </span>
      </button>
    </li>
  );
}

type Chip = "all" | "you" | "ai" | "unread" | "pinned";

export function InboxChips({
  filter,
  onChange,
  counts,
  tags,
  accounts,
  waiting,
  onManage,
}: {
  filter: InboxFilter;
  onChange: (next: InboxFilter) => void;
  counts: Record<Who, number> | undefined;
  tags: Tag[];
  accounts: Account[];
  /** How many chats of each account need the owner. */
  waiting: Record<string, number>;
  onManage: () => void;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const who = filter.who ?? "";
  const status = filter.status ?? "";
  const picked = (filter.tags ?? []).filter((id) => tags.some((x) => x.id === id));
  const account = filter.accounts?.[0] ?? "";
  const value: Chip[] = [];
  if (who === "you" || who === "ai") value.push(who);
  if (status === "unread" || status === "pinned") value.push(status);
  if (!who && !status) value.push("all");
  const hidden = status === "waiting" || status === "hidden" || picked.length > 0 || account !== "";

  const pick = (chip: Chip) => {
    if (chip === "all") onChange({ ...filter, who: "", status: "" });
    else if (chip === "you" || chip === "ai") onChange({ ...filter, who: chip, status: "" });
    else onChange({ ...filter, who: "", status: chip });
  };
  const row = (label: string, checked: boolean, next: InboxFilter, extra: Partial<SheetItem> = {}): SheetEntry => ({
    label,
    checked,
    stay: true,
    onSelect: () => onChange({ ...filter, ...next }),
    ...extra,
  });
  const items: SheetEntry[] = [
    { heading: t("chatbots.phone.state") },
    ...(["", "waiting", "hidden"] as const).map((s) => row(t(`chatbots.inbox.status.${s}`), status === s, { status: s, who: "" })),
  ];
  if (accounts.length > 1) {
    items.push({ heading: t("chatbots.phone.account") }, row(t("chatbots.inbox.allAccounts"), account === "", { accounts: [] }));
    for (const a of accounts) {
      const n = waiting[a.id];
      items.push(row(n ? `${a.label} (${n})` : a.label, account === a.id, { accounts: [a.id] }));
    }
  }
  items.push({ heading: t("chatbots.inbox.tag.filterTitle") });
  if (tags.length === 0) items.push({ note: t("chatbots.inbox.tag.none") });
  for (const tag of tags) {
    const on = picked.includes(tag.id);
    items.push(
      row(tag.name, on, { tags: on ? picked.filter((x) => x !== tag.id) : [...picked, tag.id] }, {
        mark: <TagIcon color={tag.color} size={19} />,
      }),
    );
  }
  items.push("-", {
    icon: Settings2,
    label: t("chatbots.inbox.tag.manage"),
    onSelect: onManage,
  });

  return (
    <>
      <PhoneChips<Chip>
        label={t("chatbots.phone.filter")}
        value={value}
        onChange={pick}
        chips={[
          { id: "all", label: t("chatbots.inbox.all") },
          { id: "you", label: t("chatbots.inbox.who.you"), count: counts?.you },
          { id: "ai", label: t("chatbots.inbox.who.ai"), count: counts?.ai },
          { id: "unread", label: t("chatbots.inbox.status.unread") },
          { id: "pinned", label: t("chatbots.inbox.status.pinned") },
        ]}
        end={
          <BarButton
            icon={ListFilter}
            className={hidden ? "on" : "quiet"}
            label={hidden ? t("chatbots.phone.filterOn") : t("chatbots.phone.filter")}
            aria-haspopup="dialog"
            onClick={() => setOpen(true)}
          />
        }
      />
      {open && (
        <Sheet
          title={t("chatbots.phone.filter")}
          onClose={() => setOpen(false)}
          actions={
            hidden ? (
              <button
                type="button"
                className="link"
                onClick={() => onChange({ ...filter, status: "", who: "", tags: [], accounts: [] })}
              >
                {t("chatbots.phone.clear")}
              </button>
            ) : undefined
          }
        >
          <SheetRows items={items} onClose={() => setOpen(false)} />
        </Sheet>
      )}
    </>
  );
}

const MODE_ICON = { ai: Bot, draft: PencilLine, human: UserRound } as const;
const MODES: Mode[] = ["ai", "draft", "human"];

/** Who answers this customer: one chip in the bar, the three choices in a sheet. */
export function ModeChip({
  detail,
  busy,
  onPick,
}: {
  detail: ConversationDetail;
  busy: boolean;
  onPick: (mode: Mode) => void;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const Icon = MODE_ICON[detail.mode];
  return (
    <>
      <button
        type="button"
        className="ph-chip ib-ph-mode"
        aria-haspopup="dialog"
        aria-label={`${t("chatbots.inbox.mode.label")}: ${t(`chatbots.inbox.mode.${detail.mode}`)}`}
        disabled={busy}
        onClick={() => setOpen(true)}
      >
        <Icon aria-hidden="true" />
        {t(`chatbots.phone.mode.${detail.mode}`)}
        <ChevronDown aria-hidden="true" />
      </button>
      {open && (
        <ActionSheet
          title={t("chatbots.phone.modeTitle")}
          onClose={() => setOpen(false)}
          items={[
            ...MODES.map(
              (m): SheetEntry => ({
                id: m,
                icon: MODE_ICON[m],
                label: t(`chatbots.inbox.mode.${m}`),
                checked: detail.mode === m,
                onSelect: () => {
                  if (detail.mode !== m) onPick(m);
                },
              }),
            ),
            {
              note: (
                <>
                  {detail.bot_name ? `${detail.bot_name}: ` : ""}
                  {t(`chatbots.inbox.code.${detail.who_code}`)}.
                  {detail.mode === "ai" && ` ${t("chatbots.inbox.sendHint")}`}
                </>
              ),
            },
          ]}
        />
      )}
    </>
  );
}

/** What can be done with one message; its text is there to be selected, too. */
export function MessageSheet({
  message,
  onClose,
  onPin,
  onAsk,
}: {
  message: InboxMessage;
  onClose: () => void;
  onPin: () => void;
  onAsk?: () => void;
}) {
  const { t } = useTranslation();
  const items: SheetEntry[] = [];
  if (message.text)
    items.push({
      icon: Copy,
      label: t("chatbots.phone.copy"),
      onSelect: () => void copyText(message.text),
    });
  items.push({
    icon: message.pinned ? PinOff : Pin,
    label: message.pinned ? t("chatbots.inbox.menu.unpinMessage") : t("chatbots.inbox.menu.pinMessage"),
    onSelect: onPin,
  });
  if (onAsk) items.push({ icon: MessageSquareReply, label: t("chatbots.inbox.askAi"), onSelect: onAsk });
  return (
    <Sheet title={t("chatbots.inbox.info.pinTitle")} quiet onClose={onClose}>
      {message.text && <p className="ib-ph-picked">{message.text}</p>}
      <SheetRows items={items} onClose={onClose} />
    </Sheet>
  );
}
