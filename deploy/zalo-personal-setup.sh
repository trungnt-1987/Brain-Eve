#!/usr/bin/env bash
# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
#
# No longer needed since v0.4.0 (owner 10/12/2026: "làm tương tự như mã nguồn mẫu"). The Zalo
# sidecar is part of the Docker stack and Eve links itself to it when Zalo cá nhân is switched on,
# so there is nothing to run here. Kept only so that old notes pointing at it give a clear answer.
set -euo pipefail

echo "Zalo cá nhân không cần cài từ v0.4.0."
echo "Trong Eve: Kết nối > Kênh nhắn tin > Zalo cá nhân > Bật (đánh dấu \"Tôi hiểu rủi ro\"),"
echo "rồi quét mã QR bằng tài khoản Zalo phụ."
echo "Máy chưa có container zalo-personal: cập nhật Eve (nút Cập nhật ngay), hoặc chạy"
echo "  docker compose up -d --build   (trong thư mục deploy)."
