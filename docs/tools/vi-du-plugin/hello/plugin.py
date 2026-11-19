# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Ngô Thành Trung and Brain Eve contributors
"""Plugin mẫu: mỗi tool là một hàm cùng tên, nhận dict tham số, trả str hoặc dict/list."""


def greet(args: dict) -> str:
    return f"Xin chào {args.get('name', 'anh')}!"


def count_chars(args: dict) -> dict:
    text = str(args.get("text", ""))
    return {"chars": len(text), "words": len(text.split())}
