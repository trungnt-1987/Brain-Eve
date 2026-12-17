// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Phân loại (tags) the way the Zalo app shows them (v0.1.5): a tag button under the chat's name
// with a menu of coloured tags, a "Phân loại" filter menu on the list's filter row, a coloured tag
// icon on the conversation row, and one dialog to manage the tags ("Quản lý thẻ phân loại").
import { confirm } from "../../ui/confirm";
import {
  Check,
  ChevronDown,
  MoreHorizontal,
  Tag as TagGlyph,
  X,
} from "lucide-react";
import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";

import {
  createTag,
  deleteTag,
  syncZaloLabels,
  TAG_COLORS,
  type Tag,
  updateTag,
} from "./api";

function errorText(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

/** A coloured tag shape: filled when it stands for a tag, an outline when there is none. */
export function TagIcon({
  color,
  size = 16,
}: {
  color?: string;
  size?: number;
}) {
  return (
    <TagGlyph
      size={size}
      className={`ib-tagc ib-tagc-${color || "none"}`}
      fill={color ? "currentColor" : "none"}
      aria-hidden="true"
    />
  );
}

/** Opens and closes a menu: a click outside or the Escape key closes it. */
function usePopover() {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return undefined;
    const down = (e: PointerEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false);
    };
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("pointerdown", down);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("pointerdown", down);
      document.removeEventListener("keydown", key);
    };
  }, [open]);
  return { open, setOpen, ref };
}

function ManageItem({ onClick }: { onClick: () => void }): ReactNode {
  const { t } = useTranslation();
  return (
    <button
      type="button"
      role="menuitem"
      className="ib-pop-foot"
      onClick={onClick}
    >
      {t("chatbots.inbox.tag.manage")}
    </button>
  );
}

/** The "⋯" button of a chat: the actions (pin, hide, block, export, delete ...) in one menu.
 *  ``side="right"``: the menu opens to the right of the button (over the chat beside the list,
 *  like the Zalo app) and is placed by the window, so the list's own clipping does not cut it. */
export function MoreMenu({
  children,
  label,
  side,
}: {
  children: ReactNode;
  label?: string;
  side?: "right";
}) {
  const { t } = useTranslation();
  const { open, setOpen, ref } = usePopover();
  const [spot, setSpot] = useState<{
    left: number;
    top: number;
    maxHeight: number;
  } | null>(null);
  const name = label ?? t("chatbots.inbox.menu.more");
  // Scrolling the list or resizing the window moves the button away from the menu: close it.
  useEffect(() => {
    if (!open || side !== "right") return undefined;
    const close = () => setOpen(false);
    window.addEventListener("resize", close);
    document.addEventListener("scroll", close, true);
    return () => {
      window.removeEventListener("resize", close);
      document.removeEventListener("scroll", close, true);
    };
  }, [open, side, setOpen]);
  function toggle(button: HTMLElement) {
    if (!open && side === "right") {
      const r = button.getBoundingClientRect();
      const width = 248; // the menu's width: min-width 240 plus its border
      setSpot({
        // Its left edge starts at the button's, like Zalo; on a narrow screen it stays inside.
        left: Math.max(8, Math.min(r.left, window.innerWidth - width - 8)),
        top: r.bottom + 4,
        maxHeight: Math.max(160, window.innerHeight - r.bottom - 16),
      });
    }
    setOpen((v) => !v);
  }
  return (
    <div className="ib-pop-wrap ib-more" ref={ref}>
      <button
        type="button"
        className="ib-morebtn"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={name}
        title={name}
        onClick={(e) => toggle(e.currentTarget)}
      >
        <MoreHorizontal size={18} aria-hidden="true" />
      </button>
      {open && (
        <div
          className={`ib-pop ${side === "right" ? "ib-pop-fixed" : "ib-pop-right"}`}
          role="menu"
          aria-label={name}
          style={
            side === "right" && spot
              ? { left: spot.left, top: spot.top, maxHeight: spot.maxHeight }
              : undefined
          }
          onClick={() => setOpen(false)}
        >
          {children}
        </div>
      )}
    </div>
  );
}

