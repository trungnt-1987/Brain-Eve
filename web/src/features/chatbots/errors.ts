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
  "send_failed",
]);

/** Sentences the server uses for what the owner left out in "Thêm kênh". */
const FIELDS: [RegExp, string][] = [
  [/^paste the bot token/i, "chatbots.err.needBotToken"],
  [/^paste the Page access token/i, "chatbots.err.needPageToken"],
  [/^paste the App secret/i, "chatbots.err.needAppSecret"],
];

/** A sentence of the server, said in the owner's language when the page knows it; the same
 *  text otherwise. Also used for what the server stored (the error of an account, of a send). */
export function plainMessage(text: string): string {
  const t = i18n.t.bind(i18n);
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
  for (const [pattern, key] of FIELDS) if (pattern.test(text)) return t(key);
  return text;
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
