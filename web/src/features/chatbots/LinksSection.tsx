// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Tài liệu gửi cho khách" (v0.1.35): the Google Docs this bot may send to customers as a link.
// Only the owner fills it here; the bot names a document by its number and Eve writes the link.
import { Plus, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { confirm } from "../../ui/confirm";
import {
  addLink,
  type Bot,
  type BotLink,
  listLinks,
  type MadeDoc,
  removeLink,
  updateLink,
} from "./api";
import { plainError } from "./errors";

const LEVELS_THAT_SEND = ["auto", "full"];
/** Only an address of Google Docs or Drive is drawn as a link. */
const GOOGLE_ADDRESS = /^https:\/\/(docs|drive)\.google\.com\//;

export function LinksSection({ bot }: { bot: Bot }) {
  const { t } = useTranslation();
  const [links, setLinks] = useState<BotLink[]>([]);
  const [docs, setDocs] = useState<MadeDoc[]>([]);
  const [error, setError] = useState("");
  const [name, setName] = useState("");
  const [when, setWhen] = useState("");
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    listLinks(bot.id)
      .then((r) => {
        setLinks(r.links);
        setDocs(r.docs);
      })
      .catch((err: unknown) => setError(plainError(err)));
  }, [bot.id]);
  useEffect(load, [load]);

  async function act(run: () => Promise<unknown>) {
    setError("");
    setBusy(true);
    try {
      await run();
      load();
    } catch (err) {
      setError(plainError(err));
    } finally {
      setBusy(false);
    }
  }

  const ready = Boolean(url.trim() && name.trim());
  const submit = () =>
    void act(async () => {
      await addLink(bot.id, {
        name: name.trim(),
        when_text: when.trim(),
        url: url.trim(),
      });
      setName("");
      setWhen("");
      setUrl("");
    });
  const taken = new Set(links.map((l) => l.url));
  const offered = docs.filter((d) => !taken.has(d.url));
  const works = bot.send_links && LEVELS_THAT_SEND.includes(bot.level);

  return (
    <section className="cb-links" aria-labelledby={`links-${bot.id}`}>
      <h3 id={`links-${bot.id}`}>{t("chatbots.links.title")}</h3>
      <p className="cb-muted">{t("chatbots.links.hint")}</p>
      {!works && <p className="cb-muted">{t("chatbots.links.off")}</p>}
      {links.length === 0 && (
        <p className="cb-muted">{t("chatbots.links.none")}</p>
      )}
      <ul className="cb-list">
        {links.map((l) => (
          <li key={l.id}>
            <span>
              <strong>{l.name}</strong>
              {l.when_text && (
                <span className="cb-muted"> · {l.when_text}</span>
              )}
              <br />
              {GOOGLE_ADDRESS.test(l.url) && (
                <a href={l.url} target="_blank" rel="noopener noreferrer">
                  {t("chatbots.links.open")}
                </a>
              )}
            </span>
            <label className="cb-check">
              <input
                type="checkbox"
                checked={l.enabled}
                disabled={busy}
                onChange={(e) =>
                  void act(() =>
                    updateLink(bot.id, l.id, { enabled: e.target.checked }),
                  )
                }
              />
              {t("chatbots.links.enabled")}
            </label>
            <button
              type="button"
              className="secondary"
              disabled={busy}
              aria-label={t("chatbots.links.remove", { name: l.name })}
              onClick={() => {
                void confirm({
                  body: t("chatbots.links.removeConfirm", { name: l.name }),
                  confirmLabel: t("chatbots.links.removeShort"),
                  tone: "danger",
                }).then((ok) => {
                  if (ok) void act(() => removeLink(bot.id, l.id));
                });
              }}
            >
              <Trash2 aria-hidden="true" />
            </button>
          </li>
        ))}
      </ul>
      {/* Not a <form>: this section sits inside the form of the bot, and a second submit
          would save the bot (QA1-01). Enter in a field adds the document instead. */}
      <div
        className="cb-links-add"
        role="group"
        aria-label={t("chatbots.links.add")}
        onKeyDown={(e) => {
          if (
            e.key === "Enter" &&
            !e.nativeEvent.isComposing &&
            e.target instanceof HTMLInputElement
          ) {
            e.preventDefault();
            if (ready) submit();
          }
        }}
      >
        {offered.length > 0 && (
          <label>
            {t("chatbots.links.pick")}
            <select
              value=""
              onChange={(e) => {
                const doc = offered.find((d) => d.url === e.target.value);
                if (doc) {
                  setUrl(doc.url);
                  setName((n) => n || doc.title);
                }
              }}
            >
              <option value="">{t("chatbots.links.pickNone")}</option>
              {offered.map((d) => (
                <option key={d.url} value={d.url}>
                  {d.title}
                </option>
              ))}
            </select>
          </label>
        )}
        <label>
          {t("chatbots.links.url")}
          <input
            value={url}
            maxLength={600}
            placeholder="https://docs.google.com/document/d/…"
            onChange={(e) => setUrl(e.target.value)}
          />
        </label>
        <label>
          {t("chatbots.links.name")}
          <input
            value={name}
            maxLength={100}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        <label>
          {t("chatbots.links.when")}
          <input
            value={when}
            maxLength={300}
            placeholder={t("chatbots.links.whenExample")}
            onChange={(e) => setWhen(e.target.value)}
          />
        </label>
        <button
          type="button"
          className="primary"
          disabled={busy || !ready}
          onClick={submit}
        >
          <Plus aria-hidden="true" /> {t("chatbots.links.add")}
        </button>
      </div>
      {error && <p className="cb-error">{error}</p>}
    </section>
  );
}
