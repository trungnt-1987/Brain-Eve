#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
# Kiểm nhanh (vài giây, không cần Python hay Node) rằng mọi tệp nguồn/cấu hình do Eve viết đều có
# dòng "SPDX-License-Identifier: MIT" trong 5 dòng đầu. Cùng danh sách với
# server/tests/test_license_headers_repo.py (EVE-057), chạy trước khi đẩy để khỏi đỏ CI vì tệp mới.
# Dùng: bash scripts/kiem-tra-header.sh   (trả về mã 1 nếu có tệp thiếu)
set -euo pipefail
cd "$(dirname "$0")/.."

# "thư mục|mẫu tên tệp" (giữ khớp với PATTERNS trong test nói trên)
RULES=(
  "web/src|*.ts *.tsx *.css"
  "web|Dockerfile vite.config.ts eslint.config.js"
  "sidecars/zalo-personal|*.js *.mjs *.ts Dockerfile"
  "tests/e2e|*.ts *.py *.sh"
  "tests/security|*.sh"
  "tests/sandbox|*.sh *.py"
  "deploy|*.yml *.yaml *.sh *.conf Dockerfile*"
  "server|Dockerfile pyproject.toml"
  "sandbox|*.py Dockerfile"
  ".github|*.yml *.yaml"
)
bad=0
for rule in "${RULES[@]}"; do
  dir="${rule%%|*}"; names="${rule#*|}"
  [ -d "$dir" ] || continue
  for name in $names; do
    while IFS= read -r f; do
      if ! head -n 5 "$f" | grep -q "SPDX-License-Identifier: MIT"; then
        echo "THIẾU header SPDX: $f"; bad=1
      fi
    done < <(find "$dir" \( -name node_modules -o -name .venv -o -name dist -o -name .e2e -o -name test-results -o -name playwright-report -o -name volumes \) -prune -o -type f -name "$name" -print)
  done
done
[ "$bad" = 0 ] && echo "Header SPDX: đủ." || { echo "Thêm 2 dòng đầu tệp theo CONTRIBUTING.md mục 6."; exit 1; }
