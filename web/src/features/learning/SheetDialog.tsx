// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The larger dialogs of Kỹ năng, Eve Store and the like (v0.1.29): the box of a computer with its
// head, body and foot, and on a phone the same content in a sheet from the bottom edge.
import { type LucideIcon, X } from 'lucide-react';
import { type ReactNode, type RefObject, useId, useRef } from 'react';
import { createPortal } from 'react-dom';

import { Sheet, useAsk } from '../../ui/Sheet';
import { usePhone } from '../../ui/usePhone';
import { useDialogKeys } from './dialog';

interface Props {
  title: string;
  icon: LucideIcon;
  onClose: () => void;
  closeLabel: string;
  /** Where the focus starts on a computer; the close button when left out. */
  first?: RefObject<HTMLElement | null>;
  /** Classes of the box, its body and its foot on a computer. */
  box: string;
  body: string;
  footClass?: string;
  foot?: ReactNode;
  /** Text not saved yet: closing by the cross, Esc or a click outside asks first. */
  unsaved?: boolean;
  children: ReactNode;
}

export function SheetDialog(props: Props) {
  const phone = usePhone();
  if (!phone) return <Box {...props} />;
  return (
    <Sheet title={props.title} tall className="fold" closeLabel={props.closeLabel} unsaved={props.unsaved} onClose={props.onClose}>
      <div className={`sheet-text ph-one ${props.body}`}>{props.children}</div>
      {props.foot ? <div className="ph-row ph-foot">{props.foot}</div> : null}
    </Sheet>
  );
}

function Box({ title, icon: Icon, onClose, closeLabel, first, box, body, footClass, foot, unsaved = false, children }: Props) {
  const titleId = useId();
  const frame = useRef<HTMLDivElement>(null);
  const cross = useRef<HTMLButtonElement>(null);
  const ask = useAsk();
  async function leave() {
    // Esc belongs to the question that lies on top.
    if (document.querySelector('.cf-scrim')) return;
    if (!unsaved || (await ask())) onClose();
  }
  useDialogKeys(frame, first ?? cross, () => void leave());
  return createPortal(
    <div className="key-scrim" onPointerDown={(e) => e.target === e.currentTarget && void leave()}>
      <div className={`key-dialog ${box}`} role="dialog" aria-modal="true" aria-labelledby={titleId} ref={frame} tabIndex={-1}>
        <div className="key-dialog-head">
          <h2 id={titleId}>
            <Icon aria-hidden="true" />
            {title}
          </h2>
          <button type="button" className="ibtn" ref={cross} onClick={() => void leave()} aria-label={closeLabel}>
            <X aria-hidden="true" />
          </button>
        </div>
        <div className={`key-dialog-body ${body}`}>{children}</div>
        {foot ? <div className={footClass}>{foot}</div> : null}
      </div>
    </div>,
    document.body,
  );
}
