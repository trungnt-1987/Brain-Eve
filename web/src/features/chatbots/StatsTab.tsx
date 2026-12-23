// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Thống kê tab of the Chatbot page (v0.0.3 Đợt 3, 3B): messages from customers, answers by
// the A.I. and by the owner, the average wait, for today / 7 / 30 days, next to the period
// before. Numbers come from the server; nothing is counted here.
import { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { Bot } from "lucide-react";
import { ChannelLogo } from "../channels/ChannelLogo";

import { PhoneHead } from "../../shell/phone/PhoneBar";
import { DataTable } from "../../ui/DataTable";
import { PhoneChips, PhoneItem, PhonePickChip } from "../../ui/phoneKit";
import { usePhone } from "../../ui/usePhone";
import { type Account, getInsights, type Insights } from "./api";
import { channelName as channelLabel } from "./errors";

type BotRow = { id: string; name: string; ai: number; owner: number };
type ChannelRow = BotRow & { customer: number };

/** A count in a stats table, in the interface language's digits, with the AI/owner dot. */
function Num({ v, dot }: { v: number; dot?: "ai" | "owner" }) {
  return (
    <span className="st-num">
      {dot && <i className={`st-dot ${dot}`} aria-hidden="true" />}
      {v.toLocaleString()}
    </span>
  );
}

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
    channelLabel(id, accounts.find((a) => a.channel === id)?.channel_name ?? id);
  const botName = (id: string) =>
    (id && data?.bot_names[id]) || t("chatbots.stats.noBot");
  const empty = !now || (now.customer === 0 && now.ai === 0 && now.owner === 0);

  if (usePhone()) {
    const cell = (label: string, value: string, n?: number | null, b?: number | null, beforeText?: string, lower?: boolean) => (
      <div>
        <b>
          {value}
          {beforeText !== undefined && n !== b && (
            <>
              {" "}
              <Delta now={n ?? null} before={b ?? null} text={beforeText} lowerIsBetter={lower} />
            </>
          )}
        </b>
        <span>{label}</span>
      </div>
    );
    return (
      <>
        <PhoneHead />
        <PhoneChips<string>
          label={t("chatbots.stats.period")}
          value={String(days)}
          onChange={(d) => setDays(Number(d))}
          chips={DAYS.map((d) => ({ id: String(d), label: t(`chatbots.stats.days.${d}`) }))}
          end={
            accounts.length > 1 ? (
              <span className="st-ph-pick">
                <PhonePickChip
                  label={t("chatbots.stats.allAccounts")}
                  plain=""
                  value={account}
                  onChange={setAccount}
                  options={[
                    { value: "", label: t("chatbots.stats.allAccounts") },
                    ...accounts.map((a) => ({ value: a.id, label: a.label, sub: channelLabel(a.channel, a.channel_name) })),
                  ]}
                />
              </span>
            ) : undefined
          }
        />
        {error && <p className="cb-error ph-pad">{error}</p>}
        {!data && !error && <p className="ph-empty" role="status">{t("common.loading")}</p>}
        {now && before && (
          <>
            <div className="ph-kv">
              {cell(t("chatbots.stats.customer"), String(now.customer), now.customer, before.customer, String(before.customer))}
              {cell(t("chatbots.stats.ai"), String(now.ai), now.ai, before.ai, String(before.ai))}
              {cell(t("chatbots.stats.owner"), String(now.owner), now.owner, before.owner, String(before.owner))}
            </div>
            <div className="ph-kv">
              {cell(t("chatbots.stats.chats"), String(now.chats), now.chats, before.chats, String(before.chats))}
              {cell(t("chatbots.stats.needsYou"), String(data.needs_you))}
              {cell(t("chatbots.stats.wait"), wait(now.wait_avg_s), now.wait_avg_s, before.wait_avg_s, wait(before.wait_avg_s), true)}
            </div>
            {now.truncated && <p className="cb-muted ph-pad">{t("chatbots.stats.truncated")}</p>}
            {empty ? (
              <p className="ph-empty">{t("chatbots.stats.none")}</p>
            ) : (
              <>
                <h3 className="ph-h">{t("chatbots.stats.byChannel")}</h3>
                <ul className="ph-list">
                  {Object.entries(now.by_channel)
                    .sort(([, x], [, y]) => y.customer - x.customer)
                    .map(([id, v]) => (
                      <PhoneItem
                        key={id || "none"}
                        mark={<ChannelLogo id={id} className="cb-ph-logo" />}
                        title={channelName(id)}
                        sub={t("chatbots.phone.split", { ai: v.ai, owner: v.owner })}
                        right={<span className="ph-val">{v.customer.toLocaleString()}</span>}
                      />
                    ))}
                </ul>
                <h3 className="ph-h">{t("chatbots.stats.byBot")}</h3>
                <ul className="ph-list">
                  {Object.entries(now.by_bot)
                    .sort(([, x], [, y]) => y.ai - x.ai)
                    .map(([id, v]) => (
                      <PhoneItem
                        key={id || "none"}
                        icon={Bot}
                        title={botName(id)}
                        sub={t("chatbots.phone.split", { ai: v.ai, owner: v.owner })}
                        right={<span className="ph-val">{(v.ai + v.owner).toLocaleString()}</span>}
                      />
                    ))}
                </ul>
              </>
            )}
          </>
        )}
      </>
    );
  }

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
              {a.label} ({channelLabel(a.channel, a.channel_name)})
            </option>
          ))}
        </select>
      </div>
      {error && <p className="cb-error">{error}</p>}
      {!data && !error && (
        <div className="st-cards" aria-busy="true" aria-label={t("common.loading")}>
          {[0, 1, 2, 3, 4, 5].map((i) => (
            <div key={i} className="st-card st-skel" aria-hidden="true">
              <span />
              <span />
            </div>
          ))}
        </div>
      )}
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
                <DataTable<BotRow>
                  toolbar={<h3>{t("chatbots.stats.byBot")}</h3>}
                  id="chatbot-stats-bots"
                  label={t("chatbots.stats.byBot")}
                  rows={Object.entries(now.by_bot).map(([id, v]) => ({ id, name: botName(id), ...v }))}
                  rowKey={(r) => r.id || "none"}
                  defaultSort={{ id: "ai", dir: "desc" }}
                  columns={[
                    { id: "name", header: t("chatbots.stats.bot"), cell: (r) => <b title={r.name}>{r.name}</b>, sort: (r) => r.name },
                    { id: "ai", header: t("chatbots.stats.ai"), cell: (r) => <Num v={r.ai} dot="ai" />, sort: (r) => r.ai, align: "end", width: "92px" },
                    { id: "owner", header: t("chatbots.stats.owner"), cell: (r) => <Num v={r.owner} dot="owner" />, sort: (r) => r.owner, align: "end", width: "92px" },
                    { id: "share", header: t("chatbots.stats.share"), cell: (r) => <Share ai={r.ai} owner={r.owner} />, width: "150px", secondary: true },
                  ]}
                />
              </section>
              <section className="st-panel">
                <DataTable<ChannelRow>
                  toolbar={<h3>{t("chatbots.stats.byChannel")}</h3>}
                  id="chatbot-stats-channels"
                  label={t("chatbots.stats.byChannel")}
                  rows={Object.entries(now.by_channel).map(([id, v]) => ({ id, name: channelName(id), ...v }))}
                  rowKey={(r) => r.id || "none"}
                  defaultSort={{ id: "customer", dir: "desc" }}
                  columns={[
                    {
                      id: "name",
                      header: t("chatbots.stats.channel"),
                      cell: (r) => (
                        <span className="st-ch">
                          <ChannelLogo id={r.id} className="st-logo" />
                          {r.name}
                        </span>
                      ),
                      sort: (r) => r.name,
                    },
                    { id: "customer", header: t("chatbots.stats.customer"), cell: (r) => <Num v={r.customer} />, sort: (r) => r.customer, align: "end", width: "92px" },
                    { id: "ai", header: t("chatbots.stats.ai"), cell: (r) => <Num v={r.ai} dot="ai" />, sort: (r) => r.ai, align: "end", width: "92px", secondary: true },
                    { id: "owner", header: t("chatbots.stats.owner"), cell: (r) => <Num v={r.owner} dot="owner" />, sort: (r) => r.owner, align: "end", width: "92px", secondary: true },
                    { id: "share", header: t("chatbots.stats.share"), cell: (r) => <Share ai={r.ai} owner={r.owner} />, width: "150px", secondary: true },
                  ]}
                />
              </section>
            </div>
          )}
        </>
      )}
    </div>
  );
}
