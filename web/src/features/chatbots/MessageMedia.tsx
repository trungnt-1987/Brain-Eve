// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// A picture, video, voice message or file inside a conversation bubble (v0.1.25, v0.1.32): the
// picture shows in the bubble (a click opens it large), a video and a voice message play there, a
// file is a card with its name and a download link. What customers send is kept 24 hours; after
// that the bubble says so. All come from Eve itself (/api/chatbot-inbox/<chat>/media/<message>),
// never straight from the channel.
import { FileText } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { brainPath } from "../../api";
import type { InboxMedia } from "./api";

export function MessageMedia({ media }: { media: InboxMedia }) {
  const { t } = useTranslation();
  const [failed, setFailed] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const src = brainPath(media.src);
  if (media.kind === "file") {
    return (
      <span className="ib-file">
        <FileText aria-hidden="true" />
        <bdi className="ib-file-name">{media.name || t("chatbots.inbox.file")}</bdi>
        <a
          href={brainPath(`${media.src}?download=1`)}
          download
          aria-label={t("chatbots.inbox.downloadFile", { name: media.name || t("chatbots.inbox.file") })}
        >
          {t("chatbots.inbox.download")}
        </a>
      </span>
    );
  }
  const what = media.kind;
  const caption = media.caption && <span className="ib-text">{media.caption}</span>;
  if (media.state === "expired" || media.state === "failed" || (failed && what !== "image")) {
    const why = media.state === "expired" ? "expired" : "failed";
    return (
      <>
        <span className="cb-muted ib-photo-failed">{t(`chatbots.inbox.media.${why}.${what}`)}</span>
        {caption}
      </>
    );
  }
  if (what === "video") {
    // Loaded only when played: a busy group may hold many videos.
    return (
      <>
        <video
          className="ib-video"
          src={src}
          controls
          playsInline
          preload="none"
          aria-label={media.caption || t("chatbots.inbox.media.video")}
          onError={() => setFailed(true)}
        />
        {caption}
      </>
    );
  }
  if (what === "audio") {
    return (
      <>
        <audio
          className="ib-audio"
          src={src}
          controls
          preload="none"
          aria-label={t("chatbots.inbox.media.audio")}
          onError={() => setFailed(true)}
        />
        {caption}
      </>
    );
  }
  return (
    <>
      {failed ? (
        <span className="cb-muted ib-photo-failed">{t("chatbots.inbox.photoFailed")}</span>
      ) : (
        <a
          className="ib-photo"
          href={src}
          target="_blank"
          rel="noopener noreferrer"
          title={t("chatbots.inbox.openPhoto")}
        >
          <img
            src={src}
            alt={media.caption || t("chatbots.inbox.photo")}
            className={loaded ? undefined : "ib-photo-wait"}
            onLoad={() => setLoaded(true)}
            loading="lazy"
            onError={() => setFailed(true)}
          />
        </a>
      )}
      {caption}
    </>
  );
}
