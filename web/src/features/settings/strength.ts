// SPDX-License-Identifier: MIT
// Copyright 2026 Ngô Thành Trung and Eve One contributors
// The strength bar of "Đổi mật khẩu" (round 12 S3). Only a hint while typing: the server's
// policy (eve.auth.passwords) decides, and it also refuses common passwords this rough score
// does not know about.

const RUNS = [
  '12345678901234567890',
  '09876543210987654321',
  'qwertyuiop',
  'asdfghjkl',
  'zxcvbnm',
  'abcdefghijklmnopqrstuvwxyz',
];

/** Characters of ``text`` that sit inside a run of four or more (1234, qwer, abcd...). */
function runLength(text: string): number {
  let covered = 0;
  for (let i = 0; i + 4 <= text.length; ) {
    let end = i + 4;
    if (!RUNS.some((run) => run.includes(text.slice(i, end)))) {
      i += 1;
      continue;
    }
    while (end < text.length && RUNS.some((run) => run.includes(text.slice(i, end + 1)))) end += 1;
    covered += end - i;
    i = end;
  }
  return covered;
}

/** 0 (very weak) to 4 (very strong). */
export function strength(password: string, username = ''): 0 | 1 | 2 | 3 | 4 {
  if (password.length < 12) return password.length < 8 ? 0 : 1;
  const lowered = password.toLowerCase();
  if (username && lowered.includes(username.toLowerCase())) return 0;
  if (new Set(password).size < 5) return 0;
  const classes = [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter((re) => re.test(password)).length;
  // Characters that are not part of a run, counted once per distinct character.
  const useful = Math.min(password.length - runLength(lowered), new Set(lowered).size * 2);
  let score = useful >= 20 ? 3 : useful >= 14 ? 2 : 1;
  if (classes >= 3 || password.includes(' ')) score += 1;
  if (useful < 10) score = Math.min(score, 1);
  return Math.max(0, Math.min(4, score)) as 0 | 1 | 2 | 3 | 4;
}
