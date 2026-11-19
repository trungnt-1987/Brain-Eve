// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Ngô Thành Trung and Brain Eve contributors
// JSON log lines. Never pass message text, cookies or secrets here.

export function log(level, msg, fields = {}) {
  const line = JSON.stringify({ ts: new Date().toISOString(), level, logger: 'zalo-personal', msg, ...fields });
  (level === 'error' || level === 'warning' ? process.stderr : process.stdout).write(`${line}\n`);
}
