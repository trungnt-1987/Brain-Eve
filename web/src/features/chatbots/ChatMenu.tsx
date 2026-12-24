// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The "⋯" menu of a conversation (pin, hide, mark unread, block, leave, export, delete, erase),
// shown in the conversation list when the pointer is over a row, like the Zalo app (v0.1.6). It
// used to sit in the header of the open chat; the actions are the same. On a phone they are rows of
// the "⋯" of an open chat and of a conversation that is held (v0.1.29).
import { Ban, Download, EyeOff, Eye, LogOut, MailOpen, Pin, PinOff, Trash2, type LucideIcon, UserX } from "lucide-react";
import { confirm } from "../../ui/confirm";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  blockChat,
  type Conversation,
  deleteConversation,
  eraseCustomer,
  exportConversation,
  leaveGroup,
  markRead,
  setFlags,
} from "./api";
import type { SheetEntry } from "../../ui/Sheet";
import { MoreMenu } from "./TagMenus";

export function download(name: string, data: unknown) {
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

interface ChatAction {
  id: string;
  label: string;
  icon: LucideIcon;
  run: () => void;
  /** Red in the drop-down menu. */
  danger?: boolean;
  /** Kept apart at the end of the phone's rows: it closes the chat off or removes something. */
  last?: boolean;
}

interface Hooks {
  /** The chat changed (pinned, hidden, blocked ...): reload the list and the open chat. */
  onChanged: () => void;
  /** The chat is no longer to be shown open (deleted, left, marked unread). */
  onGone: (id: number) => void;
  onError: (message: string) => void;
}

/** What can be done with one conversation, in the order of the drop-down menu. */
export function useChatActions({ onChanged, onGone, onError }: Hooks) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);

  async function act(id: number, run: () => Promise<unknown>, gone = false) {
    setBusy(true);
    onError("");
    try {
      await run();
      onChanged();
      if (gone) onGone(id);
    } catch (err) {
      onError(
        t("chatbots.failed", {
          message: err instanceof Error ? err.message : String(err),
        }),
      );
    } finally {
      setBusy(false);
    }
  }

  function list(chat: Conversation): ChatAction[] {
    const id = chat.id;
    const zaloGroup = chat.channel === "zalo_personal" && chat.chat_type === "group";
    const asked = (body: string, confirmLabel: string, run: () => Promise<unknown>, gone: boolean) => () => {
      void confirm({ body, confirmLabel, tone: "danger" }).then((ok) => {
        if (ok) void act(id, run, gone);
      });
    };
    const out: ChatAction[] = [
      {
        id: "pin",
        label: chat.pinned ? t("chatbots.inbox.menu.unpin") : t("chatbots.inbox.menu.pin"),
        icon: chat.pinned ? PinOff : Pin,
        run: () => void act(id, () => setFlags(id, { pinned: !chat.pinned })),
      },
      {
        id: "hide",
        label: chat.hidden ? t("chatbots.inbox.menu.unhide") : t("chatbots.inbox.menu.hide"),
        icon: chat.hidden ? Eye : EyeOff,
        run: () => void act(id, () => setFlags(id, { hidden: !chat.hidden })),
      },
      {
        id: "unread",
        label: t("chatbots.inbox.menu.unread"),
        icon: MailOpen,
        run: () => void act(id, () => markRead(id, false), true),
      },
      {
        id: "block",
        label: chat.blocked ? t("chatbots.inbox.menu.unblock") : t("chatbots.inbox.menu.block"),
        icon: Ban,
        last: true,
        run: chat.blocked
          ? () => void act(id, () => blockChat(id, false))
          : asked(t("chatbots.inbox.menu.blockConfirm"), t("chatbots.inbox.menu.block"), () => blockChat(id, true), false),
      },
    ];
    if (zaloGroup)
      out.push({
        id: "leave",
        label: t("chatbots.inbox.menu.leave"),
        icon: LogOut,
        last: true,
        run: asked(t("chatbots.inbox.menu.leaveConfirm"), t("chatbots.inbox.menu.leave"), () => leaveGroup(id), true),
      });
    out.push(
      {
        id: "export",
        label: t("chatbots.inbox.menu.export"),
        icon: Download,
        run: () => void act(id, async () => download(`hoi-thoai-${id}.json`, await exportConversation(id))),
      },
      {
        id: "delete",
        label: t("chatbots.inbox.menu.delete"),
        icon: Trash2,
        danger: true,
        last: true,
        run: asked(t("chatbots.inbox.menu.deleteConfirm"), t("chatbots.inbox.menu.delete"), () => deleteConversation(id), true),
      },
    );
    if (chat.chat_type === "private")
      out.push({
        id: "erase",
        label: t("chatbots.inbox.menu.erase"),
        icon: UserX,
        danger: true,
        last: true,
        run: asked(t("chatbots.inbox.menu.eraseConfirm"), t("chatbots.inbox.menu.erase"), () => eraseCustomer(id), true),
      });
    return out;
  }
  return { busy, list };
}

/** The same actions as rows of a phone sheet: the ones that block or remove last, in red. */
export function chatEntries(actions: ChatAction[], busy: boolean): SheetEntry[] {
  const row = (a: ChatAction): SheetEntry => ({
    id: a.id,
    icon: a.icon,
    label: a.label,
    danger: a.last,
    disabled: busy,
    onSelect: a.run,
  });
  return [...actions.filter((a) => !a.last).map(row), "-", ...actions.filter((a) => a.last).map(row)];
}

export function ChatMenu({ chat, ...hooks }: { chat: Conversation } & Hooks) {
  const { busy, list } = useChatActions(hooks);
  return (
    <MoreMenu side="right">
      {list(chat).map((a) => (
        <button
          key={a.id}
          type="button"
          role="menuitem"
          className={`ib-pop-item${a.danger ? " danger" : ""}`}
          disabled={busy}
          onClick={a.run}
        >
          {a.label}
        </button>
      ))}
    </MoreMenu>
  );
}
