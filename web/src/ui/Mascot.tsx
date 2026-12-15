// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// An assistant's picture: the uploaded one, else its mascot, else a mascot picked from its name.
import {
  defaultMascot,
  type MascotSpec,
  mascotMarkup,
  parseMascot,
} from "./mascots";

interface MascotProps {
  spec: MascotSpec;
  size?: number;
  className?: string;
}

export function Mascot({ spec, size = 40, className }: MascotProps) {
  return (
    <svg
      className={className}
      viewBox="0 0 64 64"
      width={size}
      height={size}
      role="img"
      aria-hidden="true"
      // Markup of fixed shapes and four small numbers, see mascotMarkup: no text of a user goes in.
      // nosemgrep: typescript.react.security.audit.react-dangerouslysetinnerhtml.react-dangerouslysetinnerhtml
      dangerouslySetInnerHTML={{ __html: mascotMarkup(spec) }}
    />
  );
}

interface AvatarProps {
  slug: string;
  avatar?: string | null;
  avatarUrl?: string | null;
  size?: number;
  className?: string;
}

export function AgentAvatar({
  slug,
  avatar,
  avatarUrl,
  size = 40,
  className,
}: AvatarProps) {
  if (avatarUrl) {
    return (
      <img
        className={`eve-avatar ${className ?? ""}`.trim()}
        src={avatarUrl}
        width={size}
        height={size}
        alt=""
        aria-hidden="true"
        loading="lazy"
      />
    );
  }
  return (
    <Mascot
      className={className}
      spec={parseMascot(avatar) ?? defaultMascot(slug)}
      size={size}
    />
  );
}
