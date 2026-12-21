// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// A picture or a file inside a conversation bubble (v0.1.25): the picture shows in the bubble
// (a click opens it large), a file is a card with its name and a download link. Both come from
// Eve itself (/api/chatbot-inbox/<chat>/media/<message>), never straight from the channel.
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
      {media.caption && <span className="ib-text">{media.caption}</span>}
    </>
  );
}
