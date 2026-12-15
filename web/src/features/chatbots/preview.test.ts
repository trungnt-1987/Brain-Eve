// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
import { describe, expect, it } from "vitest";

import { shortPreview } from "./preview";

describe("shortPreview", () => {
  it("keeps only the tag of a media message with an address", () => {
    expect(shortPreview("[photo] https://f65-zpg-r.zdn.vn/jpg/5696009164127747")).toBe("[photo]");
    expect(shortPreview("[video] https://video-stal-6.dlmd.me/gr/82d8898cf4")).toBe("[video]");
  });
  it("shrinks a long address inside a text to its site", () => {
    expect(shortPreview("Xem https://www.example.com/a/very/long/path/that/goes/on ngay")).toBe(
      "Xem example.com/… ngay",
    );
    expect(shortPreview("Vào https://eveone.vn nhé")).toBe("Vào https://eveone.vn nhé");
  });
  it("cuts a long line with an ellipsis", () => {
    const out = shortPreview("a".repeat(100));
    expect(Array.from(out)).toHaveLength(45);
    expect(out.endsWith("…")).toBe(true);
    expect(shortPreview("  Xin   chào ")).toBe("Xin chào");
  });
});
