// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Chatbot page (v0.0.3 Đợt 3, 3A + 3B).
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import "../../i18n";
import { setCsrfToken } from "../../api";
import i18n from "../../i18n";
import { asPhone, asTurningPhone, PhoneScreen } from "../../test-phone";
import { answerConfirm, jsonResponse, routedFetch } from "../../test-utils";
import type {
  Account,
  Bot,
  Conversation,
  ConversationDetail,
  InboxMessage,
} from "./api";
import { noteStep } from "../../ui/layers";
import { nameNote } from "./InfoPanel";
import { ChatbotsPage } from "./ChatbotsPage";

let accountNote = "";

const ACCOUNT: Account = {
  id: "acc_000000000001",
  channel: "telegram",
  channel_name: "Telegram",
  label: "Shop",
  external_id: "shop_bot",
  bot_id: null,
  last_error: "",
  last_ok_at: null,
  created_at: "2026-12-06T10:00:00Z",
};

function bot(extra: Partial<Bot> = {}): Bot {
  return {
    id: "bot_000000000001",
    slug: "nhi",
    folder: "chatbot/nhi",
    name: "Nhi",
    icon: "headset",
    agent_slug: "tu-van",
    enabled: false,
    audience: "nhom",
    reply_when: "mention",
    level: "suggest",
    level_name: "Chỉ đọc",
    groups: [],
    people: [],
    blocked: [],
    skip_labels: [],
    hours: {},
    yield_minutes: null,
    quiet_wait_s: 5,
    group_typing: true,
    avatar_hint: true,
    customer_profile: true,
    accept_friends: false,
    use_guide: false,
    send_links: false,
    judge_aliases: [],
    judge_trainers: [],
    account_ids: [],
    pending: 1,
    stuck: 0,
    created_at: null,
    updated_at: null,
    ...extra,
  };
}

const CONV: Conversation = {
  id: 7,
  account_id: ACCOUNT.id,
  account_label: "Shop",
  channel: "telegram",
  channel_name: "Telegram",
  bot_id: "bot_000000000001",
  bot_name: "Nhi",
  chat_id: "42",
  chat_type: "private",
  title: "Chị Lan",
  preview: "Còn hàng size M không?",
  last_at: "2026-12-06T10:00:00Z",
  last_direction: "in",
  unread: 1,
  pinned: false,
  hidden: false,
  blocked: false,
  mode: "ai",
  waiting: true,
  who: "you",
  who_code: "waiting",
  has_draft: false,
  phone: "",
  tags: [],
};

const DETAIL: ConversationDetail = {
  ...CONV,
  note: "",
  draft: null,
  profile: {},
  pins: [
    {
      id: 9,
      text: "Khách cần báo giá trước thứ Sáu",
      at: "2026-12-06T10:00:00Z",
      direction: "in",
      sender_name: "Chị Lan",
    },
    {
      id: 8,
      text: "Giá sỉ từ 10 cái",
      at: "2026-12-05T10:00:00Z",
      direction: "owner",
      sender_name: "",
    },
  ],
  ai_allowed: true,
  pending: false,
};

const MESSAGE: InboxMessage = {
  id: 1,
  direction: "in",
  sender_id: "42",
  sender_name: "Chị Lan",
  text: "Còn hàng size M không?",
  kind: "text",
  error: "",
  skip_reason: "",
  skip_label: "",
  pinned: false,
  at: "2026-12-06T10:00:00Z",
};

const PERIOD = {
  customer: 12,
  ai: 9,
  owner: 2,
  chats: 4,
  wait_avg_s: 90,
  by_bot: { bot_000000000001: { ai: 9, owner: 2 } },
  by_channel: { telegram: { customer: 12, ai: 9, owner: 2 } },
  truncated: false,
};

let api: ReturnType<typeof routedFetch>;
const posted: { path: string; body: unknown }[] = [];

