// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Thống kê tab of the Chatbot page (v0.0.3 Đợt 3, 3B): messages from customers, answers by
// the A.I. and by the owner, the average wait, for today / 7 / 30 days, next to the period
// before. Numbers come from the server; nothing is counted here.
import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { ChannelLogo } from "../channels/ChannelLogo";

import { type Account, getInsights, type Insights } from "./api";

const DAYS = [1, 7, 30] as const;

// Change against the period before: an arrow and the difference; the value before is the tooltip
// (and the screen-reader text). For a wait, a lower number is the better one.
function Delta({
  now,
  before,
  text,
  lowerIsBetter,
}: {
  now: number | null;
  before: number | null;
  text: string;
  lowerIsBetter?: boolean;
}) {
  const { t } = useTranslation();
  const label = t("chatbots.stats.before", { value: text });
  if (now === null || before === null || now === before)
    return (
      <span className="st-delta" title={label}>
        {label}
      </span>
    );
  const up = now > before;
  const good = lowerIsBetter ? !up : up;
  const diff = Math.abs(now - before);
  return (
    <span className={`st-delta ${good ? "good" : "bad"}`} title={label} aria-label={label}>
      {up ? "▲" : "▼"} {diff % 1 ? diff.toFixed(1) : diff}
    </span>
  );
}

function Card({
  label,
  value,
  now,
  before,
  beforeText,
  lowerIsBetter,
  tone,
}: {
  label: string;
  value: string;
  now?: number | null;
  before?: number | null;
  beforeText?: string;
  lowerIsBetter?: boolean;
  tone?: "warn";
}) {
  return (
    <div className={`st-card ${tone ?? ""}`.trim()}>
      <span className="st-label">{label}</span>
      <div className="st-line">
        <strong className="st-value">{value}</strong>
        {beforeText !== undefined && (
          <Delta
            now={now ?? null}
            before={before ?? null}
            text={beforeText}
            lowerIsBetter={lowerIsBetter}
          />
        )}
      </div>
    </div>
  );
}

// A bar that splits a row's answers between the A.I. and the owner.
function Share({ ai, owner }: { ai: number; owner: number }) {
  const total = ai + owner;
  const pct = total ? Math.round((ai / total) * 100) : 0;
  return (
    <div
      className="st-share"
      role="img"
      aria-label={`A.I. ${pct}%`}
      title={`A.I. ${pct}%`}
    >
      {total > 0 && (
        <>
          <span className="st-share-ai" style={{ width: `${pct}%` }} />
          <span className="st-share-owner" style={{ width: `${100 - pct}%` }} />
        </>
      )}
    </div>
  );
}

