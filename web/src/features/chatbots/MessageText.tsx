// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The words of a message in a conversation bubble (v0.1.34, QA4-09). A file or a place Eve does not
// keep is told in words, with the file's name or a link to the map (the server writes them into
// ``text``); any other message without words says what it is, never the raw "[kind]".
import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";

import type { InboxMessage } from "./api";

const NAMES: Record<string, string> = {
  image: "photo",
  photo: "photo",
  gif: "photo",
  video: "video",
  voice: "voice",
  audio: "voice",
  sticker: "sticker",
  link: "link",
  card: "card",
  contact: "card",
  file: "file",
  location: "location",
};
/** The one address the server writes for a place. */
const MAP = /^https:\/\/www\.google\.com\/maps\?q=-?\d+(\.\d+)?,-?\d+(\.\d+)?$/;

type Said = Pick<InboxMessage, "kind" | "text" | "direction">;

/** What kind of message this is, in words. */
function kindName(m: Said, t: TFunction): string {
  const name = NAMES[m.kind] ?? "other";
  const customer = m.direction === "in" && (name === "file" || name === "location");
  return t(`chatbots.inbox.kind.${customer ? `${name}In` : name}`);
}

/** The words of a message; "" when it has none ("[sticker]" is only its kind). */
function wordsOf(m: Said): string {
  const text = m.text.trim();
  return text === `[${m.kind}]` ? "" : m.text;
}

/** One line for a message: its words, else what it is (menus, labels for a screen reader). */
export function messageLine(m: Said, t: TFunction): string {
  const words = wordsOf(m);
  return !words || MAP.test(words) ? kindName(m, t) : words;
}

export function MessageText({ message: m, channel }: { message: InboxMessage; channel: string }) {
  const { t } = useTranslation();
  const words = wordsOf(m);
  if (m.kind !== "file" && m.kind !== "location")
    return <span className="ib-text">{words || kindName(m, t)}</span>;
  return (
    <>
      <span className="ib-text">{kindName(m, t)}</span>
      {MAP.test(words) ? (
        <a className="ib-text" href={words} target="_blank" rel="noopener noreferrer">
          {t("chatbots.inbox.openMap")}
        </a>
      ) : (
        words && <bdi className="ib-text">{words}</bdi>
      )}
      {m.kind === "file" && m.direction === "in" && channel === "messenger" && (
        <span className="cb-muted">{t("chatbots.inbox.seeOnPage")}</span>
      )}
    </>
  );
}
