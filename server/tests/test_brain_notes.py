# SPDX-License-Identifier: MIT
# Copyright 2026 Ngô Thành Trung and Eve One contributors
"""Note parsing: frontmatter, wikilinks, tags, folding."""

from __future__ import annotations

import pytest

from eve.brain.notes import (
    content_hash,
    extract_tags,
    extract_wikilinks,
    fold,
    parse_note,
    render_note,
    split_frontmatter,
)


def test_frontmatter_and_title() -> None:
    note = parse_note("memory/a.md", "---\ntitle: Ký ức\ntags: [x, Y]\n---\nBody #inline\n")
    assert note.title == "Ký ức"
    assert note.tags == ["x", "y", "inline"]
    assert note.folder == "memory"
    assert note.body == "Body #inline\n"
    assert note.content_hash == content_hash("---\ntitle: Ký ức\ntags: [x, Y]\n---\nBody #inline\n")


def test_title_falls_back_to_heading_then_file_name() -> None:
    assert parse_note("n.md", "# Heading\ntext").title == "Heading"
    assert parse_note("dir/file name.md", "text").title == "file name"
    assert parse_note("root.md", "x").folder == ""


def test_invalid_or_non_mapping_frontmatter() -> None:
    assert split_frontmatter("---\n: [bad\n---\nbody") == ({}, "---\n: [bad\n---\nbody")
    assert split_frontmatter("---\n- a\n---\nbody") == ({}, "body")
    assert split_frontmatter("no header") == ({}, "no header")


def test_wikilinks_variants_and_code_ignored() -> None:
    body = (
        "See [[Alpha]], [[beta|Beta alias]], [[gamma#Part]], ![[img.png]], [[Alpha]].\n"
        "`[[inline-code]]`\n```\n[[fenced]]\n```\n"
    )
    # An embedded picture or file is not a link to a note (QA3-006); an embedded note is.
    assert extract_wikilinks(body) == ["Alpha", "beta", "gamma"]
    assert extract_wikilinks("![[ảnh/pixel.PNG]] ![[Ghi chú khác]] [[so-do.png]]") == [
        "Ghi chú khác",
        "so-do.png",
    ]


@pytest.mark.parametrize("head", ["ngày: 2026-13-45", "a: !!int x", "a: " + "[" * 5000])
def test_one_unreadable_frontmatter_never_stops_the_vault(head: str) -> None:
    """An impossible date (a slip in Obsidian) raised, and with it every list of notes."""
    text = f"---\n{head}\n---\nThân bài\n"
    assert parse_note("a.md", text).body == text


def test_tags_string_and_bad_types() -> None:
    assert extract_tags({"tags": "a, #b c"}, "") == ["a", "b", "c"]
    assert extract_tags({"tags": 5}, "no tags here, url#frag, #1number") == []


def test_render_roundtrip() -> None:
    text = render_note({"title": "Tiêu đề", "pinned": True}, "line\r\nnext")
    assert text == "---\ntitle: Tiêu đề\npinned: true\n---\nline\nnext\n"
    assert parse_note("a.md", text).frontmatter == {"title": "Tiêu đề", "pinned": True}
    assert render_note({}, "plain\n") == "plain\n"
    # An empty note keeps its title and reads back with an empty body.
    empty = render_note({"title": "Mới"}, "")
    assert empty == "---\ntitle: Mới\n---\n"
    assert parse_note("notes/moi.md", empty).body == ""


def test_fold_removes_vietnamese_diacritics() -> None:
    assert fold("Sao LƯU Đà Nẵng") == "sao luu da nang"


def test_wikilinks_stay_fast_on_many_brackets() -> None:
    """A note full of "[[" must not take quadratic time (CodeQL, v0.0.3 release check)."""
    import time

    from eve.jobs.module import answer_line
    from eve.voice.mouth import speakable

    started = time.monotonic()
    assert extract_wikilinks("[[" * 50_000) == []
    links = extract_wikilinks("x [[Note A]] [[b#h|alias]] ![[img.png]] [[[[c]]")
    assert links == ["Note A", "b", "c"]
    answer_line("[[" * 50_000)
    answer_line("[a](" * 20_000)
    speakable("![" * 4_000)
    assert time.monotonic() - started < 2.0


def test_the_fast_yaml_loader_keeps_the_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    """DEV3-03: notes are read on libyaml, and nothing changes in what they mean."""
    heads = (
        "title: Ghi chú 😀\ntags: [a, 'b']\ncreated: 2026-12-01\npinned: true\nn: 1.5",
        "a: &x [1]\nb: [*x, *x]",  # an alias: refused by both
        "steps:\n  - agent: x\n    task: |\n      một\n      hai\n",
        "a:\t1",
        "- a",
        "a: 2026-13-45",
    )
    fast = [split_frontmatter(f"---\n{head}\n---\nbody") for head in heads]
    assert fast[1] == ({}, f"---\n{heads[1]}\n---\nbody")
    monkeypatch.setattr("eve.brain.notes._FAST_LOADER", None)
    assert fast == [split_frontmatter(f"---\n{head}\n---\nbody") for head in heads]
