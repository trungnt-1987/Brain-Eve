# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""The Markdown reader for Google Docs (v0.1.35)."""

from __future__ import annotations

import pytest

from eve.documents import markdown as md

SAMPLE = """# Mô tả công việc

**Vị trí:** Editor media

## Quyền lợi
- Lương 15-18 triệu
  - Thưởng dự án
- Bảo hiểm đầy đủ

1. Gửi CV
2. Phỏng vấn

| Ca | Giờ |
|----|-----|
| Sáng | 6h-14h |
| Chiều | 14h-22h |

> Ghi chú của phòng nhân sự

---
Xem [trang tuyển dụng](https://example.com/jd?a=1&b=2).
"""


def test_a_job_description_keeps_its_structure_and_diacritics() -> None:
    html = md.render(SAMPLE, "jd")
    assert html.startswith("<!DOCTYPE html>")
    assert "<h1" in html
    assert "<h2" in html
    assert html.count("<table") == 1
    assert html.count("<ul") == 2  # the list and the nested one
    assert "<ol" in html
    assert "font-style:italic" in html  # the quote
    assert "<hr" in html
    assert "Mô tả công việc" in html
    assert 'href="https://example.com/jd?a=1&amp;b=2"' in html
    assert "6h-14h" in html


def test_every_template_renders() -> None:
    for key in md.TEMPLATES:
        assert "<body" in md.render("# A\n\ntext", key)


def test_an_unknown_template_falls_back_or_is_refused() -> None:
    try:
        html = md.render("hi", "khong-co")
    except md.DocumentError:
        return
    assert "<body" in html


@pytest.mark.parametrize(
    "text",
    [
        "<script>alert(1)</script>",
        "<img src=x onerror=alert(1)>",
        "[x](javascript:alert(1))",
        "[x](data:text/html;base64,AAAA)",
        '<a href="https://evil.example">x</a>',
        "`<b>`",
        "| <i> | b |\n|---|---|\n| <u> | d |",
        "# <h1>t</h1>",
    ],
)
def test_nothing_the_model_writes_becomes_live_html(text: str) -> None:
    html = md.render(text)
    body = html.split("<body", 1)[1]
    assert "<script" not in body
    assert "<img" not in body
    assert "onerror=" not in body.replace("&", "") or "&lt;" in body
    assert 'href="javascript' not in body
    assert 'href="data' not in body
    assert '<a href="https://evil' not in body


def test_control_and_bidi_characters_are_dropped() -> None:
    html = md.render("a\u202eb\x00c\x07d")
    assert "\u202e" not in html
    assert "\x00" not in html
    assert "\x07" not in html


def test_limits_are_kept() -> None:
    with pytest.raises(md.DocumentError):
        md.render("x" * (md.MAX_CHARS + 1))
    with pytest.raises(md.DocumentError):
        md.render("\n".join("a" for _ in range(md.MAX_LINES + 1)))


def test_deep_lists_and_wide_tables_are_capped() -> None:
    deep = "\n".join("  " * n + "- x" for n in range(12))
    assert md.render(deep).count("<ul") <= md.MAX_DEPTH + 1
    wide = "|" + "|".join("c" for _ in range(40)) + "|\n|" + "|".join("-" for _ in range(40)) + "|"
    assert md.render(wide).count("<td") + md.render(wide).count("<th") <= md.MAX_COLUMNS * 2


def test_title_comes_from_the_first_heading() -> None:
    assert md.title_of("intro\n\n# Đơn xin việc\n\n## Khác") == "Đơn xin việc"
    assert md.title_of("không có tiêu đề", "Mặc định") == "Mặc định"


# -- QA round 1 and Security round 1 (v0.1.35) -------------------------------------------------


def test_a_long_run_of_spaces_in_a_heading_is_not_slow() -> None:
    """SEC1-01: the closing ``#`` is cut by string work, not by a backtracking pattern."""
    import time

    line = "# " + "a" + " " * 190_000 + "b #"
    started = time.perf_counter()
    md.render(line)
    md.title_of(line)
    assert time.perf_counter() - started < 1.0


def test_a_heading_keeps_a_hash_that_belongs_to_the_word() -> None:
    assert md.title_of("# Lập trình C#\n\nnội dung") == "Lập trình C#"
    assert md.title_of("## Mục ##\n") == "Mục"


def test_a_code_span_in_a_link_label_never_leaks_a_placeholder() -> None:
    html = md.render("[`x`](https://example.com/a)")
    assert "\x00" not in html
    assert "https://example.com/a" in html


def test_a_link_with_a_user_name_in_it_is_not_a_link() -> None:
    html = md.render("[xem](https://docs.google.com@evil.example/x)")
    assert "evil.example" not in html or "href" not in html


def test_plain_text_drops_control_and_reversing_characters() -> None:
    assert md.plain_text("JD\u202e\u0000 Editor\u200b  media\n", 60) == "JD Editor media"
    assert md.plain_text("x" * 100, 10) == "x" * 10


def test_other_patterns_are_not_slow_with_many_spaces() -> None:
    """SEC2-01: no pattern with two ``\\s*`` side by side."""
    import time

    started = time.perf_counter()
    for text in (
        "a|b\n" + " " * 150_000 + "x",
        "a|b\n" + "-" * 50_000 + " " * 50_000,
        "-" + " " * 100_000 + "x",
        "- " * 50_000 + "x",
    ):
        md.render(text)
    assert time.perf_counter() - started < 1.0


def test_tables_and_rules_still_work() -> None:
    assert "<table" in md.render("Ca|Giờ\n---|---\nSáng|6h")
    assert "<table" in md.render("| Ca | Giờ |\n|:--|--:|\n| Sáng | 6h |")
    assert "<hr" in md.render("trên\n\n* * *\n\ndưới")
    assert "<hr" in md.render("___")
    assert "<hr" not in md.render("--")
