// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Nhãn Zalo bot không tham gia" as a drop-down of ticked rows (v0.1.14).
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "../../i18n";
import "./i18n";
import { LabelMenu } from "./TagMenus";

const OPTIONS = [
  { name: "Khách hàng", color: "#f5a623" },
  { name: "Gia đình", color: "#12a594" },
];

function Harness({ manage = vi.fn() }: { manage?: () => void }) {
  const [names, setNames] = useState<string[]>([]);
  return <LabelMenu options={OPTIONS} selected={names} onChange={setNames} onManage={manage} />;
}

describe("LabelMenu", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("vi");
  });

  it("ticks labels, counts them on the button and clears them with the x", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    await user.click(screen.getByRole("button", { expanded: false }));
    await user.click(screen.getByRole("checkbox", { name: /Khách hàng/ }));
    await user.click(screen.getByRole("checkbox", { name: /gia đình/i }));
    expect(screen.getByRole("button", { name: /2/ })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: i18n.t("chatbots.form.skipClear") }));
    expect(screen.queryByRole("button", { name: i18n.t("chatbots.form.skipClear") })).toBeNull();
  });

  it("opens the tag manager from the foot of the menu", async () => {
    const manage = vi.fn();
    const user = userEvent.setup();
    render(<Harness manage={manage} />);
    await user.click(screen.getByRole("button", { expanded: false }));
    await user.click(screen.getByRole("menuitem", { name: /thẻ phân loại/i }));
    expect(manage).toHaveBeenCalledTimes(1);
  });
});
