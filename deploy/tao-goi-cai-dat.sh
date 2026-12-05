#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
#
# tao-goi-cai-dat.sh: tạo tệp cài đặt eve-vX.Y.Z.run cho người thử từ một tag phát hành đã ký
# (v0.0.3 Đợt 1, D1). Chạy trên máy của người phát hành (Git Bash trên Windows, hoặc macOS/Linux),
# trong bản clone dùng để ký tag:
#
#     bash deploy/tao-goi-cai-dat.sh eve-v0.0.3
#
# Tệp .run = bộ cài deploy/eve-cai-dat.sh LẤY TỪ CHÍNH TAG đó + một gói git (bundle) gồm nhánh eve
# và mọi tag eve-v*. Máy người thử không cần GitHub. Cùng tệp đó dùng để nạp bản mới cho máy đã cài.
# Lệnh dừng nếu tag không có chữ ký hợp lệ theo gpg.ssh.allowedSignersFile của kho này
# (docs/ops/ky-tag-phat-hanh.md mục 2), hoặc tag không nằm trên nhánh eve.
set -euo pipefail

TAG="${1:-}"
OUT_DIR="${2:-.}"
BRANCH=eve
MARK="__GOI_EVE_BEN_DUOI__"

[[ "$TAG" =~ ^eve-v[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "Cách dùng: bash deploy/tao-goi-cai-dat.sh eve-vX.Y.Z [thư mục ra]" >&2; exit 2; }
git rev-parse --git-dir >/dev/null 2>&1 || { echo "Chạy trong thư mục kho mã Eve." >&2; exit 1; }

echo "==> Kiểm chữ ký $TAG"
git verify-tag "$TAG"
git rev-parse --verify -q "refs/heads/$BRANCH" >/dev/null || { echo "Không có nhánh $BRANCH trong kho này (git fetch origin $BRANCH:$BRANCH)." >&2; exit 1; }
git merge-base --is-ancestor "$TAG" "$BRANCH" || { echo "$TAG không nằm trên nhánh $BRANCH." >&2; exit 1; }

# Gói chứa nhánh eve đến đúng tag, để máy người thử không nhận commit chưa phát hành.
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
git clone -q --no-checkout --branch "$BRANCH" . "$work/repo"
git -C "$work/repo" fetch -q --no-tags . "refs/tags/eve-v*:refs/tags/eve-v*"
git -C "$work/repo" update-ref "refs/heads/$BRANCH" "$TAG^{commit}"
mapfile -t TAGS < <(git -C "$work/repo" tag -l 'eve-v*' --merged "$BRANCH")
git -C "$work/repo" bundle create "$work/eve.bundle" "$BRANCH" "${TAGS[@]}" 2>/dev/null
git -C "$work/repo" bundle verify "$work/eve.bundle" >/dev/null

OUT="$OUT_DIR/$TAG.run"
{
  git show "$TAG:deploy/eve-cai-dat.sh"
  printf '\n%s\n' "$MARK"
  cat "$work/eve.bundle"
} >"$OUT"

echo "==> Đã tạo $OUT ($(du -h "$OUT" | cut -f1)), gồm các tag: ${TAGS[*]}"
if command -v sha256sum >/dev/null; then sha256sum "$OUT"; else shasum -a 256 "$OUT"; fi
echo "Cài trên máy người thử: chép tệp lên máy, rồi chạy: sudo bash $(basename "$OUT")"
