// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Errors of the Chatbot page in the owner's language (v0.1.28). The server answers with short
// English sentences that may carry internal names ("ProxyError", the name of a secret); the page
// says the ones it knows in its own words and never shows such a name.
import { ApiError } from "../../api";
import i18n from "../../i18n";
import "./i18n";

/** `details.reason` of an action the Hội thoại tab could not run (InboxActionError). */
const REASONS = new Set([
  "already_answered",
  "bad_text",
  "blocked",
  "bot_off",
  "busy",
  "engine",
  "human",
  "no_account",
  "no_bot",
  "no_channel",
  "no_draft",
  "no_file_channel",
  "no_message",
  "newer_answer",
  "sending",
  "send_failed",
]);

/** Sentences the server uses for what the owner left out in "Thêm kênh". */
const FIELDS: [RegExp, string][] = [
  [/^paste the bot token/i, "chatbots.err.needBotToken"],
  [/^paste the Page access token/i, "chatbots.err.needPageToken"],
  [/^paste the App secret/i, "chatbots.err.needAppSecret"],
];

/** What Eve's Messenger part says when Meta gave no picture or did not take a message (QA4-05). */
const MESSENGER: [RegExp, string][] = [
  [/the picture edge gave no data|answered without a picture/i, "chatbots.err.meta.noPicture"],
  [/only the default silhouette/i, "chatbots.err.meta.silhouette"],
  [/is not a picture Eve can read/i, "chatbots.err.meta.unreadable"],
  [/the picture is too big/i, "chatbots.err.meta.tooBig"],
  [
    /cannot fetch the picture|the picture (moved too many times|is not available|address is not Meta's)/i,
    "chatbots.err.meta.notFetched",
  ],
  [/Meta is limiting how fast/i, "chatbots.err.meta.limited"],
  [/Meta had a temporary problem/i, "chatbots.err.meta.temporary"],
  [/24 hours ago, or the app has no permission/i, "chatbots.err.meta.lateOrPermission"],
  [/wrote more than 24 hours ago/i, "chatbots.err.meta.late"],
  [/the app has no permission yet/i, "chatbots.err.meta.permission"],
  [/this account has no token or app secret/i, "chatbots.err.meta.noSecrets"],
  [/the token now belongs to another Page/i, "chatbots.err.meta.otherPage"],
];

/** The ``error`` of a message that waits its turn at the channel: nothing went wrong. */
export const SENDING = "sending";

/** Nobody can say whether a message went out: the connection broke before the answer came. */
export function outcomeUnknown(text: string): boolean {
  return /it is not known whether the message went out/i.test(text);
}

/** A sentence of the server, said in the owner's language when the page knows it; the same
 *  text otherwise. Also used for what the server stored (the error of an account, of a send). */
export function plainMessage(text: string): string {
  const t = i18n.t.bind(i18n);
  if (outcomeUnknown(text)) return t("chatbots.err.unknownEnd");
  // "Telegram: cannot reach the platform (ProxyError)": the platform is named before the colon.
  const platform = /^([^:()]{2,30}):\s/.exec(text)?.[1]?.trim() ?? "";
  if (/cannot reach|did not answer/i.test(text))
    return platform
      ? t("chatbots.err.unreachableNamed", { platform })
      : t("chatbots.err.unreachable");
  if (/ is not set; set it on the Channels screen/.test(text))
    return t("chatbots.err.channelNotSet");
  if (/token was not accepted|not a Page access token/i.test(text))
    return t("chatbots.err.tokenRefused");
  if (/^the message was not sent$/i.test(text))
    return t("chatbots.err.reason.send_failed");
  if (/^no failed message of the bot here$/i.test(text)) return t("chatbots.err.wentOut");
  for (const [pattern, key] of FIELDS) if (pattern.test(text)) return t(key);
  if (platform === "Messenger") {
    for (const [pattern, key] of MESSENGER) if (pattern.test(text)) return t(key);
    // "Messenger: messages was refused (HTTP 400, Meta code 100: ...)": Meta's own words stay.
    const refused = /^Messenger: \S+ was refused \((.+)\)$/.exec(text)?.[1];
    if (refused) return t("chatbots.err.meta.refused", { detail: refused });
  }
  return text;
}

/** Why a Page's customers have no picture. What Eve does not know by name is Meta's own answer
 *  (kept as it is) or a word for a developer ("timeout"), said as "no answer". */
export function pictureReason(note: string): string {
  return /^\w*timeout\w*$/i.test(note.trim())
    ? i18n.t("chatbots.err.meta.noAnswer")
    : plainMessage(note);
}

/** What went wrong, for the owner. */
export function plainError(err: unknown): string {
  if (!(err instanceof ApiError))
    return err instanceof Error ? err.message : String(err);
  const said = plainMessage(err.message);
  if (said !== err.message) return said;
  const reason = String(err.details.reason ?? "");
  // The Model's own words stay (they say what the Model refused); the rest is ours.
  if (err.code === "inbox_action" && REASONS.has(reason) && reason !== "engine")
    return i18n.t(`chatbots.err.reason.${reason}`);
  return err.message;
}

/** The name of a channel in the owner's language (the server sends the Vietnamese one). */
export function channelName(id: string, fallback: string): string {
  return i18n.t(`chatbots.channelName.${id}`, { defaultValue: fallback });
}
