// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// One way to say a field is wrong (UI/UX phase 2, v0.1.9; standard 07 part 4; UI-044 to UI-047):
// the Save button stays pressable; pressing it with a field missing or wrong gives the field a red
// border and aria-invalid, a line under it in the interface language (linked by aria-describedby),
// and moves the cursor to the first wrong field, scrolled into sight. No browser bubble (noValidate).
import { CircleAlert } from 'lucide-react';
import { useTranslation } from 'react-i18next';

import './fields.css';

/** The line under a wrong field. Give the field aria-describedby={id}. */
export function FieldError({ id, text }: { id: string; text: string | null | undefined }) {
  if (!text) return null;
  return (
    <p id={id} className="field-error" role="alert">
      <CircleAlert aria-hidden="true" />
      {text}
    </p>
  );
}

/** The "*" after the label of a field that must be filled. Drawn by CSS (fields.css) so it stays
 * out of the field's accessible name; screen readers hear aria-required on the field instead. */
export function RequiredMark() {
  const { t } = useTranslation();
  return <span className="field-req" aria-hidden="true" title={t('common.form.requiredMark')} />;
}

/** Scroll to the first field marked aria-invalid inside root and put the cursor in it. */
export function focusFirstInvalid(root: ParentNode | null | undefined): void {
  // After React has drawn the new aria-invalid marks.
  requestAnimationFrame(() => {
    const field = root?.querySelector<HTMLElement>('[aria-invalid="true"]');
    if (!field) return;
    field.scrollIntoView?.({ block: 'center', behavior: 'smooth' });
    field.focus({ preventScroll: true });
  });
}

/** Props for a field that may be wrong. */
export function invalidProps(id: string, error: string | null | undefined) {
  return error ? { 'aria-invalid': true as const, 'aria-describedby': id } : {};
}

/** True for an http(s) address with a host, e.g. https://example.com/v1 or http://10.0.0.5:11434. */
export function isWebAddress(text: string): boolean {
  try {
    const url = new URL(text.trim());
    return (url.protocol === 'http:' || url.protocol === 'https:') && url.hostname !== '';
  } catch {
    return false;
  }
}