/** The tag button under the chat's name: the tags of this chat, and a menu to set them. */
export function TagPicker({
  tags,
  chosen,
  busy,
  onToggle,
  onManage,
}: {
  tags: Tag[];
  chosen: Tag[];
  busy: boolean;
  onToggle: (tagId: number, on: boolean) => void;
  onManage: () => void;
}) {
  const { t } = useTranslation();
  const { open, setOpen, ref } = usePopover();
  const on = new Set(chosen.map((x) => x.id));
  const names = chosen.map((x) => x.name).join(", ");
  return (
    <div className="ib-pop-wrap" ref={ref}>
      <button
        type="button"
        className="ib-tagbtn"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={t("chatbots.inbox.tag.pick")}
        title={names || t("chatbots.inbox.tag.pick")}
        onClick={() => setOpen((v) => !v)}
      >
        {chosen.length === 0 ? (
          <TagIcon />
        ) : (
          chosen
            .slice(0, 3)
            .map((tag) => <TagIcon key={tag.id} color={tag.color} />)
        )}
      </button>
      {open && (
        <div
          className="ib-pop"
          role="menu"
          aria-label={t("chatbots.inbox.tag.pick")}
        >
          {tags.length === 0 && (
            <p className="cb-muted ib-pop-empty">
              {t("chatbots.inbox.tag.none")}
            </p>
          )}
          {tags.map((tag) => (
            <button
              key={tag.id}
              type="button"
              role="menuitemcheckbox"
              aria-checked={on.has(tag.id)}
              className="ib-pop-item"
              disabled={busy}
              onClick={() => onToggle(tag.id, !on.has(tag.id))}
            >
              <TagIcon color={tag.color} size={18} />
              <span className="ib-pop-name">{tag.name}</span>
              {on.has(tag.id) && <Check size={16} aria-hidden="true" />}
            </button>
          ))}
          <ManageItem
            onClick={() => {
              setOpen(false);
              onManage();
            }}
          />
        </div>
      )}
    </div>
  );
}

/** "Phân loại" on the list's filter row: show only the chats that have one of the ticked tags. */
export function TagFilter({
  tags,
  selected,
  onChange,
  onManage,
}: {
  tags: Tag[];
  selected: number[];
  onChange: (ids: number[]) => void;
  onManage: () => void;
}) {
  const { t } = useTranslation();
  const { open, setOpen, ref } = usePopover();
  const on = new Set(selected);
  const count = selected.filter((id) => tags.some((x) => x.id === id)).length;
  return (
    <div className="ib-pop-wrap ib-tagfilter" ref={ref}>
      <button
        type="button"
        className={`ib-pill-menu${count ? " on" : ""}`}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        {t("chatbots.inbox.tag.filter")}
        {count > 0 && ` (${count})`}
        <ChevronDown size={14} aria-hidden="true" />
      </button>
      {open && (
        <div className="ib-pop ib-pop-right" role="menu">
          <p className="ib-pop-title">{t("chatbots.inbox.tag.filterTitle")}</p>
          {tags.length === 0 && (
            <p className="cb-muted ib-pop-empty">
              {t("chatbots.inbox.tag.none")}
            </p>
          )}
          {tags.map((tag) => (
            <label key={tag.id} className="ib-pop-item ib-pop-check">
              <input
                type="checkbox"
                checked={on.has(tag.id)}
                onChange={(e) =>
                  onChange(
                    e.target.checked
                      ? [...selected, tag.id]
                      : selected.filter((id) => id !== tag.id),
                  )
                }
              />
              <TagIcon color={tag.color} size={18} />
              <span className="ib-pop-name">{tag.name}</span>
              <span className="cb-muted">{tag.count ?? 0}</span>
            </label>
          ))}
          <ManageItem
            onClick={() => {
              setOpen(false);
              onManage();
            }}
          />
        </div>
      )}
    </div>
  );
}

/** One label the bot can stay out of: its name and, when Eve knows it as a tag, its colour. */
export interface LabelOption {
  name: string;
  color?: string;
}

