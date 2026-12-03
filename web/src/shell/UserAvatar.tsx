// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The account's picture and name, the same in the sidebar foot and in Cài đặt > Tài khoản
// (M12 D2-31, owner 03/12): the uploaded picture when there is one, else the first letter; the
// display name when set, else the sign-in name.
import { useState } from 'react';

import type { SessionInfo } from '../api';

/** The name shown for the account. */
export function shownName(session: SessionInfo): string {
  return session.display_name?.trim() || session.username;
}

/** Picture or first letter. Decorative: the name is always written next to it. */
export function UserAvatar({ session, className }: { session: SessionInfo; className: string }) {
  const [broken, setBroken] = useState<string | null>(null);
  const url = session.avatar_url ?? null;
  if (url && broken !== url) {
    return (
      <span className={`${className} has-img`} aria-hidden="true">
        <img src={url} alt="" width={40} height={40} decoding="async" onError={() => setBroken(url)} />
      </span>
    );
  }
  return (
    <span className={className} aria-hidden="true">
      {(Array.from(shownName(session))[0] ?? '?').toLocaleUpperCase()}
    </span>
  );
}
