// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// "Nhãn Zalo bot không tham gia" as a list of ticked rows, no drop-down (v0.1.16).
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "../../i18n";
import "./i18n";
import { LabelList } from "./TagMenus";

const OPTIONS = [
  { name: "Khách hàng", color: "#f5a623" },
  { name: "Gia đình", color: "#12a594" },
];

function Harness({ manage = vi.fn(), start = [] as string[] }: { manage?: () => void; start?: string[] }) {
  const [names, setNames] = useState<string[]>(start);
  return (
    <>
      <LabelList options={OPTIONS} selected={names} onChange={setNames} onManage={manage} />
      <output>{names.join("|")}</output>
    </>
  );
}

describe("LabelList", () => {
  beforeEach(async () => {
    await i18n.changeLanguage("vi");
  });

  it("shows every label without opening anything and ticks them", async () => {
    const user = userEvent.setup();
    render(<Harness />);
    expect(screen.queryByRole("button", { expanded: false })).toBeNull();
    await user.click(screen.getByRole("checkbox", { name: /Khách hàng/ }));
    await user.click(screen.getByRole("checkbox", { name: /gia đình/i }));
    expect(screen.getByRole("status")).toHaveTextContent("Khách hàng|Gia đình");
    await user.click(screen.getByRole("checkbox", { name: /Khách hàng/ }));
    expect(screen.getByRole("status")).toHaveTextContent("Gia đình");
  });

  it("matches saved names without case", () => {
    render(<Harness start={["khách hàng"]} />);
    expect(screen.getByRole("checkbox", { name: /Khách hàng/ })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: /Gia đình/ })).not.toBeChecked();
  });

  it("opens the tag manager from under the list", async () => {
    const manage = vi.fn();
    const user = userEvent.setup();
    render(<Harness manage={manage} />);
    await user.click(screen.getByRole("button", { name: /thẻ phân loại/i }));
    expect(manage).toHaveBeenCalledTimes(1);
  });
});