/** "Nhãn Zalo bot không tham gia" as a drop-down like the Zalo app's "Phân loại": one button that
 *  says how many are ticked (with a clear button), a menu of ticked rows with the coloured tag,
 *  and "Quản lý thẻ phân loại" at the foot. Names are matched without case. */
export function LabelMenu({
  options,
  selected,
  onChange,
  onManage,
}: {
  options: LabelOption[];
  selected: string[];
  onChange: (names: string[]) => void;
  onManage: () => void;
}) {
  const { t } = useTranslation();
  const { open, setOpen, ref } = usePopover();
  const same = (a: string, b: string) => a.toLowerCase() === b.toLowerCase();
  const ticked = (name: string) => selected.some((x) => same(x, name));
  return (
    <div className="ib-pop-wrap ib-labelmenu" ref={ref}>
      <div className={`ib-pill-menu ib-labelbtn${selected.length ? " on" : ""}`}>
        <button
          type="button"
          className="ib-labelbtn-main"
          aria-haspopup="menu"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
        >
          {selected.length > 0
            ? t("chatbots.form.skipCount", { count: selected.length })
            : t("chatbots.form.skipPick")}
          <ChevronDown size={14} aria-hidden="true" />
        </button>
        {selected.length > 0 && (
          <button
            type="button"
            className="ib-labelbtn-clear"
            aria-label={t("chatbots.form.skipClear")}
            title={t("chatbots.form.skipClear")}
            onClick={() => onChange([])}
          >
            <X size={14} aria-hidden="true" />
          </button>
        )}
      </div>
      {open && (
        <div className="ib-pop" role="menu">
          <p className="ib-pop-title">{t("chatbots.inbox.tag.filterTitle")}</p>
          {options.length === 0 && (
            <p className="cb-muted ib-pop-empty">
              {t("chatbots.form.skipLabelsNone")}
            </p>
          )}
          {options.map((o) => (
            <label key={o.name} className="ib-pop-item ib-pop-check">
              <input
                type="checkbox"
                checked={ticked(o.name)}
                onChange={(e) =>
                  onChange(
                    e.target.checked
                      ? [...selected, o.name]
                      : selected.filter((x) => !same(x, o.name)),
                  )
                }
              />
              <TagIcon color={o.color} size={18} />
              <span className="ib-pop-name">{o.name}</span>
            </label>
          ))}
          <ManageItem
            onClick={() => {
              setOpen(false);
              onManage();
            }}
          />
        </div>
      )}
    </div>
  );
}

function Swatches({
  value,
  onPick,
}: {
  value: string;
  onPick: (color: string) => void;
}) {
  const { t } = useTranslation();
  return (
    <span
      className="ib-swatches"
      role="group"
      aria-label={t("chatbots.inbox.tag.color")}
    >
      {TAG_COLORS.map((color) => (
        <button
          key={color}
          type="button"
          className={`ib-swatch ib-tagc-${color}`}
          aria-pressed={value === color}
          aria-label={t(`chatbots.inbox.tag.colors.${color}`)}
          title={t(`chatbots.inbox.tag.colors.${color}`)}
          onClick={() => onPick(color)}
        />
      ))}
    </span>
  );
}

function ManageRow({
  tag,
  busy,
  run,
}: {
  tag: Tag;
  busy: boolean;
  run: (work: () => Promise<unknown>) => void;
}) {
  const { t } = useTranslation();
  const [name, setName] = useState(tag.name);
  return (
    <li className="ib-manage-row">
      <TagIcon color={tag.color} size={18} />
      <input
        value={name}
        maxLength={40}
        aria-label={t("chatbots.inbox.tag.name")}
        disabled={busy}
        onChange={(e) => setName(e.target.value)}
        onBlur={() => {
          const next = name.trim();
          if (!next) setName(tag.name);
          else if (next !== tag.name)
            run(() => updateTag(tag.id, { name: next }));
        }}
      />
      <Swatches
        value={tag.color}
        onPick={(color) => run(() => updateTag(tag.id, { color }))}
      />
      <button
        type="button"
        className="secondary danger"
        disabled={busy}
        onClick={() => {
          void confirm({
            body: t("chatbots.inbox.tag.removeConfirm", { name: tag.name }),
            confirmLabel: t("chatbots.inbox.tag.remove"),
            tone: "danger",
          }).then((ok) => {
            if (ok) run(() => deleteTag(tag.id));
          });
        }}
      >
        {t("chatbots.inbox.tag.remove")}
      </button>
    </li>
  );
}

