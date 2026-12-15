// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The "⋯" menu of a conversation (pin, hide, mark unread, block, leave, export, delete, erase),
// shown in the conversation list when the pointer is over a row, like the Zalo app (v0.1.6). It
// used to sit in the header of the open chat; the actions are the same.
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

export function ChatMenu({
  chat,
  onChanged,
  onGone,
  onError,
}: {
  chat: Conversation;
  /** The chat changed (pinned, hidden, blocked ...): reload the list and the open chat. */
  onChanged: () => void;
  /** The chat is no longer to be shown open (deleted, left, marked unread). */
  onGone: (id: number) => void;
  onError: (message: string) => void;
}) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const id = chat.id;
  const zaloGroup = chat.channel === "zalo_personal" && chat.chat_type === "group";

  async function act(run: () => Promise<unknown>, gone = false) {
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

  const item = (
    label: string,
    onClick: () => void,
    extra = "",
  ) => (
    <button
      type="button"
      role="menuitem"
      className={`ib-pop-item${extra ? ` ${extra}` : ""}`}
      disabled={busy}
      onClick={onClick}
    >
      {label}
    </button>
  );

  return (
    <MoreMenu side="right">
      {item(
        chat.pinned ? t("chatbots.inbox.menu.unpin") : t("chatbots.inbox.menu.pin"),
        () => void act(() => setFlags(id, { pinned: !chat.pinned })),
      )}
      {item(
        chat.hidden ? t("chatbots.inbox.menu.unhide") : t("chatbots.inbox.menu.hide"),
        () => void act(() => setFlags(id, { hidden: !chat.hidden })),
      )}
      {item(
        t("chatbots.inbox.menu.unread"),
        () => void act(() => markRead(id, false), true),
      )}
      {item(
        chat.blocked ? t("chatbots.inbox.menu.unblock") : t("chatbots.inbox.menu.block"),
        () => {
          if (chat.blocked) {
            void act(() => blockChat(id, false));
            return;
          }
          void confirm({
            body: t("chatbots.inbox.menu.blockConfirm"),
            confirmLabel: t("chatbots.inbox.menu.block"),
            tone: "danger",
          }).then((ok) => {
            if (ok) void act(() => blockChat(id, true));
          });
        },
      )}
      {zaloGroup &&
        item(t("chatbots.inbox.menu.leave"), () => {
          void confirm({
            body: t("chatbots.inbox.menu.leaveConfirm"),
            confirmLabel: t("chatbots.inbox.menu.leave"),
            tone: "danger",
          }).then((ok) => {
            if (ok) void act(() => leaveGroup(id), true);
          });
        })}
      {item(
        t("chatbots.inbox.menu.export"),
        () =>
          void act(async () =>
            download(`hoi-thoai-${id}.json`, await exportConversation(id)),
          ),
      )}
      {item(
        t("chatbots.inbox.menu.delete"),
        () => {
          void confirm({
            body: t("chatbots.inbox.menu.deleteConfirm"),
            confirmLabel: t("chatbots.inbox.menu.delete"),
            tone: "danger",
          }).then((ok) => {
            if (ok) void act(() => deleteConversation(id), true);
          });
        },
        "danger",
      )}
      {chat.chat_type === "private" &&
        item(
          t("chatbots.inbox.menu.erase"),
          () => {
            void confirm({
              body: t("chatbots.inbox.menu.eraseConfirm"),
              confirmLabel: t("chatbots.inbox.menu.erase"),
              tone: "danger",
            }).then((ok) => {
              if (ok) void act(() => eraseCustomer(id), true);
            });
          },
          "danger",
        )}
    </MoreMenu>
  );
}
