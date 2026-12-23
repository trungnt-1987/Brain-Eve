// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The parts every screen of the phone layout is made of (v0.1.29): rows edge to edge, tabs, one strip
// of chips, tiles two in a row and a one-line warning. Each row keeps its other actions behind one
// "⋯". Styles: shell/phone/phone.css. Screens use them only while usePhone() says so.
import { ChevronDown, ChevronRight, Ellipsis, type LucideIcon, TriangleAlert } from 'lucide-react';
import { type ReactNode, useEffect, useId, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

import { ActionSheet, Sheet, type SheetEntry } from './Sheet';
import { keepSelectedTabInView } from './tabs';

/** "⋯" of one row. ``name`` says which row, for a screen reader and as the title of the sheet. */
export function RowMenu({ name, items, label }: { name: string; items: readonly SheetEntry[]; label?: string }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  if (items.length === 0) return null;
  return (
    <>
      <button
        type="button"
        className="pb-ib quiet"
        aria-label={label ?? t('phone.moreFor', { name })}
        aria-haspopup="dialog"
        onClick={() => setOpen(true)}
      >
        <Ellipsis aria-hidden="true" />
      </button>
      {open && <ActionSheet title={name} items={items} onClose={() => setOpen(false)} />}
    </>
  );
}

interface PhoneItemProps {
  icon?: LucideIcon;
  /** In place of the icon: an avatar, a logo, a dot. */
  mark?: ReactNode;
  title: ReactNode;
  sub?: ReactNode;
  /** Two lines for the second text instead of one. */
  wrap?: boolean;
  /** Pressing the row; without either the row is plain text. */
  onOpen?: () => void;
  to?: string;
  openLabel?: string;
  /** What stands at the right: a value, a switch, a button. */
  right?: ReactNode;
  /** An arrow at the end: the row opens something. */
  go?: boolean;
  menu?: readonly SheetEntry[];
  menuName?: string;
  current?: boolean;
  className?: string;
  id?: string;
  children?: ReactNode;
}

export function PhoneItem({
  icon: Icon,
  mark,
  title,
  sub,
  wrap = false,
  onOpen,
  to,
  openLabel,
  right,
  go = false,
  menu,
  menuName,
  current,
  className,
  id,
  children,
}: PhoneItemProps) {
  const text = (
    <>
      <b>{title}</b>
      {sub && <small className={wrap ? 'l2' : undefined}>{sub}</small>}
    </>
  );
  return (
    <li id={id} className={`ph-li${sub ? ' two' : ''}${!mark && !Icon ? ' plain' : ''}${className ? ` ${className}` : ''}`}>
      {mark ?? (Icon && <Icon aria-hidden="true" />)}
      {to ? (
        <Link to={to} className="ph-main" aria-label={openLabel} aria-current={current ? 'true' : undefined}>
          {text}
        </Link>
      ) : onOpen ? (
        <button type="button" className="ph-main" aria-label={openLabel} aria-current={current ? 'true' : undefined} onClick={onOpen}>
          {text}
        </button>
      ) : (
        <div className="ph-main">{text}</div>
      )}
      {right}
      {go && <ChevronRight className="ph-go" aria-hidden="true" />}
      {menu && menu.length > 0 && <RowMenu name={menuName ?? (typeof title === 'string' ? title : '')} items={menu} />}
      {children}
    </li>
  );
}

export interface PhoneTab<T extends string> {
  id: T;
  label: string;
  count?: number | null;
  /** The count asks for something (red) instead of just telling a number. */
  alert?: boolean;
}

export function PhoneTabs<T extends string>({
  label,
  tabs,
  value,
  onChange,
}: {
  label: string;
  tabs: readonly PhoneTab<T>[];
  value: T;
  onChange: (id: T) => void;
}) {
  const bar = useRef<HTMLDivElement>(null);
  useEffect(() => keepSelectedTabInView(bar.current), [value]);
  return (
    <div className="ph-tabs" role="tablist" aria-label={label} ref={bar}>
      {tabs.map((tab) => (
        <button key={tab.id} type="button" role="tab" aria-selected={tab.id === value} onClick={() => onChange(tab.id)}>
          {tab.label}
          {tab.count !== undefined && tab.count !== null && (tab.count > 0 || !tab.alert) && (
            <>
              {' '}
              <i className={tab.alert ? 'ph-n' : 'ph-q'}>{tab.count}</i>
            </>
          )}
        </button>
      ))}
    </div>
  );
}

export interface PhoneChip<T extends string> {
  id: T;
  label: ReactNode;
  count?: number | null;
}

/** One row of choices that scrolls sideways; ``end`` stays in place at the right (a filter icon). */
export function PhoneChips<T extends string>({
  label,
  chips,
  value,
  onChange,
  end,
}: {
  label: string;
  chips: readonly PhoneChip<T>[];
  value: T | readonly T[];
  onChange: (id: T) => void;
  end?: ReactNode;
}) {
  const on = (id: T) => (Array.isArray(value) ? value.includes(id) : value === id);
  return (
    <div className="ph-strip">
      <div className="ph-chips" role="group" aria-label={label}>
        {chips.map((chip) => (
          <button key={chip.id} type="button" className="ph-chip" aria-pressed={on(chip.id)} onClick={() => onChange(chip.id)}>
            {chip.label}
            {chip.count !== undefined && chip.count !== null && <em> {chip.count}</em>}
          </button>
        ))}
      </div>
      {end}
    </div>
  );
}

/** One of the tiles that stand two in a row. */
export function PhoneTile({
  icon: Icon,
  tone,
  label,
  value,
  dot,
  danger,
  onOpen,
  to,
  current,
}: {
  icon: LucideIcon;
  /** A colour token without the dashes, e.g. "warn". */
  tone?: string;
  label: string;
  value?: ReactNode;
  /** Read out after the name; seen as a red dot. */
  dot?: string;
  danger?: boolean;
  onOpen?: () => void;
  to?: string;
  current?: boolean;
}) {
  const inner = (
    <>
      <Icon aria-hidden="true" style={tone ? { color: `var(--${tone})` } : undefined} />
      <span className="ph-tile-label">{label}</span>
      {value !== undefined && value !== null && value !== '' && <em>{value}</em>}
      {dot && (
        <>
          {' '}
          <span className="visually-hidden">({dot})</span>
          <span className="ph-dot" aria-hidden="true" />
        </>
      )}
    </>
  );
  const className = `ph-tile${danger ? ' danger' : ''}`;
  if (to) {
    return (
      <Link to={to} className={className} aria-current={current ? 'page' : undefined}>
        {inner}
      </Link>
    );
  }
  return (
    <button type="button" className={className} aria-current={current ? 'page' : undefined} onClick={onOpen}>
      {inner}
    </button>
  );
}

/** A warning in one line; what it means and what to do open with "Xem". */
export function PhoneWarn({ text, children }: { text: string; children?: ReactNode }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <div className="ph-warn" role="status">
      <TriangleAlert aria-hidden="true" />
      <span>{text}</span>
      {children && (
        <button type="button" onClick={() => setOpen(true)} aria-label={t('phone.seeFor', { name: text })} aria-haspopup="dialog">
          {t('phone.see')}
        </button>
      )}
      {open && (
        <Sheet title={text} onClose={() => setOpen(false)}>
          <div className="sheet-text">{children}</div>
        </Sheet>
      )}
    </div>
  );
}