export function StatsTab({ accounts }: { accounts: Account[] }) {
  const { t } = useTranslation();
  const [days, setDays] = useState<number>(7);
  const [account, setAccount] = useState("");
  const [data, setData] = useState<Insights | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(
    () =>
      getInsights(days, account)
        .then((d) => {
          setData(d);
          setError("");
        })
        .catch(() => setError(t("chatbots.loadFailed"))),
    [days, account, t],
  );

  useEffect(() => {
    void load();
  }, [load]);

  function wait(s: number | null): string {
    if (s === null) return "-";
    if (s < 60) return t("chatbots.stats.seconds", { n: Math.round(s) });
    if (s < 3600) return t("chatbots.stats.minutes", { n: Math.round(s / 60) });
    return t("chatbots.stats.hours", { n: Math.round(s / 360) / 10 });
  }

  const now = data?.now;
  const before = data?.before;
  const channelName = (id: string) =>
    accounts.find((a) => a.channel === id)?.channel_name ?? id;
  const botName = (id: string) =>
    (id && data?.bot_names[id]) || t("chatbots.stats.noBot");
  const empty = !now || (now.customer === 0 && now.ai === 0 && now.owner === 0);

  return (
    <div className="cb-tab">
      <div className="st-bar">
        <div className="st-seg" role="group" aria-label={t("chatbots.stats.period")}>
          {DAYS.map((d) => (
            <button
              key={d}
              type="button"
              className={days === d ? "on" : ""}
              aria-pressed={days === d}
              onClick={() => setDays(d)}
            >
              {t(`chatbots.stats.days.${d}`)}
            </button>
          ))}
        </div>
        <select
          value={account}
          aria-label={t("chatbots.stats.account")}
          onChange={(e) => setAccount(e.target.value)}
        >
          <option value="">{t("chatbots.stats.allAccounts")}</option>
          {accounts.map((a) => (
            <option key={a.id} value={a.id}>
              {a.label} ({a.channel_name})
            </option>
          ))}
        </select>
      </div>
      {error && <p className="cb-error">{error}</p>}
      {now && before && (
        <>
          <div className="st-cards">
            <Card
              tone={data.needs_you > 0 ? "warn" : undefined}
              label={t("chatbots.stats.needsYou")}
              value={String(data.needs_you)}
            />
            <Card
              label={t("chatbots.stats.customer")}
              value={String(now.customer)}
              now={now.customer}
              before={before.customer}
              beforeText={String(before.customer)}
            />
            <Card
              label={t("chatbots.stats.ai")}
              value={String(now.ai)}
              now={now.ai}
              before={before.ai}
              beforeText={String(before.ai)}
            />
            <Card
              label={t("chatbots.stats.owner")}
              value={String(now.owner)}
              now={now.owner}
              before={before.owner}
              beforeText={String(before.owner)}
            />
            <Card
              label={t("chatbots.stats.wait")}
              value={wait(now.wait_avg_s)}
              now={now.wait_avg_s}
              before={before.wait_avg_s}
              beforeText={wait(before.wait_avg_s)}
              lowerIsBetter
            />
            <Card
              label={t("chatbots.stats.chats")}
              value={String(now.chats)}
              now={now.chats}
              before={before.chats}
              beforeText={String(before.chats)}
            />
          </div>
          {now.truncated && (
            <p className="cb-muted">{t("chatbots.stats.truncated")}</p>
          )}
          {empty ? (
            <p className="cb-muted">{t("chatbots.stats.none")}</p>
          ) : (
            <div className="st-tables">
              <section className="st-panel">
                <h3>{t("chatbots.stats.byBot")}</h3>
                <table className="st-table" aria-label={t("chatbots.stats.byBot")}>
                  <thead>
                    <tr>
                      <th scope="col">{t("chatbots.stats.bot")}</th>
                      <th scope="col">
                        <i className="st-dot ai" aria-hidden="true" />
                        {t("chatbots.stats.ai")}
                      </th>
                      <th scope="col">
                        <i className="st-dot owner" aria-hidden="true" />
                        {t("chatbots.stats.owner")}
                      </th>
                      <th scope="col" className="st-col-bar" />
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(now.by_bot).map(([id, v]) => (
                      <tr key={id || "none"}>
                        <th scope="row">{botName(id)}</th>
                        <td>{v.ai}</td>
                        <td>{v.owner}</td>
                        <td className="st-col-bar">
                          <Share ai={v.ai} owner={v.owner} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
              <section className="st-panel">
                <h3>{t("chatbots.stats.byChannel")}</h3>
                <table className="st-table" aria-label={t("chatbots.stats.byChannel")}>
                  <thead>
                    <tr>
                      <th scope="col">{t("chatbots.stats.channel")}</th>
                      <th scope="col">{t("chatbots.stats.customer")}</th>
                      <th scope="col">
                        <i className="st-dot ai" aria-hidden="true" />
                        {t("chatbots.stats.ai")}
                      </th>
                      <th scope="col">
                        <i className="st-dot owner" aria-hidden="true" />
                        {t("chatbots.stats.owner")}
                      </th>
                      <th scope="col" className="st-col-bar" />
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(now.by_channel).map(([id, v]) => (
                      <tr key={id || "none"}>
                        <th scope="row">
                          <ChannelLogo id={id} className="st-logo" />
                          {channelName(id)}
                        </th>
                        <td>{v.customer}</td>
                        <td>{v.ai}</td>
                        <td>{v.owner}</td>
                        <td className="st-col-bar">
                          <Share ai={v.ai} owner={v.owner} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            </div>
          )}
        </>
      )}
    </div>
  );
}
