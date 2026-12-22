// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The picture of an assistant in its Cài đặt tab (v0.1.4): a big preview, "Tải ảnh lên", and a
// picker of Eve's mascots (two sets, ten colours, three expressions).
import { ChevronDown, ChevronRight, ImageUp, Trash2 } from 'lucide-react';
import { type CSSProperties, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { AvatarFileError, AVATAR_TYPES, toAvatarPng } from '../settings/avatarImage';
import '../settings/i18n';
import { AgentAvatar, Mascot } from '../../ui/Mascot';
import { defaultMascot, MASCOT_EYES, MASCOT_PALETTES, MASCOT_SETS, type MascotSpec, mascotString, parseMascot } from '../../ui/mascots';

interface Props {
  slug: string;
  /** The mascot saved on the form ("" = one picked from the name). */
  avatar: string;
  /** The picture on screen (an uploaded one), or null when a mascot shows. */
  imageUrl: string | null;
  onMascot: (value: string) => void;
  /** A new picture (already a square PNG) with a preview for the page, or null to remove it. */
  onPicture: (png: Blob | null, preview: string | null) => void;
}

export function AvatarEditor({ slug, avatar, imageUrl, onMascot, onPicture }: Props) {
  const { t } = useTranslation();
  const picker = useRef<HTMLInputElement>(null);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const spec: MascotSpec = parseMascot(avatar) ?? defaultMascot(slug);
  const update = (patch: Partial<MascotSpec>) => onMascot(mascotString({ ...spec, ...patch }));

  function choose(file: File | undefined) {
    if (!file) return;
    setError(null);
    toAvatarPng(file).then(
      (png) => {
        // The app's CSP allows data: images but not blob: ones.
        const reader = new FileReader();
        reader.onload = () => onPicture(png, typeof reader.result === 'string' ? reader.result : null);
        reader.readAsDataURL(png);
      },
      // The reason is a code ('type', 'size', 'read'), never shown as it is (QA5-008).
      (err: unknown) => setError(t(`settings.profile.error.${err instanceof AvatarFileError ? err.reason : 'read'}`)),
    );
  }

  const shapes = MASCOT_SETS[spec.set]?.shapes ?? [];
  return (
    <div className="pt-avedit">
      <div className="pt-avedit-big">
        <AgentAvatar slug={slug} avatar={avatar} avatarUrl={imageUrl} size={96} />
        {/* "Xoá ảnh" sits on the picture's corner (v0.1.22), so the two buttons below stay on
            one row also when a picture is uploaded. */}
        {imageUrl && (
          <button
            type="button"
            className="pt-avdel"
            title={t('partners.avatar.removeImage')}
            aria-label={t('partners.avatar.removeImage')}
            onClick={() => onPicture(null, null)}
          >
            <Trash2 aria-hidden="true" />
          </button>
        )}
      </div>
      <div className="pt-inline pt-avedit-actions">
        <button type="button" className="cx-ghost pt-small" onClick={() => picker.current?.click()}>
          <ImageUp aria-hidden="true" />
          {t('partners.avatar.upload')}
        </button>
        {/* v0.1.22 (owner 19/12): "Tải ảnh lên" and "Đổi hình đại diện" on one row. */}
        <button type="button" className="pt-linkbtn" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
          {open ? <ChevronDown aria-hidden="true" /> : <ChevronRight aria-hidden="true" />}
          {t('partners.avatar.change')}
        </button>
      </div>
      <input
        ref={picker}
        type="file"
        accept={AVATAR_TYPES}
        hidden
        data-testid="agent-avatar-input"
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = '';
          choose(file);
        }}
      />
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {open && (
        <div className="pt-avpick">
          <div className="pt-seg" role="group" aria-label={t('partners.avatar.set')}>
            {MASCOT_SETS.map((s, i) => (
              <button key={s.name} type="button" aria-pressed={spec.set === i} onClick={() => update({ set: i, shape: 0 })}>
                {s.name}
              </button>
            ))}
          </div>
          <div className="pt-shapes" role="group" aria-label={t('partners.avatar.shape')}>
            {shapes.map((s, i) => (
              <button
                key={s.name}
                type="button"
                title={s.name}
                aria-label={s.name}
                aria-pressed={!imageUrl && spec.shape === i && Boolean(parseMascot(avatar))}
                onClick={() => update({ shape: i })}
              >
                <Mascot spec={{ ...spec, shape: i }} size={56} />
              </button>
            ))}
          </div>
          <div className="pt-pal" role="group" aria-label={t('partners.avatar.color')}>
            {MASCOT_PALETTES.map((p, i) => (
              <button
                key={p.name}
                type="button"
                title={p.name}
                aria-label={p.name}
                aria-pressed={spec.pal === i}
                style={{ '--sw': `linear-gradient(135deg, ${p.c2}, ${p.c1})` } as CSSProperties}
                onClick={() => update({ pal: i })}
              />
            ))}
          </div>
          <div className="pt-seg" role="group" aria-label={t('partners.avatar.eyes')}>
            {MASCOT_EYES.map((eye, i) => (
              <button key={eye} type="button" aria-pressed={spec.eye === i} onClick={() => update({ eye: i })}>
                {t(`partners.avatar.eye.${eye}`)}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
