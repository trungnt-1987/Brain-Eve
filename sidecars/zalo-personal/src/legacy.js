// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// Installs set up with the old zalo-personal-setup.sh (v0.0.3 and before) kept the Zalo logins in
// ./volumes/zalo-personal. Since v0.4.0 they live in a Docker volume made with the right owner.
// On the first start with an empty volume the old folder (mounted read-only) is copied over, so
// an update needs no .env line and no new QR scan. The old folder is left as it is.

import { cp, readdir, realpath } from 'node:fs/promises';

async function entries(dir) {
  try {
    return await readdir(dir);
  } catch {
    return null;
  }
}

/** Copy the old folder into the data folder once. Returns whether anything was copied. */
export async function adoptLegacy(dataDir, legacyDir) {
  const old = await entries(legacyDir);
  if (!old || old.length === 0) return false;
  const now = await entries(dataDir);
  if (now === null || now.length > 0) return false;
  // EVE_ZALO_DATA_PATH may point both at the same host folder.
  if ((await realpath(dataDir)) === (await realpath(legacyDir))) return false;
  await cp(legacyDir, dataDir, {
    recursive: true,
    force: false,
    errorOnExist: false,
    preserveTimestamps: true,
  });
  return true;
}
