// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The dialog behind the pencil of the Thông tin panel (v0.1.5): the owner corrects how the bot
// addresses a customer, the phone, the email and the profile the bot reads. The name is shown but
// never editable: it comes from Zalo.
import { X } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useTranslation } from "react-i18next";

import type { Profile } from "./api";

export interface ProfileValues {
  xung_ho: string;
  phone: string;
  email: string;
  notes: string;
}

export function ProfileEditor({
  name,
  profile,
  onSave,
  onClose,
}: {
  name: string;
  profile: Profile;
  onSave: (values: ProfileValues) => Promise<void>;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const titleId = useId();
  const box = useRef<HTMLDivElement>(null);
  const [xungHo, setXungHo] = useState(profile.xung_ho ?? "");
  const [phone, setPhone] = useState(profile.phone ?? "");
  const [email, setEmail] = useState(profile.email ?? "");
  const [notes, setNotes] = useState(profile.notes ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    box.current?.focus();
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, [onClose]);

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
          <h2 id={titleId}>{t("chatbots.inbox.info.editTitle")}</h2>
          <button
            type="button"
            className="ibtn"
            onClick={onClose}
            aria-label={t("chatbots.inbox.info.cancel")}
          >
            <X aria-hidden="true" />
          </button>
        </div>
        <form
          className="key-dialog-body ib-contact"
          onSubmit={(e) => {
            e.preventDefault();
            setBusy(true);
            setError("");
            onSave({ xung_ho: xungHo, phone, email, notes })
              .then(onClose)
              .catch((err: unknown) =>
                setError(err instanceof Error ? err.message : String(err)),
              )
              .finally(() => setBusy(false));
          }}
        >
          <div className="ib-contact-row">
            <span>{t("chatbots.inbox.info.name")}</span>
            <span
              className="ib-contact-name"
              title={t("chatbots.inbox.info.nameHint")}
            >
              {name}
            </span>
          </div>
          <label>
            {t("chatbots.inbox.info.xungHo")}
            <input
              value={xungHo}
              maxLength={40}
              placeholder={t("chatbots.inbox.info.xungHoHint")}
              onChange={(e) => setXungHo(e.target.value)}
            />
          </label>
          <label>
            {t("chatbots.inbox.info.phone")}
            <input
              value={phone}
              maxLength={40}
              onChange={(e) => setPhone(e.target.value)}
            />
          </label>
          <label>
            {t("chatbots.inbox.info.email")}
            <input
              value={email}
              maxLength={200}
              onChange={(e) => setEmail(e.target.value)}
            />
          </label>
          <label className="ib-contact-wide">
            {t("chatbots.inbox.info.profile")}
            <textarea
              value={notes}
              rows={6}
              maxLength={1500}
              placeholder={t("chatbots.inbox.info.profileHint")}
              onChange={(e) => setNotes(e.target.value)}
            />
          </label>
          {error && <p className="cb-error">{error}</p>}
          <div className="ib-contact-actions">
            <button type="button" className="secondary" onClick={onClose}>
              {t("chatbots.inbox.info.cancel")}
            </button>
            <button type="submit" className="primary" disabled={busy}>
              {t("chatbots.inbox.info.save")}
            </button>
          </div>
        </form>
      </div>
    </div>,
    document.body,
  );
}
