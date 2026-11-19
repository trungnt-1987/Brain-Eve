# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Backup of the database and vault: local archives, rclone crypt remotes, restore tests.

ISO/IEC 27001:2022 A.8.13 (backup), A.8.24 (cryptography), A.5.23 (cloud services).
The master key and rclone config are never inside an archive (see docs/ops/sao-luu-khoi-phuc.md).
"""
