// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Thống kê tab of the Chatbot page (v0.0.3 Đợt 3, 3B): messages from customers, answers by
// the A.I. and by the owner, the average wait, for today / 7 / 30 days, next to the period
// before. Numbers come from the server; nothing is counted here.
import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { type Account, getInsights, type Insights } from "./api";

const DAYS = [1, 7, 30] as const;

function Card({
  label,
  value,
  before,
}: {
  label: string;
  value: string;
  before?: string;
}) {
  const { t } = useTranslation();
  return (
    <div className="st-card">
      <span className="st-label">{label}</span>
      <strong className="st-value">{value}</strong>
      {before !== undefined && (
        <span className="cb-muted">
          {t("chatbots.stats.before", { value: before })}
        </span>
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
        <div role="group" aria-label={t("chatbots.stats.period")}>
          {DAYS.map((d) => (
            <button
              key={d}
              type="button"
              className={days === d ? "primary" : "secondary"}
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
              label={t("chatbots.stats.customer")}
              value={String(now.customer)}
              before={String(before.customer)}
            />
            <Card
              label={t("chatbots.stats.ai")}
              value={String(now.ai)}
              before={String(before.ai)}
            />
            <Card
              label={t("chatbots.stats.owner")}
              value={String(now.owner)}
              before={String(before.owner)}
            />
            <Card
              label={t("chatbots.stats.wait")}
              value={wait(now.wait_avg_s)}
              before={wait(before.wait_avg_s)}
            />
            <Card
              label={t("chatbots.stats.chats")}
              value={String(now.chats)}
              before={String(before.chats)}
            />
            <Card
              label={t("chatbots.stats.needsYou")}
              value={String(data.needs_you)}
            />
          </div>
          {now.truncated && (
            <p className="cb-muted">{t("chatbots.stats.truncated")}</p>
          )}
          {empty ? (
            <p className="cb-muted">{t("chatbots.stats.none")}</p>
          ) : (
            <div className="st-tables">
              <table className="st-table">
                <caption>{t("chatbots.stats.byBot")}</caption>
                <thead>
                  <tr>
                    <th scope="col">{t("chatbots.stats.bot")}</th>
                    <th scope="col">{t("chatbots.stats.ai")}</th>
                    <th scope="col">{t("chatbots.stats.owner")}</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(now.by_bot).map(([id, v]) => (
                    <tr key={id || "none"}>
                      <th scope="row">{botName(id)}</th>
                      <td>{v.ai}</td>
                      <td>{v.owner}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <table className="st-table">
                <caption>{t("chatbots.stats.byChannel")}</caption>
                <thead>
                  <tr>
                    <th scope="col">{t("chatbots.stats.channel")}</th>
                    <th scope="col">{t("chatbots.stats.customer")}</th>
                    <th scope="col">{t("chatbots.stats.ai")}</th>
                    <th scope="col">{t("chatbots.stats.owner")}</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(now.by_channel).map(([id, v]) => (
                    <tr key={id || "none"}>
                      <th scope="row">{channelName(id)}</th>
                      <td>{v.customer}</td>
                      <td>{v.ai}</td>
                      <td>{v.owner}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}
