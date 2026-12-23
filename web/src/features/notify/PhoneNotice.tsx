// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// One notice on a phone (v0.1.29), the same in the bell and on the Thông báo page: a tap opens what
// it is about; reading, keeping, "Nên báo" / "Không cần báo" and deleting wait behind its "⋯".
import { Archive, ArchiveRestore, Ellipsis, Mail, MailOpen, TextSelect, ThumbsDown, ThumbsUp, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { ActionSheet, type SheetEntry } from '../../ui/Sheet';
import type { InboxItem } from '../tasks/api';
import { FeedbackNote, useFeedback } from './filter';
import { CategoryIcon, categoryLabel } from './kinds';

interface Props {
  item: InboxItem;
  when: string;
  id?: string;
  focus?: boolean;
  /** The body starts unfolded (a push that points at this notice). */
  unfolded?: boolean;
  onOpen: () => void;
  onRead: () => void;
  onArchive?: () => void;
  onDelete: () => void;
}

export function PhoneNotice({ item, when, id, focus = false, unfolded = false, onOpen, onRead, onArchive, onDelete }: Props) {
  const { t } = useTranslation();
  const [menu, setMenu] = useState(false);
  const [whole, setWhole] = useState(unfolded);
  const feedback = useFeedback(item);
  const line = [
    t(`notify.groups.${item.group ?? 'other'}`, { defaultValue: categoryLabel(item.category, t) }),
    when,
    item.filtered ? t(`notify.filter.why.${item.filtered}`) : '',
    item.untrusted ? t('notify.page.untrusted') : '',
  ].filter(Boolean);
  const rows: SheetEntry[] = [
    {
      icon: item.read ? Mail : MailOpen,
      label: item.read ? t('notify.phone.markUnread') : t('notify.phone.markRead'),
      onSelect: onRead,
    },
  ];
  if (item.body) {
    rows.push({ icon: TextSelect, label: whole ? t('notify.page.less') : t('notify.phone.whole'), onSelect: () => setWhole((v) => !v) });
  }
  if (onArchive) {
    rows.push({
      icon: item.archived ? ArchiveRestore : Archive,
      label: item.archived ? t('notify.page.unarchive') : t('notify.page.archive'),
      onSelect: onArchive,
    });
  }
  rows.push(
    { icon: ThumbsUp, label: t('notify.phone.needed'), checked: feedback.value === 'needed', onSelect: () => void feedback.press('needed') },
    {
      icon: ThumbsDown,
      label: t('notify.phone.notNeeded'),
      checked: feedback.value === 'not_needed',
      onSelect: () => void feedback.press('not_needed'),
    },
    '-',
    { icon: Trash2, label: t('notify.page.delete'), danger: true, onSelect: onDelete },
  );
  return (
    <li id={id} className={`ph-li two nt-ph${item.read ? '' : ' unread'}${focus ? ' focus' : ''}`}>
      <CategoryIcon category={item.category} />
      <button type="button" className="ph-main" onClick={onOpen}>
        <b>
          {item.title}
          {!item.read && <span className="visually-hidden"> ({t('notify.page.unread')})</span>}
        </b>
        <small>
          {line.join(' · ')}
          {!whole && item.body && ` · ${item.body}`}
        </small>
      </button>
      {!item.read && <span className="nt-dot" aria-hidden="true" />}
      <button
        type="button"
        className="pb-ib quiet"
        aria-label={t('phone.moreFor', { name: item.title })}
        aria-haspopup="dialog"
        onClick={() => setMenu(true)}
      >
        <Ellipsis aria-hidden="true" />
      </button>
      {whole && item.body && <p className="nt-ph-body">{item.body}</p>}
      <FeedbackNote {...feedback} />
      {menu && <ActionSheet title={item.title} items={rows} onClose={() => setMenu(false)} />}
    </li>
  );
}