beforeEach(async () => {
  posted.length = 0;
  const record = (path: string, reply: unknown) => (init?: RequestInit) => {
    posted.push({ path, body: JSON.parse(String(init?.body ?? "{}")) });
    return jsonResponse(200, reply);
  };
  api = routedFetch({
    "GET /api/chatbots": () =>
      jsonResponse(200, {
        bots: [bot()],
        accounts: [{ ...ACCOUNT, note: accountNote }],
      }),
    "GET /api/agents": () =>
      jsonResponse(200, {
        agents: [
          {
            slug: "tu-van",
            name: "Tư vấn viên",
            role: "",
            skills: [],
            tags: [],
            provider: "",
            model: "",
            files: 0,
            links: 0,
          },
        ],
        tags: [],
        core: {},
      }),
    "GET /api/chatbots-accounts/zalo": () => jsonResponse(200, []),
    "GET /api/meta": () =>
      jsonResponse(200, {
        redirect_url: null,
        privacy_url: null,
        app_id: null,
        pages: [],
      }),
    "GET /api/chatbots-accounts/messenger/webhook": () =>
      jsonResponse(200, {
        url: "https://eve.example/webhooks/chatbot/messenger/hook",
        verify_token: "verify-123",
        events: ["messages"],
      }),
    "POST /api/chatbots": record("create", bot()),
    "POST /api/chatbots/bot_000000000001/enabled": record(
      "enabled",
      bot({ enabled: true }),
    ),
    "GET /api/chatbots/bot_000000000001/chats?pending=true": () =>
      jsonResponse(200, [
        {
          account_id: ACCOUNT.id,
          chat_id: "-100",
          chat_type: "group",
          title: "Đại lý",
          pending: true,
          pending_count: 3,
          ignored: false,
          allowed: false,
          blocked: false,
          last_customer_at: null,
          last_bot_at: null,
        },
      ]),
    "GET /api/chatbots/bot_000000000001/events?kind=stuck&open_only=true": () =>
      jsonResponse(200, []),
    "POST /api/chatbots/bot_000000000001/allow": record("allow", bot()),
    "POST /api/chatbots/bot_000000000001/try": record("try", {
      status: "answer",
      reason: "",
      answer: "Dạ shop mở 8h",
      parts: ["Dạ shop mở 8h"],
      docs: ["chatbot/nhi/gio.md"],
    }),
    "GET /api/chatbots/bot_000000000001/judge": () =>
      jsonResponse(200, {
        active: true,
        stats: { decisions: 1, silent: 1, labeled: 0, cases: 0, lessons: 1 },
        decisions: [
          {
            id: 5,
            account_id: ACCOUNT.id,
            chat_id: "-100",
            at: "2026-12-06T10:00:00Z",
            text: "Áo thun còn size XL không?",
            sender: "Lan",
            sender_id: "555",
            sender_role: "new",
            level: "none",
            candidate: true,
            verdict: "silent",
            score: 0.5,
            threshold: 0.6,
            reason: "",
            code: "below_threshold",
            label: null,
            reaction: "",
          },
        ],
        trainers: [],
        aliases: [],
        lessons: [
          { id: 1, text: "Không chen chuyện riêng", source: "", at: "" },
        ],
        cases: [],
        tuning: {},
        profile: { text: "Đảm nhiệm:\n- tư vấn áo thun", by_owner: false },
        changes: [],
        last_review: null,
      }),
    "POST /api/chatbots/bot_000000000001/judge/label": record("label", {}),
    "POST /api/chatbots/bot_000000000001/judge/trainers": record(
      "trainers",
      bot(),
    ),
    "POST /api/chatbots-accounts": record("account", ACCOUNT),
    "GET /api/chatbot-inbox": () =>
      jsonResponse(200, {
        items: [CONV],
        total: 1,
        who_counts: { you: 1, ai: 0, owner: 0, log: 0 },
        you_total: 1,
        you_by_account: { [ACCOUNT.id]: 1 },
      }),
    "GET /api/chatbot-inbox/tags": () =>
      jsonResponse(200, [
        { id: 3, name: "Khách quen", color: "green", count: 2 },
      ]),
    "POST /api/chatbot-inbox/7/tags": record("chat-tag", null),
    "POST /api/chatbot-inbox/tags": record("tag-new", {
      id: 4,
      name: "Đại lý",
      color: "blue",
    }),
    "PATCH /api/chatbot-inbox/tags/3": record("tag-edit", null),
    "GET /api/chatbot-inbox/7": () => {
      const saved = posted.filter((p) => p.path === "note").at(-1)?.body as { note: string } | undefined;
      return jsonResponse(200, { ...DETAIL, note: saved?.note ?? DETAIL.note });
    },
    "GET /api/chatbot-inbox/7/messages": () => jsonResponse(200, [MESSAGE]),
    "GET /api/chatbot-inbox/7/agent": () => jsonResponse(200, []),
    "POST /api/chatbot-inbox/7/read": record("read", null),
    "POST /api/chatbot-inbox/7/contact": record("contact", {}),
    "POST /api/chatbot-inbox/7/pins": record("pins", null),
    "POST /api/chatbot-inbox/7/note": record("note", null),
    "POST /api/chatbot-inbox/7/reply": record("reply", { taken_over: true }),
    "GET /api/chatbot-inbox/channels": () =>
      jsonResponse(200, [
        {
          id: ACCOUNT.id,
          channel: "telegram",
          channel_name: "Telegram",
          label: "Shop",
          bot_id: "",
          bot_name: "",
          bot_enabled: false,
          no_bot: false,
          chats: 3,
          needs_you: 1,
          last_error: "",
        },
      ]),
    [`POST /api/chatbot-inbox/channels/${ACCOUNT.id}/no-bot`]: record(
      "no-bot",
      null,
    ),
    "GET /api/chatbot-inbox/insights": () =>
      jsonResponse(200, {
        days: 7,
        now: PERIOD,
        before: { ...PERIOD, customer: 5, wait_avg_s: null },
        needs_you: 1,
        bot_names: { bot_000000000001: "Nhi" },
      }),
  });
  vi.stubGlobal("fetch", api.fn);
  setCsrfToken("tok");
  await i18n.changeLanguage("vi");
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function page(path = "/chatbots") {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <ChatbotsPage />
    </MemoryRouter>,
  );
}

describe("ChatbotsPage", () => {
  it("lists bots, turns one on, allows a waiting group and tries a question", async () => {
    const user = userEvent.setup();
    page("/chatbots?tab=bots");
    expect(
      await screen.findByRole("heading", { name: "Nhi" }),
    ).toBeInTheDocument();
    expect(screen.getByText("1 cuộc chat chờ cho phép")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Bật bot" }));
    await waitFor(() =>
      expect(posted.find((p) => p.path === "enabled")?.body).toEqual({
        on: true,
      }),
    );
    await user.click(
      screen.getByRole("button", { name: /Thử · Chờ cho phép/ }),
    );
    expect(await screen.findByText(/Đại lý/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cho phép" }));
    await waitFor(() =>
      expect(posted.find((p) => p.path === "allow")?.body).toEqual({
        chat_ids: ["-100"],
        on: true,
      }),
    );
    await user.type(
      screen.getByRole("textbox", { name: "Nhập câu một khách có thể hỏi" }),
      "Mấy giờ mở cửa?",
    );
    await user.click(screen.getByRole("button", { name: "Thử" }));
    expect(await screen.findByText("Dạ shop mở 8h")).toBeInTheDocument();
    expect(
      screen.getByText("Tài liệu đã dùng: chatbot/nhi/gio.md"),
    ).toBeInTheDocument();
  });

  it("names the permission level of a bot in the page's language (QA6-008)", async () => {
    await i18n.changeLanguage("en");
    page("/chatbots?tab=bots");
    expect(await screen.findByText("Read only")).toBeInTheDocument();
    expect(screen.queryByText("Chỉ đọc")).toBeNull();
    await i18n.changeLanguage("vi");
  });

  it("opens the Bộ phán xử, labels a silence and makes a bot owner", async () => {
    const user = userEvent.setup();
    page("/chatbots?tab=bots");
    await user.click(await screen.findByRole("button", { name: "Bộ phán xử" }));
    expect(
      await screen.findByText("Áo thun còn size XL không?"),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Chưa đủ chắc · điểm 0.50 \/ ngưỡng 0.60/),
    ).toBeInTheDocument();
    expect(screen.getByText("Không chen chuyện riêng")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Sai" }));
    await waitFor(() =>
      expect(posted.find((p) => p.path === "label")?.body).toEqual({
        decision_id: 5,
        thumb: "down",
      }),
    );
    await user.click(screen.getByRole("button", { name: "Đặt làm chủ bot" }));
    await waitFor(() =>
      expect(posted.find((p) => p.path === "trainers")?.body).toEqual({
        sender_id: "555",
        on: true,
      }),
    );
  });

  it("needs the risk tick for Toàn quyền before creating", async () => {
    const user = userEvent.setup();
    page("/chatbots?tab=bots");
    await user.click(await screen.findByRole("button", { name: "Tạo bot" }));
    const form = screen.getByRole("form", { name: "Bot mới" });
    await user.type(
      within(form).getByRole("textbox", { name: "Tên bot" }),
      "Mai",
    );
    await user.click(within(form).getByRole("radio", { name: /Toàn quyền/ }));
    await user.click(within(form).getByRole("button", { name: "Tạo bot" }));
    expect(
      await within(form).findByText(
        "Cần đánh dấu xác nhận rủi ro cho mức quyền hoặc phạm vi này.",
      ),
    ).toBeInTheDocument();
    expect(posted.find((p) => p.path === "create")).toBeUndefined();
    await user.click(
      within(form).getByRole("checkbox", { name: /Tôi hiểu rủi ro/ }),
    );
    await user.click(within(form).getByRole("button", { name: "Tạo bot" }));
    await waitFor(() =>
      expect(posted.find((p) => p.path === "create")).toBeDefined(),
    );
    const body = posted.find((p) => p.path === "create")?.body as Record<
      string,
      unknown
    >;
    expect(body).toMatchObject({
      name: "Mai",
      agent_slug: "tu-van",
      level: "full",
      risk_ack: true,
      hours: {},
      clear_yield: true,
    });
  });

  it("offers the Eve guide per bot, off by default, and saves it when ticked", async () => {
    const user = userEvent.setup();
    page("/chatbots?tab=bots");
    await user.click(await screen.findByRole("button", { name: "Tạo bot" }));
    const form = screen.getByRole("form", { name: "Bot mới" });
    await user.type(
      within(form).getByRole("textbox", { name: "Tên bot" }),
      "Mai",
    );
    const guide = within(form).getByRole("checkbox", {
      name: /Dùng tài liệu hướng dẫn Eve để trả lời/,
    });
    expect(guide).not.toBeChecked();
    expect(
      within(form).getByText(/Chỉ bật cho chatbot hỗ trợ khách hàng của chính/),
    ).toBeInTheDocument();
    // QA4-04: no switch for something no code does (what is stored stays as it is).
    expect(within(form).queryByRole("checkbox", { name: /ảnh đại diện/ })).toBeNull();
    await user.click(within(form).getByRole("button", { name: "Tạo bot" }));
    await waitFor(() =>
      expect(posted.find((p) => p.path === "create")).toBeDefined(),
    );
    expect(posted.find((p) => p.path === "create")?.body).toMatchObject({
      use_guide: false,
    });
    expect(posted.find((p) => p.path === "create")?.body).not.toHaveProperty("avatar_hint");
    await waitFor(() =>
      expect(
        screen.queryByRole("form", { name: "Bot mới" }),
      ).not.toBeInTheDocument(),
    );
    posted.length = 0;
    await user.click(await screen.findByRole("button", { name: "Tạo bot" }));
    const again = screen.getByRole("form", { name: "Bot mới" });
    await user.type(
      within(again).getByRole("textbox", { name: "Tên bot" }),
      "Mai",
    );
    await user.click(
      within(again).getByRole("checkbox", {
        name: /Dùng tài liệu hướng dẫn Eve để trả lời/,
      }),
    );
    await user.click(within(again).getByRole("button", { name: "Tạo bot" }));
    await waitFor(() =>
      expect(posted.find((p) => p.path === "create")).toBeDefined(),
    );
    expect(posted.find((p) => p.path === "create")?.body).toMatchObject({
      use_guide: true,
    });
  });

  it("shows on the channel row why customer pictures are missing", async () => {
    accountNote = "Messenger: (#100) no permission";
    try {
      page("/chatbots?tab=channels");
      expect(
        await screen.findByText(
          "Chưa lấy được ảnh khách: Messenger: (#100) no permission",
        ),
      ).toBeInTheDocument();
    } finally {
      accountNote = "";
    }
  });

  it("adds a Telegram bot with a token that is not shown again", async () => {
    const user = userEvent.setup();
    page("/chatbots?tab=channels");
    expect(
      await screen.findByRole("heading", { name: "Shop" }),
    ).toBeInTheDocument();
    const form = screen.getByRole("form", { name: "Thêm bot Telegram" });
    const token = within(form).getByLabelText("Token từ @BotFather");
    expect(token).toHaveAttribute("type", "password");
    await user.type(token, "123:abc");
    await user.click(within(form).getByRole("button", { name: "Thêm" }));
    await waitFor(() =>
      expect(posted.find((p) => p.path === "account")?.body).toEqual({
        channel: "telegram",
        token: "123:abc",
        label: "",
      }),
    );
    await waitFor(() => expect(token).toHaveValue(""));
    await user.click(screen.getByRole("button", { name: "Zalo cá nhân" }));
    expect(
      screen.getByText(/Chưa có tài khoản Zalo cá nhân/),
    ).toBeInTheDocument();
  });

  it("adds a Messenger Page: shows what to paste in Meta, keeps both secrets write-only", async () => {
    const user = userEvent.setup();
    page("/chatbots?tab=channels");
    await screen.findByRole("heading", { name: "Shop" });
    await user.click(screen.getByRole("button", { name: "Messenger" }));
    const form = screen.getByRole("form", { name: "Thêm Page Messenger" });
    expect(
      await within(form).findByDisplayValue(
        "https://eve.example/webhooks/chatbot/messenger/hook",
      ),
    ).toHaveAttribute("readonly");
    expect(within(form).getByDisplayValue("verify-123")).toBeInTheDocument();
    const token = within(form).getByLabelText("Page access token");
    const secret = within(form).getByLabelText("App secret của ứng dụng Meta");
    expect(token).toHaveAttribute("type", "password");
    expect(secret).toHaveAttribute("type", "password");
    // UI-049: "Thêm" stays pressable and says which field is missing.
    await user.click(within(form).getByRole("button", { name: "Thêm" }));
    expect(token).toHaveAttribute("aria-invalid", "true");
    expect(within(form).getByText("Chưa nhập Page access token.")).toBeInTheDocument();
    expect(within(form).getByText("Chưa nhập App secret của ứng dụng Meta.")).toBeInTheDocument();
    expect(posted.find((p) => p.path === "account")).toBeUndefined();
    await user.type(token, "EAAB-token");
    await user.type(secret, "fakefakefakefakefakefakefakefake");
    await user.click(within(form).getByRole("button", { name: "Thêm" }));
    await waitFor(() =>
      expect(posted.find((p) => p.path === "account")?.body).toEqual({
        channel: "messenger",
        page_token: "EAAB-token",
        app_secret: "fakefakefakefakefakefakefakefake",
        label: "",
      }),
    );
    await waitFor(() => expect(token).toHaveValue(""));
    expect(secret).toHaveValue("");
  });

  it("opens on Hội thoại, shows who needs you and takes over with a reply", async () => {
    const user = userEvent.setup();
    page();
    const tab = await screen.findByRole("tab", { name: /Hội thoại/ });
    expect(tab).toHaveAttribute("aria-selected", "true");
    expect(
      await screen.findByLabelText("1 cuộc chat đang cần bạn"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("tab", { name: "Cần bạn (1)" }),
    ).toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    const chat = await screen.findByRole("region", { name: "Chị Lan" });
    expect(
      await within(chat).findByText("Còn hàng size M không?"),
    ).toBeInTheDocument();
    expect(
      within(chat).getByRole("switch", { name: /Cho bot trả lời/ }),
    ).toBeChecked();
    await waitFor(() =>
      expect(posted.find((p) => p.path === "read")?.body).toEqual({
        read: true,
      }),
    );
    await user.type(
      within(chat).getByRole("textbox", { name: "Nhập tin gửi khách" }),
      "Dạ còn ạ",
    );
    await user.click(within(chat).getByRole("button", { name: "Gửi" }));
    await waitFor(() =>
      expect(posted.find((p) => p.path === "reply")?.body).toEqual({
        text: "Dạ còn ạ",
      }),
    );
    expect(
      await within(chat).findByText("Đã tiếp quản: bot im ở cuộc chat này."),
    ).toBeInTheDocument();
  });

  it("shows each member's own picture beside their messages in a group, initials when there is none", async () => {
    const user = userEvent.setup();
    const saved = { type: DETAIL.chat_type, avatar: MESSAGE.sender_avatar };
    DETAIL.chat_type = "group";
    MESSAGE.sender_avatar = "/api/chatbot-inbox/7/member-avatar/42?v=1";
    try {
      page();
      await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
      const chat = await screen.findByRole("region", { name: "Chị Lan" });
      await within(chat).findByText("Còn hàng size M không?");
      const img = chat.querySelector(".ib-msg-avatar img");
      expect(img).not.toBeNull();
      expect(img?.getAttribute("src")).toContain("/member-avatar/42?v=1");
      // v0.1.22: a date pill above the day, only the time under the message (no date beside it).
      expect(chat.querySelector(".ib-day")?.textContent).toMatch(/06\/12\/2026$/);
      const time = chat.querySelector(".ib-msg-time time");
      expect(time?.textContent).toMatch(/^\d{2}:\d{2}$/);
      expect(chat.querySelector(".ib-sender")?.textContent).toBe("Chị Lan");
    } finally {
      DETAIL.chat_type = saved.type;
      MESSAGE.sender_avatar = saved.avatar;
    }
  });

  it("edits each customer fact in place behind its own pencil (v0.1.16 #9)", async () => {
    const user = userEvent.setup();
    window.localStorage.setItem("eve.chatbots.info", "1");
    page();
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    const chat = await screen.findByRole("region", { name: "Chị Lan" });
    const panel = await within(chat).findByRole("complementary", { name: "Thông tin" });
    // Two tabs: Thông tin first, then Bàn với Trợ lý; no Ghi chú tab any more.
    const tabs = within(panel).getAllByRole("tab").map((tab) => tab.textContent);
    expect(tabs).toEqual(["Thông tin", "Bàn với Trợ lý"]);
    // Three cards; each fact has its pencil shown without hovering.
    for (const title of ["Thông tin khách", "Hồ sơ khách hàng", "Ghi chú"])
      expect(within(panel).getByRole("heading", { name: title })).toBeInTheDocument();
    for (const field of ["Xưng hô", "Số điện thoại", "Email"])
      expect(within(panel).getByRole("button", { name: `Sửa ${field}` })).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();

    // Esc puts the old value back and saves nothing.
    await user.click(within(panel).getByRole("button", { name: "Sửa Email" }));
    await user.type(within(panel).getByRole("textbox", { name: "Email" }), "x@y.vn{Escape}");
    expect(within(panel).queryByRole("textbox", { name: "Email" })).toBeNull();
    expect(posted.find((p) => p.path === "contact")).toBeUndefined();

    // Enter saves only that field.
    await user.click(within(panel).getByRole("button", { name: "Sửa Xưng hô" }));
    await user.type(within(panel).getByRole("textbox", { name: "Xưng hô" }), "chị{Enter}");
    await waitFor(() =>
      expect(posted.find((p) => p.path === "contact")?.body).toEqual({ xung_ho: "chị" }),
    );
    await waitFor(() => expect(within(panel).queryByRole("textbox", { name: "Xưng hô" })).toBeNull());

    // The name has its pencil too (v0.1.16 #7); it is sent alone.
    await user.click(within(panel).getByRole("button", { name: "Sửa Tên" }));
    const nameBox = within(panel).getByRole("textbox", { name: "Tên" });
    await user.clear(nameBox);
    await user.type(nameBox, "Lan khách sỉ{Enter}");
    await waitFor(() =>
      expect(posted.filter((p) => p.path === "contact").at(-1)?.body).toEqual({ name: "Lan khách sỉ" }),
    );
    window.localStorage.removeItem("eve.chatbots.info");
  });

  it("says where an edited name lives and whether it reached Zalo (v0.1.16 #7)", () => {
    const t = (key: string) => key.split(".").at(-1) ?? key;
    expect(nameNote({ name_owner: "", name_sync: "local" }, t)).toBeUndefined();
    // A name that reached Zalo has no caption (v0.1.18).
    expect(nameNote({ name_owner: "Lan", name_sync: "zalo" }, t)).toBeUndefined();
    expect(nameNote({ name_owner: "Lan", name_sync: "local", name_sync_reason: "not_friend" }, t)).toBe("notFriend");
    expect(nameNote({ name_owner: "Lan", name_sync: "local", name_sync_reason: "channel" }, t)).toBe("local");
    expect(nameNote({ name_owner: "", name_sync: "pending" }, t)).toBe("pending");
    expect(nameNote({ name_owner: "Lan", name_sync: "failed" }, t)).toBe("failed");
  });

  it("saves the customer profile by itself while typing (v0.1.16 #10)", async () => {
    const user = userEvent.setup();
    window.localStorage.setItem("eve.chatbots.info", "1");
    page();
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    const chat = await screen.findByRole("region", { name: "Chị Lan" });
    const panel = await within(chat).findByRole("complementary", { name: "Thông tin" });
    const box = within(panel).getByRole("textbox", { name: "Hồ sơ khách hàng" });
    await user.type(box, "Khách quen");
    // Nothing is sent while the owner is still typing.
    expect(posted.find((p) => p.path === "contact")).toBeUndefined();
    await waitFor(
      () => expect(posted.find((p) => p.path === "contact")?.body).toEqual({ notes: "Khách quen" }),
      { timeout: 3000 },
    );
    expect(await within(panel).findByText("Đã tự lưu")).toBeInTheDocument();
    // Leaving the box with nothing new sends nothing again.
    await user.tab();
    expect(posted.filter((p) => p.path === "contact")).toHaveLength(1);
    window.localStorage.removeItem("eve.chatbots.info");
  });

  it("keeps the last keys of the profile when the panel goes, tabs follow the arrow keys, (i) opens on a press (v0.1.16 QA)", async () => {
    const user = userEvent.setup();
    window.localStorage.setItem("eve.chatbots.info", "1");
    page();
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    const chat = await screen.findByRole("region", { name: "Chị Lan" });
    const panel = await within(chat).findByRole("complementary", { name: "Thông tin" });
    // The (i) of the profile is a button that shows its text, also on a phone.
    await user.click(within(panel).getByRole("button", { name: "Hồ sơ khách hàng là gì?" }));
    expect(within(panel).getByText(/Bot đọc hồ sơ này/)).toHaveClass("toggletip-bubble");
    await user.keyboard("{Escape}");
    // Typed, then the tab changes at once (no blur from a click elsewhere): the text is still saved.
    await user.type(within(panel).getByRole("textbox", { name: "Hồ sơ khách hàng" }), "Khách sỉ");
    const infoTab = within(panel).getByRole("tab", { name: "Thông tin" });
    infoTab.focus();
    await user.keyboard("{ArrowRight}");
    expect(within(panel).getByRole("tab", { name: "Bàn với Trợ lý" })).toHaveAttribute("aria-selected", "true");
    expect(within(panel).getByRole("tab", { name: "Bàn với Trợ lý" })).toHaveFocus();
    expect(within(panel).getByRole("tabpanel")).toBeInTheDocument();
    await waitFor(() =>
      expect(posted.find((p) => p.path === "contact")?.body).toEqual({ notes: "Khách sỉ" }),
    );
    window.localStorage.removeItem("eve.chatbots.info");
  });

  it("talks it over with the assistant in its own tab: starters fill the box, never send (v0.1.16 #4 #5)", async () => {
    const user = userEvent.setup();
    window.localStorage.setItem("eve.chatbots.info", "1");
    page();
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    const chat = await screen.findByRole("region", { name: "Chị Lan" });
    const panel = await within(chat).findByRole("complementary", { name: "Thông tin" });
    await user.click(within(panel).getByRole("tab", { name: "Bàn với Trợ lý" }));
    expect(await within(panel).findByText(/Không gì ở đây được gửi cho khách/)).toBeInTheDocument();
    const starters = within(within(panel).getByRole("group", { name: "Gợi ý câu hỏi" }))
      .getAllByRole("button")
      .map((b) => b.textContent);
    expect(starters).toEqual(["Nên xử lý sao?", "Vì sao bot nói vậy?", "Soạn tin chốt", "Dạy bot"]);
    await user.click(within(panel).getByRole("button", { name: "Soạn tin chốt" }));
    expect(within(panel).getByRole("textbox", { name: "Hỏi Trợ lý" })).toHaveValue(
      "Soạn giúp một tin nhắn chốt cho khách này.",
    );
    expect(posted.find((p) => p.path === "agent")).toBeUndefined();
    window.localStorage.removeItem("eve.chatbots.info");
  });

  it("shows pinned messages on top of the conversation like Zalo: a card, the newest first, the rest on request, unpin in its menu", async () => {
    const user = userEvent.setup();
    window.localStorage.setItem("eve.chatbots.info", "1");
    page();
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    const chat = await screen.findByRole("region", { name: "Chị Lan" });
    const panel = await within(chat).findByRole("complementary", {
      name: "Thông tin",
    });
    const first = await within(chat).findByText(
      "Chị Lan: Khách cần báo giá trước thứ Sáu",
    );
    // On the conversation, no longer in the Ghi chú tab.
    expect(panel).not.toContainElement(first);
    expect(within(panel).queryByText("Tin đã ghim")).toBeNull();
    expect(within(chat).getByText("Tin nhắn")).toBeInTheDocument();
    expect(within(chat).queryByText(/Giá sỉ từ 10 cái/)).toBeNull();
    await user.click(
      within(chat).getByRole("button", { name: "Xem thêm 1 tin ghim" }),
    );
    expect(within(chat).getByText("Bạn: Giá sỉ từ 10 cái")).toBeInTheDocument();
    const card = first.closest<HTMLElement>(".ib-pincard");
    if (!card) throw new Error("no pin card");
    await user.click(
      within(card).getByRole("button", { name: "Thao tác với tin ghim" }),
    );
    await user.click(
      within(card).getByRole("menuitem", { name: "Bỏ ghim tin" }),
    );
    await waitFor(() =>
      expect(posted.find((p) => p.path === "pins")?.body).toEqual({
        message_id: 9,
        on: false,
      }),
    );
    window.localStorage.removeItem("eve.chatbots.info");
  });

  it("shows and hides the Thông tin panel with the button at the corner", async () => {
    const user = userEvent.setup();
    window.localStorage.setItem("eve.chatbots.info", "0");
    page();
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    const chat = await screen.findByRole("region", { name: "Chị Lan" });
    expect(
      within(chat).queryByRole("button", { name: "Thông tin" }),
    ).not.toBeInTheDocument();
    const toggle = within(chat).getByRole("button", {
      name: "Ẩn hoặc hiện bảng Thông tin",
    });
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    expect(
      within(chat).queryByRole("complementary", { name: "Thông tin" }),
    ).not.toBeInTheDocument();
    await user.click(toggle);
    expect(
      await within(chat).findByRole("complementary", { name: "Thông tin" }),
    ).toBeInTheDocument();
    expect(window.localStorage.getItem("eve.chatbots.info")).toBe("1");
    await user.click(toggle);
    expect(
      within(chat).queryByRole("complementary", { name: "Thông tin" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("tab", { name: /Chỉ ghi lại/ }),
    ).not.toBeInTheDocument();
    window.localStorage.removeItem("eve.chatbots.info");
  });

  it("sets a tag like Zalo: tag button under the name, Phân loại filter, manage dialog", async () => {
    const user = userEvent.setup();
    page();
    // the filter sits on the same row as the pills and the old tag drop-down is gone
    const pill = await screen.findByRole("tab", { name: /Cần bạn/ });
    const filter = screen.getByRole("button", { name: /Phân loại/ });
    expect(pill.closest(".ib-whorow")).toBe(filter.closest(".ib-whorow"));
    expect(pill.closest(".ib-whorow")).not.toBeNull();
    expect(screen.queryByRole("combobox", { name: "Mọi thẻ" })).toBeNull();
    // chats the owner took over stay in "Tất cả": no filter of their own (owner 22/12)
    expect(screen.queryByRole("tab", { name: /Bạn xử lý/ })).toBeNull();
    expect(
      screen.getByRole("tab", { name: /A\.I\. xử lý/ }),
    ).toBeInTheDocument();
    await user.click(filter);
    await user.click(
      await screen.findByRole("checkbox", { name: /Khách quen/ }),
    );
    await waitFor(() =>
      expect(
        api.fn.mock.calls.some(([u]) => String(u).includes("tags=3")),
      ).toBe(true),
    );
    // the tag button of the open chat
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    const chat = await screen.findByRole("region", { name: "Chị Lan" });
    await user.click(
      within(chat).getByRole("button", { name: "Gắn thẻ phân loại" }),
    );
    await user.click(
      await screen.findByRole("menuitemcheckbox", { name: /Khách quen/ }),
    );
    await waitFor(() =>
      expect(posted.find((p) => p.path === "chat-tag")?.body).toEqual({
        tag_id: 3,
        on: true,
      }),
    );
    // Quản lý thẻ phân loại: rename and add (the tag menu is still open)
    await user.click(
      await screen.findByRole("menuitem", { name: "Quản lý thẻ phân loại" }),
    );
    const dialog = await screen.findByRole("dialog", {
      name: "Quản lý thẻ phân loại",
    });
    const name = within(dialog).getByDisplayValue("Khách quen");
    await user.clear(name);
    await user.type(name, "Khách VIP");
    await user.tab();
    await waitFor(() =>
      expect(posted.find((p) => p.path === "tag-edit")?.body).toEqual({
        name: "Khách VIP",
      }),
    );
    await user.type(
      within(dialog).getByRole("textbox", { name: "Thẻ mới" }),
      "Đại lý",
    );
    await user.click(within(dialog).getByRole("button", { name: "Thêm thẻ" }));
    await waitFor(() =>
      expect(posted.find((p) => p.path === "tag-new")?.body).toMatchObject({
        name: "Đại lý",
      }),
    );
  });

  it("keeps the chat actions in a drop-down menu behind the three-dot button of the list row", async () => {
    const user = userEvent.setup();
    page();
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    const chat = await screen.findByRole("region", { name: "Chị Lan" });
    // v0.1.6: no longer in the open chat's header, but in the row of the list (shown on hover).
    expect(within(chat).queryByRole("button", { name: "Thêm thao tác" })).toBeNull();
    const row = screen.getByRole("button", { name: /Chị Lan/ }).closest("li") as HTMLElement;
    await user.click(within(row).getByRole("button", { name: "Thêm thao tác" }));
    const menu = await within(row).findByRole("menu", {
      name: "Thêm thao tác",
    });
    for (const name of ["Ghim", "Ẩn", "Chặn", "Xuất JSON"])
      expect(within(menu).getByRole("menuitem", { name })).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(within(row).queryByRole("menu")).toBeNull();
  });

  it("lets the list be widened with the bar beside it, and keeps the width", async () => {
    const user = userEvent.setup();
    window.localStorage.removeItem("eve.chatbots.listWidth");
    const { container } = page();
    const bar = await screen.findByRole("separator");
    const grid = container.querySelector(".ib-page") as HTMLElement;
    expect(grid.style.getPropertyValue("--ib-list-w")).toBe("450px");
    bar.focus();
    await user.keyboard("{ArrowRight}{ArrowRight}");
    expect(grid.style.getPropertyValue("--ib-list-w")).toBe("498px");
    expect(window.localStorage.getItem("eve.chatbots.listWidth")).toBe("498");
    await user.keyboard("{End}");
    expect(grid.style.getPropertyValue("--ib-list-w")).toBe("720px");
    await user.keyboard("{Home}");
    expect(grid.style.getPropertyValue("--ib-list-w")).toBe("240px");
    await user.dblClick(bar);
    expect(grid.style.getPropertyValue("--ib-list-w")).toBe("450px");
    window.localStorage.removeItem("eve.chatbots.listWidth");
  });

  it("shows the Thống kê figures next to the period before", async () => {
    page("/chatbots?tab=stats");
    expect(await screen.findByText("Đang cần bạn")).toBeInTheDocument();
    expect(screen.getAllByText("12").length).toBeGreaterThan(0);
    expect(screen.getAllByLabelText("kỳ trước: 5").length).toBeGreaterThan(0);
    expect(screen.getByText("2 phút")).toBeInTheDocument();
    expect(screen.getAllByTitle("kỳ trước: -").length).toBeGreaterThan(0);
    const byChannel = screen.getByRole("table", { name: "Theo kênh" });
    expect(within(byChannel).getByText("Telegram")).toBeInTheDocument();
    const byBot = screen.getByRole("table", { name: "Theo bot" });
    expect(within(byBot).getByText("Nhi")).toBeInTheDocument();
  });

  it("marks a channel without a bot as Không cần bot", async () => {
    const user = userEvent.setup();
    page("/chatbots?tab=channels");
    expect(
      await screen.findByText("3 cuộc chat · 1 cần bạn"),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("checkbox", { name: /Không cần bot/ }));
    await waitFor(() =>
      expect(posted.find((p) => p.path === "no-bot")?.body).toEqual({
        on: true,
      }),
    );
  });
});

describe("Hộp thư: ảnh và tệp (v0.1.25)", () => {
  const withZalo = async (run: () => Promise<void>) => {
    const saved = DETAIL.channel;
    DETAIL.channel = "zalo_personal";
    try {
      await run();
    } finally {
      DETAIL.channel = saved;
    }
  };

  it("shows a picture inside the bubble and a file as a card with a download link", async () => {
    const user = userEvent.setup();
    api.queue(
      "GET /api/chatbot-inbox/7/messages",
      jsonResponse(200, [
        {
          ...MESSAGE,
          id: 11,
          text: "[photo] https://f65-zpg-r.zdn.vn/jpg/1/a.jpg",
          kind: "image",
          media: { kind: "image", src: "/api/chatbot-inbox/7/media/11", name: "", caption: "" },
        },
        {
          ...MESSAGE,
          id: 12,
          text: "Giá đây ạ",
          kind: "image",
          media: { kind: "image", src: "/api/chatbot-inbox/7/media/12", name: "", caption: "Giá đây ạ" },
        },
        {
          ...MESSAGE,
          id: 13,
          direction: "owner",
          text: "bao-gia.pdf",
          kind: "file",
          media: { kind: "file", src: "/api/chatbot-inbox/7/media/13", name: "bao-gia.pdf", caption: "" },
        },
      ]),
    );
    page();
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    const chat = await screen.findByRole("region", { name: "Chị Lan" });
    const photo = await within(chat).findByRole("img", { name: "Ảnh" });
    expect(photo.getAttribute("src")).toBe("/api/chatbot-inbox/7/media/11");
    expect(photo.closest("a")?.getAttribute("target")).toBe("_blank");
    expect(photo.closest("a")?.getAttribute("rel")).toContain("noopener");
    // The link line of a picture is not shown; its words are.
    expect(within(chat).queryByText(/zdn\.vn/)).toBeNull();
    expect(within(chat).getByRole("img", { name: "Giá đây ạ" })).toBeInTheDocument();
    expect(within(chat).getByText("Giá đây ạ")).toBeInTheDocument();
    expect(within(chat).getByText("bao-gia.pdf")).toBeInTheDocument();
    const download = within(chat).getByRole("link", { name: "Tải về bao-gia.pdf" });
    expect(download.getAttribute("href")).toBe("/api/chatbot-inbox/7/media/13?download=1");
    // A picture that cannot be loaded says so instead of a broken icon.
    fireEvent.error(photo);
    expect(await within(chat).findByText("Không tải được ảnh")).toBeInTheDocument();
  });

  it("tells a file, a place and a sticker in words, never the raw kind (QA4-09)", async () => {
    const user = userEvent.setup();
    const map = "https://www.google.com/maps?q=10.77690,106.70090";
    const rows = [
      { ...MESSAGE, id: 21, kind: "file", text: "" },
      { ...MESSAGE, id: 22, kind: "file", text: "hop-dong.pdf" },
      { ...MESSAGE, id: 23, kind: "location", text: map },
      { ...MESSAGE, id: 24, kind: "location", text: "https://vi-du.test/maps?q=1,2" },
      { ...MESSAGE, id: 25, kind: "sticker", text: "[sticker]" },
      { ...MESSAGE, id: 26, kind: "sth_new", text: "" },
      { ...MESSAGE, id: 27, kind: "file", text: "", direction: "owner" as const },
    ];
    api.queue("GET /api/chatbot-inbox/7", jsonResponse(200, { ...DETAIL, channel: "messenger" }));
    api.queue("GET /api/chatbot-inbox/7/messages", jsonResponse(200, rows));
    page();
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    const chat = await screen.findByRole("region", { name: "Chị Lan" });
    expect(await within(chat).findAllByText("Khách gửi một tệp")).toHaveLength(2);
    expect(within(chat).getAllByText("Mở trong hộp thư của Page để xem")).toHaveLength(2);
    expect(within(chat).getByText("hop-dong.pdf")).toBeInTheDocument();
    expect(within(chat).getAllByText("Khách gửi vị trí")).toHaveLength(2);
    // Only the address Eve itself writes becomes a link.
    const link = within(chat).getByRole("link", { name: "Mở bản đồ" });
    expect(link).toHaveAttribute("href", map);
    expect(link.getAttribute("rel")).toContain("noopener");
    expect(within(chat).getByText("https://vi-du.test/maps?q=1,2").closest("a")).toBeNull();
    expect(within(chat).getByText("Nhãn dán")).toBeInTheDocument();
    expect(within(chat).getByText("Tin không có chữ")).toBeInTheDocument();
    expect(within(chat).getByText("Tệp đính kèm")).toBeInTheDocument();
    expect(within(chat).queryByText(/^\[/)).toBeNull();
  });

  it("sends an answer of the bot that did not go out again, and says why when it fails again (QA4-06)", async () => {
    const user = userEvent.setup();
    const failed = { error: "Messenger: cannot reach Meta (ConnectError)" };
    const rows = [
      { ...MESSAGE, id: 30 },
      { ...MESSAGE, id: 31, direction: "out" as const, text: "Còn ạ", ...failed },
      { ...MESSAGE, id: 32, direction: "owner" as const, text: "Tin của chủ", ...failed },
    ];
    api.queue("GET /api/chatbot-inbox/7/messages", jsonResponse(200, rows));
    const path = "POST /api/chatbot-inbox/7/messages/31/resend";
    api.queue(
      path,
      jsonResponse(409, {
        error: {
          code: "inbox_action",
          message: "the message was not sent",
          details: { reason: "send_failed" },
        },
      }),
    );
    api.queue(
      path,
      jsonResponse(404, { error: { code: "not_found", message: "no failed message of the bot here" } }),
    );
    api.queue(path, new Response(null, { status: 204 }));
    page();
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    const chat = await screen.findByRole("region", { name: "Chị Lan" });
    // Only on the bot's own message: what the owner typed is theirs to send.
    const again = await within(chat).findByRole("button", { name: "Gửi lại" });
    await user.click(again);
    expect(await screen.findByText(/Tin chưa gửi được tới khách/)).toBeInTheDocument();
    await user.click(again);
    expect(await screen.findByText(/Tin này đã gửi tới khách rồi/)).toBeInTheDocument();
    await user.click(again);
    expect(await screen.findByText("Đã gửi lại cho khách.")).toBeInTheDocument();
    // Read again: the message went out, nothing more to press.
    await waitFor(() =>
      expect(within(chat).queryByRole("button", { name: "Gửi lại" })).toBeNull(),
    );
  });

  it("tells waiting, unknown and out-of-date answers apart (RQA4-03, RQA4-05)", async () => {
    const user = userEvent.setup();
    const out = { ...MESSAGE, direction: "out" as const };
    const unknown = "it is not known whether the message went out";
    const rows = [
      { ...out, id: 30, text: "Câu cũ", error: "Zalo cá nhân: internal", can_resend: false },
      { ...out, id: 31, text: "Còn ạ", error: unknown, can_resend: true },
      { ...out, id: 32, text: "Giá 50k", error: "sending", can_resend: false },
    ];
    api.queue("GET /api/chatbot-inbox/7/messages", jsonResponse(200, rows));
    api.queue("POST /api/chatbot-inbox/7/messages/31/resend", new Response(null, { status: 204 }));
    page();
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    const chat = await screen.findByRole("region", { name: "Chị Lan" });
    expect(await within(chat).findByText("Đang chờ tới lượt gửi")).toBeInTheDocument();
    expect(within(chat).getByText("Chưa rõ đã gửi hay chưa")).toBeInTheDocument();
    expect(within(chat).getAllByText(/^Không gửi được/)).toHaveLength(1);
    // Only the one that may never have arrived has the button, and it asks first.
    const again = within(chat).getByRole("button", { name: "Gửi lại" });
    const ask = answerConfirm(false, true);
    await user.click(again);
    expect(ask).toHaveBeenCalledTimes(1);
    expect(screen.queryByText("Đã gửi lại cho khách.")).toBeNull();
    await user.click(again);
    expect(await screen.findByText("Đã gửi lại cho khách.")).toBeInTheDocument();
  });

  it("plays a video and a voice message, shows an album, and says when a file is gone", async () => {
    const user = userEvent.setup();
    const src = "/api/chatbot-inbox/7/media";
    const file = (kind: string, path: string, state: string, caption = "") => ({
      kind,
      src: path,
      name: "",
      caption,
      state,
    });
    api.queue(
      "GET /api/chatbot-inbox/7/messages",
      jsonResponse(200, [
        {
          ...MESSAGE,
          id: 21,
          text: "Hai ảnh lỗi",
          kind: "image",
          media: file("image", `${src}/21?n=0`, "ready"),
          more: [file("image", `${src}/21?n=1`, "ready", "Hai ảnh lỗi")],
        },
        { ...MESSAGE, id: 22, text: "[video]", kind: "video", media: file("video", `${src}/22?n=0`, "pending"), more: [] },
        { ...MESSAGE, id: 23, text: "[voice]", kind: "voice", media: file("audio", `${src}/23?n=0`, "ready"), more: [] },
        { ...MESSAGE, id: 24, text: "[photo]", kind: "photo", media: file("image", "", "expired"), more: [] },
        { ...MESSAGE, id: 25, text: "[video]", kind: "video", media: file("video", "", "failed"), more: [] },
      ]),
    );
    page();
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    const chat = await screen.findByRole("region", { name: "Chị Lan" });
    expect(await within(chat).findByRole("img", { name: "Hai ảnh lỗi" })).toBeInTheDocument();
    expect(within(chat).getByRole("img", { name: "Ảnh" }).getAttribute("src")).toBe(`${src}/21?n=0`);
    const video = within(chat).getByLabelText("Video");
    expect(video.getAttribute("src")).toBe(`${src}/22?n=0`);
    // Nothing is loaded before the owner presses play.
    expect(video.getAttribute("preload")).toBe("none");
    expect(within(chat).getByLabelText("Tin thoại").getAttribute("src")).toBe(`${src}/23?n=0`);
    expect(within(chat).getByText("Ảnh đã xoá sau 24 giờ")).toBeInTheDocument();
    expect(within(chat).getAllByText("Không mở được video")).toHaveLength(1);
    expect(within(chat).queryByText(/\[(video|voice|photo)\]/)).toBeNull();
    fireEvent.error(video);
    expect(within(chat).getAllByText("Không mở được video")).toHaveLength(2);
  });

  it("sends the chosen files one by one, the words go with the first", async () => {
    await withZalo(async () => {
      const user = userEvent.setup();
      api.queue("POST /api/chatbot-inbox/7/attachment", jsonResponse(200, { taken_over: true }));
      api.queue("POST /api/chatbot-inbox/7/attachment", jsonResponse(200, { taken_over: false }));
      page();
      await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
      const chat = await screen.findByRole("region", { name: "Chị Lan" });
      await within(chat).findByText("Còn hàng size M không?");
      const input = within(chat).getByTestId("ib-file-input");
      const picture = new File(["png"], "anh san pham.png", { type: "image/png" });
      const sheet = new File(["xls"], "bang-gia.xlsx");
      await user.upload(input, [picture, sheet]);
      expect(within(chat).getByText("anh san pham.png")).toBeInTheDocument();
      expect(within(chat).getByText("bang-gia.xlsx")).toBeInTheDocument();
      // A file can be taken off the list before sending.
      await user.click(within(chat).getByRole("button", { name: "Bỏ bang-gia.xlsx" }));
      expect(within(chat).queryByText("bang-gia.xlsx")).toBeNull();
      await user.upload(input, sheet);
      await user.type(
        within(chat).getByRole("textbox", { name: "Nhập tin gửi khách" }),
        "Giá đây ạ",
      );
      await user.click(within(chat).getByRole("button", { name: "Gửi" }));
      await waitFor(() =>
        expect(
          api.fn.mock.calls.filter(([url]) => String(url).includes("/attachment")),
        ).toHaveLength(2),
      );
      const calls = api.fn.mock.calls.filter(([url]) => String(url).includes("/attachment"));
      const [first, second] = calls;
      expect(String(first?.[0])).toContain("/api/chatbot-inbox/7/attachment?name=anh%20san%20pham.png&caption=Gi%C3%A1%20%C4%91%C3%A2y%20%E1%BA%A1");
      expect(String(second?.[0])).toMatch(/attachment\?name=bang-gia\.xlsx$/);
      expect((first?.[1]?.body as File).name).toBe("anh san pham.png");
      expect(first?.[1]?.method).toBe("POST");
      expect(await within(chat).findByText("Đã tiếp quản: bot im ở cuộc chat này.")).toBeInTheDocument();
      expect(within(chat).queryByText("anh san pham.png")).toBeNull();
      expect(within(chat).getByRole("textbox", { name: "Nhập tin gửi khách" })).toHaveValue("");
    });
  });

  it("takes a pasted picture and refuses a file above 25 MB", async () => {
    await withZalo(async () => {
      const user = userEvent.setup();
      page();
      await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
      const chat = await screen.findByRole("region", { name: "Chị Lan" });
      await within(chat).findByText("Còn hàng size M không?");
      const box = within(chat).getByRole("textbox", { name: "Nhập tin gửi khách" });
      const shot = new File(["png"], "image.png", { type: "image/png" });
      fireEvent.paste(box, { clipboardData: { files: [shot], getData: () => "" } });
      expect(within(chat).getByText("image.png")).toBeInTheDocument();
      const huge = new File(["x"], "phim.mp4");
      Object.defineProperty(huge, "size", { value: 26 * 1024 * 1024 });
      await user.upload(within(chat).getByTestId("ib-file-input"), huge);
      expect(within(chat).getByText("phim.mp4 lớn hơn 25 MB nên không gửi được.")).toBeInTheDocument();
      expect(within(chat).queryByText("phim.mp4", { selector: ".ib-file-name" })).toBeNull();
    });
  });

  it("refuses a file without a name extension or an empty file before sending", async () => {
    await withZalo(async () => {
      const user = userEvent.setup();
      page();
      await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
      const chat = await screen.findByRole("region", { name: "Chị Lan" });
      await within(chat).findByText("Còn hàng size M không?");
      await user.upload(within(chat).getByTestId("ib-file-input"), new File(["x"], "README"));
      expect(within(chat).getByText(/cần có tên kèm phần mở rộng/)).toBeInTheDocument();
      expect(within(chat).queryByText("README")).toBeNull();
    });
  });

  it("says by name that a file name is too long (QA6-005)", async () => {
    await withZalo(async () => {
      const user = userEvent.setup();
      page();
      await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
      const chat = await screen.findByRole("region", { name: "Chị Lan" });
      await within(chat).findByText("Còn hàng size M không?");
      const input = within(chat).getByTestId("ib-file-input");
      await user.upload(input, new File(["x"], `${"b".repeat(117)}.pdf`));
      expect(
        within(chat).getByText(/Tên tệp “b{40}…” dài quá 120 ký tự/),
      ).toBeInTheDocument();
      expect(within(chat).queryByText(/cần có tên kèm phần mở rộng/)).toBeNull();
      // 120 characters are taken
      await user.upload(input, new File(["x"], `${"c".repeat(116)}.pdf`));
      expect(within(chat).getByText(`${"c".repeat(116)}.pdf`)).toBeInTheDocument();
    });
  });

  it("reaches every conversation page by page, without a row twice, and keeps the open chat (QA6-001)", async () => {
    const user = userEvent.setup();
    const conv = (id: number): Conversation => ({
      ...CONV,
      id,
      chat_id: String(id),
      title: id === 7 ? "Chị Lan" : `Khách ${id}`,
      who: "ai",
      who_code: "ai",
    });
    const all = [conv(7), ...Array.from({ length: 259 }, (_, i) => conv(1000 + i))];
    const asked: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>((input, init) => {
        const [path = "", query = ""] = String(input).split("?");
        if ((init?.method ?? "GET") !== "GET" || !path.endsWith("/chatbot-inbox"))
          return api.fn(input, init);
        asked.push(query);
        const q = new URLSearchParams(query);
        const offset = Number(q.get("offset") ?? 0);
        const limit = Number(q.get("limit") ?? 50);
        // A chat moved up between the two requests of one refresh: the second request starts
        // with the row that ended the first.
        const from = offset === 200 ? 199 : offset;
        return Promise.resolve(
          jsonResponse(200, {
            items: all.slice(from, from + limit),
            total: all.length,
            who_counts: { you: 2, ai: all.length - 2, owner: 0, log: 0 },
            you_total: 2,
            you_by_account: {},
          }),
        );
      }),
    );
    page();
    const rows = () => [...document.querySelectorAll(".ib-row")];
    await screen.findByText("Đang hiện 50/260 cuộc chat");
    expect(rows()).toHaveLength(50);
    expect(screen.getByRole("tab", { name: "A.I. xử lý (258)" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Chị Lan/ }));
    await screen.findByRole("region", { name: "Chị Lan" });
    for (const n of [100, 150, 200]) {
      await user.click(screen.getByRole("button", { name: "Xem thêm" }));
      await screen.findByText(`Đang hiện ${n}/260 cuộc chat`);
      expect(rows()).toHaveLength(n);
    }
    // Past 200 rows the list is read in two requests; the row that slid into the second one is
    // not shown twice, and the counts stay those of the whole Hộp thư.
    await user.click(screen.getByRole("button", { name: "Xem thêm" }));
    await waitFor(() => expect(asked).toContain("offset=200&limit=50"));
    await screen.findByText("Đang hiện 249/260 cuộc chat");
    const titles = rows().map((r) => r.textContent);
    expect(titles).toHaveLength(249);
    expect(new Set(titles).size).toBe(249);
    expect(screen.getByRole("tab", { name: "A.I. xử lý (258)" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Chị Lan" })).toBeInTheDocument();
    // The last step shows everything and the button goes away.
    await user.click(screen.getByRole("button", { name: "Xem thêm" }));
    await waitFor(() => expect(rows()).toHaveLength(260));
    expect(new Set(rows().map((r) => r.textContent)).size).toBe(260);
    expect(screen.queryByRole("button", { name: "Xem thêm" })).toBeNull();
    // A new filter starts again with the first 50.
    await user.click(screen.getByRole("tab", { name: /Cần bạn/ }));
    await waitFor(() => expect(asked.at(-1)).toBe("who=you&limit=50"));
  }, 30_000); // 260 rows are drawn several times: slow on a busy machine

  it("grows the reply box with its text up to 160 px and shrinks it after sending", async () => {
    const tall = vi
      .spyOn(HTMLTextAreaElement.prototype, "scrollHeight", "get")
      .mockImplementation(function (this: HTMLTextAreaElement) {
        return this.value.length > 100 ? 400 : this.value ? 60 : 36;
      });
    try {
      const user = userEvent.setup();
      page();
      await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
      const chat = await screen.findByRole("region", { name: "Chị Lan" });
      const box = await within(chat).findByRole("textbox", { name: "Nhập tin gửi khách" });
      const send = within(chat).getByRole("button", { name: "Gửi" });
      const draft = within(chat).getByRole("button", { name: "A.I. soạn nội dung" });
      expect(box).toHaveStyle({ height: "36px" });
      expect(send).toBeDisabled();
      expect(draft).toBeDisabled();
      fireEvent.change(box, { target: { value: "Dạ còn ạ" } });
      expect(box).toHaveStyle({ height: "60px" });
      expect(draft).toBeEnabled();
      fireEvent.change(box, { target: { value: "a".repeat(200) } });
      expect(box).toHaveStyle({ height: "160px" });
      await user.click(send);
      await waitFor(() => expect(box).toHaveValue(""));
      expect(box).toHaveStyle({ height: "36px" });
    } finally {
      tall.mockRestore();
    }
  });

  it("has no attach button on a channel that cannot send files yet", async () => {
    const user = userEvent.setup();
    page();
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    const chat = await screen.findByRole("region", { name: "Chị Lan" });
    await within(chat).findByText("Còn hàng size M không?");
    expect(within(chat).queryByRole("button", { name: "Đính kèm ảnh hoặc tệp" })).toBeNull();
  });
});

describe("The open chat (v0.1.34)", () => {
  function Address() {
    return <output data-testid="address">{useLocation().search}</output>;
  }

  it("is in the address on a computer: a reload or a link opens it, another tab closes it", async () => {
    const user = userEvent.setup();
    const open = (path: string) =>
      render(
        <MemoryRouter initialEntries={[path]}>
          <ChatbotsPage />
          <Address />
        </MemoryRouter>,
      );
    const first = open("/chatbots");
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    await screen.findByRole("region", { name: "Chị Lan" });
    const address = screen.getByTestId("address").textContent ?? "";
    expect(address).toMatch(/^\?chat=\d+$/);
    first.unmount();
    open(`/chatbots${address}`);
    expect(await screen.findByRole("region", { name: "Chị Lan" })).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Thống kê" }));
    expect(screen.getByTestId("address")).toHaveTextContent("?tab=stats");
  });

  it("fits a low window: a phone on its side does not scroll the page to reach the box", async () => {
    const before = window.innerHeight;
    window.innerHeight = 412;
    page("/chatbots");
    const list = await screen.findByRole("region", { name: "Hội thoại" });
    expect((list.parentElement as HTMLElement).style.getPropertyValue("--ib-h")).toBe("410px");
    window.innerHeight = before;
  });

  it("stays at its end when a picture arrives late, and lets the person read further up", async () => {
    const watching = new Map<Element, () => void>();
    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor(private readonly run: () => void) {}
        observe(el: Element) {
          watching.set(el, this.run);
        }
        unobserve() {}
        disconnect() {}
      },
    );
    page("/chatbots");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    const chat = await screen.findByRole("region", { name: "Chị Lan" });
    const row = (await within(chat).findByText("Còn hàng size M không?")).closest(".ib-messages > li") as HTMLElement;
    const list = row.parentElement as HTMLElement;
    let height = 1000;
    Object.defineProperties(list, { scrollHeight: { get: () => height }, clientHeight: { get: () => 400 } });
    list.scrollTop = 600;
    fireEvent.scroll(list);
    height = 1047;
    watching.get(row)?.();
    expect(list.scrollTop).toBe(1047); // the browser stops at the end by itself
    list.scrollTop = 200;
    fireEvent.scroll(list);
    height = 1300;
    watching.get(row)?.();
    expect(list.scrollTop).toBe(200);
  });
});

describe("Chatbot on a phone (v0.1.29)", () => {
  beforeEach(asPhone);

  function phonePage(path: string) {
    return render(
      <MemoryRouter initialEntries={[path]}>
        <PhoneScreen title="Chatbot">
          <ChatbotsPage />
        </PhoneScreen>
      </MemoryRouter>,
    );
  }

  it("shows the chats as rows; opening one leaves the list and the arrow comes back", async () => {
    const user = userEvent.setup();
    phonePage("/chatbots");
    const chat = await screen.findByRole("button", { name: /Chị Lan/ });
    await user.click(chat);
    expect((await screen.findAllByText("Còn hàng size M không?")).length).toBeGreaterThan(0);
    // The conversation has the screen for itself: no list beside it.
    expect(screen.queryByRole("searchbox")).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Danh sách" }));
    expect(await screen.findByRole("button", { name: /Chị Lan/ })).toBeInTheDocument();
  });

  it("asks before a bot being set up is dropped, not when nothing was changed", async () => {
    const user = userEvent.setup();
    const ask = answerConfirm(false, true);
    phonePage("/chatbots?tab=bots");
    const open = async () => {
      await user.click(await screen.findByRole("button", { name: "Tạo bot" }));
      return screen.findByRole("textbox", { name: /^Tên/ });
    };
    const back = () => user.click(within(screen.getByRole("banner")).getByRole("button", { name: "Huỷ" }));
    await open();
    await back();
    expect(ask).not.toHaveBeenCalled();
    await user.type(await open(), "Bot bán hàng");
    await back();
    expect(ask).toHaveBeenCalledOnce();
    expect(screen.getByRole("textbox", { name: /^Tên/ })).toHaveValue("Bot bán hàng");
    await back();
    await waitFor(() => expect(screen.queryByRole("textbox", { name: /^Tên/ })).toBeNull());
  });

  it("the browser's Back closes the bot form only", async () => {
    const user = userEvent.setup();
    window.history.replaceState({ idx: 0 }, "", "/");
    window.history.pushState({ idx: 1 }, "", "/chatbots");
    noteStep();
    phonePage("/chatbots?tab=bots");
    await user.click(await screen.findByRole("button", { name: "Tạo bot" }));
    await screen.findByRole("textbox", { name: /^Tên/ });
    window.history.back();
    await waitFor(() => expect(screen.queryByRole("textbox", { name: /^Tên/ })).toBeNull());
    await waitFor(() => expect(window.location.pathname).toBe("/chatbots"));
    expect(screen.getByRole("button", { name: "Tạo bot" })).toBeInTheDocument();
  });

  it("keeps the open chat and a reply being typed when the phone is turned", async () => {
    const turn = asTurningPhone();
    const user = userEvent.setup();
    phonePage("/chatbots");
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    await user.type(await screen.findByRole("textbox", { name: "Nhập tin gửi khách" }), "Dạ còn ạ");
    turn(false);
    expect(await screen.findByRole("textbox", { name: "Nhập tin gửi khách" })).toHaveValue("Dạ còn ạ");
    // The page on its side is fitted to the window at once.
    const chat = screen.getByRole("region", { name: "Chị Lan" });
    expect((chat.closest(".ib-page") as HTMLElement).style.getPropertyValue("--ib-h")).toMatch(/px$/);
    turn(true);
    expect(await screen.findByRole("textbox", { name: "Nhập tin gửi khách" })).toHaveValue("Dạ còn ạ");
    expect(posted.filter((p) => p.path === "reply")).toEqual([]);
  });

  it("saves the note about a customer when its sheet is closed with Esc", async () => {
    const user = userEvent.setup();
    phonePage("/chatbots");
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    await user.click(await screen.findByRole("button", { name: "Thao tác của trang" }));
    await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: /^Thông tin khách/ }));
    await user.type(await screen.findByPlaceholderText("Ghi chú của bạn (chỉ bạn thấy)"), "Khách quen");
    await user.keyboard("{Escape}");
    await waitFor(() => expect(posted.filter((p) => p.path === "note").map((p) => p.body)).toEqual([{ note: "Khách quen" }]));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  const NOTE = "Ghi chú của bạn (chỉ bạn thấy)";
  async function openInfo(user: ReturnType<typeof userEvent.setup>) {
    await user.click(await screen.findByRole("button", { name: "Thao tác của trang" }));
    await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: /^Thông tin khách/ }));
    return screen.findByPlaceholderText(NOTE);
  }
  const notes = () => posted.filter((p) => p.path === "note").map((p) => p.body);

  it("shows a note changed elsewhere and never sends the old one back", async () => {
    const turn = asTurningPhone();
    const user = userEvent.setup();
    phonePage("/chatbots");
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    expect(await openInfo(user)).toHaveValue("");
    for (let n = 0; n < 2; n += 1) api.queue("GET /api/chatbot-inbox/7", jsonResponse(200, { ...DETAIL, note: "Viết trên máy tính" }));
    // Drawn anew, the chat reads its data again.
    turn(false);
    turn(true);
    await waitFor(() => expect(screen.getByPlaceholderText(NOTE)).toHaveValue("Viết trên máy tính"));
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(notes()).toEqual([]);
  });

  it("says that a note was not saved, keeps it and sends it again", async () => {
    const user = userEvent.setup();
    const refuse = () => api.queue("POST /api/chatbot-inbox/7/note", jsonResponse(500, { error: { code: "x", message: "Máy chủ bận" } }));
    phonePage("/chatbots");
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    refuse();
    await user.type(await openInfo(user), "Khách quen");
    await user.tab();
    expect(await screen.findByRole("alert")).toHaveTextContent("Chưa lưu được ghi chú: Máy chủ bận");
    // Closing tries again; refused again, the chat under it says so and the text is still there.
    refuse();
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(await screen.findByText(/Chưa lưu được ghi chú/)).toBeInTheDocument();
    expect(notes()).toEqual([]);
    expect(await openInfo(user)).toHaveValue("Khách quen");
    await user.keyboard("{Escape}");
    await waitFor(() => expect(notes()).toEqual([{ note: "Khách quen" }]));
    // Opened again before the chat has read its data anew: the new note, not the one it replaced.
    expect(await openInfo(user)).toHaveValue("Khách quen");
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(notes()).toHaveLength(1);
  });

  it("keeps a note typed before the phone was turned, also when the chat was read before it was saved", async () => {
    const turn = asTurningPhone();
    const user = userEvent.setup();
    phonePage("/chatbots");
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    await user.type(await openInfo(user), "Khách đặt 20 bộ.");
    for (let n = 0; n < 2; n += 1) api.queue("GET /api/chatbot-inbox/7", jsonResponse(200, { ...DETAIL, note: "" }));
    turn(false);
    turn(true);
    await waitFor(() => expect(notes()).toEqual([{ note: "Khách đặt 20 bộ." }]));
    const box = await screen.findByPlaceholderText(NOTE);
    expect(box).toHaveValue("Khách đặt 20 bộ.");
    await user.type(box, " Gọi trước.");
    await user.keyboard("{Escape}");
    await waitFor(() => expect(notes().at(-1)).toEqual({ note: "Khách đặt 20 bộ. Gọi trước." }));
  });

  const refuse = () => api.queue("POST /api/chatbot-inbox/7/note", jsonResponse(500, { error: { code: "x", message: "Máy chủ bận" } }));

  it("says above the list which note was not saved until it is saved or dropped", async () => {
    const user = userEvent.setup();
    phonePage("/chatbots");
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    refuse();
    await user.type(await openInfo(user), "Khách quen");
    await user.keyboard("{Escape}");
    expect(await screen.findByText(/^Chưa lưu được ghi chú: Máy chủ bận/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Danh sách" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Chưa lưu được ghi chú của Chị Lan: Máy chủ bận");
    // Put back what the server has: nothing is left to save, nothing is left to say.
    await user.click(within(alert).getByRole("button", { name: "Mở cuộc trò chuyện" }));
    await user.clear(await openInfo(user));
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.queryByText(/Chưa lưu được ghi chú/)).toBeNull();
    refuse();
    await user.type(await openInfo(user), "Khách sỉ");
    await user.keyboard("{Escape}");
    await user.click(await screen.findByRole("button", { name: "Danh sách" }));
    await user.click(within(await screen.findByRole("alert")).getByRole("button", { name: "Bỏ chữ đã gõ" }));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(notes()).toEqual([]);
  });

  it("lets the owner choose when a note that was not saved was changed elsewhere", async () => {
    const user = userEvent.setup();
    phonePage("/chatbots");
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    const fail = async () => {
      refuse();
      await user.type(await openInfo(user), "Khách quen");
      await user.tab();
      await screen.findByText(/^Chưa lưu được ghi chú: Máy chủ bận/);
      // The chat is opened again: the note was written on another device meanwhile.
      const other = { ...DETAIL, note: "Viết trên máy tính" };
      for (let n = 0; n < 9; n += 1) api.queue("GET /api/chatbot-inbox/7", jsonResponse(200, other));
      await user.keyboard("{Escape}");
    };
    refuse();
    await fail();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await user.click(screen.getByRole("button", { name: "Danh sách" }));
    await user.click(await screen.findByRole("button", { name: "Mở cuộc trò chuyện" }));
    expect(await screen.findByText(/^Ghi chú chưa lưu vì đã được đổi ở nơi khác/)).toBeInTheDocument();
    expect(await openInfo(user)).toHaveValue("Khách quen");
    expect(screen.getByText(/thành: “Viết trên máy tính”/)).toBeInTheDocument();
    // Closing sends nothing: the newer note is not replaced without a word.
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(notes()).toEqual([]);
    await openInfo(user);
    await user.click(screen.getByRole("button", { name: "Lấy bản mới" }));
    expect(screen.getByPlaceholderText(NOTE)).toHaveValue("Viết trên máy tính");
    expect(screen.queryByText(/chưa lưu/i)).toBeNull();
    await user.keyboard("{Escape}");
    expect(notes()).toEqual([]);
  });

  it("does not take typing on, or a refused choice, for the answer which note stays", async () => {
    const user = userEvent.setup();
    phonePage("/chatbots");
    await user.click(await screen.findByRole("button", { name: /Chị Lan/ }));
    refuse();
    await user.type(await openInfo(user), "Khách quen");
    refuse();
    for (let n = 0; n < 9; n += 1) api.queue("GET /api/chatbot-inbox/7", jsonResponse(200, { ...DETAIL, note: "Viết trên máy tính" }));
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await user.click(screen.getByRole("button", { name: "Danh sách" }));
    await user.click(await screen.findByRole("button", { name: "Mở cuộc trò chuyện" }));
    await screen.findByText(/^Ghi chú chưa lưu vì đã được đổi ở nơi khác/);
    api.queue("POST /api/chatbot-inbox/7/note", jsonResponse(200, {}));
    // One more letter, then closed: still nothing is replaced without a word.
    await user.type(await openInfo(user), "!");
    expect(screen.getByText(/thành: “Viết trên máy tính”/)).toBeInTheDocument();
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(notes()).toEqual([]);
    // The owner chose, the server refuses again: it says so.
    await openInfo(user);
    api.fn.mockImplementationOnce(async () => jsonResponse(500, { error: { code: "x", message: "Máy chủ bận" } }));
    await user.click(screen.getByRole("button", { name: "Lưu chữ trong ô" }));
    expect(await screen.findByText(/^Chưa lưu được ghi chú: Máy chủ bận/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Lưu chữ trong ô" })).toBeNull();
  });

  it("keeps the actions of a bot in its menu, the delete one last and red", async () => {
    const user = userEvent.setup();
    phonePage("/chatbots?tab=bots");
    expect(await screen.findByRole("switch", { name: /Nhi/ })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Thao tác khác: Nhi" }));
    const rows = within(screen.getByRole("dialog", { name: "Nhi" })).getAllByRole("button");
    expect(rows.at(-1)).toHaveClass("danger");
    await user.click(within(screen.getByRole("dialog", { name: "Nhi" })).getByRole("button", { name: /^Thử/ }));
    expect(await screen.findByRole("dialog", { name: /Thử/ })).toBeInTheDocument();
  });
});