export interface PhoneOption<T extends string> {
  value: T;
  label: string;
  /** A second, smaller line. */
  sub?: string;
  icon?: LucideIcon;
  mark?: ReactNode;
  disabled?: boolean;
}

/** One value out of a few: the row shows the one in force, pressing anywhere on it opens the list.
 * It stands at the right of a row that carries its name (``labelId``). */
export function PhoneChoice<T extends string>({
  labelId,
  title,
  value,
  options,
  onChange,
  note,
  disabled = false,
  shown,
}: {
  labelId: string;
  /** The heading of the sheet; left out it is the text of the element ``labelId``. */
  title?: string;
  value: T;
  options: readonly PhoneOption<T>[];
  onChange: (value: T) => void;
  /** What the setting does, under the choices. */
  note?: ReactNode;
  disabled?: boolean;
  /** In place of the label of the choice in force. */
  shown?: ReactNode;
}) {
  const id = useId();
  const [open, setOpen] = useState<string | null>(null);
  const chosen = options.find((o) => o.value === value);
  const items: SheetEntry[] = options.map((o) => ({
    id: o.value,
    icon: o.icon,
    mark: o.mark,
    label: o.label,
    sub: o.sub,
    disabled: o.disabled,
    checked: o.value === value,
    onSelect: () => {
      if (o.value !== value) onChange(o.value);
    },
  }));
  if (note) items.push({ note });
  return (
    <>
      <button
        type="button"
        id={id}
        className="ph-pick"
        aria-labelledby={`${labelId} ${id}`}
        aria-haspopup="dialog"
        disabled={disabled}
        onClick={() => setOpen(title ?? document.getElementById(labelId)?.textContent ?? '')}
      >
        <span className="ph-val">{shown ?? chosen?.label ?? value}</span>
        <ChevronRight className="ph-go" aria-hidden="true" />
      </button>
      {open !== null && <ActionSheet title={open} items={items} onClose={() => setOpen(null)} />}
    </>
  );
}

