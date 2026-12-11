// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Zero-setup link with Eve (v0.0.4, as in ma_nguon-mau: nothing to install for Zalo cá nhân).
// When the owner switches Zalo cá nhân on, eve-server writes link.json (the shared secret and the
// webhook path of the Brain that has the channel) into a Docker volume that only eve-server and
// this sidecar mount. The sidecar waits for that file, then follows changes to it. Settings in
// zalo-personal.env (EVE_SIDECAR_SECRET, EVE_WEBHOOK_PATH, from the older setup script) win.

import { readFileSync } from 'node:fs';

// Printable ASCII without spaces: the secrets Eve makes are 64 hex characters, older ones came
// from openssl rand -hex 32.
const SECRET = /^[\x21-\x7e]{32,512}$/;
const PATH = /^\/webhooks\/(b\/[a-z0-9]{8}\/)?ch\/zalo_personal\/[A-Za-z0-9_-]{8,128}$/;

/** The link Eve wrote, or null while there is none (or it is not readable or not valid). */
export function readLink(file) {
  let raw;
  try {
    raw = JSON.parse(readFileSync(file, 'utf8'));
  } catch {
    return null;
  }
  if (!raw || typeof raw !== 'object') return null;
  const secret = typeof raw.secret === 'string' ? raw.secret : '';
  const webhookPath = typeof raw.webhook_path === 'string' ? raw.webhook_path : '';
  if (!SECRET.test(secret) || !PATH.test(webhookPath)) return null;
  return { secret, webhookPath };
}
