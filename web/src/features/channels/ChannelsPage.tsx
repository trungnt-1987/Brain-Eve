// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Kênh nhắn tin" screen (EVE-105, round 6: D1-D3). One tab per channel, laid out like the
// ma_nguon-mau channels page as the owner asked (26/11): name, state and an on/off switch on top,
// one line saying what to do next, then step 1 "connect" (tokens, webhook) and step 2 "who may
// use it" (owner pairing), with Send test and Save at the bottom. Written from scratch for Eve.
//
// Tokens are write-only through /api/secrets: an input is always blank, "saved" shows with the
// last four characters of long values, and saving or removing needs the password or PIN (D1; TOTP until M12). All
// fields of a tab are saved together with one code. Zalo personal is switched on with the switch
// alone (v0.1.1: no "I understand the risk" tick; the warning stays on the card), without a code.
import { Check, Copy, RefreshCw, ShieldCheck } from "lucide-react";
import {
  type KeyboardEvent,
  type ReactNode,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import type { TFunction } from "i18next";
import { useTranslation } from "react-i18next";

import { ApiError } from "../../api";
import { copyText } from "../../chat/copy";
import { TotpPrompt } from "../../components/TotpPrompt";
import { type AgentSummary, listAgents } from "../partners/api";
import {
  deleteSecret,
  listSecrets,
  type SecretInfo,
  setSecrets,
} from "../credentials/api";
import {
  type ChannelInfo,
  checkChannel,
  listChannels,
  OAUTH_CHANNELS,
  type PairingCode,
  registerWebhook,
  rotatePath,
  sendTest,
  setChannelAgent,
  setChannelEnabled,
  startPairing,
  unpairChannel,
} from "./api";
import { ChannelLogo } from "./ChannelLogo";
import { OAuthConnect } from "./OAuthConnect";
import { ZaloAccounts } from "./ZaloAccounts";
import "../mcp/connections.css";
import "./channels.css";
import "./i18n";
import { PageNote } from "../../shell/phone/PhoneBar";
import { formatDateTime } from "../../ui/datetime";
import { PageIntro } from "../../ui/PageIntro";
import {
  PhoneChips,
  PhoneFold,
  PhoneItem,
  PhoneSelect,
  PhoneSwitch,
  PhoneWarn,
} from "../../ui/phoneKit";
import { Said, Sheet } from "../../ui/Sheet";
import { useKept, useKeptNote } from "../../ui/useKept";
import { usePhone } from "../../ui/usePhone";
import { keepSelectedTabInView } from "../../ui/tabs";

/** Keys the owner chooses (not copied from the platform), so Eve can offer a random one. */
const GENERATED = new Set(["verify_token"]);
const TAB_KEY = "eve.channelTab";
/** Channels that fetch their own messages when the server allows it (can_poll on the server). */
const POLLS = new Set(["telegram", "zalo_bot"]);

function errorText(err: unknown, t: TFunction): string {
  if (!(err instanceof ApiError)) return t("channels.failed");
  if (err.code === "wrong_secret") return t("totp.wrongSecret");
  if (err.code === "account_locked") return t("totp.locked");
  if (err.code === "rate_limited") return t("channels.err.rate");
  // A value with the wrong shape (a Telegram token without its bot id, v0.1.24).
  if (err.code === "secret_format") return t("channels.err.botFormat");
  if (err.code === "invalid_secret") return t("channels.err.empty");
  // Zalo personal is one per server: switching it on while another Brain has it.
  const brain = /đang bật ở Bộ não "(.+)"; hãy tắt ở đó trước/.exec(err.message);
  if (brain) return t("channels.zalo.reasons.other_brain", { brain: brain[1] });
  if (/EVE_PUBLIC_URL/.test(err.message)) return t("channels.err.publicUrl");
  if (/refused|not accepted/.test(err.message))
    return t("channels.err.refused");
  if (/cannot reach/.test(err.message)) return t("channels.err.unreachable");
  if (/switch the channel on/.test(err.message))
    return t("channels.testNeedRun");
  if (/pair your account/.test(err.message)) return t("channels.testNeedRun");
  if (/could not be sent/.test(err.message))
    return t("channels.err.testFailed");
  return err.message;
}

/** Polls that fail in a row before the card shows why: one dropped poll is not news. */
const POLL_WARN_AFTER = 3;

/** The values typed that do not have the shape their secret always has. */
function badFormat(typed: Record<string, string>, formats: Record<string, string> | undefined): string[] {
  if (!formats) return [];
  return Object.entries(typed)
    .filter(([name, value]) => {
      const pattern = formats[name];
      if (!pattern) return false;
      try {
        return !new RegExp(`^(?:${pattern})$`).test(value.trim());
      } catch {
        return false; // a pattern the browser cannot read: the server still checks
      }
    })
    .map(([name]) => name);
}

/** Why polling fails, in the owner's words: a refused token or a network problem. */
function pollReason(error: string, t: TFunction): string {
  // Only 401/403/404 mean the token itself is refused; 429 and 5xx are the platform's trouble.
  if (/not accepted|HTTP 40[134]\b/.test(error)) return t("channels.pollRefused");
  if (/HTTP (429|5\d\d)\b/.test(error)) return t("channels.pollBusy");
  if (/cannot reach|timed out|timeout/i.test(error)) return t("channels.pollUnreachable");
  return t("channels.pollError", { error });
}

function randomToken(): string {
  const bytes = new Uint8Array(24);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

function when(value: string): string {
  return formatDateTime(value);
}

function statusOf(ch: ChannelInfo): string {
  if (!ch.available) return "unavailable";
  if (ch.missing_secrets.length > 0) return "setup";
  if (!ch.enabled) return "off";
  if (!ch.owner_bound) return "pair";
  return "ok";
}

// Badge colour per status class (doc 07 section 8, v0.1.10).
const BADGE_TONE: Record<string, string> = { ok: "ok", signin: "warn", idle: "", off: "" };

const STATUS_CLASS: Record<string, string> = {
  unavailable: "off",
  setup: "idle",
  off: "off",
  pair: "signin",
  ok: "ok",
};

function readTab(): string | null {
  try {
    return window.localStorage.getItem(TAB_KEY);
  } catch {
    return null;
  }
}

function saveTab(id: string) {
  try {
    window.localStorage.setItem(TAB_KEY, id);
  } catch {
    // Private window or blocked storage: the tab is simply not remembered.
  }
}

/** "Đã ghép: <tên>", or a sentence without a name when the channel gives none (WhatsApp). */
function pairedText(t: TFunction, owner: string | null | undefined): string {
  return owner ? t("channels.pairedWith", { owner }) : t("channels.pairedNoName");
}

export function ChannelsPage() {
  const { t } = useTranslation();
  const phone = usePhone();
  const [loaded, setChannels] = useState<ChannelInfo[] | null>(null);
  // The name of a channel in the page's language (the server sends the Vietnamese one).
  const channels = useMemo(
    () =>
      loaded?.map((c) => ({
        ...c,
        label: t(`channels.name.${c.id}`, { defaultValue: c.label }),
      })) ?? null,
    [loaded, t],
  );
  const [secrets, setSecretsState] = useState<Record<string, SecretInfo>>({});
  const [error, setError] = useState<string | null>(null);
  const [current, setCurrent] = useState<string | null>(null);
  const tabs = useRef<Record<string, HTMLButtonElement | null>>({});
  const [agents, setAgents] = useState<AgentSummary[]>([]);

  // The choice of who answers is left out when the list cannot be read.
  useEffect(() => {
    let active = true;
    listAgents()
      .then((list) => active && setAgents(list.agents ?? []))
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);

  const apply = useCallback((rows: ChannelInfo[], values: SecretInfo[]) => {
    setChannels(rows);
    setSecretsState(Object.fromEntries(values.map((s) => [s.name, s])));
    setCurrent((cur) => {
      if (cur && rows.some((c) => c.id === cur)) return cur;
      const remembered = readTab();
      if (remembered && rows.some((c) => c.id === remembered))
        return remembered;
      // First visit: the first channel that is live, else the first one.
      const live = rows.find((c) => ["ok", "pair"].includes(statusOf(c)));
      return (live ?? rows[0])?.id ?? null;
    });
  }, []);

  const load = useCallback(async () => {
    const [rows, values] = await Promise.all([listChannels(), listSecrets()]);
    apply(rows, values);
  }, [apply]);

  useEffect(() => {
    let active = true;
    Promise.all([listChannels(), listSecrets()])
      .then(([rows, values]) => {
        if (active) apply(rows, values);
      })
      .catch(() => {
        if (active) setError(t("channels.loadFailed"));
      });
    return () => {
      active = false;
    };
  }, [apply, t]);

  function select(id: string, focus: boolean) {
    setCurrent(id);
    saveTab(id);
    if (focus) tabs.current[id]?.focus();
  }

  function onKey(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const list = channels ?? [];
    const last = list.length - 1;
    const next =
      event.key === "ArrowRight"
        ? (index + 1) % list.length
        : event.key === "ArrowLeft"
          ? (index + last) % list.length
          : event.key === "Home"
            ? 0
            : event.key === "End"
              ? last
              : -1;
    const target = next >= 0 ? list[next] : undefined;
    if (target) {
      event.preventDefault();
      select(target.id, true);
    }
  }

  const shown = (channels ?? []).find((c) => c.id === current);

  const panel = shown && (
    <ChannelPanel
      key={shown.id}
      channel={shown}
      secrets={secrets}
      agents={agents}
      onChanged={load}
    />
  );

  if (phone) {
    return (
      <section className="page ch-ph">
        <PageNote>
          <p>{t("channels.help")}</p>
          <p>{t("channels.helpMore")}</p>
        </PageNote>
        {error && (
          <Said>
            <p className="error" role="alert">
              {error}
            </p>
          </Said>
        )}
        {channels && current && (
          <PhoneChips
            label={t("channels.phone.choose")}
            value={current}
            onChange={(id) => select(id, false)}
            chips={channels.map((ch) => ({ id: ch.id, label: ch.label }))}
          />
        )}
        {panel}
      </section>
    );
  }

  return (
    <section className="page connections-page channels-page">
      <PageIntro text={t("channels.help")} more={t("channels.helpMore")} />
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <div className="ch-frame">
        <div
          className="tabs ch-tabs"
          role="tablist"
          aria-label={t("channels.title")}
          ref={(bar) => keepSelectedTabInView(bar)}
        >
          {(channels ?? []).map((ch, index) => {
            const on = ch.id === current;
            return (
              <button
                key={ch.id}
                ref={(el) => {
                  tabs.current[ch.id] = el;
                }}
                type="button"
                role="tab"
                id={`ch-tab-${ch.id}`}
                aria-controls="ch-panel"
                aria-selected={on}
                tabIndex={on ? 0 : -1}
                className="ch-tab"
                onClick={() => select(ch.id, false)}
                onKeyDown={(e) => onKey(e, index)}
              >
                <ChannelLogo id={ch.id} />
                <span>{ch.label}</span>
                <i
                  className={`ch-dot ch-dot-${STATUS_CLASS[statusOf(ch)]}`}
                  aria-hidden="true"
                />
              </button>
            );
          })}
        </div>
        {shown && (
          <section
            id="ch-panel"
            role="tabpanel"
            aria-labelledby={`ch-tab-${shown.id}`}
            className="ch-panel"
          >
            {panel}
          </section>
        )}
      </div>
    </section>
  );
}

type Mode = "save" | "remove" | "unpair" | "rotate" | null;

function ChannelPanel({
  channel: ch,
  secrets,
  agents,
  onChanged,
}: {
  channel: ChannelInfo;
  secrets: Record<string, SecretInfo>;
  agents: AgentSummary[];
  onChanged: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const phone = usePhone();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useKeptNote<string | null>(`channel.${ch.id}.mode.error`, null);
  const [notice, setNotice] = useState<string | null>(null);
  const [mode, setMode] = useKept<Mode>(`channel.${ch.id}.mode`, null);
  const [removing, setRemoving] = useKept<string | null>(`channel.${ch.id}.removing`, null);
  const [values, setValues] = useKept<Record<string, string>>(`channel.${ch.id}`, {});
  const [shown, setShown] = useState<Record<string, boolean>>({});
  // Counts "Zalo switched on just now": the accounts list then goes to the QR code.
  const [scan, setScan] = useState(0);
  const [pairing, setPairing] = useKept<PairingCode | null>(`channel.${ch.id}.pairing`, null);
  const [copied, setCopied] = useState(false);
  const status = statusOf(ch);
  const steps = t(`channels.guides.${ch.id}`, {
    returnObjects: true,
  }) as unknown;
  // A field the web has its own words for ("Mã bot (token)", F4) uses them; the others keep
  // the platform's own name (App Secret, Verify token...) as the server gives it.
  const label = (name: string) => {
    const short = name.split(".").pop() ?? name;
    const own = secrets[name]?.label ?? short;
    return t(`channels.fields.${short}`, { defaultValue: own });
  };
  const typed = Object.fromEntries(
    Object.entries(values).filter(([, v]) => v.trim()),
  );
  // "Save and turn on" when the channel is off (Zalo personal has nothing to save).
  const saveTurnsOn = ch.available && !ch.enabled && !ch.needs_risk_ack;
  const botToken = secrets[`channel.${ch.id}.bot_token`];

  async function run(
    action: () => Promise<unknown>,
    done?: string,
  ): Promise<boolean> {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await action();
      setMode(null);
      if (done) setNotice(done);
      await onChanged();
      return true;
    } catch (err) {
      setError(errorText(err, t));
      return false;
    } finally {
      setBusy(false);
    }
  }

  function toggle(on: boolean) {
    if (on && ch.id === "zalo_personal") {
      // The server still asks for accept_risk; the switch itself is the owner's answer.
      void run(
        () => setChannelEnabled(ch.id, true, true),
        t("channels.turnedOn"),
      ).then((ok) => ok && setScan((n) => n + 1));
      return;
    }
    void run(
      () => (on ? turnOn() : setChannelEnabled(ch.id, false)),
      on ? undefined : t("channels.turnedOff"),
    );
  }

  // Turning a bot channel on also registers its webhook when that is still missing, so the
  // owner never needs a separate step; a failure leaves the "not registered" line in view.
  async function turnOn() {
    await setChannelEnabled(ch.id, true);
    if (
      ch.auto_webhook &&
      !ch.polling &&
      !ch.webhook_set &&
      ch.webhook_url &&
      botToken?.set
    )
      await registerWebhook(ch.id).catch(() => undefined);
  }

  function save() {
    setError(null);
    setNotice(null);
    if (saveTurnsOn) {
      const missing = ch.secrets.filter((n) => !secrets[n]?.set && !typed[n]);
      if (missing.length > 0) {
        setError(
          t("channels.needField", { field: missing.map(label).join(", ") }),
        );
        return;
      }
    }
    if (Object.keys(typed).length > 0) {
      // Check the shape before asking for the password (v0.1.24): no password typed in vain.
      if (badFormat(typed, ch.formats).length > 0) {
        setError(t("channels.err.botFormat"));
        return;
      }
      setMode("save");
      return;
    }
    if (saveTurnsOn) void run(turnOn, t("channels.turnedOn"));
    else setNotice(t("channels.nothingToSave"));
  }

  async function saveWith(code: string) {
    const tokenChanged =
      ch.auto_webhook &&
      Object.keys(typed).some((n) => n.endsWith(".bot_token"));
    // A new bot token forgets the old webhook secret, so register again straight away when
    // Eve has a public address: the owner no longer needs a separate step (owner feedback 26/11).
    let hookFailed = false;
    const ok = await run(async () => {
      await setSecrets(typed, code);
      setValues({});
      setShown({});
      // Saved: a retry after a later step fails must not send the (now empty) form again.
      setMode(null);
      if (saveTurnsOn) await setChannelEnabled(ch.id, true);
      if (tokenChanged && !ch.polling && ch.webhook_url) {
        try {
          await registerWebhook(ch.id);
        } catch {
          hookFailed = true;
        }
      }
    });
    if (ok)
      setNotice(
        tokenChanged && !ch.polling && (hookFailed || !ch.webhook_url)
          ? t("channels.tokenChanged")
          : saveTurnsOn
            ? t("channels.turnedOn")
            : t("channels.saved"),
      );
  }

  // Zalo personal: Eve makes the sidecar's secret and path itself (v0.1.0), and the
  // sidecar posts on the private Docker network, so neither is shown (M12a, as ma_nguon-mau).
  const internal = ch.id === "zalo_personal";
  const guideList = Array.isArray(steps) ? (
    <ol className="conn-steps">
      {(steps as string[]).map((step) => (
        <li key={step}>{step}</li>
      ))}
    </ol>
  ) : null;
  const guideBlock = guideList && (
    <details className="ch-guide">
      <summary>{t("channels.guide")}</summary>
      {guideList}
    </details>
  );
  const pair = () =>
    void run(async () => {
      // The bot can only hear "/pair" through its webhook: register it first when it
      // is still missing (a failure stops here and shows why, instead of handing out
      // a code that can never be used).
      if (
        ch.auto_webhook &&
        !ch.polling &&
        !ch.webhook_set &&
        ch.webhook_url &&
        botToken?.set
      )
        await registerWebhook(ch.id);
      setPairing(await startPairing(ch.id));
    });
  const ownerField = (
    <div className="ch-field">
      <div className="ch-field-label">
        <span>{t("channels.ownerField")}</span>
      </div>
      <div className={`ch-owner${ch.owner_bound ? " ch-owner-ok" : ""}`}>
        {ch.owner_bound ? (
          <>
            <span className="conn-set">
              <ShieldCheck aria-hidden="true" />{" "}
              <span
                className="ch-owner-name"
                title={pairedText(t, ch.owner_label)}
              >
                {pairedText(t, ch.owner_label)}
              </span>
            </span>
            <button
              type="button"
              className="conn-more-btn"
              disabled={busy}
              onClick={() => setMode("unpair")}
            >
              {t("channels.unpair")}
            </button>
          </>
        ) : (
          <>
            <span className="muted">{t("channels.notPairedYet")}</span>
            <button
              type="button"
              className="secondary btn-sm"
              disabled={busy || !ch.enabled}
              title={ch.enabled ? undefined : t("channels.pairOff")}
              onClick={pair}
            >
              {t("channels.pair")}
            </button>
          </>
        )}
      </div>
      {/* UI-042/UI-049 (v0.1.10): say why the account is not paired yet and why the button
          may be off, in the line under the field instead of only on hover. */}
      <small className="ch-hint">
        {!ch.enabled && !ch.owner_bound
          ? t("channels.pairOff")
          : !ch.owner_bound
            ? t("channels.notPairedHelp")
            : t("channels.whoHelp")}
      </small>
    </div>
  );
  const where = ch.webhook_url;
  // Zalo OA connects with a sign-in button (v0.1.0); typing the tokens stays
  // possible, folded away.
  const oauth = OAUTH_CHANNELS.has(ch.id);
  const wrapManual = (fields: ReactNode) =>
    oauth ? (
      <details className="ch-guide ch-adv ch-manual">
        <summary>{t("channels.oauth.manual")}</summary>
        {fields}
      </details>
    ) : (
      fields
    );

  async function copyUrl() {
    if (!where) return;
    try {
      await navigator.clipboard.writeText(where);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }

  let line: ReactNode = t(`channels.line.${status}`);
  if (status === "ok") {
    line = (
      <>
        {ch.owner_label
          ? t("channels.line.ok", { owner: ch.owner_label })
          : t("channels.line.okNoName")}{" "}
        <span
          className="muted"
          title={t("channels.stats", {
            received: ch.received_count,
            rejected: ch.rejected_count,
          })}
        >
          ·{" "}
          {ch.last_received_at
            ? t("channels.lastAt", {
                at: when(ch.last_received_at),
              })
            : t("channels.never")}
        </span>
      </>
    );
  }

  const confirmBox = (kind: "unpair" | "rotate") => (
    <div
      className="conn-confirm"
      role="group"
      aria-label={
        kind === "unpair" ? t("channels.unpair") : t("channels.rotate")
      }
    >
      <p>
        {kind === "unpair"
          ? t("channels.unpairAsk", { label: ch.label })
          : t("channels.rotateAsk", { label: ch.label })}
      </p>
      <div className="conn-actions">
        <button
          type="button"
          className="secondary"
          onClick={() => setMode(null)}
        >
          {t("channels.cancel")}
        </button>
        <button
          type="button"
          className="btn-danger"
          disabled={busy}
          onClick={() =>
            void run(() =>
              kind === "unpair" ? unpairChannel(ch.id) : rotatePath(ch.id),
            )
          }
        >
          {t("channels.confirm")}
        </button>
      </div>
    </div>
  );

  const secretFields = ch.secrets.map((name) => {
    const info = secrets[name];
    const key = name.split(".").pop() ?? name;
    const id = `ch-${ch.id}-${key}`;
    return (
      <div key={name} className="ch-field">
        <div className="ch-field-label">
          <label htmlFor={id}>{label(name)}</label>
          {info?.set && (
            <span className="conn-set ch-saved">
              <Check aria-hidden="true" />{" "}
              {t("channels.savedBadge")}
              {info.hint && (
                <code className="ch-hint"> ••••{info.hint}</code>
              )}
            </span>
          )}
          {info?.set && (
            <button
              type="button"
              className="conn-more-btn"
              disabled={busy}
              aria-label={t("channels.removeOf", {
                label: label(name),
              })}
              onClick={() => {
                setRemoving(name);
                setMode("remove");
              }}
            >
              {t("channels.remove")}
            </button>
          )}
        </div>
        <div className="ch-input-row">
          <input
            id={id}
            type={shown[name] ? "text" : "password"}
            autoComplete="off"
            spellCheck={false}
            maxLength={4096}
            placeholder={info?.set ? t("channels.keepSaved") : ""}
            value={values[name] ?? ""}
            onChange={(e) => {
              setValues((v) => ({
                ...v,
                [name]: e.target.value,
              }));
              setShown((s) => ({ ...s, [name]: false }));
            }}
          />
          {GENERATED.has(key) && (
            <button
              type="button"
              className="secondary ch-small"
              onClick={() => {
                setValues((v) => ({
                  ...v,
                  [name]: randomToken(),
                }));
                setShown((s) => ({ ...s, [name]: true }));
              }}
            >
              {t("channels.generate")}
            </button>
          )}
        </div>
        {shown[name] && (
          <small className="muted">
            {t("channels.generated")}
          </small>
        )}
      </div>
    );
  });
  const pairBox = pairing && (
    <div className="ch-pair" role="status">
      <p>{t("channels.pairHint")}</p>
      <code className="ch-pair-code">/pair {pairing.code}</code>
      {phone && <CopyCode text={`/pair ${pairing.code}`} />}
      <p className="muted conn-sub">
        {t("channels.pairUntil", {
          at: when(pairing.expires_at),
        })}
      </p>
    </div>
  );
  const hookBox = (
    <div className="ch-hook">
      {where && (
        <>
          <span className="ch-field-label">
            {t("channels.webhookUrl")}
          </span>
          <p className="conn-where">
            <code>{where}</code>
            <button
              type="button"
              className="btn-icon"
              onClick={() => void copyUrl()}
              aria-label={
                copied ? t("channels.copied") : t("channels.copy")
              }
              title={
                copied ? t("channels.copied") : t("channels.copy")
              }
            >
              {copied ? (
                <Check aria-hidden="true" />
              ) : (
                <Copy aria-hidden="true" />
              )}
            </button>
          </p>
          <span className="muted ch-hint">
            {t("channels.webhookManual")}
          </span>
        </>
      )}
      <div className="conn-more">
        <button
          type="button"
          className="conn-more-btn"
          disabled={busy}
          onClick={() => setMode("rotate")}
        >
          <RefreshCw aria-hidden="true" /> {t("channels.rotate")}
        </button>
      </div>
      {mode === "rotate" && !phone && confirmBox("rotate")}
    </div>
  );
  const savePrompt = mode === "save" && (
    <TotpPrompt
      mode="secret"
      title={t("channels.totpSave", { channel: ch.label })}
      help={t("channels.totpHelp")}
      confirmLabel={
        saveTurnsOn ? t("channels.saveOff") : t("channels.saveOn")
      }
      busy={busy}
      error={error}
      onConfirm={(code) => void saveWith(code)}
      onCancel={() => {
        setMode(null);
        setError(null);
      }}
    />
  );
  const removePrompt = mode === "remove" && removing && (
    <TotpPrompt
      mode="secret"
      title={t("channels.totpRemove", {
        label: label(removing),
        channel: ch.label,
      })}
      help={t("channels.totpHelp")}
      confirmLabel={t("channels.remove")}
      busy={busy}
      error={error}
      onConfirm={(code) =>
        void run(
          () => deleteSecret(removing, code),
          t("channels.removed"),
        )
      }
      onCancel={() => {
        setMode(null);
        setError(null);
      }}
    />
  );
  const check = () =>
    void run(async () => {
      const { account } = await checkChannel(ch.id);
      setNotice(t("channels.checkOk", { account }));
    });
  const test = () =>
    void run(
      () => sendTest(ch.id),
      ch.owner_label
        ? t("channels.testSent", { owner: ch.owner_label })
        : t("channels.testSentNoName"),
    );
  const register = () =>
    void run(
      () => registerWebhook(ch.id),
      t("channels.webhookDone", { label: ch.label }),
    );

  if (phone) {
    const live =
      status === "ok"
        ? ch.last_received_at
          ? t("channels.lastAt", { at: when(ch.last_received_at) })
          : t("channels.never")
        : null;
    const cancel = () => {
      setMode(null);
      setError(null);
    };
    const askTitle = {
      save: t("channels.totpSave", { channel: ch.label }),
      remove: removing
        ? t("channels.totpRemove", { label: label(removing), channel: ch.label })
        : "",
      unpair: t("channels.unpair"),
      rotate: t("channels.rotate"),
    };
    const saveButton = (first?: () => void) => (
      <button
        type="button"
        className="grow"
        disabled={busy || mode === "save"}
        onClick={() => {
          first?.();
          save();
        }}
      >
        {saveTurnsOn ? t("channels.saveOff") : t("channels.saveOn")}
      </button>
    );
    return (
      <>
        {ch.available && ch.enabled && ch.poll_error && (ch.poll_failures ?? 0) >= POLL_WARN_AFTER && (
          <PhoneWarn text={t("channels.phone.pollFailed")}>
            <p>{pollReason(ch.poll_error, t)}</p>
          </PhoneWarn>
        )}
        {ch.available && !ch.polling && !ch.webhook_url && !internal && (
          <PhoneWarn text={t(POLLS.has(ch.id) ? "channels.phone.noPolling" : "channels.phone.noPublicUrl")}>
            <p>{t(POLLS.has(ch.id) ? "channels.noPolling" : "channels.noPublicUrl")}</p>
          </PhoneWarn>
        )}
        {internal && ch.available && ch.missing_secrets.length > 0 && (
          <PhoneWarn text={t("channels.phone.setupMissing")}>
            <p>{t("channels.zalo.setupMissing")}</p>
          </PhoneWarn>
        )}
        {internal && (
          <PhoneWarn text={t("channels.phone.zaloRisk")}>
            <p>{t("channels.zalo.warn")}</p>
          </PhoneWarn>
        )}
        <ul className="ph-list">
          <PhoneItem
            mark={<ChannelLogo id={ch.id} className="ch-ph-logo" />}
            title={ch.label}
            sub={[t(`channels.status.${status}`), ...(live ? [live] : [])].join(" · ")}
            right={
              ch.available ? (
                <PhoneSwitch
                  label={t("channels.switchOf", { label: ch.label })}
                  checked={ch.enabled}
                  disabled={busy || (!ch.enabled && ch.missing_secrets.length > 0)}
                  onChange={toggle}
                />
              ) : undefined
            }
          />
        </ul>
        {notice && (
          <Said>
            <p className="ch-notice" role="status">
              {notice}
            </p>
          </Said>
        )}
        {error && !["save", "remove"].includes(mode ?? "") && (
          <Said>
            <p className="error" role="alert">
              {error}
            </p>
          </Said>
        )}
        {!ch.available && <p className="ph-note">{t("channels.unavailableHelp")}</p>}
        {ch.available && (
          <>
            {internal && <ZaloAccounts scanRequest={scan} onChanged={() => void onChanged()} />}
            {!internal && !oauth && <div className="ch-ph-fields">{secretFields}</div>}
            {pairBox}
            <ul className="ph-list ch-ph-rows">
              {oauth && (
                <>
                  <PhoneFold name={`channel.${ch.id}.fold.oauth`} title={t("channels.oauth.title")} tall>
                    <div className="sheet-text ph-one">
                      <OAuthConnect
                        channel={ch}
                        hasApp={Boolean(
                          secrets[`channel.${ch.id}.app_secret`]?.set && secrets[`channel.${ch.id}.app_id`]?.set,
                        )}
                        onChanged={onChanged}
                      />
                    </div>
                  </PhoneFold>
                  <PhoneFold name={`channel.${ch.id}.fold.manual`} title={t("channels.oauth.manual")} tall>
                    {(close) => (
                      <>
                        <div className="sheet-text ph-one">{secretFields}</div>
                        <div className="ph-row ph-foot">{saveButton(close)}</div>
                      </>
                    )}
                  </PhoneFold>
                </>
              )}
              <PhoneItem
                title={t("channels.ownerField")}
                sub={ch.owner_bound ? pairedText(t, ch.owner_label) : t("channels.notPairedYet")}
                right={
                  ch.owner_bound ? (
                    <button type="button" className="secondary btn-sm" disabled={busy} onClick={() => setMode("unpair")}>
                      {t("channels.unpair")}
                    </button>
                  ) : (
                    <button type="button" className="secondary btn-sm" disabled={busy || !ch.enabled} onClick={pair}>
                      {t("channels.pair")}
                    </button>
                  )
                }
              />
              {ch.auto_webhook && !ch.polling && ch.webhook_url && !ch.webhook_set && (
                <PhoneItem
                  title="Webhook"
                  sub={t("channels.webhookNotSet")}
                  right={
                    <button type="button" className="secondary btn-sm" disabled={busy || !botToken?.set} onClick={register}>
                      {t("channels.webhook")}
                    </button>
                  }
                />
              )}
              {(agents.length > 0 || ch.agent_slug) && (
                <PhoneSelect
                  title={t("channels.agentField")}
                  value={ch.agent_slug ?? ""}
                  disabled={busy}
                  note={t("channels.agentHint")}
                  onChange={(slug) => void run(() => setChannelAgent(ch.id, slug || null), t("channels.saved"))}
                  options={[
                    { value: "", label: t("channels.agentEve") },
                    ...(ch.agent_slug && !agents.some((a) => a.slug === ch.agent_slug)
                      ? [{ value: ch.agent_slug, label: ch.agent_slug }]
                      : []),
                    ...agents.map((a) => ({ value: a.slug, label: a.name })),
                  ]}
                />
              )}
              {ch.can_check && botToken?.set && (
                <PhoneItem title={t("channels.check")} go onOpen={busy ? undefined : check} />
              )}
              {!ch.auto_webhook && !internal && (
                <PhoneFold name={`channel.${ch.id}.fold.webhook`} title={t("channels.webhookAdv")}>
                  <div className="sheet-text ph-one">{hookBox}</div>
                </PhoneFold>
              )}
              {guideList && (
                <PhoneFold name={`channel.${ch.id}.fold.guide`} title={t("channels.guide")} tall>
                  <div className="sheet-text ph-one">{guideList}</div>
                </PhoneFold>
              )}
            </ul>
            <PageNote>
              <p>{t(ch.enabled || ch.owner_bound ? "channels.whoHelp" : "channels.pairOff")}</p>
            </PageNote>
            <div className="ph-row ch-ph-end">
              <button type="button" className="secondary" disabled={busy || status !== "ok"} onClick={test}>
                {t("channels.test")}
              </button>
              {!internal && !oauth && saveButton()}
            </div>
          </>
        )}
        {mode && (
          <Sheet title={askTitle[mode]} className="fold ask" onClose={cancel}>
            <div className="sheet-text ph-one">
              {savePrompt}
              {removePrompt}
              {(mode === "unpair" || mode === "rotate") && confirmBox(mode)}
            </div>
          </Sheet>
        )}
      </>
    );
  }

  return (
    <div className="ch-card">
      <div className="ch-head">
        <div className="ch-name">
          <ChannelLogo id={ch.id} className="conn-icon" />
          <h2>{ch.label}</h2>
          <span className={`sbadge ${BADGE_TONE[STATUS_CLASS[status] ?? ""] ?? ""}`}>
            {t(`channels.status.${status}`)}
          </span>
        </div>
        {ch.available && (
          <label className="ch-switch" title={t("channels.switchTitle")}>
            <input
              type="checkbox"
              role="switch"
              aria-label={t("channels.switchOf", { label: ch.label })}
              checked={ch.enabled}
              disabled={busy || (!ch.enabled && ch.missing_secrets.length > 0)}
              onChange={(e) => toggle(e.target.checked)}
            />
            <span className="ch-track" aria-hidden="true" />
            <span>{t("channels.on")}</span>
          </label>
        )}
      </div>

      <p
        className={`ch-status ch-status-${STATUS_CLASS[status]}`}
        role="status"
      >
        {line}
      </p>

      {internal && <p className="conn-warn">{t("channels.zalo.warn")}</p>}
      {internal && ch.available && ch.missing_secrets.length > 0 && (
        <p className="conn-warn">{t("channels.zalo.setupMissing")}</p>
      )}
      {/* Telegram and Zalo Bot poll without a public address unless the server turned polling
          off (EVE_CHANNEL_POLLING=false); say which one it is instead of "they do not need it". */}
      {/* v0.1.24: show why polling fails (for example a token pasted without its bot id). */}
      {ch.available && ch.enabled && ch.poll_error && (ch.poll_failures ?? 0) >= POLL_WARN_AFTER && (
        <p className="conn-warn" role="alert">
          {pollReason(ch.poll_error, t)}
        </p>
      )}
      {ch.available && !ch.polling && !ch.webhook_url && !internal && (
        <p className="conn-warn">
          {t(POLLS.has(ch.id) ? "channels.noPolling" : "channels.noPublicUrl")}
        </p>
      )}

      {ch.available && (
        <>
          {!internal && guideBlock}

          {internal && (
            <ZaloAccounts
              scanRequest={scan}
              guide={guideBlock}
              owner={ownerField}
              onChanged={() => void onChanged()}
            />
          )}

          {oauth && (
            <OAuthConnect
              channel={ch}
              hasApp={Boolean(
                secrets[`channel.${ch.id}.app_secret`]?.set &&
                  secrets[`channel.${ch.id}.app_id`]?.set,
              )}
              onChanged={onChanged}
            />
          )}

          {/* One section: the tokens and the owner account share one grid, two columns on a
              wide screen (owner feedback 26/11: no numbered steps). */}
          <div className="ch-body">
            {!internal && (
              <div className="ch-fields">
                {wrapManual(secretFields)}
                {ownerField}
              </div>
            )}
            {mode === "unpair" && confirmBox("unpair")}
            {pairBox}

            {/* Only what needs the owner stays in view; the address and path tools sit under
                "Webhook (nâng cao)" (owner feedback 26/11). */}
            {/* A missing public address is said once, in the banner above the tabs. */}
            {ch.auto_webhook &&
              !ch.polling &&
              ch.webhook_url &&
              !ch.webhook_set && (
                <div className="conn-more">
                  <span className="ch-warn-text">
                    {t("channels.webhookNotSet")}
                  </span>
                  <button
                    type="button"
                    className="conn-more-btn"
                    disabled={busy || !botToken?.set}
                    onClick={register}
                  >
                    {t("channels.webhook")}
                  </button>
                </div>
              )}
            {/* Telegram and Zalo Bot register their webhook themselves, so they show nothing here
                (owner feedback 26/11); path rotation stays in the CLI for them. */}
            {!ch.auto_webhook && !internal && (
              <details className="ch-guide ch-adv">
                <summary>{t("channels.webhookAdv")}</summary>
                {hookBox}
              </details>
            )}
          </div>

          {savePrompt}
          {removePrompt}

          {notice && (
            <p className="ch-notice" role="status">
              {notice}
            </p>
          )}
          {error && !["save", "remove"].includes(mode ?? "") && (
            <p className="error conn-error" role="alert">
              {error}
            </p>
          )}

          {(agents.length > 0 || ch.agent_slug) && (
            <div className="ch-field ch-agent">
              <div className="ch-field-label">
                <label htmlFor={`ch-${ch.id}-agent`}>
                  {t("channels.agentField")}
                </label>
              </div>
              <select
                id={`ch-${ch.id}-agent`}
                value={ch.agent_slug ?? ""}
                disabled={busy}
                onChange={(e) =>
                  void run(
                    () => setChannelAgent(ch.id, e.target.value || null),
                    t("channels.saved"),
                  )
                }
              >
                <option value="">{t("channels.agentEve")}</option>
                {ch.agent_slug &&
                  !agents.some((a) => a.slug === ch.agent_slug) && (
                    <option value={ch.agent_slug}>{ch.agent_slug}</option>
                  )}
                {agents.map((a) => (
                  <option key={a.slug} value={a.slug}>
                    {a.name}
                  </option>
                ))}
              </select>
              <small className="ch-hint">{t("channels.agentHint")}</small>
            </div>
          )}

          <div className="ch-actions">
            {ch.can_check && botToken?.set && (
              <button
                type="button"
                className="secondary"
                disabled={busy}
                onClick={check}
              >
                {t("channels.check")}
              </button>
            )}
            <button
              type="button"
              className="secondary"
              disabled={busy || status !== "ok"}
              title={status === "ok" ? undefined : t("channels.testNeedRun")}
              onClick={test}
            >
              {t("channels.test")}
            </button>
            {!internal && (
              <button
                type="button"
                disabled={busy || mode === "save"}
                onClick={save}
              >
                {saveTurnsOn ? t("channels.saveOff") : t("channels.saveOn")}
              </button>
            )}
          </div>
        </>
      )}
      {!ch.available && (
        <p className="muted conn-desc">{t("channels.unavailableHelp")}</p>
      )}
    </div>
  );
}

/** On a phone the code goes to another app by hand: one press copies the whole line. */
function CopyCode({ text }: { text: string }) {
  const { t } = useTranslation();
  const [done, setDone] = useState(false);
  return (
    <button
      type="button"
      className="secondary btn-sm"
      onClick={() => {
        void copyText(text).then(setDone);
      }}
    >
      {done ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
      {done ? t("channels.copied") : t("channels.phone.copyCode")}
    </button>
  );
}
