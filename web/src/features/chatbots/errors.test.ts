// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// QA6-004: the Chatbot page says the server's errors in the owner's language, without internal
// names (the class of an exception, the name of a secret).
import { beforeEach, describe, expect, it } from "vitest";

import "../../i18n";
import { ApiError } from "../../api";
import i18n from "../../i18n";
import { plainError, plainMessage } from "./errors";

const RAW = [
  "Telegram: cannot reach the platform (ProxyError)",
  "Messenger: cannot reach Meta (ProxyError)",
  "Zalo cá nhân: cannot reach the sidecar",
  "channel.zalo_personal.sidecar_secret is not set; set it on the Channels screen",
  "the message was not sent",
  "paste the bot token from @BotFather",
  "paste the Page access token",
  "paste the App secret of the Meta app",
  "Telegram: the token was not accepted",
];

describe("errors of the Chatbot page", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("vi");
  });

  it("says the known server sentences in Vietnamese and in English, never with an internal name", async () => {
    for (const lang of ["vi", "en"]) {
      await i18n.changeLanguage(lang);
      for (const raw of RAW) {
        const said = plainMessage(raw);
        expect(said).not.toBe(raw);
        expect(said).not.toMatch(/ProxyError|sidecar|channel\.|is not set/);
        expect(said).not.toMatch(/chatbots\.err\./); // every key exists in both languages
      }
    }
    await i18n.changeLanguage("vi");
    expect(plainMessage("Telegram: cannot reach the platform (ProxyError)")).toBe(
      "Máy chủ Eve chưa kết nối được tới Telegram. Kiểm tra mạng của máy chủ rồi thử lại.",
    );
    expect(plainMessage("")).toBe("");
    expect(plainMessage("Messenger: (#100) no permission")).toBe(
      "Messenger: (#100) no permission",
    );
  });

  it("reads the reason of an action that could not run", () => {
    const err = (message: string, reason: string) =>
      new ApiError(409, "inbox_action", message, null, { reason });
    expect(plainError(err("there is no draft waiting here", "no_draft"))).toBe(
      "Không còn câu A.I. soạn nào đang chờ ở đây.",
    );
    expect(plainError(err("the message was not sent", "send_failed"))).toBe(
      "Tin chưa gửi được tới khách. Thử lại sau ít phút.",
    );
    // a failed send whose cause is known says the cause
    expect(
      plainError(err("Messenger: cannot reach Meta (ProxyError)", "send_failed")),
    ).toMatch(/chưa kết nối được tới Messenger/);
    expect(
      plainError(
        err(
          "channel.zalo_personal.sidecar_secret is not set; set it on the Channels screen",
          "send_failed",
        ),
      ),
    ).toMatch(/^Kênh này đang tắt hoặc chưa thiết lập xong/);
    // the Model's own words stay
    expect(plainError(err("Model quá tải", "engine"))).toBe("Model quá tải");
    expect(plainError(new Error("x"))).toBe("x");
  });
});
