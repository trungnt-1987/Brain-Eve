// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The "Bộ phán xử" panel of one bot (v0.0.3 Đợt 3, 3C, like ma_nguon-mau): what the judge
// decided in groups, Right/Wrong, who may teach the bot (chủ bot), lessons, learned cases, the
// role profile, recent changes with undo, and Forget all. Message text here is customers' text:
// shown as plain text only.
import { confirm } from "../../ui/confirm";
import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { formatDateTime } from "../../ui/datetime";
import { useKept, useKeptNote } from "../../ui/useKept";
import {
  type Bot,
  type JudgeDecision,
  type JudgePanel as Panel,
  judgeDeleteCase,
  judgeForget,
  judgeLabel,
  judgePanel,
  judgeRevert,
  judgeSaveProfile,
  judgeTrainer,
} from "./api";
import { plainError } from "./errors";

// Said in the owner's language, without the server's internal names (errors.ts).
const errorText = plainError;

interface Props {
  bot: Bot;
  onClose: () => void;
  onChanged: () => void;
}

export function JudgePanel({ bot, onClose, onChanged }: Props) {
  const { t } = useTranslation();
  const [data, setData] = useState<Panel | null>(null);
  const [onlySilent, setOnlySilent] = useState(false);
  const [editing, setEditing] = useKept(`judge.${bot.id}.editing`, false);
  const [profile, setProfile] = useKept(`judge.${bot.id}.profile`, "");
  // What is being written is not replaced by a fresh reading.
  const writing = useRef(editing);
  useEffect(() => {
    writing.current = editing;
  }, [editing]);
  const [error, setError] = useKeptNote(`judge.${bot.id}.editing.error`, "");

  const load = useCallback(() => {
    judgePanel(bot.id, onlySilent)
      .then((d) => {
        setData(d);
        if (!writing.current) setProfile(d.profile.text);
      })
      .catch((err: unknown) =>
        setError(t("chatbots.failed", { message: errorText(err) })),
      );
  }, [bot.id, onlySilent, setProfile, t, setError]);

  useEffect(load, [load]);

  async function act(run: () => Promise<unknown>, changedBot = false) {
    setError("");
    try {
      await run();
      load();
      if (changedBot) onChanged();
    } catch (err) {
      setError(t("chatbots.failed", { message: errorText(err) }));
    }
  }

  function codeText(d: JudgeDecision): string {
    if (!d.code) return d.reason;
    const key = `chatbots.judge.code.${d.code}`;
    const text = t(key);
    return text === key ? d.code : text;
  }

  const trainerIds = new Set(data?.trainers.map((x) => x.id) ?? []);

  return (
    <section
      className="jp"
      aria-label={t("chatbots.judge.title", { name: bot.name })}
    >
      <div className="jp-head">
        <h3>{t("chatbots.judge.title", { name: bot.name })}</h3>
        <button
          type="button"
          className="secondary danger"
          onClick={() => {
            void confirm({
              body: t("chatbots.judge.forgetConfirm"),
              confirmLabel: t("chatbots.judge.forget"),
              tone: "danger",
            }).then((ok) => {
              if (ok) void act(() => judgeForget(bot.id));
            });
          }}
        >
          {t("chatbots.judge.forget")}
        </button>
        <button type="button" className="secondary" onClick={onClose}>
          {t("chatbots.judge.close")}
        </button>
      </div>
      {data && !data.active && (
        <p className="cb-notice">{t("chatbots.judge.idle")}</p>
      )}
      {data && (
        <>
          <p className="cb-muted">{t("chatbots.judge.stats", data.stats)}</p>
          <p className="cb-muted">
            {data.last_review
              ? t("chatbots.judge.lastReview", {
                  when: formatDateTime(data.last_review),
                })
              : t("chatbots.judge.noReview")}
          </p>

          <h4>{t("chatbots.judge.trainers")}</h4>
          {data.trainers.length === 0 && (
            <p className="cb-muted">{t("chatbots.judge.noTrainers")}</p>
          )}
          <ul className="jp-chips">
            {data.trainers.map((tr) => (
              <li key={tr.id} className="cb-chip">
                {tr.name || t("chatbots.judge.unknownPerson")}
                <button
                  type="button"
                  className="link"
                  onClick={() =>
                    void act(() => judgeTrainer(bot.id, tr.id, false), true)
                  }
                >
                  {t("chatbots.judge.removeTrainer")}
                </button>
              </li>
            ))}
          </ul>

          <p className="cb-muted">{t("chatbots.judge.hint")}</p>
          <label className="cb-check">
            <input
              type="checkbox"
              checked={onlySilent}
              onChange={(e) => setOnlySilent(e.target.checked)}
            />
            {t("chatbots.judge.onlySilent")}
          </label>
          {data.decisions.length === 0 && (
            <p className="cb-muted">{t("chatbots.judge.empty")}</p>
          )}
          <ul className="jp-list">
            {data.decisions.map((d) => (
              <li key={d.id} className="jp-row">
                <div className="jp-meta">
                  <span
                    className={`cb-chip ${d.verdict === "reply" ? "on" : ""}`}
                  >
                    {d.verdict === "reply"
                      ? t("chatbots.judge.spoke")
                      : t("chatbots.judge.silent")}
                  </span>
                  <strong>{d.sender || d.sender_id}</strong>
                  {d.sender_id &&
                    (trainerIds.has(d.sender_id) ? (
                      <span className="cb-chip">
                        {t("chatbots.judge.trainerBadge")}
                      </span>
                    ) : (
                      <button
                        type="button"
                        className="link"
                        onClick={() =>
                          void act(
                            () => judgeTrainer(bot.id, d.sender_id, true),
                            true,
                          )
                        }
                      >
                        {t("chatbots.judge.makeTrainer")}
                      </button>
                    ))}
                  <span className="cb-muted">{formatDateTime(d.at)}</span>
                </div>
                <p className="cb-quote">{d.text}</p>
                <p className="cb-muted">
                  {codeText(d)}
                  {d.score != null &&
                    d.threshold != null &&
                    ` · ${t("chatbots.judge.score", {
                      score: d.score.toFixed(2),
                      threshold: d.threshold.toFixed(2),
                    })}`}
                  {d.label && (
                    <span className="cb-chip jp-label">
                      {t(`chatbots.judge.label.${d.label}`)}
                    </span>
                  )}
                </p>
                {d.candidate && (
                  <div className="cb-actions">
                    <button
                      type="button"
                      className="secondary"
                      title={
                        d.verdict === "reply"
                          ? t("chatbots.judge.rightReply")
                          : t("chatbots.judge.rightSilent")
                      }
                      onClick={() =>
                        void act(() => judgeLabel(bot.id, d.id, "up"))
                      }
                    >
                      {t("chatbots.judge.right")}
                    </button>
                    <button
                      type="button"
                      className="secondary"
                      title={
                        d.verdict === "reply"
                          ? t("chatbots.judge.wrongReply")
                          : t("chatbots.judge.wrongSilent")
                      }
                      onClick={() =>
                        void act(() => judgeLabel(bot.id, d.id, "down"))
                      }
                    >
                      {t("chatbots.judge.wrong")}
                    </button>
                  </div>
                )}
              </li>
            ))}
          </ul>

          <h4>{t("chatbots.judge.lessons")}</h4>
          {data.lessons.length === 0 && (
            <p className="cb-muted">{t("chatbots.judge.noLessons")}</p>
          )}
          <ul className="cb-list">
            {data.lessons.map((l) => (
              <li key={l.id}>{l.text}</li>
            ))}
          </ul>

          <h4>{t("chatbots.judge.cases")}</h4>
          {data.cases.length === 0 && (
            <p className="cb-muted">{t("chatbots.judge.noCases")}</p>
          )}
          <ul className="cb-list">
            {data.cases.map((c) => (
              <li key={c.id}>
                <span
                  className={`cb-chip ${c.verdict === "reply" ? "on" : ""}`}
                >
                  {c.verdict === "reply"
                    ? t("chatbots.judge.spoke")
                    : t("chatbots.judge.silent")}
                </span>
                <span className="cb-chip">
                  {t(`chatbots.judge.source.${c.source}`, {
                    defaultValue: c.source,
                  })}
                </span>
                <span className="cb-quote">{c.text}</span>
                <button
                  type="button"
                  className="link"
                  onClick={() => void act(() => judgeDeleteCase(bot.id, c.id))}
                >
                  {t("chatbots.judge.deleteCase")}
                </button>
              </li>
            ))}
          </ul>

          <h4>
            {data.profile.by_owner
              ? t("chatbots.judge.profileByOwner")
              : t("chatbots.judge.profile")}
          </h4>
          {editing ? (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void act(async () => {
                  await judgeSaveProfile(bot.id, profile.trim());
                  writing.current = false;
                  setEditing(false);
                });
              }}
            >
              <textarea
                value={profile}
                rows={8}
                maxLength={3000}
                aria-label={t("chatbots.judge.editProfile")}
                onChange={(e) => setProfile(e.target.value)}
              />
              <button
                type="submit"
                className="primary"
                disabled={profile.trim().length < 20}
              >
                {t("chatbots.judge.saveProfile")}
              </button>
            </form>
          ) : (
            <>
              <pre className="jp-profile">{data.profile.text}</pre>
              <button
                type="button"
                className="secondary"
                onClick={() => setEditing(true)}
              >
                {t("chatbots.judge.editProfile")}
              </button>
            </>
          )}

          {data.changes.length > 0 && (
            <>
              <h4>{t("chatbots.judge.changes")}</h4>
              <ul className="cb-list">
                {data.changes.map((c) => (
                  <li key={c.id}>
                    <span className="cb-muted">{formatDateTime(c.at)}</span>{" "}
                    {c.actor} · {c.op} · {c.status}
                    {(c.status === "applied" || c.status === "kept") &&
                      c.op !== "code_feedback" && (
                        <button
                          type="button"
                          className="link"
                          onClick={() =>
                            void act(() => judgeRevert(bot.id, c.id))
                          }
                        >
                          {t("chatbots.judge.undo")}
                        </button>
                      )}
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
      {error && <p className="cb-error">{error}</p>}
    </section>
  );
}
