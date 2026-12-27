// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Tài liệu gửi cho khách" (v0.1.35).
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { setCsrfToken } from "../../api";
import i18n from "../../i18n";
import { answerConfirm, jsonResponse, routedFetch } from "../../test-utils";
import type { Bot } from "./api";
import { LinksSection } from "./LinksSection";

const DOC = "https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789/edit?usp=sharing";
const BOT = {
  id: "bot_000000000001",
  name: "Nhi",
  level: "auto",
  send_links: true,
} as unknown as Bot;

let sent: { method: string; url: string; body: unknown }[] = [];

function serve(listing: unknown, extra: Record<string, () => Response> = {}) {
  const api = routedFetch({
    [`GET /api/chatbots/${BOT.id}/links`]: () => jsonResponse(200, listing),
    ...extra,
  });
  const wrapped = vi.fn<typeof fetch>((input, init) => {
    if (init?.method && init.method !== "GET") {
      sent.push({ method: init.method, url: String(input), body: init.body ? JSON.parse(String(init.body)) : null });
    }
    return api.fn(input, init);
  });
  vi.stubGlobal("fetch", wrapped);
}

beforeEach(async () => {
  sent = [];
  setCsrfToken("tok");
  await i18n.changeLanguage("vi");
});
afterEach(() => vi.unstubAllGlobals());

describe("Tài liệu gửi cho khách", () => {
  it("lists the documents with an open link and says when the bot sends none", async () => {
    serve({ links: [{ id: 1, name: "Mô tả Editor", when_text: "Khi xin JD", url: DOC, enabled: true }], docs: [] });
    render(<LinksSection bot={{ ...BOT, send_links: false }} />);
    expect(await screen.findByText("Mô tả Editor")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Mở tài liệu" })).toHaveAttribute("href", DOC);
    expect(screen.getByRole("link", { name: "Mở tài liệu" })).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByText(/Bot chưa gửi link/)).toBeInTheDocument();
  });

  it("adds a document Eve made with its name filled in", async () => {
    const user = userEvent.setup();
    serve(
      { links: [], docs: [{ title: "Mô tả Editor", url: DOC }] },
      { [`POST /api/chatbots/${BOT.id}/links`]: () => jsonResponse(201, { id: 1, name: "x", when_text: "", url: DOC, enabled: true }) },
    );
    render(<LinksSection bot={BOT} />);
    await user.selectOptions(await screen.findByLabelText("Chọn tài liệu Eve đã tạo"), DOC);
    await user.type(screen.getByLabelText("Gửi khi nào"), "Khi khách xin JD");
    await user.click(screen.getByRole("button", { name: /Thêm vào danh sách/ }));
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]).toMatchObject({
      method: "POST",
      body: { name: "Mô tả Editor", when_text: "Khi khách xin JD", url: DOC },
    });
  });

  it("shows why an address was refused", async () => {
    const user = userEvent.setup();
    serve(
      { links: [], docs: [] },
      {
        [`POST /api/chatbots/${BOT.id}/links`]: () =>
          jsonResponse(400, { error: { code: "invalid_link", message: "Chỉ nhận địa chỉ Google Docs." } }),
      },
    );
    render(<LinksSection bot={BOT} />);
    await user.type(await screen.findByLabelText("Địa chỉ tài liệu Google"), "https://evil.example/x");
    await user.type(screen.getByLabelText(/Tên tài liệu/), "JD");
    await user.click(screen.getByRole("button", { name: /Thêm vào danh sách/ }));
    expect(await screen.findByText("Chỉ nhận địa chỉ Google Docs.")).toBeInTheDocument();
  });

  it("switches a document off and removes it after asking", async () => {
    const user = userEvent.setup();
    answerConfirm(true);
    serve(
      { links: [{ id: 1, name: "Mô tả Editor", when_text: "", url: DOC, enabled: true }], docs: [] },
      {
        [`PATCH /api/chatbots/${BOT.id}/links/1`]: () => jsonResponse(200, {}),
        [`DELETE /api/chatbots/${BOT.id}/links/1`]: () => new Response(null, { status: 204 }),
      },
    );
    render(<LinksSection bot={BOT} />);
    await user.click(await screen.findByRole("checkbox", { name: "Cho gửi" }));
    await waitFor(() => expect(sent[0]).toMatchObject({ method: "PATCH", body: { enabled: false } }));
    await user.click(screen.getByRole("button", { name: "Xoá Mô tả Editor khỏi danh sách" }));
    await waitFor(() => expect(sent[1]).toMatchObject({ method: "DELETE" }));
  });

  it("does not submit the form of the bot it sits in (QA1-01)", async () => {
    const user = userEvent.setup();
    const outer = vi.fn((e: React.FormEvent) => e.preventDefault());
    serve(
      { links: [], docs: [] },
      { [`POST /api/chatbots/${BOT.id}/links`]: () => jsonResponse(201, { id: 1, name: "x", when_text: "", url: DOC, enabled: true }) },
    );
    render(
      <form onSubmit={outer}>
        <LinksSection bot={BOT} />
      </form>,
    );
    await user.type(await screen.findByLabelText("Địa chỉ tài liệu Google"), DOC);
    await user.type(screen.getByLabelText(/Tên tài liệu/), "JD");
    fireEvent.keyDown(screen.getByLabelText(/Tên tài liệu/), { key: "Enter" });
    await waitFor(() => expect(sent).toHaveLength(1));
    await user.type(screen.getByLabelText("Địa chỉ tài liệu Google"), DOC);
    await user.type(screen.getByLabelText(/Tên tài liệu/), "JD2");
    await user.click(screen.getByRole("button", { name: /Thêm vào danh sách/ }));
    await waitFor(() => expect(sent).toHaveLength(2));
    expect(outer).not.toHaveBeenCalled();
  });

  it("draws no link for an address that is not Google's", async () => {
    serve({ links: [{ id: 1, name: "X", when_text: "", url: "javascript:alert(1)", enabled: true }], docs: [] });
    render(<LinksSection bot={BOT} />);
    expect(await screen.findByText("X")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Mở tài liệu" })).toBeNull();
  });
});
