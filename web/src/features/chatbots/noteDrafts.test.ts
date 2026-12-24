// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The note about a customer between the first key and the server (v0.1.29).
import { renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { saveNote } from "./api";
import { forgetNote, isOvertaken, isSettled, keepMine, type NoteDraft, noteTime, sendNote, typeNote, useFailedNotes, useSettledNote } from "./noteDrafts";

vi.mock("./api", () => ({ saveNote: vi.fn() }));

const save = vi.mocked(saveNote);
const chat = (note: string) => ({ id: 7, note, title: "Chị Lan" });
/** What the box shows: a draft is only read through its hook, so the test looks at what is sent. */
const sent = () => save.mock.calls.map(([, text]) => text);
const settle = () => new Promise((resolve) => setTimeout(resolve));
const failed = (more: Partial<NoteDraft>): NoteDraft => ({ text: "Khách quen", state: "failed", error: "x", known: ["Cũ"], who: "Chị Lan", at: 0, ...more });

beforeEach(() => save.mockReset());
afterEach(() => forgetNote(7));

describe("noteDrafts", () => {
  it("sends the old note back when a newer text was saved meanwhile", async () => {
    let answer: () => void = () => undefined;
    save.mockImplementationOnce(() => new Promise((resolve) => (answer = () => resolve(undefined as never))));
    save.mockResolvedValue(undefined as never);
    typeNote(chat("Cũ"), "Cũ, mua sỉ");
    sendNote(7, () => undefined);
    typeNote(chat("Cũ"), "Cũ, mua sỉ lẻ");
    answer();
    await settle();
    // The screen still holds the note from before the save.
    typeNote(chat("Cũ"), "Cũ");
    sendNote(7, () => undefined);
    await settle();
    expect(sent()).toEqual(["Cũ, mua sỉ", "Cũ"]);
  });

  it("sends nothing when the text is what the server has", async () => {
    typeNote(chat("Cũ"), "Cũ hơn");
    typeNote(chat("Cũ"), "Cũ");
    sendNote(7, () => undefined);
    await settle();
    expect(sent()).toEqual([]);
  });

  it("knows its own text again after the answer was lost, whatever the blanks", () => {
    expect(isSettled(failed({ text: "Khách quen " }), "Khách quen", noteTime())).toBe(true);
    expect(isOvertaken(failed({ text: "Khách quen " }), "Khách quen")).toBe(false);
    expect(isOvertaken(failed({ text: "Khách quen nữa", known: ["Cũ", "Khách quen "] }), "Khách quen")).toBe(false);
    expect(isOvertaken(failed({}), "Của người khác")).toBe(true);
  });

  it("is done with a note the server had after all, also when its box is closed, and says it in the owner's language", async () => {
    save.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    typeNote(chat("Cũ"), "Khách quen");
    sendNote(7, () => undefined);
    await settle();
    const { result, rerender } = renderHook(
      ({ note }) => {
        useSettledNote(7, note, noteTime());
        return useFailedNotes();
      },
      { initialProps: { note: "Cũ" } },
    );
    expect(result.current.map(([, draft]) => draft.error)).toEqual(["Chưa kết nối được máy chủ Eve"]);
    rerender({ note: "Khách quen" });
    expect(result.current).toEqual([]);
  });

  it("sends the text of the box once the owner chose it", async () => {
    save.mockRejectedValueOnce(new Error("offline"));
    save.mockResolvedValue(undefined as never);
    typeNote(chat("Cũ"), "Khách quen");
    sendNote(7, () => undefined);
    await settle();
    keepMine(7, "Của người khác", () => undefined);
    await settle();
    expect(sent()).toEqual(["Khách quen", "Khách quen"]);
  });
});
