// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The Chatbot page (v0.0.3 Đợt 3, 3A).
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import "../../i18n";
import { setCsrfToken } from "../../api";
import i18n from "../../i18n";
import { jsonResponse, routedFetch } from "../../test-utils";
import type { Account, Bot } from "./api";
import { ChatbotsPage } from "./ChatbotsPage";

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
    account_ids: [],
    pending: 1,
    stuck: 0,
    created_at: null,
    updated_at: null,
    ...extra,
  };
}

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
      jsonResponse(200, { bots: [bot()], accounts: [ACCOUNT] }),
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
    "POST /api/chatbots-accounts": record("account", ACCOUNT),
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
    page();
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

  it("needs the risk tick for Toàn quyền before creating", async () => {
    const user = userEvent.setup();
    page();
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
    expect(
      screen.getByText(/Chưa có tài khoản Zalo cá nhân/),
    ).toBeInTheDocument();
  });
});