/** "Quản lý thẻ phân loại": rename, recolour, delete and add tags. */
export function TagManager({
  tags,
  onClose,
  onChanged,
}: {
  tags: Tag[];
  onClose: () => void;
  onChanged: () => void;
}) {
  const { t } = useTranslation();
  const titleId = useId();
  const box = useRef<HTMLDivElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [name, setName] = useState("");
  const [color, setColor] = useState<string>(
    TAG_COLORS[tags.length % TAG_COLORS.length] ?? "blue",
  );
  const [synced, setSynced] = useState("");

  useEffect(() => {
    box.current?.focus();
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [onClose]);

  function run(work: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    work()
      .then(onChanged)
      .catch((err: unknown) => setError(errorText(err)))
      .finally(() => setBusy(false));
  }

  return createPortal(
    <div
      className="key-scrim"
      onPointerDown={(e) => e.target === e.currentTarget && onClose()}
    >
      <div
        className="key-dialog ib-manage"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        ref={box}
        tabIndex={-1}
      >
        <div className="key-dialog-head">
          <h2 id={titleId}>
            <TagGlyph aria-hidden="true" />
            {t("chatbots.inbox.tag.manage")}
          </h2>
          <button
            type="button"
            className="ibtn"
            onClick={onClose}
            aria-label={t("chatbots.inbox.tag.close")}
          >
            <X aria-hidden="true" />
          </button>
        </div>
        <div className="key-dialog-body">
          {tags.length === 0 && (
            <p className="cb-muted">{t("chatbots.inbox.tag.none")}</p>
          )}
          <ul className="ib-manage-list">
            {tags.map((tag) => (
              <ManageRow
                key={`${tag.id}:${tag.name}`}
                tag={tag}
                busy={busy}
                run={run}
              />
            ))}
          </ul>
          <form
            className="ib-manage-add"
            onSubmit={(e) => {
              e.preventDefault();
              const next = name.trim();
              if (!next) return;
              run(async () => {
                await createTag(next, color);
                setName("");
                setColor(
                  TAG_COLORS[(tags.length + 1) % TAG_COLORS.length] ?? "blue",
                );
              });
            }}
          >
            <TagIcon color={color} size={18} />
            <input
              value={name}
              maxLength={40}
              placeholder={t("chatbots.inbox.tag.newName")}
              aria-label={t("chatbots.inbox.tag.newName")}
              onChange={(e) => setName(e.target.value)}
            />
            <Swatches value={color} onPick={setColor} />
            <button type="submit" disabled={busy || !name.trim()}>
              {t("chatbots.inbox.tag.add")}
            </button>
          </form>
          <div className="ib-manage-sync">
            <button
              type="button"
              className="secondary"
              disabled={busy}
              onClick={() => {
                setSynced("");
                run(async () => {
                  const r = await syncZaloLabels();
                  setSynced(
                    r.failed.length > 0
                      ? t("chatbots.inbox.tag.syncFailed", {
                          names: r.failed.join(", "),
                        })
                      : t("chatbots.inbox.tag.synced", {
                          created: r.created,
                          assigned: r.assigned,
                          removed: r.removed,
                          recoloured: r.recoloured,
                          pushed: r.pushed,
                        }),
                  );
                });
              }}
            >
              {t("chatbots.inbox.tag.sync")}
            </button>
            <span className="cb-muted">{t("chatbots.inbox.tag.syncHint")}</span>
          </div>
          {synced && <p role="status" className="cb-muted">{synced}</p>}
          {error && <p className="cb-error">{error}</p>}
        </div>
      </div>
    </div>,
    document.body,
  );
}