/** A row that keeps a form or a longer list out of the page: pressing it opens that in a sheet. */
export function PhoneFold({
  title,
  value,
  sub,
  icon,
  tall,
  children,
}: {
  title: string;
  value?: ReactNode;
  sub?: ReactNode;
  icon?: LucideIcon;
  tall?: boolean;
  /** A function gets the way to close the sheet. */
  children: ReactNode | ((close: () => void) => ReactNode);
}) {
  const [open, setOpen] = useState(false);
  const close = () => setOpen(false);
  return (
    <PhoneItem
      icon={icon}
      title={title}
      sub={sub}
      right={value !== undefined && value !== null && value !== '' ? <span className="ph-val">{value}</span> : undefined}
      go
      onOpen={() => setOpen(true)}
    >
      {open && (
        <Sheet title={title} tall={tall} className="fold" onClose={close}>
          {typeof children === 'function' ? children(close) : children}
        </Sheet>
      )}
    </PhoneItem>
  );
}

/** A chip that holds one choice of a list ("Tháng này ▾"): pressing it opens the list. */
export function PhonePickChip<T extends string>({
  label,
  value,
  options,
  onChange,
  plain,
}: {
  /** What is being chosen, read out and shown as the heading of the sheet. */
  label: string;
  value: T;
  options: readonly PhoneOption<T>[];
  onChange: (value: T) => void;
  /** The value that filters nothing: the chip stays quiet and shows ``label``. */
  plain?: T;
}) {
  const [open, setOpen] = useState(false);
  const chosen = options.find((o) => o.value === value);
  return (
    <>
      <button
        type="button"
        className={`ph-chip${plain !== undefined && value !== plain ? ' on' : ''}`}
        aria-haspopup="dialog"
        aria-label={`${label}: ${chosen?.label ?? value}`}
        onClick={() => setOpen(true)}
      >
        {value === plain ? label : (chosen?.label ?? value)}
        <ChevronDown aria-hidden="true" />
      </button>
      {open && (
        <ActionSheet
          title={label}
          onClose={() => setOpen(false)}
          items={options.map((o) => ({
            id: o.value,
            icon: o.icon,
            mark: o.mark,
            label: o.label,
            sub: o.sub,
            checked: o.value === value,
            onSelect: () => onChange(o.value),
          }))}
        />
      )}
    </>
  );
}
